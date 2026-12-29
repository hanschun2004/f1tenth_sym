"""HTTP side of the replay tab, see docs/PROTOCOL.md. Nothing here touches ROS topics.

A bag is read and looked at on one thread of its own, so the simulator's messages keep going
out meanwhile.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import shutil
import tempfile
from urllib.parse import unquote, urlparse

import tornado.ioloop
import tornado.web

from . import convert as cv

LOCAL = {'127.0.0.1', '::1', '::ffff:127.0.0.1'}
MAX_UPLOAD = 4 * 1024 ** 3
# What belongs to a bag folder. The -wal file holds the end of a recording that was killed.
UPLOADABLE = re.compile(r'[^/\\]+\.(db3|db3-wal|db3-shm|mcap|yaml)$')
SESSION = re.compile(r'[a-z0-9]{8,32}$')


class ReplayService:

    def __init__(self, options, logger):
        self.options = options
        self.log = logger
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.replay = None
        self.pictures = {}      # (map name, index) -> png
        self.root = None        # where uploads wait until they are read

    def upload_path(self, session, name):
        if not SESSION.match(session) or not UPLOADABLE.match(name) or name.startswith('.'):
            raise ValueError(f'{name!r} is not a file of a rosbag')
        if self.root is None:
            self.root = tempfile.mkdtemp(prefix='f1tenth_replay_')
        folder = os.path.join(self.root, session)
        os.makedirs(folder, exist_ok=True)
        return os.path.join(folder, name)

    @staticmethod
    def local_path(text):
        """A typed or pasted path, also as a file manager copies it."""
        text = text.strip().strip('\'"')
        if text.startswith('file://'):
            text = unquote(urlparse(text).path)
        path = os.path.expanduser(text)
        # In a distrobox the files of the host outside the home folder are below /run/host.
        if not os.path.exists(path) and os.path.exists('/run/host' + path):
            path = '/run/host' + path
        if not os.path.isabs(path):
            raise ValueError('give the full path of the bag folder, such as ~/bags/run1')
        return path

    def open(self, path, name=None):
        from .replay import Replay  # only here, so that the simulator runs without rosbag2
        replay = Replay(path, self.options)
        if name:
            replay.name, replay.path = name, None
        self.replay = replay
        self.pictures = {}
        self.log.info(f"Replay: '{replay.name}', {replay.duration:.1f} s")
        return self.info()

    def open_upload(self, session, name):
        if not SESSION.match(session) or self.root is None:
            raise ValueError('nothing was uploaded')
        folder = os.path.join(self.root, session)
        try:
            return self.open(folder, str(name)[:200] or 'rosbag')
        finally:    # everything is in memory now
            shutil.rmtree(folder, ignore_errors=True)

    def loaded(self):
        if self.replay is None:
            raise ValueError('no bag is open')
        return self.replay

    def info(self):
        return {'loaded': False} if self.replay is None else {'loaded': True, **self.replay.info()}

    def frame(self, t, topics):
        replay = self.loaded()
        t = min(max(t, 0.0), replay.duration)
        return {'state': replay.state(t), 'map': replay.map_index(t),
                'overlays': [replay.overlay(topic, t) for topic in topics]}

    def map(self, name, t):
        description, cells = self.loaded().map(name, t)
        key = (name, description['index'])
        if key not in self.pictures:
            if len(self.pictures) > 20:
                self.pictures.clear()
            self.pictures[key] = cv.grid_png(cells, description['width'], description['height'])
        return description, self.pictures[key]

    def set_start_line(self, pose):
        replay = self.loaded()
        replay.set_start_line(pose)
        return replay.lap_summary()

    def close(self):
        self.pool.shutdown(wait=False)
        if self.root:
            shutil.rmtree(self.root, ignore_errors=True)

    def routes(self):
        args = {'service': self}
        return [(r'/api/replay/upload/([^/]+)/([^/]+)', Upload, args),
                (r'/api/replay/(open|start_line)', Change, args),
                (r'/api/replay/(info|frame|times|map|map\.png)', Read, args)]


class Handler(tornado.web.RequestHandler):

    def initialize(self, service):
        self.service = service

    async def work(self, fn, *args):
        """Run on the replay thread; answer what a person can act on as an error."""
        try:
            return await tornado.ioloop.IOLoop.current().run_in_executor(
                self.service.pool, fn, *args)
        except Exception as e:  # noqa: BLE001 - a broken bag must not end the simulator
            if not isinstance(e, (ValueError, OSError)):
                self.service.log.error(f'replay: {e!r}')
            self.fail(str(e) or type(e).__name__)
            return None

    def fail(self, text, status=400):
        self.set_status(status)
        self.finish({'error': text})

    def reply(self, data):
        self.set_header('Content-Type', 'application/json')
        self.set_header('Cache-Control', 'no-store')
        self.finish(json.dumps(data, separators=(',', ':'), allow_nan=False))


def refuse_other_pages(handler):
    """Another website the person visits must not reach this. A browser only sends the header
    cross-origin after asking, and nothing here says yes."""
    if handler.request.headers.get('X-Replay') != '1':
        raise tornado.web.HTTPError(403)


class Upload(tornado.web.RequestHandler):
    """One file of a dropped bag, written to disk as it arrives."""

    def initialize(self, service):
        self.service = service
        self.file = None

    def prepare(self):
        refuse_other_pages(self)
        self.request.connection.set_max_body_size(MAX_UPLOAD)
        try:
            self.file = open(self.service.upload_path(*self.path_args), 'wb')
        except (ValueError, OSError) as e:
            raise tornado.web.HTTPError(400, reason=str(e).encode('ascii', 'replace').decode())

    def data_received(self, chunk):
        self.file.write(chunk)

    def put(self, *args):
        self.file.close()
        self.finish({})

    def on_finish(self):
        if self.file:
            self.file.close()


Upload = tornado.web.stream_request_body(Upload)


class Change(Handler):

    async def post(self, what):
        refuse_other_pages(self)
        try:
            body = json.loads(self.request.body)
            if what == 'start_line':
                pose = tuple(float(body[k]) for k in ('x', 'y', 'yaw'))
                task = (self.service.set_start_line, pose)
            elif 'upload' in body:
                task = (self.service.open_upload, str(body['upload']), body.get('name', ''))
            elif self.request.remote_ip in LOCAL:
                task = (self.service.open, self.service.local_path(str(body['path'])))
            else:  # only the person at this computer may choose among its files
                return self.fail('a folder path only works on the computer that runs the '
                                 'simulator. Drop the folder here to upload it', 403)
        except (ValueError, KeyError, TypeError) as e:
            return self.fail(str(e))
        data = await self.work(*task)
        if data is not None:
            self.reply(data)


class Read(Handler):

    async def get(self, what):
        try:
            if what == 'info':
                task = (self.service.info,)
            elif what == 'frame':
                topics = [t for t in self.get_query_arguments('topic')]
                task = (self.service.frame, float(self.get_query_argument('t')), topics)
            elif what == 'times':
                topic = self.get_query_argument('topic')
                task = (lambda: {'times': self.service.loaded().times(topic)},)
            else:
                task = (self.service.map, self.get_query_argument('name'),
                        float(self.get_query_argument('t', '0')))
        except ValueError as e:
            return self.fail(str(e))
        data = await self.work(*task)
        if data is None:
            return
        if what == 'map.png':
            self.set_header('Content-Type', 'image/png')
            self.set_header('Cache-Control', 'no-cache')
            self.finish(data[1])
        else:
            self.reply(data[0] if what == 'map' else data)
