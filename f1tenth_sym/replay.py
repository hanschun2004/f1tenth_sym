"""A rosbag2 recording, read straight from its files and shown at any moment of it.

Nothing is published: a replay must not reach the running simulator or the algorithm. A moment
is built from the newest message of every topic up to then, in the format of docs/PROTOCOL.md,
so the GUI draws it like the watch mode does. Stepping back and forth gives the same picture.
"""
from bisect import bisect_right
from collections import Counter, OrderedDict
import glob
import math
import os
import re
from types import SimpleNamespace

import rclpy.logging
from rclpy.serialization import deserialize_message
import rosbag2_py
from rosidl_runtime_py.utilities import get_message
import yaml

from . import convert as cv
from .engine.maps import list_maps, load_map
from .events import EventLog
from .laps import LapTimer
from .localization import Frames, Localization, ODOMETRY, seconds, WITH_COVARIANCE
from .web_node import HIDDEN_TOPICS, overlay_data, OVERLAY_TYPES, WebNode

# The same limits as the watch mode, see watch_node.py
GAP_S = 1.0
STALE_S = 0.5
JOYSTICK_S = 0.2
YAW_RATE_S = 0.2

MAX_BYTES = 2 * 1024 ** 3   # everything is kept in memory
SERIES_S = 0.05             # step of the speed graph
EVENT_S = 0.1               # how often the event detector looks
CHECKPOINT = 50             # marker messages between two saved states
STORAGE = {'.db3': 'sqlite3', '.mcap': 'mcap'}
SCAN = 'sensor_msgs/msg/LaserScan'
DRIVE = 'ackermann_msgs/msg/AckermannDriveStamped'
GRID = 'nav_msgs/msg/OccupancyGrid'
MARKERS = ('visualization_msgs/msg/Marker', 'visualization_msgs/msg/MarkerArray')
# Cannot be drawn and would fill the memory.
SKIP_TYPES = {'sensor_msgs/msg/Image', 'sensor_msgs/msg/CompressedImage',
              'theora_image_transport/msg/Packet'}
BAG_MAP = '(rosbag)'


def bag_files(path):
    """(files in recording order, storage id) of a bag folder or a single bag file."""
    if os.path.isfile(path):
        if os.path.splitext(path)[1] in STORAGE:
            return [path], STORAGE[os.path.splitext(path)[1]]
        path = os.path.dirname(path)    # metadata.yaml was given
    if not os.path.isdir(path):
        raise ValueError(f'there is no folder {path}')
    try:
        with open(os.path.join(path, 'metadata.yaml')) as f:
            meta = yaml.safe_load(f)['rosbag2_bagfile_information']
        if meta.get('compression_mode'):
            raise ValueError('this bag is compressed. Decompress it first, for example with '
                             '"ros2 bag convert"')
    except (OSError, KeyError, TypeError, yaml.YAMLError):
        pass    # a recording that was killed has none, and the files are enough
    # Split recordings are named <bag>_0, <bag>_1, ... <bag>_10.
    folder = glob.escape(path)
    found = [f for ext in STORAGE for f in glob.glob(os.path.join(folder, '*' + ext))]
    files = sorted(found, key=lambda f: [
        int(t) if t.isdigit() else t for t in re.split(r'(\d+)', f)])
    if not files:
        inside = [d for d in sorted(os.listdir(path))
                  if glob.glob(os.path.join(glob.escape(os.path.join(path, d)), '*.db3'))]
        raise ValueError('no .db3 or .mcap file in this folder'
                         + (f'. Open one of the bags inside it: {", ".join(inside[:5])}'
                            if inside else ''))
    return files, STORAGE[os.path.splitext(files[0])[1]]


class Topic:

    def __init__(self, name, msg_type):
        self.name = name
        self.msg_type = msg_type
        self.times = []     # ns while reading, then seconds from the start
        self.raw = []
        self.cls = None
        self.error = None
        try:
            self.cls = get_message(msg_type)
        except (AttributeError, ImportError, ValueError):
            self.error = f'{msg_type} is not installed on this computer'

    def index(self, t):
        """Of the newest message up to t, or -1."""
        return bisect_right(self.times, t) - 1


