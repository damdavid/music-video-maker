"""A realistic person: MakeHuman anatomy with photographed skin, fitted clothes and hair, on a skeleton that plays recorded motion.

Built only when the realism pack is installed (see assets.py); figure.py's simple figure stands in otherwise. Faces -Y.
"""

import random
import zlib
from functools import lru_cache

import bpy
import numpy as np
from mathutils import Matrix, Vector

from . import assets, faces, grip, materials, mhdata, wear

from .perform import Performance, Skeleton, local

EYES = ("LeftEye", "RightEye")
# What each outfit is made of: a garment, shoes, and whether its print is replaced by plain cloth.
OUTFITS = {
    "male": {
        "tee": ("male_casualsuit06", "shoes05", True), "hoodie": ("male_casualsuit02", "shoes06", True), "jacket": ("male_casualsuit05", "shoes01", False),
        "coat": ("male_casualsuit05", "shoes04", False), "suit": ("male_elegantsuit01", "shoes03", False), "overalls": ("male_worksuit01", "shoes01", False),
        "dress": ("male_casualsuit03", "shoes04", False), "robe": ("male_casualsuit02", "shoes01", True), "armor": ("male_casualsuit06", "shoes01", True),
    },
    "female": {
        "tee": ("female_casualsuit01", "shoes05", True), "hoodie": ("male_casualsuit02", "shoes06", True), "jacket": ("male_casualsuit05", "shoes01", False),
        "coat": ("male_casualsuit05", "shoes04", False), "suit": ("male_elegantsuit01", "shoes03", False), "overalls": ("male_worksuit01", "shoes01", False),
        "dress": ("female_casualsuit01", "shoes04", True), "robe": ("male_casualsuit02", "shoes01", True), "armor": ("female_casualsuit01", "shoes01", True),
    },
}
HAIR = {
    "male": {"short": ("short02", "short04", "short03", "short01"), "long": ("bob01",), "bun": ("ponytail01",), "hat": ("short04",), "hood": ("short02",)},
    "female": {"short": ("bob01", "bob02", "short03"), "long": ("long01",), "bun": ("ponytail01", "braid01"), "hat": ("bob01",), "hood": ("bob01",)},
}
# The helper surfaces of the base mesh that garments without a file are cut from.
TIGHTS, SKIRT = (15328, 18002), (18002, 18722)
BODY_VERTS = 13380
# Expressions as amounts of facial muscle, from MakeHuman's units.
UNIT_PATH = "expression/units/caucasian/"
BOTH = lambda name, v: {f"{name.replace('*', s)}": v for s in ("left", "right")}
MOODS = {
    "neutral": {"mouth-corner-puller": 0.1, **BOTH("eyebrows-*-inner-up", 0.12)},
    "happy": {"mouth-corner-puller": 0.75, "mouth-part-later": 0.08, **BOTH("eye-*-slit", 0.35), **BOTH("eyebrows-*-up", 0.15)},
    "sad": {"mouth-depression": 0.65, **BOTH("eyebrows-*-inner-up", 0.9), **BOTH("eye-*-slit", 0.25)},
    "surprised": {"mouth-open": 0.3, **BOTH("eyebrows-*-up", 0.85), **BOTH("eye-*-opened-up", 0.8)},
    "calm": {"mouth-corner-puller": 0.18, **BOTH("eye-*-slit", 0.2)},
    "determined": {"mouth-compression": 0.55, **BOTH("eyebrows-*-down", 0.75), **BOTH("eye-*-slit", 0.3)},
}
KEYS = tuple(u for u in assets.UNITS)


def _lum(hex_color: str) -> float:
    r, g, b, _ = materials._rgba(hex_color)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _ages(age: str) -> dict[str, float]:
    return {"young": {"young": 1.0}, "middle": {"young": 0.55, "old": 0.45}, "old": {"old": 0.95, "young": 0.05}}[age]


@lru_cache(maxsize=64)
def _target(name: str) -> np.ndarray:
    base = mhdata.load_base(assets.MPFB)
    return mhdata.read_target(assets.MPFB / "targets" / f"{name}.target.gz", len(base.obj.verts))


@lru_cache(maxsize=32)
def _garment(kind: str, name: str) -> mhdata.Garment:
    return mhdata.read_garment(assets.PEOPLE / kind / name / f"{name}.mhclo")


def shape_body(gender: str, age: str, dark: float, seed: int, face: dict | None = None) -> np.ndarray:
    """The base mesh made into one particular person. `dark` (0..1) blends the face between the data's regional averages.
    `face` is a chosen face shape (see faces.py); what it sets is not varied at random."""
    base = mhdata.load_base(assets.MPFB)
    rng = random.Random(seed)
    v = base.obj.verts.copy()
    heavy = max(-1.0, min(1.0, rng.gauss(0, 0.35)))
    fit = rng.uniform(0.0, 0.5) if gender == "male" else rng.uniform(0.0, 0.25)
    asian = rng.uniform(0.0, 0.35) * (1 - dark)
    for a, w in _ages(age).items():
        for race, r in (("caucasian", (1 - dark) - asian), ("african", dark), ("asian", asian)):
            if r > 0.01:
                v += _target(f"macrodetails/{race}-{gender}-{a}") * w * r
        v += _target(f"macrodetails/universal-{gender}-{a}-averagemuscle-averageweight") * w * (1 - fit - abs(heavy) * 0.6)
        v += _target(f"macrodetails/universal-{gender}-{a}-maxmuscle-averageweight") * w * fit
        v += _target(f"macrodetails/universal-{gender}-{a}-averagemuscle-{'max' if heavy > 0 else 'min'}weight") * w * abs(heavy) * 0.6
    for s in assets.FACE_SHAPES:  # nobody has an average face
        x = max(-0.7, min(0.7, rng.gauss(0, 0.3)))
        if face and s in faces.PAIRS:
            continue
        v += _target(f"{s}-{'incr' if x > 0 else 'decr'}") * abs(x)
    for name, amount in faces.amounts(face or {}).items():
        v += _target(name) * amount
    return v


