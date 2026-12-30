"""The GUI window with the simulator or the watch mode behind it, switched by its tabs.

ROS_DOMAIN_ID is fixed when a process joins the network, and the simulator's made-up /scan, /map
and /tf must be gone before anything listens to a real car. So exactly one of the two nodes runs,
as a process of its own on the same port, and this one replaces it when it asks to. See switch.py.
"""
import json
import logging
import os
import select
import signal
import subprocess
import sys
import tempfile
import time

from . import switch
from .web_node import local_url, open_window

POLL_S = 0.1
STOP_S = 3.0    # launch kills us 5 s after Ctrl+C, the node has to be gone before that

log = logging.getLogger('f1tenth_sym')

# For a network that drops multicast: Fast DDS (Humble's default) is also told to look for the
# others at the car's address. Multicast and this computer stay on the list.
FASTDDS_PROFILE = """<?xml version="1.0" encoding="UTF-8"?>
<profiles xmlns="http://www.eprosima.com/XMLSchemas/fastRTPS_Profiles">
  <transport_descriptors>
    <transport_descriptor>
      <transport_id>udp</transport_id>
      <type>UDPv4</type>
      <maxInitialPeersRange>40</maxInitialPeersRange>
    </transport_descriptor>
  </transport_descriptors>
  <participant profile_name="car" is_default_profile="true">
    <rtps>
      <userTransports><transport_id>udp</transport_id></userTransports>
      <useBuiltinTransports>false</useBuiltinTransports>
      <builtin>
        <initialPeersList>
          <locator><udpv4><address>{car_ip}</address></udpv4></locator>
          <locator><udpv4><address>239.255.0.1</address></udpv4></locator>
          <locator><udpv4><address>127.0.0.1</address></udpv4></locator>
        </initialPeersList>
      </builtin>
    </rtps>
  </participant>
</profiles>
"""


def temp_file(suffix, text):
    with tempfile.NamedTemporaryFile('w', suffix=suffix, delete=False) as f:
        f.write(text)
    return f.name


class App:

    def __init__(self, watch_config, sim_args):
        self.watch_config = watch_config
        self.sim_args = sim_args
        self.sim_domain = int(os.environ.get('ROS_DOMAIN_ID') or 0)
        self.gui = None         # host, port, ... as the first node reads them
        self.wish = {'mode': 'sim', 'domain': self.sim_domain}
        self.run = 0            # tells a page that another node answers now
        self.window = None
        self.opened = False
        self.stopping = False
        self.temp_files = []    # of the running node

    def command(self):
        """(arguments, environment) of the node to run now."""
        env = dict(os.environ)
        if self.wish['mode'] == 'sim':
            return [sys.executable, '-m', 'f1tenth_sym.sim_node', *self.sim_args], env
        env['ROS_DOMAIN_ID'] = str(self.wish['domain'])
        env['ROS_LOCALHOST_ONLY'] = '0'     # the car is another computer
        params = {k: self.gui[k] for k in ('host', 'port', 'web_dir', 'cartographer_config')
                  if self.gui[k] not in ('', None)}
        params_file = temp_file(
            '.yaml', json.dumps({'f1tenth_sym': {'ros__parameters': {**params, 'window': False}}}))
        self.temp_files.append(params_file)
        if self.wish.get('car_ip'):     # without it, the terminal's own settings stay
            profile = temp_file('.xml', FASTDDS_PROFILE.format(car_ip=self.wish['car_ip']))
            self.temp_files.append(profile)
            # the second name is what newer ROS releases read first
            env['FASTRTPS_DEFAULT_PROFILES_FILE'] = env['FASTDDS_DEFAULT_PROFILES_FILE'] = profile
        return [sys.executable, '-m', 'f1tenth_sym.watch_node', '--ros-args',
                '--params-file', self.watch_config, '--params-file', params_file], env

    def start(self):
        self.run += 1
        args, env = self.command()
        read, write = os.pipe()
        env[switch.ENV] = json.dumps({
            'fd': write, 'parent': os.getpid(), 'sim_domain': self.sim_domain, 'run': self.run,
            'domain': self.wish['domain'], 'notice': self.wish.get('notice'),
            'car_ip': self.wish.get('car_ip', '')})
        # A session of its own: Ctrl+C in the terminal reaches only us, and we pass it on once.
        child = subprocess.Popen(args, env=env, pass_fds=[write], start_new_session=True)
        os.close(write)
        return child, read

    def open_gui(self):
        """The first time a node serves the GUI: open the window, or say where to look."""
        if self.opened:
            return
        self.opened = True
        url = local_url(self.gui['host'], self.gui['port'])
        if self.gui['window']:
            self.window = open_window(url, 'f1tenth_sym', log)
        else:
            log.info(f'GUI: {url}')

    def window_open(self):
        """False once the person has closed the window."""
        if self.window is None or self.window.poll() is None:
            return True
        if self.window.returncode == 0:
            return False
        log.error(f'The GUI window failed (exit code {self.window.returncode}). Open '
                  f"{local_url(self.gui['host'], self.gui['port'])} in a browser. If PyQt5 is "
                  'missing: sudo apt install python3-pyqt5.qtwebengine')
        self.window = None
        return True

    def follow(self, child, read):
        """Run until this node has ended. Returns (what it asked for next, its exit code)."""
        next_wish, data, ends = None, b'', None
        while True:
            if read is not None and select.select([read], [], [], POLL_S)[0]:
                chunk = os.read(read, 65536)
                data += chunk
                while b'\n' in data:
                    line, data = data.split(b'\n', 1)
                    message = json.loads(line)
                    self.gui = self.gui or message.get('gui')
                    next_wish = message.get('next', next_wish)
                    if message.get('listening'):
                        self.open_gui()
                if not chunk:
                    os.close(read)
                    read = None
                continue
            if child.poll() is not None and read is None:
                return next_wish, child.returncode
            if read is None:
                time.sleep(POLL_S)
            elif child.poll() is not None:  # something it started still holds the pipe
                os.close(read)
                read = None
            if self.stopping or not self.window_open():
                self.stopping = True
                if ends is None:
                    child.send_signal(signal.SIGINT)
                    ends = time.monotonic() + STOP_S
                elif time.monotonic() > ends:
                    child.kill()

    def serve(self):
        def stop(*_):
            self.stopping = True
        signal.signal(signal.SIGINT, stop)
        signal.signal(signal.SIGTERM, stop)
        code = 0
        try:
            while not self.stopping:
                next_wish, code = self.follow(*self.start())
                while self.temp_files:
                    os.unlink(self.temp_files.pop())
                if next_wish is None or self.gui is None:
                    break
                self.wish = next_wish
        finally:
            if self.window and self.window.poll() is None:
                self.window.stdin.close()   # tells the window to quit
                try:
                    self.window.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    self.window.kill()
        return 0 if self.stopping else code


def main():
    logging.basicConfig(format='[%(levelname)s] %(message)s', level=logging.INFO)
    watch_config, *sim_args = sys.argv[1:]
    sys.exit(App(watch_config, sim_args).serve())


if __name__ == '__main__':
    main()