def read_bag(path):
    """({name: Topic}, start time in ns, [skipped topic names])."""
    files, storage = bag_files(path)
    topics, skipped, size = {}, set(), 0
    for file in files:
        reader = rosbag2_py.SequentialReader()
        try:
            reader.open(rosbag2_py.StorageOptions(uri=file, storage_id=storage),
                        rosbag2_py.ConverterOptions('cdr', 'cdr'))
            types = {t.name: t.type for t in reader.get_all_topics_and_types()}
            while reader.has_next():
                name, data, stamp = reader.read_next()
                if name in HIDDEN_TOPICS or types[name] in SKIP_TYPES:
                    skipped.add(name)
                    continue
                size += len(data)
                if size > MAX_BYTES:
                    raise ValueError('this bag is larger than 2 GB without its images. Cut it '
                                     'down with "ros2 bag convert" or record fewer topics')
                if name not in topics:
                    topics[name] = Topic(name, types[name])
                topics[name].times.append(stamp)
                topics[name].raw.append(data)
        except RuntimeError as e:   # what rosbag2 raises for a broken or unknown file
            raise ValueError(f'cannot read {os.path.basename(file)}: {e}') from e
    if not topics:
        raise ValueError('there is no message in this bag')
    start = min(t.times[0] for t in topics.values())
    for t in topics.values():
        order = sorted(range(len(t.times)), key=t.times.__getitem__)
        t.raw = [t.raw[i] for i in order]
        t.times = [(t.times[i] - start) * 1e-9 for i in order]
    return topics, start, sorted(skipped)


class _NoNode:
    """Localization subscribes through its node. A replay hands it the messages instead."""

    def create_subscription(self, *args, **kwargs):
        return None

    def guard(self, fn):
        return fn

    def get_logger(self):
        return rclpy.logging.get_logger('f1tenth_sym.replay')