def relax_hands(v: np.ndarray, base) -> np.ndarray:
    """The base mesh's fingers are spread wide; bring them together so hands look at ease."""
    for side in ("Left", "Right"):
        tip, root = base.order.index(f"{side}HandFinger1"), base.order.index(f"{side}FingerBase")
        w = base.weights[:, tip] + base.weights[:, root]
        ids = np.nonzero(w > 0.05)[0]
        start = base.joint(base.bones[f"{side}FingerBase"]["head"], v)
        along = base.joint(base.bones[f"{side}HandFinger1"]["tail"], v) - start
        length = np.linalg.norm(along)
        along /= length
        rel = v[ids] - start
        flat = rel - (rel @ along)[:, None] * along
        across = np.linalg.svd(flat - flat.mean(0), full_matrices=False)[2][0]
        far = np.clip(rel @ along / length, 0, 1.2) * np.minimum(w[ids], 1)
        side_by = (rel - rel.mean(0)) @ across
        v[ids] -= (side_by * 0.34 * far)[:, None] * across
    return v


class Human:
    """The same handles as figure.Figure for what is worn and carried, with motion coming from a Performance."""

    def __init__(self, name: str, colors: dict, hair: str, outfit: str, gender: str, height: float, hat: str | None = None, accessories=(), age: str = "young", seed: int | None = None, detail: int = 1, face: dict | None = None, seated: bool = False):
        self.name, self.h, self.gender, self.outfit = name, height, gender, outfit
        self.hat = hat
        self.seated = seated  # for the whole scene: long skirts then lie over the knees
        self.real = True  # wearables pick cloth and closer-fitting parts for a lifelike figure
        skirted = outfit in ("robe", "armor") or (outfit == "dress" and gender == "female")
        self.detail = detail  # 0 for background people: no expressions, no smoothing
        base = mhdata.load_base(assets.MPFB)
        seed = zlib.crc32(name.encode()) if seed is None else seed
        rng = random.Random(seed)
        tone = _lum(colors["body"])
        dark = max(0.0, min(1.0, (0.36 - tone) / 0.22))
        v = relax_hands(shape_body(gender, age, dark, seed, face), base)
        floor, top = v[:BODY_VERTS, 2].min(), v[:BODY_VERTS, 2].max()
        self.scale = height / (top - floor)
        garment, shoes, plain = OUTFITS[gender][outfit]
        shoe = _garment("clothes", shoes)
        sole = shoe.fit(v)[:, 2].min()  # they stand on their shoes
        self.place = lambda p: (p - np.array([0.0, 0.0, sole])) * self.scale
        self.verts = v
        self._skeleton(base)
        self._armature()
        self.root = self.arm
        self.weights = np.concatenate([base.weights, np.zeros((len(base.weights), 2))], 1)
        self._arm_bones = [n for n, name in enumerate(base.order) if any(k in name for k in ("Hand", "Arm", "Thumb", "Finger"))]
        for i, (lo, hi) in enumerate(((14598, 14670), (14670, 14742))):
            self.weights[lo:hi] = 0
            self.weights[lo:hi, len(base.order) + i] = 1

        units = {u: _target(UNIT_PATH + u) for u in KEYS} if detail else {}
        self.meshes: list = []
        clothes = _garment("clothes", garment) if garment else None
        hidden = set(shoe.hides) | (set(clothes.hides) if clothes else set())
        if skirted:  # a top from the garment, a skirt cut from the body's own; bare legs show below it
            z = self.place(v)[:, 2] / height
            hidden = {i for i in hidden if z[i] > 0.5 or i in set(shoe.hides.tolist())} | {int(i) for i in np.nonzero((z[:BODY_VERTS] > {"robe": 0.13, "armor": 0.385}.get(outfit, 0.31)) & (z[:BODY_VERTS] < 0.56))[0] if self.weights[i, self._arm_bones].sum() < 0.3}
        skin = self._skin(gender, age, dark, colors["body"], rng)
        self._mesh("body", base.obj, v, self.weights, skin, units, keep=lambda f, g: g == "body" and not all(i in hidden for i in f))
        eye = self._eye(rng, dark)
        self._fitted("eyes", _garment("eyes", "low-poly"), eye, {})
        hair_rgb = colors["hair"]
        if detail:
            self._fitted("lashes", _garment("eyelashes", "eyelashes02" if gender == "female" else "eyelashes01"), self._cutout("lashes", assets.PEOPLE / f"eyelashes/{'eyelashes02/eyelashes02' if gender == 'female' else 'eyelashes01/eyelashes01'}.png", "#0c0908", 1.0), units)
            brow = rng.choice(("eyebrow001", "eyebrow004", "eyebrow007") if gender == "male" else ("eyebrow002", "eyebrow010", "eyebrow011"))
            self._fitted("brows", _garment("eyebrows", brow), self._cutout("brows", assets.PEOPLE / f"eyebrows/{brow}/{brow}.png", hair_rgb, 1.0), units)
            self._fitted("teeth", _garment("teeth", "teeth_base"), self._photo("teeth", assets.PEOPLE / "teeth/teeth_base/teeth.png", 0.25), units)
        self._hair(hair, hair_rgb, rng, hat)
        if clothes:
            self._clothes(garment, clothes, colors, plain, outfit)
        self._cut_garment(outfit, colors)
        self._fitted("shoes", shoe, self._shoe_mat(shoes, colors), {})

        self._handles()
        if outfit == "armor":
            self._armor(colors)
        if hat in ("cowboy", "sun_hat"):
            folder = assets.PEOPLE / "clothes" / "fedora01"
            self._fitted("hat", _garment("clothes", "fedora01"), materials.garment(f"{self.name}-hat", {"color": next(folder.glob("*diffuse*"))}, colors["accent"], None), {})
        elif hat:
            wear.add_hat(self, hat, colors)
        self.head = self.face
        wear.add_accessories(self, list(accessories or ()), colors)
        self.held: dict[str, wear.Held] = {}
        self.grasp: dict[str, tuple] = {}  # item -> how it is held, the resting hand, the middle of the grip and the item's axes there
        self._holding = "?"

    def gender_scale(self) -> float:
        return 1.0

    # ------------------------------------------------------------------ skeleton

    def _skeleton(self, base) -> None:
        names = list(base.order) + list(EYES)
        heads, tails = [], []
        for n in base.order:
            b = base.bones[n]
            heads.append(base.joint(b["head"], self.verts))
            tails.append(base.joint(b["tail"], self.verts))
        for cube in ("joint-l-eye", "joint-r-eye"):
            c = self.verts[base.joints[cube]].mean(0)
            heads.append(c)
            tails.append(c + np.array([0.0, -0.2, 0.0]))
        parents = [base.order.index(base.bones[n]["parent"]) if base.bones[n]["parent"] else -1 for n in base.order] + [base.order.index("Head")] * 2
        self.sk = Skeleton(names, parents, self.place(np.array(heads)), self.place(np.array(tails)))

    def _armature(self) -> None:
        sk = self.sk
        data = bpy.data.armatures.new(f"{self.name}-rig")
        self.arm = bpy.data.objects.new(f"{self.name}-rig", data)
        bpy.context.scene.collection.objects.link(self.arm)
        bpy.context.view_layer.objects.active = self.arm
        bpy.ops.object.mode_set(mode="EDIT")
        for n, p, h, t in zip(sk.names, sk.parents, sk.head, sk.tail):
            b = data.edit_bones.new(n)
            b.head, b.tail = Vector(h), Vector(t)
            if p >= 0:
                b.parent = data.edit_bones[sk.names[p]]
        bpy.ops.object.mode_set(mode="OBJECT")
        self.rest = np.array([data.bones[n].matrix_local.to_3x3() for n in sk.names])
        for pb in self.arm.pose.bones:
            pb.rotation_mode = "QUATERNION"

    # ------------------------------------------------------------------ meshes

    def _mesh(self, part: str, obj: mhdata.Obj, verts: np.ndarray, weights: np.ndarray, mats, units: dict, keep=None, face_mat=None, smooth: bool = True):
        faces = [i for i, (f, g) in enumerate(zip(obj.faces, obj.groups)) if keep is None or keep(f, g)]
        used = np.array(sorted({v for i in faces for v in obj.faces[i]}))
        if part == "body":
            self.body_verts = used
        remap = np.full(len(verts), -1)
        remap[used] = np.arange(len(used))
        mesh = bpy.data.meshes.new(f"{self.name}-{part}")
        at = self.place(verts[used])
        mesh.from_pydata(at.tolist(), [], [[int(remap[v]) for v in obj.faces[i]] for i in faces])
        uv = mesh.uv_layers.new(name="uv")
        uv.data.foreach_set("uv", np.concatenate([obj.uvs[list(obj.face_uvs[i])] for i in faces]).astype(np.float32).ravel())
        mesh.polygons.foreach_set("use_smooth", np.ones(len(faces), dtype=bool))
        for m in mats if isinstance(mats, (list, tuple)) else [mats]:
            mesh.materials.append(m)
        if face_mat is not None:
            mesh.polygons.foreach_set("material_index", np.array([face_mat[i] for i in faces], dtype=np.int32))
        mesh.update()
        o = bpy.data.objects.new(f"{self.name}-{part}", mesh)
        bpy.context.scene.collection.objects.link(o)
        w = weights[used]
        for b, n in enumerate(self.sk.names):
            idx = np.nonzero(w[:, b] > 0.01)[0]
            if len(idx):
                group = o.vertex_groups.new(name=n)
                # Vertices sharing a weight go in together, which is most of them.
                vals = np.round(w[idx, b], 2)
                for val in np.unique(vals):
                    group.add(idx[vals == val].tolist(), float(val), "REPLACE")
        moved = {u: d[used] * self.scale for u, d in units.items() if np.abs(d[used]).max() > 0.002}
        if moved:
            o.shape_key_add(name="Basis")
            for u, d in moved.items():
                key = o.shape_key_add(name=u)
                key.data.foreach_set("co", (at + d).astype(np.float32).ravel())
                key.value = 0.0
        o.parent = self.arm
        o.modifiers.new("rig", "ARMATURE").object = self.arm
        if smooth and self.detail:
            sub = o.modifiers.new("smooth", "SUBSURF")
            sub.levels, sub.render_levels = 0, 1
        self.meshes.append(o)
        return o

    def _fitted(self, part: str, g: mhdata.Garment, mats, units: dict, **kw):
        return self._mesh(part, g.obj, g.fit(self.verts), g.follow(self.weights), mats, {u: g.follow(d) for u, d in units.items()}, **kw)

    def _cut_garment(self, outfit: str, colors: dict) -> None:
        """The skirts of dresses, robes and long coats, cut from the body's helper surface and eased off the skin."""
        if outfit not in ("dress", "robe", "coat", "armor") or (outfit == "dress" and self.gender == "male"):
            return
        base = mhdata.load_base(assets.MPFB)
        long = outfit == "robe"
        cloth = materials.cloth(f"{self.name}-{outfit}", colors["top"], 0.85)  # a soldier's tunic, under the strips
        v = self.verts.copy()
        ids = sorted({i for f, g in zip(base.obj.faces, base.obj.groups) if g == "helper-skirt" for i in f})
        # Ease the cloth outward along the surface so it hangs rather than clings.
        normal = np.zeros_like(v)
        for f, g in zip(base.obj.faces, base.obj.groups):
            if g == "helper-skirt":
                n = np.cross(v[f[1]] - v[f[0]], v[f[2]] - v[f[0]])
                for i in f:
                    normal[i] += n
        normal[ids] /= np.maximum(np.linalg.norm(normal[ids], axis=1, keepdims=True), 1e-9)
        ease = {"dress": 0.05, "robe": 0.12, "coat": 0.22, "armor": 0.1}[outfit]
        v[ids] += normal[ids] * ease
        z = lambda f: self.place(v[list(f)])[:, 2].mean() / self.h
        hem = {"dress": 0.27, "robe": 0.06, "coat": 0.33, "armor": 0.37}[outfit]
        edge = np.arange(*SKIRT)
        low = self.place(v[edge])[:, 2]
        v[edge, 2] += np.maximum(hem * self.h - low, 0) / self.scale  # a straight hem
        def keep(f, g):
            if g == "helper-skirt":
                return z(f) > hem + 0.001 and not (outfit == "coat" and np.abs(v[list(f), 0]).mean() < 0.35 and v[list(f), 1].mean() < 0)
            return False

        weights = self.weights.copy()
        weights[edge] = self._skirt_weights(v[edge])
        o = self._mesh(outfit, base.obj, v, weights, cloth, {}, keep=keep)
        thick = o.modifiers.new("thick", "SOLIDIFY")
        thick.thickness, thick.offset = 0.004, 1.0
        if long:
            sash = materials.cloth(f"{self.name}-sash", colors["accent"], 0.8)
            wear_z = 0.075
            self._sash = (sash, wear_z)
        if outfit == "armor":
            self._strips(v[edge][low >= hem * self.h], hem, colors["bottom"])

    def _skirt_weights(self, v: np.ndarray) -> np.ndarray:
        """A skirt follows the hips more the higher it is, and both legs near the hem, so a stride opens it without tearing it."""
        sk = self.sk
        down = np.clip((0.53 - self.place(v)[:, 2] / self.h) / 0.14, 0, 1)
        side = np.clip(0.5 + v[:, 0] / 1.1, 0, 1)
        side = side * side * (3 - 2 * side)
        w = np.zeros((len(v), self.weights.shape[1]))
        w[:, sk.index("Hips")] = 1 - down
        shin = np.clip((0.33 - self.place(v)[:, 2] / self.h) / 0.1, 0, 1) if self.seated else 0.0 * down
        for bone, k in (("Left", side), ("Right", 1 - side)):
            w[:, sk.index(f"{bone}UpLeg")], w[:, sk.index(f"{bone}Leg")] = down * k * (1 - shin), down * k * shin
        return w

    # ------------------------------------------------------------------ armour

    def _made(self, part: str, points: np.ndarray, faces: list, weights: np.ndarray, mat, thick: float, smooth: bool = True):
        """A piece of our own making, moving with the body. Points are in the base mesh's own units."""
        obj = mhdata.Obj(points, np.zeros((1, 2)), faces, [(0,) * len(f) for f in faces], ["made"] * len(faces))
        o = self._mesh(part, obj, points, weights, mat, {}, smooth=smooth)
        solid = o.modifiers.new("thick", "SOLIDIFY")
        solid.thickness, solid.offset = thick * self.h, 1.0
        return o

    def _strips(self, skirt: np.ndarray, hem: float, color: str) -> None:
        """The leather strips over a soldier's tunic: two overlapping rows lying on the skirt's own shape."""
        unit = self.h / self.scale  # one height, in the base mesh's units
        z = self.place(skirt)[:, 2] / self.h
        middle = np.array([0.0, (skirt[:, 1].max() + skirt[:, 1].min()) / 2])
        turn = np.linspace(-np.pi, np.pi, 145)
        levels = np.linspace(0.58, hem + 0.02, 8)
        rings = []
        for at in levels:
            near = skirt[np.abs(z - at) < 0.022][:, :2] - middle
            order = np.argsort(np.arctan2(near[:, 1], near[:, 0]))
            a, d = np.arctan2(near[order, 1], near[order, 0]), np.linalg.norm(near[order], axis=1)
            rings.append(np.interp(turn, a, d, period=2 * np.pi))
        # Never narrower lower down, so the strips hang instead of tucking in.
        rings = np.maximum.accumulate(np.array(rings), 0)
        lift = lambda at: at * unit + skirt[0, 2] - z[0] * unit
        for row, (count, out, end) in enumerate(((18, 0.004, 0.0), (18, 0.0085, 0.028))):
            points, faces, centres = [], [], []
            for k in range(count):
                mid = -np.pi + 2 * np.pi * (k + 0.5 * row) / count
                half = 0.86 * np.pi / count
                first = len(points)
                for i, at in enumerate(levels):
                    low = at if i < len(levels) - 1 else at + 0.004
                    for u in (-1.0, 0.0, 1.0):
                        a = mid + u * half * (0.8 if i == len(levels) - 1 else 1.0)
                        d = np.interp((a + np.pi) % (2 * np.pi) - np.pi, turn, rings[i]) + out * unit
                        drop = end * i / (len(levels) - 1) + (0.0 if u or i < len(levels) - 1 else -0.004)
                        points.append([middle[0] + d * np.cos(a), middle[1] + d * np.sin(a), lift(low + drop)])
                        centres.append(np.cos(mid) * np.interp(mid % (2 * np.pi) - (2 * np.pi if mid % (2 * np.pi) > np.pi else 0), turn, rings[i]))
                for i in range(len(levels) - 1):
                    for u in range(2):
                        p = first + 3 * i + u
                        faces.append((p, p + 3, p + 4, p + 1))
            points = np.array(points)
            # Each strip moves as one piece from side to side.
            follow = points.copy()
            follow[:, 0] = centres
            mat = materials.principled(f"{self.name}-strips{row}", wear._shade(color, -8 * row), 0.6)
            self._made(f"strips{row}", points, faces, self._skirt_weights(follow), mat, 0.0022, smooth=False)

    def _plate(self, part: str, bones: tuple, lo: float, hi: float, out: float, mat, front: bool = False, bone: str | None = None) -> None:
        """A plate shaped to the body: its own surface between two heights (or two places along a bone), lifted off the skin."""
        base = mhdata.load_base(assets.MPFB)
        v = self.verts[:BODY_VERTS].copy()
        near = self.weights[:BODY_VERTS][:, [self.sk.index(b) for b in bones]].sum(1) > 0.5
        if bone:
            i = self.sk.index(bone)
            start, axis = self.sk.head[i], self.sk.tail[i] - self.sk.head[i]
            length = np.linalg.norm(axis)
            axis = axis / length
            along = (self.place(v) - start) @ axis / length
            step = axis * length / self.scale
        else:
            along, step = self.place(v)[:, 2] / self.h, np.array([0.0, 0.0, self.h / self.scale])
        normal = np.zeros_like(v)
        faces = []
        for f, g in zip(base.obj.faces, base.obj.groups):
            if g != "body" or not near[list(f)].all():
                continue
            n = np.cross(v[f[1]] - v[f[0]], v[f[2]] - v[f[0]])
            normal[list(f)] += n
            if lo - 0.01 < along[list(f)].mean() < hi + 0.01 and not (front and n[1] / max(np.linalg.norm(n), 1e-9) > 0.55):
                faces.append(tuple(f))
        normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-9)
        v += (np.clip(along, lo, hi) - along)[:, None] * step  # straight edges
        v += normal * out * self.h / self.scale
        self._made(part, v, faces, self.weights[:BODY_VERTS], mat, 0.003)

    def _armor(self, colors: dict) -> None:
        metal = materials.beaten_metal(f"{self.name}-plates", colors["accent"])
        leather = materials.principled(f"{self.name}-belt", wear._shade(colors["bottom"], -12), 0.55)
        self._plate("belt", ("Hips", "LowerBack", "Spine", "LHipJoint", "RHipJoint"), 0.565, 0.597, 0.0165, leather)
        for side in ("Left", "Right"):
            self._plate(f"greave{side}", (f"{side}Leg",), 0.075, 0.262, 0.004, metal, front=True)
            self._plate(f"bracer{side}", (f"{side}ForeArm",), 0.3, 0.9, 0.004, metal, bone=f"{side}ForeArm")

    # ------------------------------------------------------------------ surfaces

    def _photo(self, part: str, path, rough: float, tint=None):
        return materials.photo(f"{self.name}-{part}", {"color": path}, rough, tint=tint)

    def _skin(self, gender: str, age: str, dark: float, color: str, rng):
        race = "african" if dark > 0.55 else "caucasian"
        years = {"young": "young", "middle": "middleage", "old": "old"}[age]
        folder = assets.PEOPLE / "skins" / f"{years}_{race}_{gender}"
        path = next(folder.glob("*.png"))
        return materials.skin(f"{self.name}-skin", path, color, freckle=rng.uniform(0.0, 1.0))

    def _eye(self, rng, dark: float):
        kind = "brown" if dark > 0.35 else rng.choice(("brown", "brownlight", "green", "blue", "grey", "bluegreen"))
        return materials.eye(f"{self.name}-eye", assets.PEOPLE / f"eyes/materials/{kind}_eye.png")

    def _cutout(self, part: str, path, color: str, amount: float):
        return materials.cutout(f"{self.name}-{part}", path, color, amount)

    def _hair(self, hair: str, color: str, rng, hat) -> None:
        if hair == "none":
            return
        styles = HAIR[self.gender][hair]
        # A hat needs flat hair under it.
        style = ("short04" if self.gender == "male" or hat in ("helmet",) else "bob01") if hat and hair != "long" else rng.choice(styles)
        g = _garment("hair", style)
        png = next((assets.PEOPLE / "hair" / style).glob("*_diffuse.png"))
        self._fitted("hair", g, materials.hair_cards(f"{self.name}-hair", png, color), {})

    def _clothes(self, name: str, g: mhdata.Garment, colors: dict, plain: bool, outfit: str) -> None:
        """Tops and trousers are separate pieces of one mesh, so each piece takes the colour of the half of the body it is on."""
        n = len(g.obj.verts)
        root = list(range(n))

        def find(i):
            while root[i] != i:
                root[i] = root[root[i]]
                i = root[i]
            return i

        for f in g.obj.faces:
            for i in f[1:]:
                root[find(i)] = find(f[0])
        at = self.place(g.fit(self.verts))
        pieces: dict[int, list[int]] = {}
        for i in range(n):
            pieces.setdefault(find(i), []).append(i)
        kind, tops = {}, []
        for r, ids in pieces.items():
            z = at[ids, 2]
            low = z.min() < 0.3 * self.h
            kind[r] = 1 if low and z.max() < 0.75 * self.h else 0
            if kind[r] == 0:
                tops.append((len(ids), r))
        # Under an open jacket, the smaller piece is the shirt.
        for size, r in sorted(tops, reverse=True)[1:]:
            if size > 60:
                kind[r] = 2
        fm = [kind[find(f[0])] for f in g.obj.faces]
        folder = assets.PEOPLE / "clothes" / name
        maps = {"color": folder / f"{name}_diffuse.png", "normal": folder / f"{name}_normal.png", "ao": folder / f"{name}_ao.png"}
        maps = {k: p for k, p in maps.items() if p.exists()}
        mats = []
        for slot, color in ((0, colors["top"]), (1, colors["bottom"]), (2, "#d9d5cc")):
            faces = [i for i, k in enumerate(fm) if k == slot]
            uvs = g.obj.uvs[[g.obj.face_uvs[i][0] for i in faces]] if faces else None
            mats.append(materials.garment(f"{self.name}-cloth{slot}", maps, color, uvs, plain=plain and slot != 1, amount=0.0 if outfit in ("suit",) and slot == 2 else 1.0))
        if outfit == "armor":  # a cuirass shaped to the chest
            mats[0] = materials.beaten_metal(f"{self.name}-cuirass", colors["accent"])
        keep = None
        if outfit in ("robe", "armor") or (outfit == "dress" and self.gender == "female"):
            if outfit == "armor":  # the tunic's sleeves come out from under the breastplate
                arms = g.follow(self.weights)[:, [self.sk.index(n) for n in ("LeftArm", "RightArm")]].sum(1)
                mats[2] = materials.cloth(f"{self.name}-sleeves", colors["top"], 0.85)
                fm = [2 if k == 0 and arms[list(f)].mean() > 0.5 else k for f, k in zip(g.obj.faces, fm)]
            else:
                mats[0] = materials.cloth(f"{self.name}-bodice", colors["top"], 0.85)
            keep = {f: k != 1 for f, k in zip(g.obj.faces, fm)}
        self._fitted("clothes", g, mats, {}, face_mat=fm, **({"keep": lambda f, _: keep[f]} if keep else {}))

    def _shoe_mat(self, shoes: str, colors: dict):
        folder = assets.PEOPLE / "clothes" / shoes
        if self.outfit == "armor":  # the shoe and its sock in one leather: a soldier's boot
            return materials.principled(f"{self.name}-shoes", wear._shade("#4a3021", 0), 0.6)
        maps = {"color": folder / f"{shoes}_diffuse.png", "normal": folder / f"{shoes}_normal.png"}
        return materials.photo(f"{self.name}-shoes", {k: p for k, p in maps.items() if p.exists()}, 0.5)

    # ------------------------------------------------------------------ handles for hats, bags and props

    def _pin(self, name: str, bone: str, at, scale=(1.0, 1.0, 1.0)):
        """An empty fixed to a bone, standing upright at `at` when the person is at rest."""
        o = bpy.data.objects.new(f"{self.name}-{name}", None)
        o.empty_display_size = 0.02
        bpy.context.scene.collection.objects.link(o)
        o.parent, o.parent_type, o.parent_bone = self.arm, "BONE", bone
        b = self.arm.data.bones[bone]
        parent = b.matrix_local @ Matrix.Translation((0.0, b.length, 0.0))
        o.matrix_parent_inverse = parent.inverted()
        o.location = Vector(at)
        o.scale = scale
        return o

    def _handles(self) -> None:
        """Hats, bags and armour are sized for figure.py's proportions; these empties stand where its joints would be."""
        sk, H = self.sk, self.h
        skull = self.place(self.verts[:BODY_VERTS])
        eyes = self.place(self.verts[14598:14742])
        eye_z, eye_y, top = eyes[:, 2].mean(), eyes[:, 1].min(), skull[:, 2].max()
        upper = skull[skull[:, 2] > eye_z + 0.02 * H]
        mid = (upper[:, 1].max() + upper[:, 1].min()) / 2
        # Hats: the band goes round the forehead and the crown over the top. Glasses: over the eyes.
        tall = (top - eye_z - 0.032 * H) / (0.039 * H)
        self.head = self._pin("headpin", "Head", (0.0, mid - 0.002 * H, top + 0.004 * H - 0.145 * H * tall), (1.04, (upper[:, 1].max() - upper[:, 1].min()) / 2 / (0.0625 * H), tall))
        self.face = self._pin("facepin", "Head", (0.0, eye_y - 0.009 * H + 0.0555 * H, eye_z - 0.098 * H), (1.0, 1.0, 1.0))
        # How wide this head is where glasses and headphones sit: at the pupils, the temples and the ears.
        level = skull[np.abs(skull[:, 2] - eye_z) < 0.012 * H]
        temple = level[(level[:, 1] > eye_y) & (level[:, 1] < eye_y + 0.02 * H)]
        self.head_fit = (np.abs(eyes[:, 0]).mean() / H, np.abs(temple[:, 0]).max() / H, np.abs(level[:, 0]).max() / H)
        chest = sk.head[sk.index("LeftArm")]
        self.spine = self._pin("spinepin", "Spine1", (0.0, chest[1] - 0.01 * H, chest[2] - 0.27 * H))
        self.spine_rest = (0.0, chest[1] - 0.01 * H, chest[2] - 0.27 * H)
        self.pelvis = self._pin("pelvispin", "Hips", (0.0, sk.head[0][1], chest[2] - 0.27 * H))
        self.elbow, self.wrist, self.knee = {}, {}, {}
        for side, long in (("L", "Left"), ("R", "Right")):
            self.wrist[side] = bpy.data.objects.new(f"{self.name}-wrist{side}", None)
            bpy.context.scene.collection.objects.link(self.wrist[side])
            self.wrist[side].parent = self.arm
            for store, bone in ((self.elbow, f"{long}ForeArm"), (self.knee, f"{long}Leg")):
                pin = self._pin(f"{bone}pin", bone, sk.head[sk.index(bone)])
                d = Vector(sk.dir(bone))
                pin.rotation_mode = "QUATERNION"
                pin.rotation_quaternion = (-d).to_track_quat("Z", "Y")
                store[side] = pin
        if getattr(self, "_sash", None):
            mat, z = self._sash
            wear.torus(f"{self.name}-sash", self.spine, (0, 0.004 * H, z * H), 0.092 * H, 0.012 * H, mat).scale.y *= 0.78

    # ------------------------------------------------------------------ motion

    def add_held(self, kind: str, colors: dict) -> None:
        if kind not in self.held:
            h = self.held[kind] = wear.Held(self, kind, colors)
            if h.grip is not None:
                h.grip.parent, h.grip.location, h.grip.rotation_mode = self.arm, (0.0, 0.0, 0.0), "QUATERNION"
                self._close_hand(kind)

    def _close_hand(self, kind: str) -> None:
        """Works out how the right hand closes on an item and keeps that as a shape of the body, switched on while it is held."""
        base, hold = mhdata.load_base(assets.MPFB), grip.HOLDS[kind]
        at = self.place(self.verts)
        fingers = [np.array([at[base.joints[f"joint-r-finger-{f}-{j}"]].mean(0) for j in range(1, 5)]) for f in range(1, 6)]
        w = lambda *names: base.weights[:, [base.order.index(n) for n in names]].sum(1)
        thumb = w("RThumb") > 0.5
        hand = grip.read_hand(at, self.sk.head[self.sk.index("RightHand")], fingers, (w("RightHand", "RightFingerBase", "RightHandFinger1", "RThumb") > 0.5) & ~thumb, thumb)
        shape, middle, axes = grip.close(at, hand, hold, self.h)
        self.grasp[kind] = (hold, hand, middle, axes)
        body = self.meshes[0]
        if not body.data.shape_keys:
            body.shape_key_add(name="Basis")
        body.shape_key_add(name=f"hold-{kind}").data.foreach_set("co", shape[self.body_verts].astype(np.float32).ravel())

    def hold(self, frame: int, kind: str | None) -> None:
        if kind == self._holding:
            return
        before, self._holding = self._holding, kind
        for k in self.grasp:
            closed = self.meshes[0].data.shape_keys.key_blocks[f"hold-{k}"]
            if before != "?":  # closes as the item appears, not slowly from the last change
                closed.value = float(k == before)
                closed.keyframe_insert("value", frame=frame - 1)
            closed.value = float(k == kind)
            closed.keyframe_insert("value", frame=frame)
        for k, h in self.held.items():
            h.show(frame, k == kind)

    def animate(self, f0: int, p: Performance, eyes: np.ndarray, face: dict[str, np.ndarray], place: np.ndarray, yaw: np.ndarray) -> None:
        """Keys a whole scene at once: the performance, where the eyes look, the face, and where the person stands and faces."""
        sk = self.sk
        F, n = len(p.turn), len(sk.names) - 2
        rel = local(p, sk)[:, :n]
        frames = np.arange(f0, f0 + F, dtype=np.float32)
        basis = np.swapaxes(self.rest[:n], -1, -2) @ rel @ self.rest[:n]
        curves = _Curves(self.arm)
        for b in range(n):
            curves.set(f'pose.bones["{sk.names[b]}"].rotation_quaternion', _quats(basis[:, b]), frames, sk.names[b])
        hips = p.hips - sk.head[0]
        curves.set('pose.bones["Hips"].location', hips @ self.rest[0], frames, "Hips")
        from .perform import about, turn_z

        look = turn_z(eyes[:, 0]) @ about(np.broadcast_to(np.array([1.0, 0, 0]), (F, 3)), -eyes[:, 1])
        for i, e in enumerate(EYES):
            r = self.rest[n + i]
            curves.set(f'pose.bones["{e}"].rotation_quaternion', _quats(r.T @ look @ r), frames, e)
        curves.set("location", place, frames)
        curves.set("rotation_euler", np.stack([np.zeros(F), np.zeros(F), yaw], 1), frames)
        for kind, (hold, hand, middle, axes) in self.grasp.items():
            i = sk.index("RightHand")
            turn = p.turn[:, i]
            place_in = p.joints(sk)[:, i] + turn @ (middle - sk.head[i])
            facing = turn @ axes
            if hold.hangs:  # upright, with its handle lying in the hand
                x = facing[:, :, 2] * [1, 1, 0]
                x /= np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-6)
                z = np.broadcast_to(np.array([0.0, 0.0, 1.0]), x.shape)
                facing = np.stack([x, np.cross(z, x), z], 2)
            item = _Curves(self.held[kind].grip)
            item.set("location", place_in, frames)
            item.set("rotation_quaternion", _quats(facing), frames)
        for o in self.meshes:
            keys = o.data.shape_keys
            if keys:
                kc = _Curves(keys)
                for block in keys.key_blocks[1:]:
                    if block.name in face:
                        kc.set(f'key_blocks["{block.name}"].value', face[block.name][:, None], frames, scalar=True)


