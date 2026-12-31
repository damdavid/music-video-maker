"""Ancient clothes cut to each person's own body: draped robes, open over-robes, tunics, sandals and headscarves (the "BoM-" outfits).

Every garment is a tube of cloth round an upright axis: at each height the body's own outline, eased outward, that hangs straight from
wherever it was widest above. Sizes are in body heights; an angle is 0 at the front and grows towards their left.
"""

import math
from dataclasses import dataclass, field, replace

import numpy as np

PREFIX = "BoM-"
SOLE = 0.007  # how thick a sandal is
TURN = 2 * math.pi


@dataclass(frozen=True)
class Layer:
    color: str  # which of the character's colours
    hem: float
    ease: float = 0.007
    flare: float = 0.05
    folds: float = 0.007
    neck: float = 0.022  # how far the neckline dips in front
    wide: float = 0.0  # and how much wider than the neck it is
    belt: bool = False
    open: float = 0.0  # half the gap down the front of an over-robe
    panels: bool = False  # open at the sides instead
    sleeve: float = 0.0  # where it ends: 1 is the elbow, 2 the wrist
    loose: float = 0.006  # the sleeve's room at the shoulder and
    mouth: float = 0.012  # at its end
    leather: bool = False
    stripes: tuple = ()  # how many, how much of the cloth they cover, their colour (or how much darker)
    trim: str = ""
    trims: tuple = (0.0, 0.0, 0.0, 0.0)  # width along the hem, the open edges, the neck and the sleeves' ends
    pattern: bool = False


@dataclass(frozen=True)
class Look:
    layers: tuple
    belt: tuple = ()  # colour, height, half its width
    end: float = 0.0  # how far down the belt's loose end hangs
    sandals: str = "plain"
    extras: tuple = field(default=())


BELT = 0.605
LOOKS = {
    # A striped, belted robe with wide elbow sleeves.
    "BoM-robe": Look((Layer("top", 0.06, belt=True, sleeve=1.12, loose=0.01, mouth=0.026, stripes=(44, 0.1, -26), folds=0.008, neck=0.05),), ("accent", BELT, 0.008), 0.32),
    # A long robe and over it a second one, open down the front, with wide, edged sleeves.
    "BoM-open-robe": Look((
        Layer("bottom", 0.05, belt=True, trim="accent", trims=(0, 0, 0.017, 0), pattern=True),
        Layer("top", 0.115, ease=0.017, flare=0.07, open=0.036, sleeve=1.12, loose=0.013, mouth=0.034, trim="accent", trims=(0.009, 0, 0, 0.007), folds=0.009),
    ), ("accent", BELT, 0.013)),
    # An elder's: a long-sleeved robe under a sleeveless one in broad stripes.
    "BoM-striped-robe": Look((
        Layer("bottom", 0.045, belt=True, sleeve=1.88, loose=0.01, mouth=0.034),
        Layer("top", 0.085, ease=0.017, flare=0.075, open=0.034, stripes=(26, 0.4, "bottom"), folds=0.008),
    ), ("accent", BELT, 0.017)),
    # A calf-length tunic with edged sleeves under a long open vest with a patterned border.
    "BoM-vest": Look((
        Layer("bottom", 0.215, belt=True, sleeve=0.62, mouth=0.014, trim="accent", trims=(0, 0, 0.012, 0.014), flare=0.09),
        Layer("top", 0.25, ease=0.015, flare=0.11, open=0.04, trim="accent", trims=(0.042, 0, 0, 0), pattern=True, folds=0.006),
    ), ("gold", BELT, 0.008)),
    # A working man's tunic, above the knee, with a wide belt and laced sandals.
    "BoM-tunic": Look((Layer("top", 0.335, belt=True, sleeve=0.4, mouth=0.012, neck=0.04, trim="shade", trims=(0.018, 0, 0, 0), flare=0.12, folds=0.007),), ("accent", BELT, 0.022), sandals="laced", extras=("strap",)),
    # A leather jerkin laced at the neck over a short-sleeved shirt, with a tied belt, gold wristbands and laced sandals.
    "BoM-jerkin": Look((
        Layer("bottom", 0.42, belt=True, sleeve=0.62, mouth=0.013, neck=0.022, trim="shade", trims=(0, 0, 0, 0.008)),
        Layer("top", 0.3, ease=0.014, belt=True, leather=True, neck=0.075, flare=0.13, folds=0.005),
    ), ("leather", BELT, 0.018), sandals="laced", extras=("laces", "ties", "wristbands")),
    # A panelled over-tunic front and back, edged in gold, over a long-sleeved white robe.
    "BoM-tabard": Look((
        Layer("bottom", 0.045, belt=True, sleeve=1.88, loose=0.01, mouth=0.034),
        Layer("top", 0.1, ease=0.015, flare=0.075, belt=True, panels=True, neck=0.04, wide=0.012, trim="accent", trims=(0.03, 0, 0.016, 0)),
    ), ("dark", BELT, 0.012), 0.27),
}


def is_one(outfit: str) -> bool:
    return outfit in LOOKS