class Replay:

    ego = 'ego_racecar'

    def __init__(self, path, options):
        """options: maps_dir, vehicle, lidar_mount, half_width, min_lap_m."""
        self.options = options
        self.path = path
        self.name = os.path.basename(os.path.normpath(path))
        self.topics, self.start_ns, self.skipped = read_bag(path)
        self.duration = max(t.times[-1] for t in self.topics.values())
        self.cache = OrderedDict()      # (topic, index) -> message
        self.markers = {}               # topic -> {index: marker states}
        self.find_roles()
        self.read_tf()
        self.build_track()
        self.start_line = self.samples[0][2] if self.samples else None
        self.build_laps()
        self.build_events()

    # ---- messages ---------------------------------------------------------

    def message(self, topic, i):
        key = (topic.name, i)
        msg = self.cache.get(key)
        if msg is None:
            msg = self.cache[key] = deserialize_message(topic.raw[i], topic.cls)
            while len(self.cache) > 500:
                self.cache.popitem(last=False)
        return msg

    def latest(self, role, t):
        """(message, its age) of the topic of a role at t, or (None, None)."""
        topic = self.roles.get(role)
        i = -1 if topic is None else topic.index(t)
        if i < 0:
            return None, None
        return self.message(topic, i), t - topic.times[i]

    def fresh(self, role, t):
        msg, age = self.latest(role, t)
        return msg if msg is not None and age <= STALE_S else None

    # ---- which topic is what ----------------------------------------------

    def find_roles(self):
        usable = {n: t.msg_type for n, t in self.topics.items() if not t.error}

        def only(default, kind):
            return WebNode.choose(usable, kind, None, default, ())

        odometry = [n for n, kind in usable.items() if kind == ODOMETRY and 'opp' not in n]
        frames = {n: self.message(self.topics[n], 0).header.frame_id.lstrip('/') for n in odometry}
        # The odometry in the map frame: the true position in a simulator bag.
        truth = sorted((n for n in odometry if frames[n] == 'map'), key=lambda n: (len(n), n))
        wheels = [n for n in odometry if frames[n] != 'map']
        names = {
            'speed': '/odom' if '/odom' in usable else wheels[0] if len(wheels) == 1 else None,
            'scan': only('/scan', SCAN),
            'map': only('/map', GRID),
            'drive': only('/drive', DRIVE),
            'command': '/ackermann_cmd',
            'joystick': '/teleop',
            'vesc': '/sensors/core',
            'truth': truth[0] if truth else None,
            'collision': next((n for n in sorted(usable) if re.fullmatch(
                r'/(?!opp)\w*/collision', n)), None),
        }
        self.roles = {role: self.topics[n] for role, n in names.items() if n in usable}
        self.opponents = sorted(
            n for n, kind in usable.items() if kind == ODOMETRY
            and re.fullmatch(r'/opp_racecar\d*/odom', n))

    def read_tf(self):
        self.static = Frames('')
        self.links = {}     # child -> ([time], [(parent, pose, stamp)])
        self.tf = []        # the converted /tf messages, for build_track
        for name, keep in (('/tf_static', False), ('/tf', True)):
            topic = self.topics.get(name)
            if topic is None or topic.error:
                continue
            for i, at in enumerate(topic.times):
                msg = deserialize_message(topic.raw[i], topic.cls)
                if keep:
                    self.tf.append(msg)
                for parent, child, pose, stamp in Localization.links(msg):
                    if keep:
                        times, links = self.links.setdefault(child, ([], []))
                        times.append(at)
                        links.append((parent, pose, stamp))
                    else:
                        self.static.set_fixed(parent, child, pose)
        frames = set(self.links) | set(self.static.fixed)
        frames |= {parent for parent, _ in self.static.fixed.values()}
        frames |= {links[1][0][0] for links in self.links.values()}
        ego = sorted(f for f in frames if f.endswith('/base_link') and not f.startswith('opp'))
        self.base_frame = 'base_link' if 'base_link' in frames or not ego else ego[0]
        self.static.base = self.base_frame

    def frames_at(self, t):
        frames = Frames(self.base_frame)
        frames.fixed = self.static.fixed
        for child, (times, links) in self.links.items():
            i = bisect_right(times, t) - 1
            if i >= 0:
                frames.set_moving(links[i][0], child, links[i][1], links[i][2], times[i])
        return frames

    # ---- the path of the car ----------------------------------------------

    def build_track(self):
        """Runs the localization of the watch mode over the whole recording."""
        self.samples = []   # (time, stamp, pose, source, jumps so far)
        self.heard = []     # times a position arrived
        self.jumps = []     # (time, size)
        now = 0.0
        speed_role = self.roles.get('speed') or self.roles.get('truth')

        def speed():
            i = speed_role.index(now) if speed_role else -1
            return self.message(speed_role, i).twist.twist.linear.x if i >= 0 else None

        def moved(stamp, pose, msg):
            self.samples.append((now, stamp, pose, loc.source, loc.jumps))

        loc = Localization(_NoNode(), self.base_frame, 'laser',
                           tuple(self.options['lidar_mount']), '', moved, clock=lambda: now)
        loc.speed = speed
        loc.frames.fixed = self.static.fixed
        self.localization = loc

        skip = {'/initialpose'} | {r.name for k, r in self.roles.items() if k == 'speed'}
        feed = []
        for name, topic in self.topics.items():
            if topic.error:
                continue
            is_pose = (topic.msg_type in (ODOMETRY, WITH_COVARIANCE) and name not in skip
                       and 'opp' not in name)
            if name == '/tf' or is_pose:
                feed += [(at, name, i) for i, at in enumerate(topic.times)]
        for now, name, i in sorted(feed):
            topic = self.topics[name]
            msg = self.tf[i] if name == '/tf' else deserialize_message(topic.raw[i], topic.cls)
            before = loc.jumps
            if name == '/tf':
                loc.on_tf(msg)
            else:
                loc.on_message(name, msg)
            if loc.heard == now:
                self.heard.append(now)
            if loc.jumps > before:
                self.jumps.append((now, loc.jump_size))
        self.tf = None
        # The first messages may come from a fallback, before the usual source was heard.
        usual = Counter(s[3]['topic'] for s in self.samples).most_common(1)
        self.pose_source = next((s[3] for s in reversed(self.samples)
                                 if s[3]['topic'] == usual[0][0]), None) if usual else None
        if usual:
            first = next(i for i, s in enumerate(self.samples) if s[3]['topic'] == usual[0][0])
            del self.samples[:first]
        self.sample_times = [s[0] for s in self.samples]
        self.jump_times = [j[0] for j in self.jumps]

    def sample(self, t):
        """Index of the position of the car at t, or -1."""
        return bisect_right(self.sample_times, t) - 1

    def broken(self, i):
        """True if the car did not drive from sample i - 1 to sample i."""
        (_, stamp, _, _, jumps), (_, before, _, _, old) = self.samples[i], self.samples[i - 1]
        return jumps > old or not -1.0 < stamp - before <= GAP_S

    # ---- laps and events --------------------------------------------------

    def build_laps(self):
        timer = LapTimer(self.options['half_width'], self.options['min_lap_m'])
        if self.start_line:
            timer.set_line(self.start_line)
        self.lap_at = []    # per sample: (laps done, time of the running lap)
        self.laps = []
        self.hits = []      # (time, [x, y])
        hit = self.roles.get('collision')
        for i, (at, stamp, pose, _, _) in enumerate(self.samples):
            if i and self.broken(i):
                timer.abort()
            if timer.update(stamp, pose[0], pose[1]):
                self.laps.append({**timer.laps[-1], 't': round(at, 3)})
            j = hit.index(at) if hit else -1
            if j >= 0 and self.message(hit, j).data and timer.hit(pose[0], pose[1]):
                self.hits.append((round(at, 3), timer.collisions[-1]))
            self.lap_at.append((len(timer.laps), timer.current))

    def lap_info(self, t):
        i = self.sample(t)
        done, current = self.lap_at[i] if i >= 0 else (0, None)
        times = [lap['time'] for lap in self.laps[:done]]
        return {'count': done, 'last': times[-1] if times else None,
                'best': min(times, default=None),
                'current': None if current is None else round(current, 3)}

    def build_events(self):
        """What the watch mode would have listed while the car drove."""
        log = EventLog(limit=2000)
        signals = {k: self.roles.get(r) for k, r in
                   (('odom', 'speed'), ('scan', 'scan'), ('vesc', 'vesc'), ('drive', 'drive'))}
        for step in range(int(self.duration / EVENT_S) + 1):
            t = step * EVENT_S
            heard = {}
            for signal, topic in signals.items():
                i = topic.index(t) if topic else -1
                heard[signal] = topic.times[i] if i >= 0 else None
            i = bisect_right(self.heard, t) - 1
            heard['pose'] = self.heard[i] if i >= 0 else None
            n = bisect_right(self.jump_times, t)
            vesc, _ = self.latest('vesc', t)
            for kind, info in log.check(
                    t, heard, n, cv.num(self.jumps[n - 1][1], 3) if n else None,
                    None if vesc is None else int(vesc.state.fault_code)):
                self.add_event(log, kind, t, **info)
        hit = self.roles.get('collision')
        before = False
        for i, t in enumerate(hit.times if hit else []):
            now = bool(deserialize_message(hit.raw[i], hit.cls).data)
            if now and not before:
                self.add_event(log, 'collision', t)
            before = now
        self.events = sorted(log.events, key=lambda e: e['t'])

    def add_event(self, log, kind, t, **info):
        i = self.sample(t)
        log.add(kind, t=round(t, 3), at=round(self.start_ns * 1e-9 + t, 3),
                stamp=round(self.samples[i][1], 3) if i >= 0 else None, **info)

    def set_start_line(self, pose):
        self.start_line = pose
        self.build_laps()

    # ---- one moment -------------------------------------------------------

    def state(self, t):
        i = self.sample(t)
        pose = self.samples[i][2] if i >= 0 else None
        seen = {k: self.latest(r, t)[1] for k, r in (
            ('odom', 'speed'), ('scan', 'scan'), ('command', 'command'), ('drive', 'drive'),
            ('joystick', 'joystick'), ('vesc', 'vesc'))}
        h = bisect_right(self.heard, t) - 1
        seen['pose'] = t - self.heard[h] if h >= 0 else None
        n = bisect_right(self.jump_times, t)
        command = self.command(t)
        speed, slip = self.motion(t, command['speed'])
        hit, _ = self.latest('collision', t)
        vesc = self.fresh('vesc', t)
        car = {
            'id': self.ego, 'pose': None if pose is None else cv.pose_out(pose),
            'speed': speed, 'steer': None, 'yaw_rate': self.yaw_rate(t), 'slip': slip,
            'command': command, 'collision': None if hit is None else bool(hit.data),
            'vesc': None if vesc is None else {
                'voltage': cv.num(vesc.state.voltage_input, 2),
                'fault': int(vesc.state.fault_code)},
            'jumps': {'count': n, 'size': cv.num(self.jumps[n - 1][1], 3) if n else None,
                      'ago': round(t - self.jump_times[n - 1], 1) if n else None},
            'lap': self.lap_info(t),
        }
        # Named also before their first message, so the list of topics does not change in between.
        sources = {role: self.roles[role].name if role in self.roles else None for role in
                   ('speed', 'scan', 'map', 'drive', 'command', 'joystick', 'vesc')}
        sources['pose'] = self.samples[i][3] if i >= 0 else self.pose_source
        return {
            'type': 'state', 'time': round(t, 3), 'paused': False,
            'age': {k: None if a is None else round(a, 2) for k, a in seen.items()},
            'cars': [car] + self.opponent_cars(t),
            'scan': self.scan(t),
            'from': sources,
        }

    def motion(self, t, wanted):
        """(speed, slip angle). Only the odometry of a simulator also knows the slip."""
        if 'speed' in self.roles:
            wheels = self.fresh('speed', t)
            return None if wheels is None else cv.num(wheels.twist.twist.linear.x), None
        truth = self.fresh('truth', t)
        if truth is None:
            return None, None
        v = truth.twist.twist.linear
        slip = None
        if math.hypot(v.x, v.y) > 0.5:
            # Backwards is reversing when that was asked for, and a spin when it was not.
            way = -1.0 if wanted is not None and wanted < 0 else 1.0
            slip = cv.num(math.atan2(way * v.y, way * v.x))
        return cv.num(v.x), slip

    def command(self, t):
        sent, _ = self.latest('command', t)
        applied = sent is not None
        msg = self.fresh('command' if applied else 'drive', t)
        if msg is None:
            return {'speed': None, 'steer': None, 'source': None, 'applied': applied}
        stick = self.roles.get('joystick')
        j = stick.index(t) if stick else -1
        command = self.roles.get('command')
        joystick = (applied and j >= 0
                    and command.times[command.index(t)] - stick.times[j] <= JOYSTICK_S)
        return {'speed': cv.num(msg.drive.speed), 'steer': cv.num(msg.drive.steering_angle),
                'source': 'joystick' if joystick else 'drive', 'applied': applied}

    def yaw_rate(self, t):
        i = self.sample(t)
        if i < 0 or t - self.sample_times[i] > STALE_S:
            return None
        first = i
        while first > 0 and not self.broken(first) and (
                self.samples[i][1] - self.samples[first - 1][1] <= YAW_RATE_S + 1e-6):
            first -= 1
        (_, t0, a, _, _), (_, t1, b, _, _) = self.samples[first], self.samples[i]
        turn = math.remainder(b[2] - a[2], math.tau)
        return cv.num(turn / (t1 - t0)) if t1 - t0 > 0.05 else None

    def scan(self, t):
        msg = self.fresh('scan', t)
        if msg is None:
            return None
        pose = (0.0, 0.0, 0.0)
        i = self.sample(t)
        if i >= 0:  # where the car was when the scan was taken
            stamp = seconds(msg.header.stamp)
            pose = min(self.samples[max(0, i - 99):i + 1], key=lambda s: abs(s[1] - stamp))[2]
        mount = self.localization.mount(msg.header.frame_id)
        return {'car': self.ego, 'local': i < 0,
                'pose': cv.pose_out(cv.compose(pose, mount)), 'mount': cv.pose_out(mount),
                'angle_min': cv.num(msg.angle_min, 6),
                'angle_increment': cv.num(msg.angle_increment, 8),
                'ranges_mm': cv.scan_ranges_mm(msg.ranges, msg.range_min, msg.range_max)}

    def opponent_cars(self, t):
        cars = []
        for name in self.opponents:
            topic = self.topics[name]
            i = topic.index(t)
            if i < 0 or t - topic.times[i] > STALE_S:
                continue
            msg = self.message(topic, i)
            cars.append({
                'id': name.split('/')[1], 'pose': cv.pose_out(cv.pose2d(msg.pose.pose)),
                'speed': cv.num(msg.twist.twist.linear.x), 'steer': None,
                'yaw_rate': cv.num(msg.twist.twist.angular.z), 'slip': None,
                'command': {'speed': None, 'steer': None, 'source': None, 'applied': False},
                'collision': None, 'lap': {'count': 0, 'last': None, 'best': None,
                                           'current': None}})
        return cars

    # ---- overlays ---------------------------------------------------------

    def frame_pose(self, frame_id, t):
        i = self.sample(t)
        where = SimpleNamespace(frames=self.frames_at(t),
                                default_mount=tuple(self.options['lidar_mount']))
        return WebNode.where_is(frame_id, where, self.samples[i][2] if i >= 0 else None)

    def sensor_frame(self, frame_id, t):
        if self.sample(t) >= 0:
            return self.frame_pose(frame_id, t), False
        found = self.frames_at(t).to_map(frame_id.lstrip('/'))
        if found:
            return found[0], False
        return self.localization.mount(frame_id), True

    def overlay(self, name, t):
        topic = self.topics.get(name)
        out = {'type': 'overlay', 'topic': name, 'error': None, 'kind': None}
        if topic is None:
            return out
        if topic.error:
            out['error'] = topic.error
            return out
        i = topic.index(t)
        if i < 0:
            return out
        try:
            if topic.msg_type in MARKERS:
                out.update(self.marker_overlay(topic, i, t))
            elif topic.msg_type in OVERLAY_TYPES:
                at = topic.times[i]
                out.update(overlay_data(self.message(topic, i),
                                        lambda frame: self.frame_pose(frame, at),
                                        lambda frame: self.sensor_frame(frame, at)))
            else:
                out.update(kind='values', values=cv.values_out(self.message(topic, i)))
        except (LookupError, ValueError) as e:
            out['error'] = str(e)
        return out

    def marker_overlay(self, topic, i, t):
        """Markers add up, so this starts from a state saved on the way."""
        saved = self.markers.setdefault(topic.name, {-1: cv.MarkerStore()})
        start = max(k for k in saved if k <= i)
        store = saved[start].copy()
        error = None
        for k in range(start + 1, i + 1):
            at = topic.times[k]
            msg = self.message(topic, k)
            for m in msg.markers if hasattr(msg, 'markers') else [msg]:
                try:
                    frame = ((0, 0, 0) if m.action in (2, 3)
                             else self.frame_pose(m.header.frame_id, at))
                except LookupError as e:
                    error = str(e)
                    continue
                store.apply(m, frame, at)
            if k % CHECKPOINT == 0 or k == i:
                for old in [j for j in saved if j >= 0 and j % CHECKPOINT and j != k]:
                    del saved[old]  # only the newest of the states in between is kept
                saved[k] = store.copy()
        store.expire(t)
        return {'kind': 'markers', 'markers': store.items(), 'error': error}

    # ---- the recording as a whole -----------------------------------------

    def info(self):
        track, last = [], None
        for t, _, pose, _, _ in self.samples:
            if last is None or math.dist(pose[:2], last[:2]) >= 0.02:
                broke = last is None or math.dist(pose[:2], last[:2]) > 1.0
                track.append([round(t, 3), cv.num(pose[0], 3), cv.num(pose[1], 3), broke])
                last = pose
        step = max(SERIES_S, self.duration / 40000)
        series = []
        for k in range(int(self.duration / step) + 1):
            t = k * step
            wanted = self.command(t)['speed']
            series.append([round(t, 3), self.motion(t, wanted)[0], wanted])
        vehicle = dict(self.options['vehicle'])
        if not ('truth' in self.roles and 'speed' not in self.roles):
            vehicle['center_offset'] = round(vehicle['wheelbase'] / 2, 4)   # pose is the rear axle
        return {
            'name': self.name, 'path': self.path, 'duration': round(self.duration, 3),
            'vehicle': vehicle, 'ego': self.ego, 'epoch': round(self.start_ns * 1e-9, 3),
            'defaults': self.drawn_topics(), 'start': self.first_picture(),
            'topics': [{'topic': n, 'msg_type': t.msg_type, 'count': len(t.times)}
                       for n, t in sorted(self.topics.items())],
            'skipped': self.skipped,
            'steps': {role: self.roles[role].name for role in ('scan', 'drive', 'command', 'speed')
                      if role in self.roles},
            'maps': ([BAG_MAP] if 'map' in self.roles else [])
            + list_maps(self.options['maps_dir']),
            'track': track, 'series': series, 'events': self.events,
            **self.lap_summary(),
        }

    def drawn_topics(self):
        """The topics that make the picture, checked when the bag is opened."""
        drawn = ('scan', 'map', 'drive', 'command')
        names = [self.roles[r].name for r in drawn if r in self.roles] + self.opponents
        return names + [self.pose_source['topic']] if self.pose_source else names

    def first_picture(self):
        """The first moment with the car, the scan and the map."""
        firsts = [self.roles[r].times[0] for r in ('scan', 'map') if r in self.roles]
        firsts += self.sample_times[:1]
        return math.ceil(min(max(firsts, default=0.0), self.duration) * 1000) / 1000

    def lap_summary(self):
        return {'laps': self.laps, 'collisions': self.hits,
                'start_line': None if self.start_line is None else {
                    'pose': cv.pose_out(self.start_line),
                    'half_width': self.options['half_width']}}

    def times(self, name):
        topic = self.topics.get(name)
        if topic is None:
            raise ValueError(f'no topic {name} in this bag')
        return [round(t, 4) for t in topic.times]

    def map_index(self, t):
        topic = self.roles.get('map')
        return -1 if topic is None else max(0, topic.index(t))

    def map(self, name, t=0.0):
        """(description, cells) of a map: the recorded one at t, or an installed one."""
        if name == BAG_MAP and 'map' in self.roles:
            i = self.map_index(t)
            grid = self.message(self.roles['map'], i)
            info = grid.info
            return ({'name': BAG_MAP, 'index': i, 'width': info.width, 'height': info.height,
                     'resolution': round(info.resolution, 7),
                     'origin': cv.pose_out(cv.pose2d(info.origin))}, grid.data)
        if name not in list_maps(self.options['maps_dir']):   # also keeps paths out
            raise ValueError(f'no map {name!r}')
        grid = load_map(os.path.join(self.options['maps_dir'], name + '.yaml'))
        return ({'name': name, 'index': 0, 'width': grid.width, 'height': grid.height,
                 'resolution': round(grid.resolution, 7), 'origin': cv.pose_out(grid.origin)},
                grid.occupancy)
