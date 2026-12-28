"""Problems of the real car that can be switched on in the simulator. No ROS imports.

Everything is off by default. All of it applies to the ego car only.
"""
from collections import deque
import math

# name: (off, lowest, highest)
NUMBERS = {
    'drive_timeout': (0.0, 0.0, 2.0),   # s without /drive until the target speed is 0
    'drive_delay': (0.0, 0.0, 0.5),     # s from /drive to the motor and the servo
    'scan_delay': (0.0, 0.0, 0.5),      # s from a scan to its message
    'speed_gain': (1.0, 0.5, 1.5),      # real speed / commanded speed
    'steer_offset': (0.0, -0.15, 0.15),  # rad added to the steering command, + is left
}
SWITCHES = ('cut_scan', 'cut_odom', 'cut_tf')


def defaults():
    return {**{name: off for name, (off, _, _) in NUMBERS.items()},
            **dict.fromkeys(SWITCHES, False)}


def update(current, changes):
    """current with changes applied. Raises ValueError and changes nothing if one is wrong."""
    result = dict(current)
    for name, value in changes.items():
        if name in SWITCHES:
            if not isinstance(value, bool):
                raise ValueError(f"'{name}' must be true or false")
        elif name in NUMBERS:
            _, low, high = NUMBERS[name]
            if (isinstance(value, bool) or not isinstance(value, (int, float))
                    or not math.isfinite(value) or not low <= value <= high):
                raise ValueError(f"'{name}' must be a number from {low:g} to {high:g}")
            value = float(value)
        else:
            raise ValueError(f"no fault '{name}'")
        result[name] = value
    return result


class Delay:
    """Holds items back for a while, on the simulation clock, without changing their order."""

    def __init__(self):
        self.items = deque(maxlen=2000)  # a paused simulator must not collect without end

    def push(self, now, delay, item):
        self.items.append((now + delay, item))

    def due(self, now):
        """Take out what has waited long enough."""
        out = []
        while self.items and self.items[0][0] <= now + 1e-9:
            out.append(self.items.popleft()[1])
        return out

    def clear(self):
        self.items.clear()
