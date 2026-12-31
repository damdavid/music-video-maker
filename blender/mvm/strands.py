"""Real hair for lifelike people: thousands of strands grown from the scalp, combed into a style and kept off the skin. Only numpy.

A few hundred guides are grown first, each following the style's comb, gravity and the shape of the head; the rest are filled in
between them, gathered into locks and roughened a little. Lengths are metres on a figure at rest, standing at the origin and
facing -y, with x to its left and z up.
"""

import math
from dataclasses import dataclass

import numpy as np

STYLES = ("short", "frazzled", "long", "bun", "buzz", "afro", "curly", "braid", "flat", "long_flat", "bob")
FACIAL = ("stubble", "mustache", "goatee", "beard", "full_beard")


def _unit(v: np.ndarray) -> np.ndarray:
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


@dataclass
class Head:
    """Where hair can grow. `verts` and `tris` are skin; `eye`, `top` and `chin` are heights; `mid` is the depth of the head's middle."""

    verts: np.ndarray
    tris: np.ndarray
    ear: np.ndarray  # per vertex, how much of it is ear
    eye: float
    top: float
    chin: float
    mid: float

    @property
    def size(self) -> float:
        return (self.top - self.eye) / 0.12

    def where(self, p: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Height (0 at the eyes, 1 at the crown) and degrees round from the face (0) to the back of the head (180)."""
        return (p[:, 2] - self.eye) / (self.top - self.eye), np.degrees(np.arctan2(np.abs(p[:, 0]), -(p[:, 1] - self.mid)))


class Field:
    """Distance to the skin and clothes on a grid, so many points at once can be kept outside them."""

    def __init__(self, lo, hi, step: float, distance):
        self.lo, self.step = np.asarray(lo, float), step
        self.n = np.maximum(np.ceil((np.asarray(hi, float) - self.lo) / step).astype(int) + 1, 2)
        axes = [self.lo[a] + np.arange(self.n[a]) * step for a in range(3)]
        points = np.stack(np.meshgrid(*axes, indexing="ij"), -1).reshape(-1, 3)
        self.d = np.asarray(distance(points), dtype=np.float32).reshape(self.n)

    def at(self, p: np.ndarray) -> np.ndarray:
        q = np.clip((p - self.lo) / self.step, 0, self.n - 1.001)
        i = q.astype(int)
        f = q - i
        out = np.zeros(len(p))
        for c in range(8):
            o = np.array([c & 1, c >> 1 & 1, c >> 2 & 1])
            w = np.prod(np.where(o, f, 1 - f), 1)
            j = i + o
            out += w * self.d[j[:, 0], j[:, 1], j[:, 2]]
        return out

    def normal(self, p: np.ndarray) -> np.ndarray:
        e = self.step * 0.75
        return _unit(np.stack([self.at(p + d) - self.at(p - d) for d in np.eye(3) * e], 1))

    def push(self, p: np.ndarray, margin) -> np.ndarray:
        """Moves points that are too close (or inside) out along the surface's normal."""
        short = margin - self.at(p)
        near = short > 0
        if near.any():
            p = p.copy()
            p[near] += self.normal(p[near]) * short[near, None]
        return p


@dataclass
class Hair:
    """Strands with the same number of points each. `length` is per strand; `loose` (per point) is how much it hangs free of the head."""

    points: np.ndarray  # (N, K, 3)
    radius: float
    loose: np.ndarray  # (N, K)


# The edge of the scalp: how high it is, going round from the middle of the forehead to the nape.
EDGE = ((0, 0.54), (18, 0.56), (28, 0.52), (37, 0.36), (45, 0.18), (53, -0.02), (61, -0.16), (72, -0.17), (82, -0.05), (104, 0.0), (118, -0.22), (138, -0.5), (160, -0.6), (180, -0.6))


def scalp(head: Head, p: np.ndarray, male: bool = False) -> np.ndarray:
    """How surely hair grows at points on the skin: 0 outside the hairline, 1 well inside it."""
    u, az = head.where(p)
    a, h = np.array(EDGE).T
    if male:  # squarer, a little higher at the temples
        h = h + np.interp(a, (0, 20, 30, 42, 60), (0.02, 0.05, 0.1, 0.04, 0.0))
    return np.clip((u - np.interp(az, a, h)) / 0.09 + 0.35, 0, 1)


def roots(head: Head, n: int, chance: np.ndarray, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """`n` places on the skin with their normals, spread evenly by area and thinned by `chance` (per vertex)."""
    t = head.tris
    a, b, c = head.verts[t[:, 0]], head.verts[t[:, 1]], head.verts[t[:, 2]]
    cross = np.cross(b - a, c - a)
    w = np.linalg.norm(cross, axis=1) * chance[t].mean(1)
    if w.sum() <= 0:
        return np.zeros((0, 3)), np.zeros((0, 3))
    pick = rng.choice(len(t), n, p=w / w.sum())
    r = np.sqrt(rng.random(n))
    s = rng.random(n)
    at = a[pick] * (1 - r)[:, None] + b[pick] * (r * (1 - s))[:, None] + c[pick] * (r * s)[:, None]
    # Normals shared between faces, so strands don't fan out facet by facet.
    vn = np.zeros_like(head.verts)
    for k in range(3):
        np.add.at(vn, t[:, k], cross)
    vn = _unit(vn)
    nrm = vn[t[pick, 0]] * (1 - r)[:, None] + vn[t[pick, 1]] * (r * (1 - s))[:, None] + vn[t[pick, 2]] * (r * s)[:, None]
    return at, _unit(nrm)


def _tangent(v: np.ndarray, n: np.ndarray) -> np.ndarray:
    return v - np.sum(v * n, 1, keepdims=True) * n


def _grow(at, nrm, length, steps: int, lift, comb, weight, stiff, field: Field, margin) -> np.ndarray:
    """Guides grown a step at a time: they leave the skin by `lift`, turn towards the comb, and fall by `weight`."""
    p = at.copy()
    d = _unit(nrm * lift[:, None] + _unit(_tangent(comb(p, 0.0), nrm)) * (1 - lift[:, None]))
    ds = (length / (steps - 1))[:, None]
    out = [p]
    for k in range(1, steps):
        s = k / (steps - 1)
        want = comb(p, s)
        near = field.at(p) < margin + 0.02
        flow = np.where(near[:, None], _unit(_tangent(want, field.normal(p))), _unit(want))
        d = _unit(d * stiff + flow * (1 - stiff) + np.array([0.0, 0.0, -1.0]) * weight[:, None] * s)
        q = field.push(p + d * ds, margin * min(1.0, 3 * s))
        d = _unit(q - p)
        p = p + d * ds
        out.append(p)
    return np.stack(out, 1)


def _fill(guides: np.ndarray, at: np.ndarray, side_g: np.ndarray, side: np.ndarray, clump: float, rough: float, trim: float, rng) -> tuple[np.ndarray, np.ndarray]:
    """Strands between the guides: a blend of the nearest three, drawn towards the nearest as they go, each a little its own way."""
    G, K, _ = guides.shape
    n = len(at)
    near = np.zeros((n, 3), int)
    dist = np.zeros((n, 3))
    for i in range(0, n, 2000):  # in parts: all pairs at once would need gigabytes
        d = np.linalg.norm(at[i : i + 2000, None] - guides[None, :, 0], axis=2) + np.abs(side[i : i + 2000, None] - side_g[None]) * 0.5
        near[i : i + 2000] = np.argsort(d, 1)[:, :3]
        dist[i : i + 2000] = np.take_along_axis(d, near[i : i + 2000], 1)
    w = 1 / (dist + 0.002) ** 2
    w /= w.sum(1, keepdims=True)
    rel = guides - guides[:, :1]
    p = at[:, None] + np.einsum("nk,nkpd->npd", w, rel[near])
    s = np.linspace(0, 1, K)
    first = guides[near[:, 0]] + rng.normal(0, 0.0016, (n, 1, 3))
    p += (first - p) * (clump * s**1.4)[None, :, None]
    # Two slow waves of its own per strand, and now and then a stray that goes its own way.
    stray = np.where(rng.random(n) < 0.015, 1.5, 1.0)[:, None, None]
    # Short hair has less room to stray in.
    rough = rough * np.clip(np.linalg.norm(p[:, -1] - p[:, 0], axis=1) / 0.16, 0.12, 1)[:, None, None]
    for turns in (0.7, 1.9):
        ph = rng.uniform(0, 2 * math.pi, (n, 1, 3))
        amp = np.clip(rng.normal(0, 1, (n, 1, 3)), -1.6, 1.6) / turns * rough * stray
        p += amp * (np.sin(2 * math.pi * turns * s[None, :, None] + ph) - np.sin(ph)) * s[None, :, None] ** 0.7
    # Uneven ends.
    cut = 1 - rng.random(n) ** 2 * trim
    pos = s[None] * cut[:, None] * (K - 1)
    i = np.minimum(pos.astype(int), K - 2)
    f = (pos - i)[..., None]
    row = np.arange(n)[:, None]
    return p[row, i] * (1 - f) + p[row, i + 1] * f, near[:, 0]


def _coils(p: np.ndarray, radius: float, pitch: float, lock: np.ndarray, rng, own: float = 0.25) -> np.ndarray:
    """Winds strands into ringlets; those of one lock wind together."""
    n, K, _ = p.shape
    d = _unit(np.gradient(p, axis=1))
    ref = np.where(np.abs(d[..., 2:]) > 0.9, np.array([1.0, 0, 0]), np.array([0.0, 0, 1.0]))
    x = _unit(np.cross(d, ref))
    y = np.cross(d, x)
    along = np.concatenate([np.zeros((n, 1)), np.cumsum(np.linalg.norm(np.diff(p, axis=1), axis=2), 1)], 1)
    many = int(lock.max()) + 1
    phase = (rng.uniform(0, 2 * math.pi, many)[lock] + rng.normal(0, own * 2, n))[:, None]
    r = radius * (rng.uniform(0.7, 1.3, many)[lock] * rng.uniform(1 - own, 1 + own, n))[:, None] * np.minimum(along / (pitch * 0.6), 1)
    a = 2 * math.pi * along / (pitch * rng.uniform(0.85, 1.2, many)[lock][:, None]) * np.where(rng.random(many)[lock] < 0.5, 1, -1)[:, None] + phase
    return p + (x * np.cos(a)[..., None] + y * np.sin(a)[..., None]) * r[..., None]


def _clear(p: np.ndarray, field: Field, margin: float) -> np.ndarray:
    n, K, _ = p.shape
    s = np.minimum(np.linspace(0, 3, K), 1)[None].repeat(n, 0).ravel()
    return field.push(p.reshape(-1, 3), margin * s).reshape(n, K, 3)


def _crumpled(g: np.ndarray, most: float = 3.4) -> np.ndarray:
    """Guides that got caught, at the neck mostly, and turned back and forth there: their strands would show as a scribble."""
    d = _unit(np.diff(g, axis=1))
    return np.arccos(np.clip(np.sum(d[:, 1:] * d[:, :-1], 2), -1, 1)).sum(1) > most


def _together(p: np.ndarray, cell: float = 0.01, few: float = 1 / 500, alone: float = 0.12) -> np.ndarray:
    """Which strands keep to the rest of the hair, and don't cross open air (or skin) by themselves for a good part of their length."""
    n, K, _ = p.shape
    i = np.floor((p - p.reshape(-1, 3).min(0)) / cell).astype(int) + 1
    size = i.reshape(-1, 3).max(0) + 2
    count = np.zeros(size)
    np.add.at(count, tuple(i.reshape(-1, 3).T), 30 / K)
    for axis in range(3):
        count = count + np.roll(count, 1, axis) + np.roll(count, -1, axis)
    return (count[i[..., 0], i[..., 1], i[..., 2]] < n * few).mean(1) <= alone


def _loose(head: Head, p: np.ndarray) -> np.ndarray:
    """Hair below the jaw rests on the shoulders more than it follows the head."""
    x = np.clip((head.chin + 0.03 - p[..., 2]) / 0.12, 0, 1)
    return x * x * (3 - 2 * x)


def grow(style: str, head: Head, field: Field, seed: int, male: bool = False, count: int = 24000) -> Hair:
    """One head of hair. `field` covers the head and, for hair that reaches them, the neck, shoulders and back."""
    if style not in STYLES:
        raise ValueError(f"unknown hair style: {style}")
    rng = np.random.default_rng(seed)
    S = head.size
    chance = scalp(head, head.verts, male) * (head.ear < 0.05)
    many = {"afro": 700, "curly": 520, "buzz": 60}.get(style, 900)
    count = {"afro": int(count * 1.1), "curly": int(count * 0.9), "buzz": int(count * 1.5)}.get(style, count)
    g_at, g_n = roots(head, many, chance, rng)
    at, nrm = roots(head, count, chance, rng)
    if style == "buzz":
        s = np.linspace(0, 1, 3)[None, :, None]
        lay = _unit(nrm * 0.75 + _unit(_tangent(np.array([[0.0, 0.25, -1.0]]).repeat(len(at), 0), nrm)) * 0.5 + rng.normal(0, 0.12, nrm.shape))
        long = rng.uniform(0.004, 0.0065, len(at))[:, None, None] * S
        return Hair(at[:, None] + lay[:, None] * s * long, 0.00009, np.zeros((len(at), 3)))
    if style == "afro":
        u, _ = head.where(at)
        s = np.linspace(0, 1, 22)[None, :, None]
        out = _unit(nrm + np.array([0.0, 0.05, 0.16]) + rng.normal(0, 0.09, nrm.shape))
        long = (0.078 * S * np.clip(0.62 + 0.42 * u, 0.4, 1.0) * (1 - rng.random(len(at)) ** 2 * 0.35))[:, None, None]
        p = at[:, None] + out[:, None] * s * long
        near = np.concatenate([np.argmin(np.linalg.norm(at[i : i + 2000, None] - g_at[None], axis=2), 1) for i in range(0, len(at), 2000)])
        return Hair(_coils(p, 0.0036, 0.0125, near, rng, 0.5), 0.00009, np.zeros(p.shape[:2]))
    if style in ("bun", "braid"):
        return _tied(style, head, field, at, nrm, g_at, g_n, rng, male, count)

    gu, gaz = head.where(g_at)
    part = float(rng.choice((-1, 1))) * (0.5 if style in ("short", "frazzled", "flat") else rng.choice((0.0, 0.22, 0.3))) * 0.075 * S
    # The parting runs back from the forehead and fades out at the crown.
    def side(p):
        """1 or -1 to either side of the parting, running smoothly into each other where there is none."""
        u, az = head.where(p)
        parted = np.clip((u - 0.55) / 0.2, 0, 1) * np.clip((105 - az) / 30, 0, 1)
        edge = part + 0.0013 * np.sin(p[:, 1] * 130 + seed)  # nobody parts their hair with a ruler
        return np.where(p[:, 0] >= edge, 1.0, -1.0) * parted + np.tanh(p[:, 0] / (0.03 * S)) * (1 - parted)

    sg, sc = side(g_at), side(at)
    top = np.clip((gu - 0.22) / 0.55, 0, 1)
    top = top * top * (3 - 2 * top)  # 1 on top of the head, 0 at the sides and back
    front = np.clip((100 - gaz) / 60, 0, 1)
    jitter = rng.normal(0, 1, len(g_at))
    if style in ("short", "frazzled"):
        look = 4 if style == "frazzled" else int(rng.integers(3)) if male else 3
        # Frazzled: every lock on top has a mind of its own, though neighbours half agree.
        q = g_at / S
        way = np.stack([np.sin(q[:, 0] * 55 + q[:, 1] * 38 + seed), np.sin(q[:, 1] * 61 - q[:, 0] * 34 + 2 * seed)], 1) * 0.65 + rng.normal(0, 0.45, (len(g_at), 2))
        swoop = -np.sign(part or 1.0)

        def comb(p, s):
            v = np.zeros_like(p)
            if look == 0:  # combed over from a parting
                v += np.stack([sg, 0.75 - 0.45 * front, -0.15 - 0.5 * s + 0 * top], 1) * top[:, None]
            elif look == 1:  # pushed up and back
                v += np.stack([p[:, 0] * 3, 1.0 + 0 * top, 0.35 - 0.8 * s + 0 * top], 1) * top[:, None]
            elif look == 2:  # a textured crop, forward
                v += np.stack([swoop * 0.35 + jitter * 0.35, -1.0 + 0 * top, 0.1 - 0.5 * s + 0 * top], 1) * top[:, None]
            elif look == 4:
                v += np.stack([way[:, 0], way[:, 1] - 0.25 * front, 0.75 - 0.95 * s + 0 * top], 1) * top[:, None]
            else:  # a pixie: swept across the brow, close at the neck
                v += np.stack([swoop * 0.9 + jitter * 0.15, -0.65 * front + 0.4 * (1 - front), -0.35 - 0.4 * s + 0 * top], 1) * top[:, None]
            v += np.stack([0 * top, 0.35 - 0.25 * front + jitter * 0.1, -1.0 + 0 * top], 1) * (1 - top)[:, None]
            return v

        long_top = (0.062, 0.058, 0.042, 0.085, 0.055)[look]
        long_side = (0.014, 0.013, 0.012, 0.05, 0.015)[look]
        length = S * (long_side + (long_top - long_side) * top) * np.exp(jitter * (0.2 if look == 4 else 0.1))
        lift = 0.18 + 0.34 * top * (0.5 + 0.5 * front) if look < 3 else 0.2 + (0.56 * top**3 if look == 4 else 0 * top) + 0.1 * (look == 3)
        margin = 0.003 + 0.011 * top * rng.random(len(g_at))
        # A stiffer strand keeps standing the way it left the head.
        g = _grow(g_at, g_n, length, 12, lift, comb, 0.2 - (0.12 * top if look == 4 else 0 * top), 0.82 if look == 4 else 0.6, field, margin)
        p, _ = _fill(g, at, sg, sc, 0.62 if look == 4 else 0.5, 0.003, 0.35, rng)
        p = _clear(p, field, 0.0018)
        p = p[_together(p)]
        return Hair(p, 0.000085, np.zeros(p.shape[:2]))
    if style == "flat":  # under a hat
        comb = lambda p, s: np.stack([p[:, 0] * 4, 0.35 + 0 * top, -1.0 + 0 * top], 1)
        g = _grow(g_at, g_n, S * (0.018 + 0.012 * (1 - front)), 8, 0.05 + 0 * top, comb, 0.2 + 0 * top, 0.5, field, 0.0015 + 0 * top)
        p, _ = _fill(g, at, sg, sc, 0.4, 0.0012, 0.3, rng)
        return Hair(_clear(p, field, 0.001), 0.000085, np.zeros(p.shape[:2]))

    # Long and curly hair falls from the parting over the sides and down the back.
    curly = style == "curly"
    flat = style == "long_flat"
    down = (-0.012 if style == "bob" else 0.10 if curly else 0.33 if not male else 0.16) * S * rng.uniform(0.92, 1.12)
    ends = head.chin - down + jitter * 0.014 * (1.6 if curly else 1)
    away = 1 - top * front  # hair at the brow is swept aside before it falls

    ahead = np.where(gu < 0.05, -1.0, np.clip((104 - gaz) / 24, 0, 1) * 2 - 1)  # 1 for hair that ends up in front of the shoulder, -1 behind it

    def comb(p, s):
        u, _ = head.where(p)
        # Over the top it runs aside and back from the parting; from the temples down it simply hangs.
        hang = np.clip((0.95 - u) / 0.5, 0, 1)
        out = np.stack([sg * (1 - hang), (0.2 + 0.35 * away) * (1 - hang), -0.25 - hang], 1)
        # Clear of the face: anything hanging in front of it is drawn round to the side.
        face = (p[:, 1] < head.mid - 0.015 * S) & (np.abs(p[:, 0]) < 0.077 * S) & (u < 0.62) & (p[:, 2] > head.chin - 0.045)
        out[:, 0] += face * np.where(sg >= 0, 1.0, -1.0) * 1.2
        out[:, 1] += face * 1.1
        # At the shoulders it parts to the front or the back instead of lying out along them.
        rest = np.clip((head.chin - p[:, 2]) / 0.03, 0, 1) * (field.at(p) < margin + 0.015)
        out[:, 1] -= rest * ahead * 1.3
        # Under the ears it closes in on the neck a little, but never across the throat.
        out[:, 0] -= np.clip(-u - 0.1, 0, 1) * np.sign(p[:, 0]) * 0.42 * (np.abs(p[:, 0]) > 0.062 * S)
        out[:, 0] += (np.abs(p[:, 0]) < 0.05 * S) * (p[:, 1] < head.mid) * (u < 0) * np.where(sg >= 0, 1.0, -1.0) * 1.5
        return out

    length = np.maximum(g_at[:, 2] - ends, 0.05) * (1.12 if not curly else 1.05) + 0.03
    layer = rng.random(len(g_at))
    margin = (0.0025 + (0.004 if flat else 0.02 if curly else 0.008) * layer) * S
    g = _grow(g_at, g_n, length, 30, np.full(len(g_at), 0.08 if flat else 0.4 if curly else 0.2), comb, 0.5 + 0 * top, 0.5, field, margin)
    K = 30
    if not curly:  # a slow wave that neighbouring locks share
        s = np.linspace(0, 1, K)
        bend = rng.uniform(0.004, 0.012)
        ph = g_at[:, 0] * 14 + g_at[:, 1] * 9 + rng.normal(0, 0.5, len(g_at))
        wave = np.sin(ph[:, None] + s[None] * length[:, None] * 2 * math.pi / rng.uniform(0.11, 0.17)) * bend * np.clip(s * 2 - 0.35, 0, 1)
        out = _unit(np.stack([g[:, -1, 0] - 0, g[:, -1, 1] - head.mid], 1))
        g[:, :, :2] += out[:, None] * wave[..., None]
    ok = ~_crumpled(g)
    if ok.sum() > len(g) // 2:
        g, sg = g[ok], sg[ok]
    p, lock = _fill(g, at, sg, sc, 0.8 if curly else 0.6, 0.001 if curly else 0.0026, 0.3, rng)
    if curly:
        p = _finer(p, 66)
        p = _coils(p, 0.0105, 0.042, lock, rng, 0.07)
    p = _clear(p, field, 0.0025)
    # What still ends up across the throat or the face goes.
    x, y, z = np.abs(p[..., 0]), p[..., 1], p[..., 2]
    throat = (x < 0.058 * S) & (y < head.mid + 0.005) & (z < head.chin + 0.012) & (z > head.chin - 0.075)
    face = (x < 0.052 * S) & (y < head.mid - 0.05 * S) & (z < head.eye + 0.03 * S) & (z > head.chin - 0.01)
    # So does hair that got caught under the jaw and never came down with the rest.
    caught = p[:, -1, 2] > head.chin - 0.35 * down if down > 0.05 else np.zeros(len(p), bool)
    p = p[~((throat | face).any(1) | caught)]
    p = p[_together(p)]
    return Hair(p, 0.000085, _loose(head, p))


def _finer(p: np.ndarray, K: int) -> np.ndarray:
    pos = np.linspace(0, p.shape[1] - 1, K)
    i = np.minimum(pos.astype(int), p.shape[1] - 2)
    f = (pos - i)[None, :, None]
    return p[:, i] * (1 - f) + p[:, i + 1] * f


def _tied(style: str, head: Head, field: Field, at, nrm, g_at, g_n, rng, male: bool, count: int) -> Hair:
    """Hair drawn back to one place, then wound into a bun or plaited down the back."""
    S = head.size
    K = 26
    high = {"bun": 0.5 if not male else 0.62, "braid": -0.15}[style]
    start = np.array([0.0, head.mid + 0.2, head.eye + high * (head.top - head.eye)])
    # Where that height meets the back of the head.
    for _ in range(60):
        start[1] -= float(field.at(start[None])[0]) * 0.8
    back = field.normal(start[None])[0]
    tie = start + back * 0.006

    def gather(p0: np.ndarray, layer: np.ndarray) -> np.ndarray:
        """Along the scalp to the tie, by the shortest way round."""
        out, p = [p0], p0.copy()
        total = np.linalg.norm(tie - p0, axis=1) * 1.25
        for k in range(1, K):
            left = tie - p
            far = np.linalg.norm(left, axis=1, keepdims=True)
            d = _unit(left)
            n = field.normal(p)
            d = _unit(np.where(far > 0.03, _tangent(d, n) + d * 0.15, d))
            step = np.minimum(total[:, None] / (K - 1), far)
            s = k / (K - 1)
            arch = (0.002 + 0.006 * layer) * math.sin(math.pi * min(s * 1.15, 1)) + 0.0012
            p = field.push(p + d * step, arch * np.minimum(far[:, 0] / 0.02, 1))
            out.append(p)
        out[-1] = tie + (out[-1] - tie) * 0.5
        return np.stack(out, 1)

    g = gather(g_at, rng.random(len(g_at)))
    p, _ = _fill(g, at, np.zeros(len(g_at)), np.zeros(len(at)), 0.35, 0.001, 0.0, rng)
    p = _clear(p, field, 0.0014)
    n = count // 4
    if style == "bun":
        r = (0.034 if not male else 0.026) * S
        c = tie + back * r * 0.72
        x = _unit(np.cross(back, [0.0, 0.0, 1.0])[None])[0]
        y = np.cross(back, x)
        lock = rng.integers(0, 16, n)
        turn0 = rng.uniform(0, 2 * math.pi, 16)[lock] + rng.normal(0, 0.12, n)
        ring = rng.uniform(0.25, 1.0, 16)[lock] + rng.normal(0, 0.09, n)
        a = turn0[:, None] + np.linspace(0, 1, K)[None] * rng.uniform(2.5, 5.5, 16)[lock][:, None]
        # Coils lie side by side from the rim up to the top of the knot.
        tilt = np.clip(ring[:, None] + np.linspace(-0.22, 0.22, K)[None] * np.where(lock % 2, 1, -1)[:, None], 0.05, 1.1) * math.pi * 0.62
        shell = r * (1 + 0.07 * np.cos((ring[:, None] * 5 + a * 0.5) * math.pi) + rng.normal(0, 0.018, n)[:, None])
        q = c + shell[..., None] * (np.sin(tilt)[..., None] * (np.cos(a)[..., None] * x + np.sin(a)[..., None] * y) + np.cos(tilt)[..., None] * back * 0.85)
        loose = np.zeros((len(p) + n, K))
    else:
        # The plait's middle line hangs from the tie down the back.
        steps = 60
        long = 0.34 * S
        mid = [tie]
        d = _unit((back + np.array([0, 0, -0.6]))[None])[0]
        for k in range(1, steps):
            d = _unit((d * 0.7 + np.array([0, 0.0, -0.3]))[None])[0]
            mid.append(field.push((mid[-1] + d * long / steps)[None], 0.017)[0])
        mid = np.array(mid)
        lock = rng.integers(0, 3, n)
        ang, rad = rng.uniform(0, 2 * math.pi, n), np.sqrt(rng.random(n))
        q = np.zeros((n, K * 2, 3))
        reach = np.clip(rng.uniform(0.86, 1.04, n), 0, 1)
        for k, s in enumerate(np.linspace(0, 1, K * 2)):
            at_s = s * reach * (steps - 1)
            i = np.minimum(at_s.astype(int), steps - 2)
            f = (at_s - i)[:, None]
            c = mid[i] * (1 - f) + mid[i + 1] * f
            ph = s * reach * long / 0.052 * math.pi + lock * 2 * math.pi / 3
            thin = np.clip(1.15 - 0.55 * s * reach, 0.3, 1) * np.minimum(0.55 + s * 8, 1)
            tail = np.clip((s * reach - 0.9) / 0.1, 0, 1)  # past the band it is loose again
            off_x = np.sin(ph) * 0.0115 * thin * (1 - tail)
            off_y = np.sin(2 * ph) * 0.0058 * thin * (1 - tail)
            swirl = ang + s * 5
            body = rad * 0.0088 * thin * (1 - 0.45 * np.exp(-(((s * reach - 0.9) / 0.012) ** 2)))
            q[:, k] = c + np.stack([off_x + np.cos(swirl) * body * 1.1, off_y + np.sin(swirl) * body, 0 * ph], 1)
        p = _finer(p, K * 2)
        loose = np.zeros((len(p) + n, K * 2))
        loose[len(p) :] = _loose(head, q)
    return Hair(np.concatenate([p, q]), 0.000085, loose)


# ---------------------------------------------------------------------- brows and beards


def beard_area(kind: str, u: np.ndarray, x: np.ndarray, mouth: dict) -> np.ndarray:
    """How surely a beard grows at points on the face. `u` is height and `x` distance from the middle, both in mouth widths;
    `mouth` has the heights of the nose's base, the lips' line and the chin in the same units."""
    ramp = lambda v, a, b: np.clip((v - a) / (b - a), 0, 1)
    ax = np.abs(x)
    lip = ramp(u, 0.1, 0.2) * (1 - ramp(u, mouth["nose"] - 0.12, mouth["nose"] - 0.02)) * (1 - ramp(ax, 0.55, 0.75))
    chin = (1 - ramp(u, -0.32, -0.2)) * (1 - ramp(ax, 0.42, 0.6)) * ramp(u, mouth["chin"] - 0.35, mouth["chin"] - 0.15)
    join = (1 - ramp(np.abs(ax - 0.62), 0.07, 0.16)) * (1 - ramp(u, 0.15, 0.3)) * ramp(u, -0.75, -0.5)
    # The cheeks' edge falls from the sideburns to the corner of the mouth.
    line = 0.12 + 0.85 * np.clip((ax - 0.55) / 0.9, 0, 1.4)
    jaw = (1 - ramp(u, line - 0.1, line + 0.12)) * ramp(ax, 0.45, 0.62)
    under = (1 - ramp(u, -0.32, -0.2)) * ramp(u, mouth["chin"] - 0.75, mouth["chin"] - 0.45)
    if kind == "mustache":
        return lip
    if kind == "goatee":
        return np.maximum.reduce([lip, chin, join])
    return np.maximum.reduce([lip, chin, join, jaw * ramp(u, mouth["chin"] - 0.75, mouth["chin"] - 0.45), under])
