"""Fit a LiDAR scan to the map near a rough position."""
import math

import numpy as np
from scipy.ndimage import binary_erosion, distance_transform_edt

BEAMS = 180
GOOD = 0.4           # below this the scan does not really fit anywhere near
SURE = 0.7           # a fit this good is right. Below it, other headings are tried too
CLEARLY = 0.15       # and they have to be better by this much
# (reach m, step m, reach rad, step rad, how many metres off a wall a point may be), each search
# around the best pose of the one before
STEPS = ((0.6, 0.1, 0.35, 0.05, 0.25), (0.1, 0.025, 0.05, 0.0125, 0.1),
         (0.02, 0.01, 0.01, 0.0025, 0.1))
ANY_HEADING = (0.6, 0.1, math.pi, 0.0873, 0.25)


def refine(pose, ranges, angle_min, angle_increment, walls, resolution, origin):
    """The LiDAR pose near this one where the scan fits the walls best, or None if it fits nowhere.
    The heading may be far off, as long as another one fits clearly better.

    walls is a boolean array with row 0 at the map's origin, ranges are metres, NaN for no return.
    """
    r = np.asarray(ranges, dtype=float)
    a = angle_min + np.arange(len(r)) * angle_increment
    ok = np.isfinite(r)
    r, a = r[ok], a[ok]
    if len(r) < 20 or not walls.any():
        return None
    # Points spread evenly along the walls. Evenly by angle, a wall next to the car would be all.
    along = np.cumsum(np.minimum(r, 5.0))
    pick = np.searchsorted(along, np.linspace(0, along[-1], BEAMS, endpoint=False))
    x, y = r[pick] * np.cos(a[pick]), r[pick] * np.sin(a[pick])
    # Only the surface counts: in a map with solid ground behind the walls, a scan that reaches
    # into the ground would fit perfectly.
    surface = walls & ~binary_erosion(walls, border_value=1)
    if not surface.any():
        return None
    off = distance_transform_edt(~surface) * resolution
    h, w = walls.shape
    co, so = math.cos(origin[2]), math.sin(origin[2])

    def fit(poses, spread):
        c, s = np.cos(poses[:, 2:]), np.sin(poses[:, 2:])
        px = poses[:, :1] + c * x - s * y - origin[0]
        py = poses[:, 1:2] + s * x + c * y - origin[1]
        u = np.floor((co * px + so * py) / resolution).astype(int)
        v = np.floor((-so * px + co * py) / resolution).astype(int)
        inside = (u >= 0) & (v >= 0) & (u < w) & (v < h)
        d = np.where(inside, off[v.clip(0, h - 1), u.clip(0, w - 1)], np.inf)
        return np.exp(-0.5 * (d / spread) ** 2).mean(axis=1)

    start = np.array(pose, dtype=float)

    def search(steps):
        best = start
        for reach, step, turn, turn_step, spread in steps:
            n, k = round(reach / step), round(turn / turn_step)
            d = np.arange(-n, n + 1) * step
            t = np.arange(-k, k + 1) * turn_step
            poses = best + np.stack(np.meshgrid(d, d, t, indexing='ij'), axis=-1).reshape(-1, 3)
            # Along a bare corridor every place fits equally well: then stay where the user clicked.
            away = np.hypot(poses[:, 0] - start[0], poses[:, 1] - start[1])
            best = poses[np.argmax(fit(poses, spread) - 0.05 * away)]
        return tuple(map(float, best)), fit(best[None], spread)[0]

    found, score = search(STEPS)
    if score < SURE:
        turned, better = search((ANY_HEADING,) + STEPS[1:])
        if better >= GOOD and better - score >= CLEARLY:
            return turned
    return found if score >= GOOD else None
