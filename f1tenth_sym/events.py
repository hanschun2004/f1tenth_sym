"""What went wrong while watching the car, and when. No ROS imports."""
from collections import deque

LOST_S = 0.5   # a signal silent this long is lost, as in the GUI
STALL_S = 0.3  # after a pause this long of our own, silence says nothing about the car
SIGNALS = ('pose', 'odom', 'scan', 'vesc', 'drive')


class EventLog:

    def __init__(self, limit=200):
        self.events = deque(maxlen=limit)
        self.count = 0
        self.lost = {}     # signal -> when it was last heard before it went silent
        self.jumps = 0
        self.fault = 0
        self.checked = None

    def add(self, kind, **info):
        self.count += 1
        event = {'n': self.count, 'kind': kind, **info}
        self.events.append(event)
        return event

    def clear(self):
        self.events.clear()

    def check(self, now, heard, jumps, jump_size, fault):
        """(kind, details) of everything new. heard maps a signal to the time of its last
        message or None, jumps counts position jumps, fault is the VESC fault code or None."""
        found = []
        stalled = self.checked is not None and now - self.checked > STALL_S
        self.checked = now
        for signal in SIGNALS:
            last = heard.get(signal)
            if last is None or stalled:
                continue
            if now - last > LOST_S:
                if signal not in self.lost:
                    self.lost[signal] = last
                    found.append(('lost', {'signal': signal}))
            elif signal in self.lost:
                gap = round(last - self.lost.pop(signal), 1)
                found.append(('back', {'signal': signal, 'gap': gap}))
        if jumps > self.jumps:
            self.jumps = jumps
            found.append(('jump', {'size': jump_size}))
        if fault is not None and fault != self.fault:
            self.fault = fault
            found.append(('fault', {'code': fault}) if fault else ('fault_cleared', {}))
        return found