def expression(mood: np.ndarray, names: list[str], strength: np.ndarray, blink: np.ndarray, sing: np.ndarray, wide: np.ndarray) -> dict[str, np.ndarray]:
    """Facial muscle amounts per frame. `mood` is (F, moods) with how much of each named mood shows."""
    out = {u: np.zeros(len(blink)) for u in KEYS}
    for m, name in enumerate(names):
        for unit, amount in MOODS.get(name, {}).items():
            out[unit] += mood[:, m] * amount * strength
    # Singing opens the jaw, rounds or spreads the lips, and wins over a mood's closed mouth.
    out["mouth-open"] = np.maximum(out["mouth-open"], 0.55 * sing)
    out["mouth-compression"] *= 1 - np.minimum(sing * 1.5, 1)
    out["mouth-pursing"] += 0.4 * sing * np.clip(-wide, 0, 1)
    out["mouth-retraction"] += 0.35 * sing * np.clip(wide, 0, 1)
    for s in ("left", "right"):
        out[f"eye-{s}-closure"] = np.maximum(out[f"eye-{s}-closure"], 1 - blink)
        out[f"eye-{s}-slit"] *= blink
    return {k: np.clip(x, 0, 1) for k, x in out.items()}


def _quats(m: np.ndarray) -> np.ndarray:
    """Rotation matrices to quaternions that never flip sign from one frame to the next."""
    q = np.array([Matrix(r).to_quaternion() for r in m])
    flip = np.cumprod(np.where(np.sum(q[1:] * q[:-1], 1) < 0, -1, 1))
    q[1:] *= flip[:, None]
    return q


class _Curves:
    """Writes whole animation curves at once; keying frame by frame takes minutes for a song."""

    def __init__(self, target):
        self.target = target
        anim = target.animation_data_create()
        if anim.action is None:
            anim.action = bpy.data.actions.new(f"{target.name}-motion")
        self.action = anim.action

    def set(self, path: str, values: np.ndarray, frames: np.ndarray, group: str = "", scalar: bool = False) -> None:
        for i in range(values.shape[1]):
            fc = self.action.fcurve_ensure_for_datablock(self.target, path, index=0 if scalar else i, group_name=group)
            fc.keyframe_points.clear()
            fc.keyframe_points.add(len(frames))
            co = np.empty(len(frames) * 2, dtype=np.float32)
            co[0::2], co[1::2] = frames, values[:, i]
            fc.keyframe_points.foreach_set("co", co)
            fc.keyframe_points.foreach_set("interpolation", np.ones(len(frames), dtype=np.uint8))
            fc.update()