def smooth(x, a: float, b: float):
    """0 before a, 1 after b (either way round), eased."""
    t = np.clip((np.asarray(x, float) - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def around(x: np.ndarray, n: int) -> np.ndarray:
    """Averages each row of a closed ring with its neighbours, n times."""
    for _ in range(n):
        x = (np.roll(x, 1, 1) + 2 * x + np.roll(x, -1, 1)) / 4
    return x


@dataclass
class Form:
    """The outline of a body without its arms: how far it reaches from the axis at each height and angle."""

    z: np.ndarray  # rising
    r: np.ndarray  # (heights, angles), without gaps
    mid: np.ndarray  # where the axis is, front to back, at each height

    def at(self, table: np.ndarray, a, z) -> np.ndarray:
        n = table.shape[1]
        i = np.clip(np.interp(z, self.z, np.arange(len(self.z))), 0, len(self.z) - 1.001)
        j = (np.asarray(a) / TURN * n) % n
        i0, j0 = i.astype(int), j.astype(int) % n
        u, v = i - i0, j - np.floor(j)
        j1 = (j0 + 1) % n
        return (table[i0, j0] * (1 - v) + table[i0, j1] * v) * (1 - u) + (table[i0 + 1, j0] * (1 - v) + table[i0 + 1, j1] * v) * u

    def point(self, a, z, r) -> np.ndarray:
        return np.stack([np.sin(a) * r, np.interp(z, self.z, self.mid) - np.cos(a) * r, np.broadcast_to(z, np.shape(r))], -1)


def fill(r: np.ndarray) -> np.ndarray:
    """Closes the gaps in an outline (the armholes) from what is beside them, and carries it down where the body ends."""
    r = r.copy()
    n = r.shape[1]
    for row in r:
        ok = np.nonzero(~np.isnan(row))[0]
        if len(ok) > n // 4:
            row[:] = np.interp(np.arange(n), ok, row[ok], period=n)
        else:
            row[:] = np.nan
    good = ~np.isnan(r[:, 0])
    k = np.nonzero(good)[0]
    return np.stack([np.interp(np.arange(len(r)), k, r[k, j]) for j in range(n)], 1)


def hang(form: Form, layer: Layer, belt: float) -> np.ndarray:
    """How far out the cloth is at each of the form's heights and angles, before its folds."""
    raw = around(form.r, 2)
    out = np.empty_like(raw)
    order = np.argsort(-form.z)
    held, last = None, np.inf
    for i in order:
        z = form.z[i]
        body = raw[i]
        if z > 0.765:
            held = body
        elif layer.belt and z <= belt:
            held = body if held is None or last > belt else np.maximum(held, body)
        else:
            held = np.maximum(held, body)
        k = float(smooth(z, belt + 0.05, belt)) if layer.belt and z > belt else 0.0  # drawn in above the belt
        out[i] = held * (1 - k) + body * k
        last = z
    out = np.maximum(around(out, 9), raw)
    from_ = belt if layer.belt else 0.7
    return out + layer.ease + layer.flare * np.clip(from_ - form.z, 0, None)[:, None]


def ripple(a, z, amount: float, top: float, hem: float, seed: int, belt: float | None):
    """The folds: none at the shoulders, deep at the hem, and small gathers either side of a belt."""
    rng = np.random.default_rng(seed)
    wave = np.zeros(np.broadcast(a, z).shape)
    for n in (5, 8, 11, 15):
        wave = wave + np.sin(n * a + rng.uniform(0, TURN) + rng.uniform(-3, 3) * z) * rng.uniform(0.5, 1)
    deep = np.clip((top - z) / max(top - hem, 0.05), 0, 1) ** 0.8
    out = amount * deep * wave / 1.5
    if belt is not None:
        near = np.exp(-(((z - belt) / 0.05) ** 2)) * (1 - np.exp(-(((z - belt) / 0.022) ** 2)))  # pressed flat under it
        out = out + 0.0016 * near * np.sin(46 * a + 3 * np.sin(5 * a + seed))
    return out


def neckline(form: Form, layer: Layer, a) -> np.ndarray:
    """Height of the neck's edge: round the foot of the neck, lower in front."""
    side = form.r[:, [form.r.shape[1] // 4, 3 * form.r.shape[1] // 4]].mean(1)
    high = form.z[np.nonzero((side > 0.05 + layer.wide) & (form.z > 0.7) & (form.z < 0.9))[0].max()] + 0.004
    front = np.clip(np.cos(a), 0, 1) ** (2.5 if layer.neck < 0.06 else 6)
    return high - layer.neck * front - 0.004 * np.clip(-np.cos(a), 0, 1)


@dataclass
class Cloth:
    points: np.ndarray
    faces: list
    marks: np.ndarray  # turns round, distance from the open edge, distance from the hem
    neck: np.ndarray  # distance from the neck


def tube(form: Form, layer: Layer, belt: float, seed: int, fine: float = 1.0) -> tuple[Cloth, np.ndarray]:
    """The body of a garment, and the table of how far out it lies."""
    table = hang(form, layer, belt)
    rows, cols = int(64 * fine), int(168 * fine)
    t = np.linspace(0, 1, rows) ** 1.35  # closer together over the shoulders
    u = np.linspace(0, 1, cols + 1)
    u, t = np.meshgrid(u, t)
    a = u * TURN + math.pi  # joined at the back
    top = neckline(form, layer, a)
    z = top + (layer.hem - top) * t
    if layer.open:
        r = np.maximum(form.at(table, 0 * z, z), 0.03)
        gap = np.arcsin(np.clip(layer.open / r, 0, 0.8))
        a = gap + u * (TURN - 2 * gap)
        top = neckline(form, layer, a)
        z = top + (layer.hem - top) * t
    r = form.at(table, a, z) + ripple(a, z, layer.folds, 0.72, layer.hem, seed, belt if layer.belt else None)
    p = form.point(a, z, r)
    edge = np.minimum(u, 1 - u) * TURN * r if layer.open else np.full(z.shape, 1.0)
    n = cols + 1
    faces = []
    for i in range(rows - 1):
        for j in range(cols):
            if layer.panels and z[i, j] < 0.805 and abs(math.sin(a[i, j])) > 0.86:
                continue
            k = j + 1 if layer.open or j + 1 < cols else 0
            faces.append((i * n + j, (i + 1) * n + j, (i + 1) * n + k, i * n + k))
    return Cloth(p.reshape(-1, 3), faces, np.stack([a / TURN, edge, z - layer.hem], -1).reshape(-1, 3), (top - z).reshape(-1)), table


def strip(form: Form, table: np.ndarray, a: float, top: float, end: float, half: float, out: float) -> tuple[np.ndarray, list]:
    """A flat length of cloth lying on a garment from one height down to another."""
    z, v = np.meshgrid(np.linspace(top, end, 24), np.linspace(-1, 1, 4), indexing="ij")
    middle = a + 0.05 * np.sin((top - z) * 14)
    r = form.at(table, middle, z)
    side = middle + v * half * smooth(z, top + 0.004, top - 0.05) / r * 0.5 + v * half / r * 0.5
    p = form.point(side, z, np.maximum(r, form.at(table, side, z)) + out)
    return p.reshape(-1, 3), [(i * 4 + j, (i + 1) * 4 + j, (i + 1) * 4 + j + 1, i * 4 + j + 1) for i in range(23) for j in range(3)]


def ring(form: Form, table: np.ndarray, z: float, half: float, out: float, n: int = 120) -> tuple[np.ndarray, list, np.ndarray]:
    """A belt, and how far out it lies all round."""
    a = np.arange(n) / n * TURN
    base = around(np.stack([np.max([form.at(table, a, np.full(n, z + v * half)) for v in (-1.0, -0.5, 0.0, 0.5, 1.0)], 0)]), 3)[0]
    rows = [form.point(a, np.full(n, z + v * half), base + out + 0.0012 * (1 - v * v)) for v in (1.0, 0.5, 0.0, -0.5, -1.0)]
    return np.concatenate(rows), [(i * n + j, (i + 1) * n + j, (i + 1) * n + (j + 1) % n, i * n + (j + 1) % n) for i in range(4) for j in range(n)], base + out + 0.0012


def cord(points: np.ndarray, radius: float, closed: bool = False, sides: int = 8) -> tuple[np.ndarray, list]:
    """A round cord or thong through the points."""
    p = np.asarray(points, float)
    d = np.roll(p, -1, 0) - np.roll(p, 1, 0) if closed else np.gradient(p, axis=0)
    d /= np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-9)
    side = np.cross(d, np.where(np.abs(d[:, 2:]) > 0.9, [[0.0, 1.0, 0.0]], [[0.0, 0.0, 1.0]]))
    side /= np.maximum(np.linalg.norm(side, axis=1, keepdims=True), 1e-9)
    up = np.cross(side, d)
    k = np.arange(sides) / sides * TURN
    v = (p[:, None] + radius * (np.cos(k)[None, :, None] * side[:, None] + np.sin(k)[None, :, None] * up[:, None])).reshape(-1, 3)
    n = len(p)
    return v, [(i * sides + j, (i + 1) % n * sides + j, (i + 1) % n * sides + (j + 1) % sides, i * sides + (j + 1) % sides) for i in range(n if closed else n - 1) for j in range(sides)]


def hull(p: np.ndarray) -> np.ndarray:
    """The outline round points on a plane, in order."""
    p = np.unique(np.round(p, 6), axis=0)

    def half(pts):
        out = []
        for q in pts:
            while len(out) > 1 and (out[-1][0] - out[-2][0]) * (q[1] - out[-2][1]) - (out[-1][1] - out[-2][1]) * (q[0] - out[-2][0]) <= 0:
                out.pop()
            out.append(q)
        return out[:-1]

    return np.array(half(list(p)) + half(list(p[::-1])))


class Tailor:
    """Cuts and hangs one person's clothes. `h` is the human.Human wearing them."""

    def __init__(self, h, outfit: str, colors: dict, seed: int):
        from mathutils.bvhtree import BVHTree

        from . import assets, mhdata

        self.h, self.outfit, self.look, self.seed = h, outfit, LOOKS.get(outfit), seed
        if self.look and h.seated:  # over the knees, and lying on the thighs under the hands
            self.look = replace(self.look, layers=tuple(replace(x, hem=min(x.hem, 0.25), flare=0.0, folds=0.002, ease=0.5 * x.ease) for x in self.look.layers))
        self.colors = {**colors, "leather": "#5a3a22", "gold": "#b98a35"}
        self.fine = 1.0 if h.detail else 0.55
        self.worn: list = []  # the points and faces of what is on already
        base = mhdata.load_base(assets.MPFB)
        self.v = h.place(h.verts) / h.h
        self.n = 13380
        body = self.v[: self.n]
        arms = h.weights[: self.n][:, h._arm_bones].sum(1)
        self.arms = arms
        trunk, whole = [], []
        for f, g in zip(base.obj.faces, base.obj.groups):
            if g == "helper-skirt" and self.v[list(f), 2].mean() < 0.56:
                trunk.append(f)
            elif g == "body" and max(arms[i] for i in f) < (0.75 if self.v[f[0], 2] > 0.77 else 0.4) and self.v[f[0], 2] > 0.5:
                (trunk if self.v[f[0], 2] < 0.9 else whole).append(f)
        self.tree = BVHTree.FromPolygons(self.v.tolist(), trunk)
        self.body_tree = BVHTree.FromPolygons(self.v.tolist(), [f for f, g in zip(base.obj.faces, base.obj.groups) if g == "body"])
        self.head_tree = BVHTree.FromPolygons(self.v.tolist(), whole + trunk)
        z = np.linspace(0.03, 0.9, 88)
        mid = []
        for at in z:
            near = body[(np.abs(body[:, 2] - max(at, 0.52)) < 0.012) & (arms < 0.3) & (np.abs(body[:, 0]) < 0.05)]
            mid.append((near[:, 1].min() + near[:, 1].max()) / 2)
        mid = np.convolve(np.pad(mid, 6, "edge"), np.ones(13) / 13, "valid")
        angles = np.arange(96) / 96 * TURN
        self.form = Form(z, fill(np.array([[self._reach(self.tree, a, at, m) for a in angles] for at, m in zip(z, mid)])), mid)

    def _reach(self, tree, a: float, z: float, mid: float) -> float:
        d = (math.sin(a), -math.cos(a), 0.0)
        hit = tree.ray_cast((d[0] * 0.4, mid + d[1] * 0.4, z), (-d[0], -d[1], 0.0), 0.4)[3]
        return math.nan if hit is None else 0.4 - hit

    def width(self, low: float, high: float) -> float:
        """How far the clothes reach out to the side between two heights."""
        table = np.maximum.reduce([hang(self.form, x, self.look.belt[1]) + 0.5 * x.folds for x in self.look.layers])
        n = table.shape[1]
        return float(table[(self.form.z > low) & (self.form.z < high)][:, [n // 4, 3 * n // 4]].max())

    # -------------------------------------------------------------- putting it on

    def _near(self, p: np.ndarray, of: np.ndarray, spread: float = 0.012) -> np.ndarray:
        """The bones a point follows: those of the body near it."""
        from mathutils.kdtree import KDTree

        ids = np.nonzero(of)[0]
        tree = KDTree(len(ids))
        for k, i in enumerate(ids):
            tree.insert(self.v[i], k)
        tree.balance()
        out = np.empty((len(p), self.h.weights.shape[1]))
        for k, q in enumerate(p.tolist()):
            found = tree.find_n(q, 10)
            d = np.array([x[2] for x in found])
            w = np.exp(-(((d - d.min()) / spread) ** 2))
            out[k] = (w / w.sum()) @ self.h.weights[ids[[x[1] for x in found]]]
        return out

    def _follow(self, p: np.ndarray) -> np.ndarray:
        """For what hangs from the shoulders: the trunk above, the hips and legs below."""
        body = np.arange(len(self.v)) < self.n
        body[: self.n] &= (self.arms < 0.6) & (self.v[: self.n, 2] > 0.52) & (self.v[: self.n, 2] < 0.88)
        k = smooth(p[:, 2], 0.6, 0.53)[:, None]
        w = np.zeros((len(p), self.h.weights.shape[1]))
        high = k[:, 0] < 1
        w[high] = self._near(p[high], body)
        return w * (1 - k) + self.h._skirt_weights(self._unplace(p)) * k

    def _unplace(self, p: np.ndarray) -> np.ndarray:
        return p * self.h.h / self.h.scale + [0, 0, self.h.sole]

    def put(self, part: str, p: np.ndarray, faces: list, weights: np.ndarray, mat, thick: float = 0.0012, marks: np.ndarray | None = None, neck: np.ndarray | None = None, smooth_: bool = True):
        from . import mhdata

        if marks is not None:
            self.worn.append((p, faces))
        obj = mhdata.Obj(p, np.zeros((1, 2)), faces, [(0,) * len(f) for f in faces], ["made"] * len(faces))
        attrs = {} if marks is None else {"cloth": marks, "neck": np.stack([neck] * 3, 1)}
        o = self.h._mesh(part, obj, self._unplace(p), weights, mat, {}, smooth=smooth_, attrs=attrs)
        if thick:
            solid = o.modifiers.new("thick", "SOLIDIFY")
            solid.thickness, solid.offset = thick * self.h.h, 1.0
        return o

    def paint(self, part: str, layer: Layer, sleeve: bool = False):
        """The cloth of one garment, with its stripes and borders."""
        from . import flesh, materials
        from .wear import _shade

        color = self.colors[layer.color]
        mat = materials.cloth(f"{self.h.name}-{part}", color, 0.62 if layer.leather else 0.88, folds=0.45)
        g, bsdf = flesh.Nodes(mat), mat.node_tree.nodes["Principled BSDF"]
        if layer.leather:
            bsdf.inputs["Sheen Weight"].default_value = 0.0
            bsdf.inputs["Specular IOR Level"].default_value = 0.4
        c = bsdf.inputs["Base Color"].links[0].from_socket
        if layer.leather:
            c = g.mix(c, materials._rgba(_shade(color, -45)), g.ramp(g.noise(g.attr("rest").outputs["Vector"], 14.0, 6.0), 0.5, 0.8, 0.0, 0.55))
        turn, edge, low = g.split(g.attr("cloth").outputs["Vector"])
        neck = g.split(g.attr("neck").outputs["Vector"])[0]
        if layer.stripes:
            count, share, other = layer.stripes
            other = self.colors[other] if isinstance(other, str) else _shade(color, other)
            wave = g.math("FRACT", g.mul(turn, float(count) / (3 if sleeve else 1)))
            c = g.mix(c, materials._rgba(other), g.math("LESS_THAN", wave, share))
        hem, side, collar, cuff = layer.trims
        if layer.trim and any(layer.trims):
            trim = _shade(color, -38) if layer.trim == "shade" else self.colors[layer.trim]
            on = None
            for width, away in ((cuff if sleeve else hem, low), (0 if sleeve else side, edge), (0 if sleeve else collar, neck)):
                if width:
                    x = g.math("LESS_THAN", away, width)
                    on = x if on is None else g.math("MAXIMUM", on, x)
            if on is not None:
                border = materials._rgba(trim)
                if layer.pattern:  # a zigzag, with a line above and below
                    width = hem or collar
                    away = low if hem else neck
                    v = g.math("DIVIDE", away, width)
                    zig = g.math("PINGPONG", g.mul(turn, 90.0 if hem else 40.0), 0.5)
                    thread = g.math("LESS_THAN", g.math("ABSOLUTE", g.math("SUBTRACT", v, g.add(0.32, g.mul(zig, 0.7)))), 0.09)
                    lines = g.math("GREATER_THAN", g.math("ABSOLUTE", g.math("SUBTRACT", v, 0.5)), 0.42)
                    border = g.mix(border, materials._rgba(_shade(trim, 62)), g.math("MAXIMUM", thread, lines))
                c = g.mix(c, border, on)
        g.links.new(c, bsdf.inputs["Base Color"])
        return mat

    def _plain(self, part: str, color: str, rough: float = 0.8):
        from . import materials

        color = self.colors.get(color, color)
        return materials.cloth(f"{self.h.name}-{part}", color, rough, folds=0.2)

    # -------------------------------------------------------------- the clothes

    def dress(self) -> None:
        from .wear import _shade

        look = self.look
        self.colors["dark"] = _shade(self.colors["top"], -40)
        table = None
        color, belt, half = look.belt
        for k, layer in enumerate(look.layers):
            last = k == len(look.layers) - 1
            cloth, table_k = tube(self.form, layer, belt, self.seed + k, self.fine)
            if table is not None:  # each layer clears the one under it, folds and all
                more = np.clip(table + 0.006 - table_k, 0, None)
                away = Form.at(self.form, more, cloth.marks[:, 0] * TURN, cloth.points[:, 2])
                d = cloth.points[:, :2] - np.stack([np.zeros(len(away)), np.interp(cloth.points[:, 2], self.form.z, self.form.mid)], 1)
                cloth.points[:, :2] += d / np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-6) * away[:, None]
                table_k = table_k + more
            part = "clothes" if last else f"under{k}"  # hair lies on the one called clothes
            self.put(part, cloth.points, cloth.faces, self._follow(cloth.points), self.paint(part, layer), marks=cloth.marks, neck=cloth.neck)
            if layer.sleeve:
                for side in ("Left", "Right"):
                    self._sleeve(f"{part}-{side}", side, layer)
            if layer.belt:
                table = table_k
        # The belt goes over the innermost belted layer, under an open robe.
        p, f, around_ = ring(self.form, table, belt, half, 0.0045)
        mat = self._plain("belt", color, 0.6 if color == "leather" else 0.8)
        self.put("belt", p, f, self._follow(p), mat, 0.002)
        if look.end:
            for a, end, wide in ((0.2, look.end, 0.011), (0.3, look.end + 0.05, 0.009)):
                p, f = strip(self.form, table, a, belt, end, wide, 0.006)
                self.put(f"beltend{end}", p, f, self._follow(p), mat, 0.0015)
            knot = self.form.point(np.linspace(0.14, 0.36, 7), np.full(7, belt), self.form.at(table, np.linspace(0.14, 0.36, 7), np.full(7, belt)) + 0.008)
            p, f = cord(knot, 0.0085)
            self.put("knot", p, f, self._follow(p), mat, 0)
        self._extras(table, belt, half, around_)
        self._sandals(look.sandals)

    def _arm(self, side: str):
        sk = self.h.sk
        joint = [sk.head[sk.index(f"{side}Arm")], sk.head[sk.index(f"{side}ForeArm")], sk.tail[sk.index(f"{side}ForeArm")]]
        return [np.asarray(j) / self.h.h for j in joint]

    def _along(self, side: str, p: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Where points are along an arm (0 the shoulder, 1 the elbow, 2 the wrist) and how far from its middle."""
        a, b, c = self._arm(side)
        out, off = np.zeros(len(p)), np.full(len(p), np.inf)
        for k, (q0, q1) in enumerate(((a, b), (b, c))):
            d = q1 - q0
            t = (p - q0) @ d / (d @ d)
            t = np.clip(t, -1 if k == 0 else 0, 1 if k == 0 else 2)
            far = np.linalg.norm(p - (q0 + t[:, None] * d), axis=1)
            near = far < off
            out[near], off[near] = t[near] + k, far[near]
        return out, off

    def _sleeve(self, part: str, side: str, layer: Layer) -> None:
        a, b, c = self._arm(side)
        mine = np.zeros(len(self.v), bool)
        bones = [self.h.sk.index(f"{side}{n}") for n in ("Shoulder", "Arm", "ForeArm")]
        mine[: self.n] = self.h.weights[: self.n][:, bones[1:]].sum(1) > 0.35
        s_of, off = self._along(side, self.v[mine])
        rows, cols = int(38 * self.fine), int(48 * self.fine)
        start = -0.42
        s = np.linspace(start, layer.sleeve, rows)
        limb = np.array([np.percentile(off[np.abs(s_of - x) < 0.09], 96) if (np.abs(s_of - x) < 0.09).any() else np.nan for x in np.maximum(s, 0.25)])
        limb = np.interp(s, s[~np.isnan(limb)], limb[~np.isnan(limb)])
        t = np.clip(s / layer.sleeve, 0, 1)
        room = layer.loose + (layer.mouth - layer.loose) * t**1.6
        # Down the arm, and from the shoulder inward along the collarbone, where it goes in under the body of the garment.
        root = np.asarray(self.h.sk.head[self.h.sk.index(f"{side}Shoulder")]) / self.h.h
        unit = lambda x: x / np.linalg.norm(x)
        inward, first, second = unit(a - root), unit(b - a), unit(c - b)
        k0, k = smooth(s, -0.22, 0.3)[:, None], smooth(s, 0.5, 1.5)[:, None]
        d = (inward * (1 - k0) + first * k0) * (1 - k) + second * k
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        length = np.linalg.norm(b - a)
        middle = lambda x: np.where(x[:, None] < 0, a + inward * length * x[:, None], np.where(x[:, None] < 1, a + (b - a) * x[:, None], b + (c - b) * (x[:, None] - 1)))
        centre = np.mean([middle(s + x) for x in np.linspace(-0.3, 0.3, 9) * 1.0], 0) * (away := smooth(s, 0.3, 0.7)[:, None]) + middle(s) * (1 - away)
        e1 = np.array([0.0, 1.0, 0.0]) - d[:, 1:2] * d
        e1 /= np.linalg.norm(e1, axis=1, keepdims=True)
        e2 = np.cross(d, e1)
        q = np.arange(cols) / cols * TURN
        out = np.cos(q)[None, :, None] * e1[:, None] + np.sin(q)[None, :, None] * e2[:, None]
        # Over the shoulder it lies on the body itself; further down it is simply round.
        lie = np.repeat(limb[:, None], cols, 1)
        for i in np.nonzero(s < 0.55)[0]:
            on = np.array([self.body_tree.ray_cast((centre[i] + o * 0.075).tolist(), (-o).tolist(), 0.075)[3] or 0.0 for o in out[i]])
            on = np.where(on > 0, 0.075 - on, limb[i])
            lie[i] = np.minimum(on, 0.05) + (limb[i] - np.minimum(on, 0.05)) * smooth(s[i], 0.05, 0.55)
        lie = around(lie, 2)
        lie[1:-1] = (lie[:-2] + 2 * lie[1:-1] + lie[2:]) / 4
        r = lie + (room + layer.ease - 0.004)[:, None] - 0.03 * smooth(s, -0.3, start)[:, None]
        q = np.arange(cols) / cols * TURN
        fold = 1 + 0.045 * t[:, None] ** 1.5 * np.sin(6 * q[None] + 2 * s[:, None] + self.seed) + 0.02 * np.sin(3 * q[None] + 9 * s[:, None])
        p = (centre[:, None] + (r * fold)[..., None] * out).reshape(-1, 3)
        faces = [(i * cols + j, (i + 1) * cols + j, (i + 1) * cols + (j + 1) % cols, i * cols + (j + 1) % cols) for i in range(rows - 1) for j in range(cols)]
        if side == "Right":
            faces = [f[::-1] for f in faces]
        length = length * np.clip(layer.sleeve - s, 0, None)
        marks = np.stack([np.tile(q / TURN, rows), np.ones(rows * cols), np.repeat(length, cols)], 1)
        mine[: self.n] |= (self.v[: self.n, 0] * (1 if side == "Left" else -1) > 0.03) & (self.v[: self.n, 2] > 0.72) & (self.v[: self.n, 2] < 0.87)
        weights = self._near(p, mine, 0.02)
        self.put(part, p, faces, weights, self.paint(part, layer, True), marks=marks, neck=np.ones(len(p)))

    def _extras(self, table: np.ndarray, belt: float, half: float, on_belt: np.ndarray) -> None:
        form, extras = self.form, self.look.extras

        def tie(part, ends, radius, mat, over=None):
            a, z = (np.linspace(x, y, 12) for x, y in zip(*ends))
            r = form.at(table, a, z) + 0.0035 if over is None else np.interp(a % TURN, np.arange(len(over)) / len(over) * TURN, over, period=TURN) + 0.0015
            p, f = cord(form.point(a, z, r), radius)
            self.put(part, p, f, self._follow(p), mat, 0)

        if "strap" in extras:  # a strip of leather along the middle of the belt
            a = np.arange(len(on_belt)) / len(on_belt) * TURN
            p, f = cord(form.point(a, np.full(len(a), belt), on_belt - 0.001), 0.0065, closed=True)
            p[:, 2] = belt + (p[:, 2] - belt) * 1.1
            self.put("strap", p, f, self._follow(p), self._plain("strap", "leather", 0.55), 0)
        if "ties" in extras:
            mat = self._plain("ties", "accent")
            for k in (-1, 1):
                tie(f"tie{k}", ((-0.3 * k, belt - half * 1.15), (0.3 * k, belt + half * 1.15)), 0.0035, mat, on_belt)
        if "laces" in extras:
            layer = self.look.layers[-1]
            top = float(neckline(form, layer, np.array([math.pi / 2]))[0])
            low = top - layer.neck
            mat = self._plain("laces", "leather", 0.6)
            for i in range(3):
                z0, z1 = low + 0.012 + 0.014 * i, low + 0.026 + 0.014 * i
                wide = lambda z: math.acos(min(1.0, max(0.0, (top - z) / layer.neck) ** (1 / 6))) + 0.07
                for k in (-1, 1):
                    tie(f"lace{i}{k}", ((-k * wide(z0), z0), (k * wide(z1), z1)), 0.0014, mat)
        if "wristbands" in extras:
            from . import materials

            for side in ("Left", "Right"):
                self.h._plate(f"wristband{side}", (f"{side}ForeArm",), 0.5, 0.9, 0.0035, materials.beaten_metal(f"{self.h.name}-gold", "#c89a3c"), bone=f"{side}ForeArm")

    def _sandals(self, style: str) -> None:
        from . import materials

        leather = materials.principled(f"{self.h.name}-sandal", "#6b4427", 0.62)
        ground = self.v[: self.n, 2].min()
        for k, side in ((1, "Left"), (-1, "Right")):
            foot = np.zeros(len(self.v), bool)
            foot[: self.n] = (self.v[: self.n, 0] * k > 0) & (self.v[: self.n, 2] < ground + 0.045)
            print_ = self.v[foot & (self.v[:, 2] < ground + 0.014)][:, :2]
            edge = hull(print_)
            far = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(np.vstack([edge, edge[:1]]), axis=0), axis=1))])
            at = np.linspace(0, far[-1], 48, endpoint=False)
            edge = np.stack([np.interp(at, far, np.append(edge[:, i], edge[0, i])) for i in range(2)], 1)
            middle = edge.mean(0)
            d = edge - middle
            edge = middle + d * (1 + 0.0022 / np.linalg.norm(d, axis=1, keepdims=True))
            rows = [np.column_stack([edge, np.full(48, ground + z)]) for z in (0.0006, -SOLE)]
            p = np.concatenate([*rows, *rows, [[*middle, ground + 0.0006], [*middle, ground - SOLE]]])
            f = [(192, i, (i + 1) % 48) for i in range(48)] + [(193, 48 + (i + 1) % 48, 48 + i) for i in range(48)] + [(96 + i, 144 + i, 144 + (i + 1) % 48, 96 + (i + 1) % 48) for i in range(48)]
            self.put(f"sole{side}", p, f, self._near(p, foot), leather, 0, smooth_=False)
            bones = (f"{side}Foot", f"{side}ToeBase")
            for i, (lo, hi) in enumerate(((0.36, 0.52), (0.78, 0.95)) if style == "plain" else ((0.3, 0.42), (0.58, 0.7), (0.86, 0.98))):
                self.h._plate(f"strap{side}{i}", bones, lo, hi, 0.0012, leather, bone=f"{side}Foot")
            leg = (f"{side}Leg", f"{side}Foot")
            self.h._plate(f"ankle{side}", leg, 0.05 + SOLE, 0.058 + SOLE, 0.0012, leather)
            if style == "laced":
                self.h._plate(f"shin{side}", leg, 0.112, 0.121, 0.0012, leather)
                self._lace(side, k, 0.056 + SOLE, 0.115, leather)

    def _lace(self, side: str, k: int, low: float, high: float, mat) -> None:
        """Two thongs crossing round the shin."""
        leg = np.zeros(len(self.v), bool)
        leg[: self.n] = (self.v[: self.n, 0] * k > 0) & (self.v[: self.n, 2] > low - 0.02) & (self.v[: self.n, 2] < high + 0.02)
        p = self.v[leg]
        for way in (-1, 1):
            line = []
            for t in np.linspace(0, 1, 40):
                z, a = low + (high - low) * t, way * t * TURN
                near = p[np.abs(p[:, 2] - z) < 0.012]
                c = (near[:, :2].min(0) + near[:, :2].max(0)) / 2
                d = np.array([math.sin(a), -math.cos(a)])
                q = near[:, :2] - c
                on = q @ d / np.linalg.norm(q, axis=1) > 0.9
                line.append([*(c + d * (np.linalg.norm(q[on], axis=1).mean() + 0.0015)), z])
            v, f = cord(np.array(line), 0.0019)
            self.put(f"lace{side}{way}", v, f, self._near(v, leg), mat, 0)

    # -------------------------------------------------------------- headwear

    def _skull(self) -> tuple[float, float]:
        eyes = self.v[14598:14742]
        z = eyes[:, 2].mean() + 0.031
        near = self.v[: self.n][(np.abs(self.v[: self.n, 2] - z) < 0.01)]
        return z, (near[:, 1].min() + near[:, 1].max()) / 2

    def headband(self, color: str) -> None:
        z, mid = self._skull()
        a = np.arange(96) / 96 * TURN
        r = around(np.nan_to_num(np.array([[self._reach(self.head_tree, x, z, mid) for x in a]]), nan=0.055), 3)[0] + 0.0065
        rows = [np.stack([np.sin(a) * (r + o), mid - np.cos(a) * (r + o), np.full(96, z + v * 0.0065)], 1) for v, o in ((1, 0), (0.6, 0.0012), (0, 0.0016), (-0.6, 0.0012), (-1, 0))]
        p = np.concatenate(rows)
        f = [(i * 96 + j, (i + 1) * 96 + j, (i + 1) * 96 + (j + 1) % 96, i * 96 + (j + 1) % 96) for i in range(4) for j in range(96)]
        w = np.zeros((len(p), self.h.weights.shape[1]))
        w[:, self.h.sk.index("Head")] = 1
        self.put("headband", p, f, w, self._plain("headband", color), 0.0015)

    def headscarf(self, color: str) -> None:
        """A cloth over the head, held by a cord round the brow and falling over the shoulders."""
        from . import materials
        from .wear import _shade

        z0, mid0 = self._skull()
        mix = "#%02x%02x%02x" % tuple(round(0.2 * int(color[i : i + 2], 16) + 0.8 * c) for i, c in ((1, 236), (3, 226), (5, 204)))
        cols, over, down = int(120 * self.fine), int(20 * self.fine), int(38 * self.fine)
        u = np.linspace(0, 1, cols + 1)
        rows = []
        for e in np.linspace(math.pi / 2 - 0.02, 0, over):
            line = []
            for a in u * TURN:
                d = np.array([math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)])
                hit = self.head_tree.ray_cast((np.array([0, mid0, z0]) + d * 0.3).tolist(), (-d).tolist(), 0.3)[3]
                line.append([*d, 0.06 if hit is None else 0.3 - hit])
            rows.append(line)
        rows = np.array(rows)
        reach = around(rows[..., 3][:, :-1], 3)
        reach = np.concatenate([reach, reach[:, :1]], 1)
        dome = np.array([0, mid0, z0]) + rows[..., :3] * (reach + 0.0085)[..., None]
        clothes = hang(self.form, self.look.layers[-1], BELT) if self.look else self.form.r + 0.012
        worn = None
        if self.worn:
            from mathutils.bvhtree import BVHTree

            first = np.cumsum([0] + [len(x) for x, _ in self.worn])
            worn = BVHTree.FromPolygons(np.concatenate([x for x, _ in self.worn]).tolist(), [tuple(i + n for i in f) for n, (_, fs) in zip(first, self.worn) for f in fs])
        held, lines = np.linalg.norm(dome[-1][:, :2] - [0, mid0], axis=1), []
        for i in range(1, down + 1):
            t = i / down
            open_ = 1.12 * float(smooth(t, 0.0, 0.16)) - 0.1 * t
            a = open_ + u * (TURN - 2 * open_)
            end = 0.775 + 0.045 * np.abs(np.sin(a)) ** 6 - 0.05 * smooth(-np.cos(a), 0.2, 1.0)
            z = z0 + (end - z0) * t
            m = mid0 + (np.interp(z, self.form.z, self.form.mid) - mid0) * smooth(z, z0 - 0.04, 0.86)
            head = np.array([self._reach(self.head_tree, x, y, q) if y > 0.87 else math.nan for x, y, q in zip(a, z, m)])
            head = np.nan_to_num(head, nan=0.0)
            straight = np.interp(a, u * TURN, held) + 0.016 * t
            body = np.where(z > 0.88, 0, self.form.at(clothes, a, np.minimum(z, 0.89)) + 0.008)
            if worn:
                over_ = np.array([self._reach(worn, x, y - 0.011, q) for x, y, q in zip(a, z, m)])
                body = np.maximum(body, np.nan_to_num(over_, nan=0.0) + 0.013 + 0.012 * np.exp(-(((z - 0.845) / 0.018) ** 2)))
            r = np.maximum(np.maximum(straight, head + 0.006), np.minimum(body, 0.14))
            r = r + 0.0035 * smooth(t, 0.1, 0.6) * np.sin(13 * a + 1.5 * t + self.seed)
            lines.append((a, m, z, r))
        a, m, z, r = (np.array(x) for x in zip(*lines))
        least = r.copy()
        for _ in range(12):  # it lies over the shoulders in one sweep
            r[1:-1] = (r[:-2] + 2 * r[1:-1] + r[2:]) / 4
            r[:, 1:-1] = (r[:, :-2] + 2 * r[:, 1:-1] + r[:, 2:]) / 4
            r = np.maximum(r, least)
        lines = np.stack([np.sin(a) * r, m - np.cos(a) * r, z], -1)
        p = np.concatenate([dome.reshape(-1, 3), lines.reshape(-1, 3)])
        n = cols + 1
        f = [(i * n + j, (i + 1) * n + j, (i + 1) * n + j + 1, i * n + j + 1) for i in range(over + down - 1) for j in range(cols)]
        body = np.arange(len(self.v)) < self.n
        body[: self.n] &= (self.arms < 0.5) & (self.v[: self.n, 2] > 0.7) & (self.v[: self.n, 2] < 0.87)
        w = np.zeros((len(p), self.h.weights.shape[1]))
        w[:, self.h.sk.index("Head")] = 1
        k = smooth(p[:, 2], 0.94, 0.855)
        low = k > 0
        w[low] = w[low] * (1 - k[low, None]) + self._near(p[low], body) * k[low, None]
        self.put("headscarf", p, f, w, materials.cloth(f"{self.h.name}-headscarf", mix, 0.9, folds=0.6), 0.0012)
        ring_ = dome[-1][:-1] + [0, 0, 0.0035]
        out = ring_[:, :2] - [0, mid0]
        ring_[:, :2] += out / np.linalg.norm(out, axis=1, keepdims=True) * 0.0025
        for i, lift in enumerate((0.0, 0.0062)):
            v, g = cord(ring_ + [0, 0, lift], 0.0034, closed=True)
            head = np.zeros((len(v), self.h.weights.shape[1]))
            head[:, self.h.sk.index("Head")] = 1
            self.put(f"scarfcord{i}", v, g, head, self._plain("scarfcord", _shade(color, -20)), 0)


def hidden(h) -> set:
    """The body's points nobody can see under the clothes, left out so they never come through."""
    look, tailor = h.tailor.look, h.tailor
    p, n = tailor.v[: tailor.n], tailor.n
    a = np.arctan2(p[:, 0], -(p[:, 1] - np.interp(p[:, 2], tailor.form.z, tailor.form.mid)))
    out = np.zeros(n, bool)
    trunk = tailor.arms < 0.45
    for layer in look.layers:
        if not layer.open and not layer.panels:
            deep = layer.neck > 0.06
            out |= trunk & (p[:, 2] < neckline(tailor.form, layer, a) - (0.02 if deep else 0.014)) & (p[:, 2] > layer.hem + 0.05)
        if layer.sleeve:
            for side in ("Left", "Right"):
                bones = [h.sk.index(f"{side}{x}") for x in ("Arm", "ForeArm")]
                s, _ = tailor._along(side, p)
                out |= (h.weights[:n][:, bones].sum(1) > 0.3) & (s < layer.sleeve - (0.4 if layer.mouth > 0.02 else 0.18)) & (s > -0.5)
    return set(np.nonzero(out)[0].tolist())
