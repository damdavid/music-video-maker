"""The shapes of a baseball cap and of the arms of a pair of glasses, as plain numbers (no Blender needed).

A cap is measured in body heights in the hat handle's frame (see wear.add_hat): x to their left, y backwards, z up, the skull about
0.047 wide and 0.062 deep to each side of the middle, topping out at 0.145.
"""

import math

import numpy as np

RX, RY, MID = 0.0525, 0.0685, 0.004  # the band round the head, and how far back its middle is
TOP = 0.156
BRIM_FROM = math.radians(62)  # how far round to each side the peak is sewn on
GAP = math.radians(27)  # the opening over the strap at the back, to each side
GAP_HIGH = 0.026
REACH = 0.047  # how far the peak stands out from the forehead
AROUND, UP = 144, 20


def band(a) -> np.ndarray:
    """Height of the cap's lower edge, by angle round from the front: above the brows, over the ears, lower at the back."""
    a = np.abs((np.asarray(a, float) + np.pi) % (2 * np.pi) - np.pi)
    side = np.clip(a / math.radians(85), 0, 1)
    back = np.clip((a - math.radians(85)) / math.radians(95), 0, 1)
    return 0.1025 - 0.0095 * side * side * (3 - 2 * side) - 0.007 * back * back * (3 - 2 * back)


def _bulge(a, h) -> np.ndarray:
    """How wide the crown is at a share `h` of its height, against the band. The two front panels are stiff and stand up before they turn over."""
    front = np.clip(np.cos(a), 0, 1) ** 2
    n = 2.15 + 0.75 * front
    return np.clip(1 - np.clip(h, 0, 1) ** n, 0, 1) ** (1 / n)


def _on_crown(a, z) -> np.ndarray:
    low = band(a)
    k = _bulge(a, (z - low) / (TOP - low))
    return np.stack([np.sin(a) * RX * k, MID - np.cos(a) * RY * k, z], -1)


def crown() -> tuple[np.ndarray, list]:
    """The six panels, drawn in a little at the seams, with the opening at the back."""
    a = np.linspace(0, 2 * np.pi, AROUND, endpoint=False)
    off = np.abs(a - np.pi) / GAP
    low = band(a) + np.where(off < 1, GAP_HIGH * np.sqrt(np.clip(1 - off**2, 0, 1)), 0)
    h = np.sin(np.linspace(0, np.pi / 2, UP + 1))[:-1]
    rows = []
    for k in h:
        p = _on_crown(a, low + (TOP - low) * k)
        puff = 1 + 0.016 * np.abs(np.sin(3 * a)) ** 0.6 * (1 - k)
        p[:, 0] *= puff
        p[:, 1] = MID + (p[:, 1] - MID) * puff
        rows.append(p)
    hem = rows[0] * [0.96, 0.96, 1] + [0, MID * 0.04, 0.004]  # turned in, so the edge has a thickness
    v = np.concatenate([hem, *rows, [[0, MID, TOP]]])
    n = len(rows) + 1
    f = [[r * AROUND + i, r * AROUND + (i + 1) % AROUND, (r + 1) * AROUND + (i + 1) % AROUND, (r + 1) * AROUND + i] for r in range(n - 1) for i in range(AROUND)]
    f += [[(n - 1) * AROUND + i, (n - 1) * AROUND + (i + 1) % AROUND, n * AROUND] for i in range(AROUND)]
    return v, f


def seams() -> list[np.ndarray]:
    """Lines up the crown where the panels meet: front, back and two to each side."""
    out = []
    for k in range(6):
        a = k * math.pi / 3
        low = band(a) + (GAP_HIGH if k == 3 else 0)
        out.append(_on_crown(np.full(22, a), low + (TOP - low) * np.sin(np.linspace(0, np.pi / 2, 22))) + [0, 0, 0.0002])
    return out


def eyelets() -> list[np.ndarray]:
    """The air hole in the middle of each panel."""
    out = []
    for k in range(6):
        a = np.array([(k + 0.5) * math.pi / 3])
        out.append(_on_crown(a, band(a) + (TOP - band(a)) * 0.74)[0])
    return out


def strap() -> tuple[np.ndarray, list]:
    """The adjusting strap across the opening."""
    a = np.linspace(np.pi - GAP * 1.12, np.pi + GAP * 1.12, 20)
    rows = [np.stack([np.sin(a) * RX * k, MID - np.cos(a) * RY * k, band(a) + z], -1) for k, z in ((1.0, 0.0005), (1.012, 0.0005), (1.012, 0.0085), (1.0, 0.0085))]
    f = [[r * 20 + i, r * 20 + i + 1, (r + 1) % 4 * 20 + i + 1, (r + 1) % 4 * 20 + i] for r in range(4) for i in range(19)]
    return np.concatenate(rows), f


def _peak(u, w) -> np.ndarray:
    """A point on the peak: u from -1 to 1 across it, w from 0 at the forehead to 1 at its edge. It bends down towards both sides."""
    a = u * BRIM_FROM
    inner = np.stack([np.sin(a) * RX, MID - np.cos(a) * RY], -1)
    corner = MID - math.cos(BRIM_FROM) * RY
    long = corner - (MID - RY) + REACH
    x = np.sin(BRIM_FROM) * RX * np.sin(u * np.pi / 2) * (1 + 0.1 * np.cos(u * np.pi / 2))
    outer = np.stack([x, corner - long * np.cos(u * np.pi / 2) ** 0.75], -1)
    xy = inner + (outer - inner) * w[..., None]
    out = np.linalg.norm(xy - inner, axis=-1)
    z = band(a) + 0.0022 - 0.13 * out - 4.2 * (xy[..., 0] ** 2) * np.clip(out / 0.03, 0, 1)
    return np.concatenate([xy, z[..., None]], -1)


