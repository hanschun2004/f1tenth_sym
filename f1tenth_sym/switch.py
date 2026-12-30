"""What a node knows about the app (app.py) that runs it: how to ask for the other mode.

The app gives its node a pipe in the environment. Without it (ros2 run, watch.launch.py) there is
nobody to switch, and the GUI has no watch tab.
"""
import ipaddress
import json
import os

import tornado.ioloop
import tornado.web

ENV = 'F1TENTH_SYM_APP'
MAX_DOMAIN = 232    # the highest ROS_DOMAIN_ID DDS has ports for


class Switch:

    def __init__(self, mode, given):
        self.mode = mode
        self.fd = given['fd']
        self.parent = given['parent']
        self.domain = given['domain']
        self.sim_domain = given['sim_domain']
        self.car_ip = given['car_ip']
        self.run = given['run']
        self.notice = given['notice']   # why this mode came up without being asked for
        self.asked = False

    @classmethod
    def from_env(cls, mode):
        given = os.environ.pop(ENV, None)
        return None if given is None else cls(mode, json.loads(given))

    def send(self, message):
        os.write(self.fd, (json.dumps(message) + '\n').encode())

    def ask(self, mode, domain=None, notice=None, car_ip=''):
        """The app starts that mode once this node has ended. car_ip, if given, is where to look
        for the car on a network that does not pass on the multicast that finds it."""
        if mode not in ('sim', 'watch'):
            raise ValueError("'mode' must be 'sim' or 'watch'")
        domain = self.sim_domain if mode == 'sim' else domain
        if not isinstance(domain, int) or isinstance(domain, bool) or not 0 <= domain <= MAX_DOMAIN:
            raise ValueError(f'ROS_DOMAIN_ID must be a whole number from 0 to {MAX_DOMAIN}')
        car_ip = car_ip.strip() if mode == 'watch' and isinstance(car_ip, str) else car_ip
        if mode == 'sim':
            car_ip = ''
        elif car_ip != '':
            try:
                if not isinstance(car_ip, str):
                    raise ValueError
                ipaddress.IPv4Address(car_ip)
            except ValueError:
                raise ValueError('The car IP must look like 192.168.0.10, or be empty') from None
        self.send({'next': {'mode': mode, 'domain': domain, 'notice': notice, 'car_ip': car_ip}})
        self.asked = True

    def orphaned(self):
        """The app was killed: a simulator left behind would keep publishing."""
        return os.getppid() != self.parent

    def state(self):
        return {'mode': self.mode, 'domain': self.domain, 'sim_domain': self.sim_domain,
                'car_ip': self.car_ip, 'run': self.run, 'notice': self.notice}

    def routes(self, stop):
        return [(r'/api/mode', Mode, {'switch': self, 'stop': stop})]


class Mode(tornado.web.RequestHandler):
    """GET: which node answers. POST {mode, domain, car_ip}: end it and start the other one."""

    def initialize(self, switch, stop):
        self.switch = switch
        self.stop = stop

    def get(self):
        self.set_header('Cache-Control', 'no-store')
        self.finish(self.switch.state())

    def post(self):
        # A browser asks before it sends this header from another website, and gets no yes.
        if self.request.headers.get('X-Mode') != '1':
            raise tornado.web.HTTPError(403)
        if self.switch.asked:
            self.set_status(409)
            return self.finish({'error': 'already switching'})
        try:
            body = json.loads(self.request.body)
            self.switch.ask(body['mode'], body.get('domain'), car_ip=body.get('car_ip', ''))
        except (ValueError, KeyError, TypeError) as e:
            self.set_status(400)
            return self.finish({'error': str(e)})
        self.finish(self.switch.state())
        tornado.ioloop.IOLoop.current().call_later(0.2, self.stop)  # the answer goes out first