def peak(across: int = 48, out: int = 12, thick: float = 0.0017) -> tuple[np.ndarray, list]:
    """The curved peak, with an upper and a lower side and an edge of its own so the edge stays crisp."""
    u, w = np.meshgrid(np.linspace(-1, 1, across + 1), np.linspace(-0.03, 1, out + 1), indexing="ij")
    top = _peak(u, w).reshape(-1, 3)
    n, m = len(top), out + 1
    under = top - [0, 0, thick]
    v = [top, under]
    f = []
    for i in range(across):
        for j in range(out):
            q = [i * m + j, i * m + j + 1, (i + 1) * m + j + 1, (i + 1) * m + j]
            f += [q, [n + k for k in reversed(q)]]
    rim = top[out::m]
    v += [rim, rim - [0, 0, thick]]
    f += [[2 * n + i, 2 * n + across + 1 + i, 2 * n + across + 2 + i, 2 * n + i + 1] for i in range(across)]
    return np.concatenate(v), f


def stitches() -> list[np.ndarray]:
    """The rows of stitching along the peak."""
    u = np.linspace(-0.93, 0.93, 40)
    return [_peak(u, np.full(40, w)) + [0, 0, 0.0001] for w in (0.3, 0.44, 0.58, 0.72, 0.86, 0.96)]


def tuck(p: np.ndarray) -> np.ndarray:
    """Hair under a cap: what would come out through the crown is laid against the head, and below the band it eases out again."""
    x, y = p[..., 0] / RX, (p[..., 1] - MID) / RY
    a = np.arctan2(x, -y)
    low = band(a)
    z = np.minimum(p[..., 2], TOP - 0.006)
    room = 0.95 * _bulge(a, (z - low) / (TOP - 0.004 - low)) + np.clip((low - z) / 0.03, 0, 1) ** 1.5 * 1.2
    r = np.hypot(x, y)
    k = np.where(z > low - 0.03, np.minimum(1, room / np.maximum(r, 1e-6)), 1)
    return np.stack([p[..., 0] * k, MID + (p[..., 1] - MID) * k, z], -1)


def bind(p: np.ndarray, z: float = 0.1055, half: float = 0.013) -> np.ndarray:
    """Hair with a band tied round it: pressed to the head under the band, free again above and below."""
    x, y = p[..., 0] / 0.047, (p[..., 1] - MID) / 0.0625
    r = np.hypot(x, y)
    away = np.clip((np.abs(p[..., 2] - z) - half) / 0.02, 0, 1)
    k = np.minimum(1, (1.0 + 0.9 * away * away) / np.maximum(r, 1e-6))
    return np.stack([p[..., 0] * k, MID + (p[..., 1] - MID) * k, p[..., 2]], -1)


def rectangle(wide: float, high: float, corner: float) -> list[tuple[float, float]]:
    """Once round a rectangle with rounded corners, given half its width and height."""
    out = []
    for k, (sx, sz) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
        for a in np.linspace(k, k + 1, 6) * np.pi / 2:
            out.append((float(sx * (wide - corner) + corner * np.cos(a)), float(sz * (high - corner) + corner * np.sin(a))))
    return [*out, out[0]]


def temple(skull: np.ndarray, ear: np.ndarray, h: float, start, surface, thick: float) -> np.ndarray:
    """One arm of a pair of glasses, from `start` at the corner of the frame: back along the temple, over the top of the ear and down behind it.

    `skull` is the body's points on their left side, `ear` how much of an ear each is (0 where it isn't), `h` their height, and
    `surface(y, z)` how far out the skin is there (None beside the head).
    """
    # The skin round an ear counts a little too, so only what stands clear of the head beside it is taken for the ear.
    part, rest = skull[ear > 0.05], skull[ear <= 0.05]
    side = rest[(np.abs(rest[:, 1] - np.median(part[:, 1])) < 0.02 * h) & (np.abs(rest[:, 2] - part[:, 2].max()) < 0.02 * h)]
    flat = np.percentile(side[:, 0], 90) if len(side) else 0.043 * h
    out = part[part[:, 0] > flat + 0.0035 * h]
    crest = out[out[:, 2].argmax()]
    back = out[out[:, 2] > crest[2] - 0.02 * h][:, 1].max()
    top = crest[2] + 0.0005 * h + thick
    knots = np.array([start[1:], (crest[1] - 0.006 * h, top), (crest[1] + 0.002 * h, top), (back, top - 0.004 * h), (back + 0.003 * h, top - 0.01 * h), (back + 0.0035 * h, top - 0.02 * h)])
    far = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(knots, axis=0), axis=1))])
    s = np.linspace(0, far[-1], 60)
    y, z = np.interp(s, far, knots[:, 0]), np.interp(s, far, knots[:, 1])
    skin = [surface(*q) for q in zip(y, z)]
    # Never further out than just off the head, so that behind the ear it is hidden by the ear.
    lie = np.array([min(flat + 0.003 * h, flat if x is None else x) for x in skin]) + 0.7 * thick
    straight = np.interp(s, [0, far[1]], [start[0], lie[np.searchsorted(s, far[1])]])
    x = np.maximum(lie, np.where(s < far[1], straight, 0))
    line = np.stack([x, y, z], 1)
    for _ in range(6):  # a bent rod has no corners
        line[1:-1] = (line[:-2] + 2 * line[1:-1] + line[2:]) / 4
        line[:, 0] = np.maximum(line[:, 0], lie)
    return line
