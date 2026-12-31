"""A realistic person: MakeHuman anatomy with photographed skin, fitted clothes and hair, on a skeleton that plays recorded motion.

Built only when the realism pack is installed (see assets.py); figure.py's simple figure stands in otherwise. Faces -Y.
"""

import dataclasses
import random
import zlib
from functools import lru_cache

import bpy
import numpy as np
from mathutils import Matrix, Vector

from . import anatomy, assets, faces, flesh, grip, headwear, materials, mhdata, robes, strands, wear

from .perform import Performance, Skeleton, local

EYES = ("LeftEye", "RightEye")
# What each outfit is made of: a garment, shoes, and whether its print is replaced by plain cloth.
OUTFITS = {
    "male": {
        "tee": ("male_casualsuit06", "shoes05", True), "hoodie": ("male_casualsuit02", "shoes06", True), "jacket": ("male_casualsuit05", "shoes01", False),
        "coat": ("male_casualsuit05", "shoes04", False), "suit": ("male_elegantsuit01", "shoes03", False), "overalls": ("male_worksuit01", "shoes01", False),
        "dress": ("male_casualsuit03", "shoes04", False), "robe": ("male_casualsuit02", "shoes01", True), "armor": ("male_casualsuit06", "shoes01", True),
        "shirt": ("male_casualsuit03", "shoes04", True), "skirt": ("male_casualsuit03", "shoes04", True), "sporty": ("male_casualsuit04", "shoes05", True),
    },
    "female": {
        "tee": ("female_casualsuit01", "shoes05", True), "hoodie": ("male_casualsuit02", "shoes06", True), "jacket": ("male_casualsuit05", "shoes01", False),
        "coat": ("male_casualsuit05", "shoes04", False), "suit": ("male_elegantsuit01", "shoes03", False), "overalls": ("male_worksuit01", "shoes01", False),
        "dress": ("female_casualsuit01", "shoes04", True), "robe": ("male_casualsuit02", "shoes01", True), "armor": ("female_casualsuit01", "shoes01", True),
        "shirt": ("male_casualsuit03", "shoes04", True), "skirt": ("female_elegantsuit01", "shoes04", True), "sporty": ("female_sportsuit01", "shoes05", True),
    },
}
HAIR = {
    "male": {"short": ("short02", "short04", "short03", "short01"), "frazzled": ("short02", "short04", "short03", "short01"), "long": ("bob01",), "bun": ("ponytail01",), "hat": ("short04",), "hood": ("short02",), "buzz": ("short04",), "curly": ("bob01",), "afro": ("afro01",), "braid": ("ponytail01",)},
    "female": {"short": ("bob01", "bob02", "short03"), "frazzled": ("bob01", "bob02", "short03"), "long": ("long01",), "bun": ("ponytail01", "braid01"), "hat": ("bob01",), "hood": ("bob01",), "buzz": ("short04",), "curly": ("bob02",), "afro": ("afro01",), "braid": ("braid01",)},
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
# Muscles whose two halves are moved apart, so no smile is perfectly even.
SPLIT = ("mouth-corner-puller", "mouth-retraction", "mouth-upward-retraction", "mouth-depression")
KEYS = tuple(u for u in assets.UNITS)
# What expressions do to the skin itself (see flesh.skin).
CREASES = ("raise", "frown", "squint")
IRISES = {"brown": "brown", "brownlight": "hazel", "green": "green", "blue": "blue", "grey": "gray", "bluegreen": "green"}
# How freely each kind of hair swings, from 0 to 1.
SWING = {"long": 1.0, "long_flat": 1.0, "curly": 0.6, "bob": 0.45, "braid": 0.7, "short": 0.06, "afro": 0.1}
_grown: dict = {}  # hair already grown this run: it is the same in every scene


def _lum(hex_color: str) -> float:
    r, g, b, _ = materials._rgba(hex_color)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _ages(age: str) -> dict[str, float]:
    return {"young": {"young": 1.0}, "middle": {"young": 0.55, "old": 0.45}, "old": {"old": 0.95, "young": 0.05}}[age]


@lru_cache(maxsize=160)
def _target(name: str) -> np.ndarray:
    base = mhdata.load_base(assets.MPFB)
    path = assets.MPFB / "targets" / f"{name}.target.gz"
    if not path.exists():  # added after this pack was installed and couldn't be fetched (assets.fetch_extras)
        return np.zeros((len(base.obj.verts), 3))
    return mhdata.read_target(path, len(base.obj.verts))


@lru_cache(maxsize=32)
def _garment(kind: str, name: str) -> mhdata.Garment:
    return mhdata.read_garment(assets.PEOPLE / kind / name / f"{name}.mhclo")


def _roots_of(ancestry: str | None, dark: float, asian: float) -> tuple[tuple[str, float], ...]:
    """How much of each of the data's three regional averages a face has: as chosen, else guessed from how dark the skin is."""
    chosen = {"european": (1.0, 0.0, 0.0), "african": (0.0, 1.0, 0.0), "east_asian": (0.0, 0.0, 1.0), "mixed": (0.4, 0.35, 0.25)}.get(ancestry or "")
    return tuple(zip(("caucasian", "african", "asian"), chosen or ((1 - dark) - asian, dark, asian)))


def shape_body(gender: str, age: str, dark: float, seed: int, face: dict | None = None, weight: float | None = None, muscle: float | None = None, ancestry: str | None = None) -> np.ndarray:
    """The base mesh made into one particular person. `dark` (0..1) blends the face between the data's regional averages.
    `face` is a chosen face shape (see faces.py), `weight` (-1 slim to 1 heavy) and `muscle` (0 to 1) a chosen build; what they
    set is not varied at random."""
    base = mhdata.load_base(assets.MPFB)
    rng = random.Random(seed)
    v = base.obj.verts.copy()
    heavy = max(-1.0, min(1.0, rng.gauss(0, 0.35)))
    fit = rng.uniform(0.0, 0.5) if gender == "male" else rng.uniform(0.0, 0.25)
    asian = rng.uniform(0.0, 0.35) * (1 - dark)
    if weight is not None:
        # The data's own extremes are mild, so a chosen build goes on past them; the random ones stay near the middle.
        heavy = max(-1.0, min(1.0, weight)) * (3.4 if weight > 0 else 2.0)
    if muscle is not None:
        fit = max(0.0, min(1.0, muscle)) * 1.7 * (1 - 0.12 * max(0.0, heavy))  # both at once would burst the sleeves
    for a, w in _ages(age).items():
        for race, r in _roots_of(ancestry, dark, asian):
            if r > 0.01:
                v += _target(f"macrodetails/{race}-{gender}-{a}") * w * r
        v += _target(f"macrodetails/universal-{gender}-{a}-averagemuscle-averageweight") * w * (1 - fit - abs(heavy) * 0.6)
        v += _target(f"macrodetails/universal-{gender}-{a}-maxmuscle-averageweight") * w * fit
        v += _target(f"macrodetails/universal-{gender}-{a}-averagemuscle-{'max' if heavy > 0 else 'min'}weight") * w * abs(heavy) * 0.6
    for s in assets.FACE_SHAPES:  # nobody has an average face
        x = max(-0.7, min(0.7, rng.gauss(0, 0.3)))
        if face and s in faces.PAIRS:
            continue
        v += _target(f"{s}-{faces.ends(s)[x > 0]}") * abs(x)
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

    def __init__(self, name: str, colors: dict, hair: str, outfit: str, gender: str, height: float, hat: str | None = None, accessories=(), age: str = "young", seed: int | None = None, detail: int = 1, face: dict | None = None, seated: bool = False, weight: float | None = None, muscle: float | None = None, ancestry: str | None = None, eye_color: str | None = None, freckles: float | None = None, makeup: str | None = None, facial_hair: str | None = None):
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
        v = relax_hands(shape_body(gender, age, dark, seed, face, weight, muscle, ancestry), base)
        floor, top = v[:BODY_VERTS, 2].min(), v[:BODY_VERTS, 2].max()
        self.scale = height / (top - floor)
        draped = robes.is_one(outfit)  # cut to the body, with sandals, instead of taken from the pack
        garment, shoes, plain = (None, None, True) if draped else OUTFITS[gender][outfit]
        shoe = _garment("clothes", shoes) if shoes else None
        sole = shoe.fit(v)[:, 2].min() if shoe else floor - robes.SOLE * (top - floor)  # they stand on their shoes
        self.sole = sole
        self.place = lambda p: (p - np.array([0.0, 0.0, sole])) * self.scale
        self.verts = v
        self._skeleton(base)
        at = self.place(v[:BODY_VERTS])
        limb = np.array([any(k in n for k in ("Arm", "Hand", "Finger", "Thumb")) for n in base.order])
        trunk = base.weights[:BODY_VERTS][:, limb].sum(1) < 0.05
        upper = base.weights[:BODY_VERTS][:, [base.order.index("LeftArm")]].sum(1) > 0.6

        def half(low, high):
            on = trunk & (at[:, 2] > low * height) & (at[:, 2] < high * height)
            return np.abs(at[on, 0]).max() / height

        girth = np.ptp(at[upper, 1]) / height  # a thick arm needs more room at the waist
        # How far out the arms must hang to clear the hips and the waist; nothing for most people.
        self.arms_out = float(np.clip(max((half(0.44, 0.53) - 0.112) / 0.3, (half(0.56, 0.66) + 0.5 * girth - 0.125) / 0.17), 0, 0.35))
        self._armature()
        self.root = self.arm
        self.weights = np.concatenate([base.weights, np.zeros((len(base.weights), 2))], 1)
        self._arm_bones = [n for n, name in enumerate(base.order) if any(k in name for k in ("Hand", "Arm", "Thumb", "Finger"))]
        for i, (lo, hi) in enumerate(((14598, 14670), (14670, 14742))):
            self.weights[lo:hi] = 0
            self.weights[lo:hi, len(base.order) + i] = 1

        units = {u: _target(UNIT_PATH + u) for u in KEYS} if detail else {}
        half = 1 / (1 + np.exp(-v[:, :1] / 0.045))  # 1 on their left, 0 on their right, blending over the middle of the mouth
        for u in SPLIT if detail else ():
            d = units.pop(u)
            units[u + ".L"], units[u + ".R"] = d * half, d * (1 - half)
        self.crease_mats: list = []
        self.attrs: dict[str, np.ndarray] = {}
        self.swing = None
        self.meshes: list = []
        clothes = _garment("clothes", garment) if garment else None
        hidden = (set(shoe.hides) if shoe else set()) | (set(clothes.hides) if clothes else set())
        self.tailor = robes.Tailor(self, outfit, colors, seed % 1000) if draped or (hat or "").startswith(robes.PREFIX) else None
        if draped:
            hidden |= robes.hidden(self)
            self.arms_out = max(self.arms_out, min((self.tailor.width(0.42, 0.5) - 0.112) / 0.3, 0.35))  # the hands hang outside the cloth
        if skirted:  # a top from the garment, a skirt cut from the body's own; bare legs show below it
            z = self.place(v)[:, 2] / height
            hidden = {i for i in hidden if z[i] > 0.5 or i in set(shoe.hides.tolist())} | {int(i) for i in np.nonzero((z[:BODY_VERTS] > {"robe": 0.13, "armor": 0.385}.get(outfit, 0.31)) & (z[:BODY_VERTS] < 0.56))[0] if self.weights[i, self._arm_bones].sum() < 0.3}
        hair_rgb = colors["hair"]
        self.years = {"young": 0.0, "middle": 0.5, "old": 1.0}[age]
        style = self._style(hair, hat, rng)
        eye_kind = rng.choice(("brown", "brownlight", "green", "blue", "grey", "bluegreen")) if dark <= 0.35 else "brown"
        if detail:
            skin = self._close_skin(gender, age, dark, colors, rng, ancestry, freckles, makeup or "none", facial_hair, style, seed)
        else:
            skin = self._skin(gender, age, dark, colors["body"], rng)
        self._mesh("body", base.obj, v, self.weights, skin, units, keep=lambda f, g: g == "body" and not all(i in hidden for i in f), attrs=self.attrs)
        if detail:
            self._eyes(eye_color or ("dark_brown" if dark > 0.6 else IRISES[eye_kind]), seed, units)
            self._fitted("lashes", _garment("eyelashes", "eyelashes02" if gender == "female" else "eyelashes01"), self._cutout("lashes", assets.PEOPLE / f"eyelashes/{'eyelashes02/eyelashes02' if gender == 'female' else 'eyelashes01/eyelashes01'}.png", "#0c0908", 1.0), units)
            brow = rng.choice(("eyebrow001", "eyebrow004", "eyebrow007") if gender == "male" else ("eyebrow002", "eyebrow010", "eyebrow011"))
            self._fitted("brows", _garment("eyebrows", brow), self._cutout("brows", assets.PEOPLE / f"eyebrows/{brow}/{brow}.png", hair_rgb, 1.0), units)
            self._fitted("teeth", _garment("teeth", "teeth_base"), self._photo("teeth", assets.PEOPLE / "teeth/teeth_base/teeth.png", 0.25), units)
            self._tongue(base, units)
            if facial_hair and facial_hair != "none":
                self._beard(facial_hair, hair_rgb, base, units, seed)
        else:
            self._fitted("eyes", _garment("eyes", "low-poly"), materials.eye(f"{self.name}-eye", assets.PEOPLE / f"eyes/materials/{eye_kind}_eye.png"), {})
            self._hair(hair, hair_rgb, rng, hat)
        if clothes:
            self._clothes(garment, clothes, colors, plain, outfit)
        self._cut_garment(outfit, colors)
        if draped:
            self.tailor.dress()
        else:
            self._fitted("shoes", shoe, self._shoe_mat(shoes, colors), {})

        self._handles()
        if detail and style:
            key = (style, gender, age, seed, height, outfit, ancestry, weight, muscle, round(dark, 3), tuple(sorted((face or {}).items())))
            self._strands(style, key, hair_rgb, seed)
        if outfit == "armor":
            self._armor(colors)
        if hat in ("cowboy", "sun_hat"):
            folder = assets.PEOPLE / "clothes" / "fedora01"
            self._fitted("hat", _garment("clothes", "fedora01"), materials.garment(f"{self.name}-hat", {"color": next(folder.glob("*diffuse*"))}, colors["accent"], None), {})
        elif hat == "BoM-headscarf":
            self.tailor.headscarf(colors["accent"])
        elif hat == "BoM-headband":
            self.tailor.headband(colors["accent"])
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

    def _mesh(self, part: str, obj: mhdata.Obj, verts: np.ndarray, weights: np.ndarray, mats, units: dict, keep=None, face_mat=None, smooth: bool = True, attrs: dict | None = None):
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
        for m in mesh.materials:
            flesh.pin(m)
        for name, x in {"rest": at, **{k: x[used] for k, x in (attrs or {}).items()}}.items():
            mesh.attributes.new(name, "FLOAT_VECTOR", "POINT").data.foreach_set("vector", np.asarray(x, dtype=np.float32).ravel())
        return self._dress(part, mesh, at, weights[used], {u: d[used] * self.scale for u, d in units.items()}, smooth)

    def _dress(self, part: str, mesh, at: np.ndarray, w: np.ndarray, units: dict, smooth: bool = True):
        """Puts a mesh on the skeleton: `w` is per point and bone, `units` how far each facial muscle moves each point."""
        o = bpy.data.objects.new(f"{self.name}-{part}", mesh)
        bpy.context.scene.collection.objects.link(o)
        for b, n in enumerate(self.sk.names):
            idx = np.nonzero(w[:, b] > 0.01)[0]
            if len(idx):
                group = o.vertex_groups.new(name=n)
                # Vertices sharing a weight go in together, which is most of them.
                vals = np.round(w[idx, b], 2)
                for val in np.unique(vals):
                    group.add(idx[vals == val].tolist(), float(val), "REPLACE")
        moved = {u: d for u, d in units.items() if np.abs(d).max() > 0.0002}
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

    def _close_skin(self, gender: str, age: str, dark: float, colors: dict, rng, ancestry, freckles, makeup: str, facial_hair, style, seed: int):
        """Skin for someone who may fill the frame, with the map of their face it is painted by (kept in self.attrs)."""
        kind = {"european": "caucasian", "african": "african", "east_asian": "asian"}.get(ancestry or "", "african" if dark > 0.55 else "caucasian")
        folder = assets.PEOPLE / "skins" / f"{({'young': 'young', 'middle': 'middleage', 'old': 'old'})[age]}_{kind}_{gender}"
        at = self.place(self.verts)
        size = lambda name: np.linalg.norm(_target(name), axis=1)
        upper, lower = size("mouth/mouth-upperlip-volume-incr"), size("mouth/mouth-lowerlip-volume-incr")
        head = self.weights[:, self.sk.index("Head")]
        self.ear = np.maximum(size("ears/l-ear-scale-incr"), size("ears/r-ear-scale-incr")) / 0.1
        m = self.marks = anatomy.landmarks(at, at[14598:14742], upper, lower, size("nose/nose-scale-horiz-incr"), size("chin/chin-height-incr"), size(UNIT_PATH + "eyebrows-left-down"))
        lash = at[[*range(*anatomy.LASHES_UP[0]), *range(*anatomy.LASHES_UP[1]), *anatomy.LID_L, *anatomy.LID_R]]
        z = anatomy.regions(at, m, self.ear, upper, lower, lash, head)
        self.skull = strands.Head(at[:BODY_VERTS], self._head_tris(at, head, m), self.ear[:BODY_VERTS], m.eye, m.top, m.chin, 0.0)
        level = at[:BODY_VERTS][(at[:BODY_VERTS, 2] > m.brow) & (head[:BODY_VERTS] > 0.5)]
        self.skull.mid = float(level[:, 1].min() + level[:, 1].max()) / 2
        grows = strands.scalp(self.skull, at, gender == "male") * (self.ear < 0.05) * head * (style is not None)
        mouth = dict(nose=(m.nose_base - m.lips) / m.mouth, chin=(m.chin - m.lips) / m.mouth)
        area = strands.beard_area("goatee" if facial_hair in ("goatee",) else "mustache" if facial_hair == "mustache" else "beard", (at[:, 2] - m.lips) / m.mouth, at[:, 0] / m.mouth, mouth)
        area = area * (at[:, 1] < m.eye_y + 0.085 * self.skull.size) * np.clip(head + self.weights[:, self.sk.index("Neck1")], 0, 1) * (z["lips"] < 0.2) * (self.ear < 0.05)
        self.beard = area
        none = np.zeros(len(at))
        grown = facial_hair not in (None, "none")
        # A shaved man's beard still shows faintly.
        stubble = {"stubble": 0.75, "mustache": 0.6, "goatee": 0.6, "beard": 0.85, "full_beard": 0.9}.get(facial_hair or "", 0.16 if gender == "male" and age != "young" else 0.09 if gender == "male" else 0.0)
        z = {k: np.where(np.isfinite(x), x, 0) for k, x in z.items()}
        self.attrs = {
            "face1": np.stack([z["lips"], z["cheek"], z["nose"]], 1), "face2": np.stack([z["ear"], z["forehead"], z["frown"]], 1),
            "face3": np.stack([z["crow"], z["under"], z["shade"]], 1), "face4": np.stack([z["liner"], area if stubble else none, grows], 1),
        }
        spotted = rng.uniform(0.0, 1.0) ** 3 * (1 - dark) * 0.7 if freckles is None else freckles
        self.skin_mat = flesh.skin(f"{self.name}-skin", next(folder.glob("*.png")), colors["body"], colors["hair"] if style or grown or stubble else None, self.years, spotted, makeup, stubble, seed)
        return self.skin_mat

    def _head_tris(self, at: np.ndarray, head: np.ndarray, m) -> np.ndarray:
        base = mhdata.load_base(assets.MPFB)
        out = []
        for f, g in zip(base.obj.faces, base.obj.groups):
            if g == "body" and head[f[0]] > 0.3 and at[f[0], 2] > m.chin - 0.03:
                out += [(f[0], f[k], f[k + 1]) for k in range(1, len(f) - 1)]
        return np.array(out)

    def _plain(self, part: str, at: np.ndarray, faces, w: np.ndarray, mat, units: dict, attrs: dict | None = None, smooth: bool = False):
        """A mesh made here, already in place."""
        mesh = bpy.data.meshes.new(f"{self.name}-{part}")
        mesh.from_pydata(at.tolist(), [], faces)
        mesh.polygons.foreach_set("use_smooth", np.ones(len(mesh.polygons), dtype=bool))
        mesh.materials.append(mat)
        for name, x in {"rest": at, **(attrs or {})}.items():
            mesh.attributes.new(name, "FLOAT_VECTOR", "POINT").data.foreach_set("vector", np.asarray(x, dtype=np.float32).ravel())
        mesh.update()
        return self._dress(part, mesh, at, w, units, smooth)

    def _eyes(self, kind: str, seed: int, units: dict) -> None:
        """Eyeballs with a set-back iris under a clear front, and the line of water along the lower lid."""
        ball = self.place(_garment("eyes", "low-poly").fit(self.verts))
        white, clear = flesh.eye(f"{self.name}-eye", kind, seed, self.years), flesh.wet(f"{self.name}-wet")
        at = self.place(self.verts)
        for i, (bone, lid) in enumerate(zip(EYES, (anatomy.LID_L, anatomy.LID_R))):
            k = self.sk.index(bone)
            c = self.sk.head[k]
            mine = ball[ball[:, 0] * c[0] > 0]
            radius = float(np.ptp(mine[:, 0])) / 2
            points, faces, info = anatomy.eyeball(radius)
            w = np.zeros((len(points), len(self.sk.names)))
            w[:, k] = 1
            self._plain(f"eye{i}", points + c, faces, w, white, {}, {"iris": info})
            points, faces = anatomy.cornea(radius)
            shell = self._plain(f"cornea{i}", points + c, faces, w[: len(points)], clear, {})
            shell.visible_shadow = False
            # Water lies where the lid meets the ball: a thin bead that moves with the lid.
            edge = np.array(lid)
            line = at[edge] + np.array([0.0, -0.0002, 0.0002])
            along = np.gradient(line, axis=0)
            along /= np.linalg.norm(along, axis=1, keepdims=True)
            out = line - c
            out /= np.linalg.norm(out, axis=1, keepdims=True)
            up = np.cross(along, out)
            thick = 0.00042 * np.sin(np.linspace(0.12, np.pi - 0.12, len(edge)))[:, None]
            ring = np.concatenate([line + (np.cos(a) * out + np.sin(a) * up) * thick for a in np.linspace(0, 2 * np.pi, 6, endpoint=False)])
            n = len(edge)
            faces = [(s * n + j, s * n + j + 1, (s + 1) % 6 * n + j + 1, (s + 1) % 6 * n + j) for s in range(6) for j in range(n - 1)]
            pick = np.tile(edge, 6)
            bead = self._plain(f"tear{i}", ring, faces, self.weights[pick], clear, {u: d[pick] * self.scale for u, d in units.items()})
            bead.visible_shadow = False

    def _tongue(self, base, units: dict) -> None:
        v = self.verts
        ids = np.unique([i for f, g in zip(base.obj.faces, base.obj.groups) if g == "helper-tongue" for i in f])
        tip = np.zeros(len(v))
        y = v[ids, 1]
        tip[ids] = np.clip((np.median(y) - y) / (np.median(y) - y.min()), 0, 1) ** 1.5
        lift = tip[:, None] * np.array([0.0, -0.03, 0.13])
        mat = materials.principled(f"{self.name}-tongue", "#a8524e", 0.32, sss=0.2)
        self._mesh("tongue", base.obj, v, self.weights, mat, {**units, "tongue": lift}, keep=lambda f, g: g == "helper-tongue")

    def _style(self, hair: str, hat, rng) -> str | None:
        """Which of strands.py's styles this hair is, allowing for what is worn over it."""
        if hair == "none":
            return None
        if hat == "BoM-headscarf":  # all of it goes under the cloth
            return None
        if hair in ("hat", "hood") or (hat and hat != "BoM-headband"):
            return {"long": "long_flat", "curly": "long_flat", "braid": "braid", "buzz": "buzz"}.get(hair, "flat")
        if hair == "short" and self.gender == "female":
            return rng.choice(("bob", "bob", "short"))
        return hair

    def _strands(self, style: str, key: tuple, color: str, seed: int) -> None:
        """Grows the hair and hangs it on the head; what lies on the shoulders goes partly with them (hair that is moved by _sway)."""
        m = self.marks
        if key not in _grown:
            from mathutils.bvhtree import BVHTree

            base, at = mhdata.load_base(assets.MPFB), self.place(self.verts)
            tree = BVHTree.FromPolygons(at[:BODY_VERTS].tolist(), [f for f, g in zip(base.obj.faces, base.obj.groups) if g == "body"])
            coat = None
            worn = next((o for o in self.meshes if o.name == f"{self.name}-clothes"), None)
            if worn is not None:
                co = np.empty(len(worn.data.vertices) * 3, dtype=np.float32)
                worn.data.vertices.foreach_get("co", co)
                coat = BVHTree.FromPolygons(co.reshape(-1, 3).tolist(), [list(p.vertices) for p in worn.data.polygons])
            collar = self.sk.head[self.sk.index("LeftArm")][2] + 0.035

            def off(t, x):
                at, n, _, d = t.find_nearest(x)
                return d if (x[0] - at[0]) * n[0] + (x[1] - at[1]) * n[1] + (x[2] - at[2]) * n[2] >= 0 else -d

            def distance(q):
                """To the skin, thickened from the collar down so hair lies over the clothes and never slips in at the neck."""
                out = np.empty(len(q))
                for i, x in enumerate(q.tolist()):
                    d = off(tree, x)
                    under = min(max((collar + 0.03 - x[2]) / 0.03, 0.0), 1.0)
                    out[i] = d - 0.014 * under
                    if coat is not None and under > 0.5 and -0.05 < d < 0.09:
                        out[i] = min(out[i], off(coat, x) - 0.002)
                return out

            low = {"long": 0.42, "long_flat": 0.42, "curly": 0.22, "braid": 0.42, "bob": 0.08}.get(style, 0.03)
            y = self.skull.mid
            field = strands.Field((-0.16, y - 0.17, m.chin - low), (0.16, y + 0.2, m.top + 0.05), 0.0075, distance)
            _grown[key] = strands.grow(style, self.skull, field, seed, self.gender == "male")
        h = _grown[key]
        if self.hat in ("cap", "beanie"):
            at, size = np.array(self.head.location), np.array(self.head.scale) * self.h
            h = dataclasses.replace(h, points=headwear.tuck((h.points - at) / size) * size + at)
        elif self.hat == "BoM-headband":
            at, size = np.array(self.head.location), np.array(self.head.scale) * self.h
            h = dataclasses.replace(h, points=headwear.bind((h.points - at) / size) * size + at)
        pin = self._pin("hairpin", "Head", (0.0, 0.0, 0.0))
        amount = SWING.get(style, 0.0)
        if amount:
            self.swing = bpy.data.objects.new(f"{self.name}-sway", None)  # its location is how far the ends are blown or thrown
            bpy.context.scene.collection.objects.link(self.swing)
            self.swing_amount = amount
        shoulders = self._pin("shoulderpin", "Spine1", (0.0, 0.0, 0.0)) if h.loose.any() else None
        clothes = next((x for x in self.meshes if x.name == f"{self.name}-clothes"), None)
        mat = flesh.hair(f"{self.name}-strands", color)
        # Shadows of every strand take the quick renderer five times as long as all the rest, so there a sparse stand-in that the
        # camera can't see casts them. Hair is also half the time of a quick frame, so drafts show fewer, thicker strands
        # (render.setup_render picks which of them are used).
        for name, every, fat in (("hair", 1, 1.0), ("hairshade", 16, 5.0), ("hairdraft", 4, 2.0)):
            points, loose = h.points[::every], h.loose[::every]
            n, k, _ = points.shape
            data = bpy.data.hair_curves.new(f"{self.name}-{name}")
            data.add_curves([k] * n)
            data.points.foreach_set("position", points.astype(np.float32).ravel())
            taper = np.clip(1.25 - np.linspace(0, 1, k) ** 3, 0.25, 1)
            for key_, domain, x in (("radius", "POINT", np.tile(taper * h.radius * fat, n)), ("tone", "CURVE", np.random.default_rng(seed).random(n)), ("loose", "POINT", loose.ravel())):
                layer = data.attributes.get(key_) or data.attributes.new(key_, "FLOAT", domain)
                layer.data.foreach_set("value", x.astype(np.float32))
            data.materials.append(mat)
            o = bpy.data.objects.new(f"{self.name}-{name}", data)
            o["mvm_hair"] = name
            bpy.context.scene.collection.objects.link(o)
            o.parent = pin
            if amount:
                _hang(o, self.swing, shoulders, clothes)

    def _beard(self, kind: str, color: str, base, units: dict, seed: int) -> None:
        """Short hairs rooted in the skin of the jaw and lip, which go where it goes."""
        rng = np.random.default_rng(seed + 5)
        m, tris = self.marks, self.skull.tris
        at = self.place(self.verts)
        area = strands.beard_area(kind, (at[:, 2] - m.lips) / m.mouth, at[:, 0] / m.mouth, dict(nose=(m.nose_base - m.lips) / m.mouth, chin=(m.chin - m.lips) / m.mouth)) * (self.beard > 0)
        count = {"stubble": 6500, "mustache": 2600, "goatee": 4200, "beard": 9500, "full_beard": 10500}[kind]
        cross = np.cross(at[tris[:, 1]] - at[tris[:, 0]], at[tris[:, 2]] - at[tris[:, 0]])
        w = np.linalg.norm(cross, axis=1) * area[tris].mean(1)
        if w.sum() <= 0:
            return
        t = tris[rng.choice(len(tris), count, p=w / w.sum())]
        a, b = np.sqrt(rng.random(count)), rng.random(count)
        bary = np.stack([1 - a, a * (1 - b), a * b], 1)
        carry = lambda x: np.einsum("nk,nkd->nd", bary, x[t])
        normal = np.zeros_like(at)
        for k in range(3):
            np.add.at(normal, tris[:, k], cross)
        normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
        root, nrm = carry(at), carry(normal)
        u = (root[:, 2] - m.lips) / m.mouth
        x = root[:, 0] / m.mouth
        lip = (u > 0.05) & (np.abs(x) < 0.8)
        chin = np.clip(1 - np.abs(x) / 0.7, 0, 1) * (u < -0.3)
        long = {"stubble": 0.0016, "mustache": 0.009, "goatee": 0.012, "beard": 0.0095, "full_beard": 0.026}[kind] * (1 + 0.8 * chin * (kind != "stubble"))
        long = np.where(lip, np.minimum(long, 0.0085), long) * rng.uniform(0.6, 1.1, count) * np.clip(0.35 + carry(area[:, None])[:, 0], 0.35, 1)
        way = np.where(lip[:, None], np.stack([np.sign(x) * np.clip(np.abs(x) * 2.4, 0.15, 1.2), 0 * x - 0.1, 0 * x - 0.75], 1), np.stack([x * 0.12, 0 * x - 0.12, 0 * x - 1.0], 1))
        way = way + rng.normal(0, 0.2, way.shape)
        way /= np.linalg.norm(way, axis=1, keepdims=True)
        K = 3 if kind == "stubble" else 5
        path, p, d = [root], root, nrm * 0.75 + way * 0.45
        for k in range(1, K):
            d = d * 0.62 + way * 0.5 + nrm * 0.12
            d /= np.linalg.norm(d, axis=1, keepdims=True)
            p = p + d * (long / (K - 1))[:, None]
            path.append(p)
        side = np.cross(d, nrm)
        side /= np.maximum(np.linalg.norm(side, axis=1, keepdims=True), 1e-9)
        r = 0.00009
        rings = []
        for k, p in enumerate(path):
            fat = r * (1 - 0.75 * (k / (K - 1)) ** 2)
            rings += [p + side * fat, p - side * fat * 0.5 + nrm * fat * 0.87, p - side * fat * 0.5 - nrm * fat * 0.87]
        points = np.stack(rings, 1).reshape(-1, 3)
        one = np.array([(k * 3 + j, k * 3 + (j + 1) % 3, k * 3 + 3 + (j + 1) % 3, k * 3 + 3 + j) for k in range(K - 1) for j in range(3)])
        faces = (one[None] + np.arange(count)[:, None, None] * 3 * K).reshape(-1, 4).tolist()
        spread = lambda y: np.repeat(y, 3 * K, axis=0)
        self._plain("beard", points, faces, spread(carry(self.weights)), flesh.whisker(f"{self.name}-beard", color), {u_: spread(carry(x_)) * self.scale for u_, x_ in units.items()}, {"tone3": spread(rng.random((count, 1)).repeat(3, 1))})

    def _cutout(self, part: str, path, color: str, amount: float):
        return materials.cutout(f"{self.name}-{part}", path, color, amount)

    def _hair(self, hair: str, color: str, rng, hat) -> None:
        if hair == "none" or hat == "BoM-headscarf":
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
            kind[r] = 1 if (low and z.max() < 0.75 * self.h) or z.max() < 0.64 * self.h else 0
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
        folds = {}
        if self.detail:
            amount, along = anatomy.folds(self.place(g.fit(self.verts)), self.sk)
            if outfit == "armor":
                amount[:, 4] = 0  # metal doesn't fold at the waist
            folds = {"fold1": amount[:, :3], "fold2": amount[:, 3:6], "fold3": np.stack([amount[:, 6], 0 * along, along], 1)}
            for m in mats:
                if not m.name.endswith("cuirass"):
                    flesh.crease(m)
                    self.crease_mats.append(m)
        self._fitted("clothes", g, mats, {}, face_mat=fm, attrs=folds, **({"keep": lambda f, _: keep[f]} if keep else {}))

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

    def temple(self, start, thick: float) -> np.ndarray | None:
        """The arm of a pair of glasses on their left side, from `start`, in the frame of the handle glasses hang on. None without the pack's face shapes."""
        from mathutils.bvhtree import BVHTree

        ear = np.linalg.norm(_target("ears/l-ear-scale-incr")[:BODY_VERTS], axis=1) / 0.1
        if not ear.any():
            return None
        skull, base, at = self.place(self.verts[:BODY_VERTS]), mhdata.load_base(assets.MPFB), np.array(self.face.location)
        tree = BVHTree.FromPolygons(skull.tolist(), [f for f, g in zip(base.obj.faces, base.obj.groups) if g == "body"])

        def surface(y, z):
            hit = tree.ray_cast((0.12 * self.h, y, z), (-1.0, 0.0, 0.0), 0.12 * self.h)[0]
            return None if hit is None else hit[0]

        left = skull[:, 0] > 0
        return headwear.temple(skull[left], ear[left], self.h, np.array(start) + at, surface, thick) - at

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
                    amount = face.get(block.name, face.get(block.name.split(".")[0]))
                    if amount is not None:
                        kc.set(f'key_blocks["{block.name}"].value', amount[:, None], frames, scalar=True)
        if self.detail:
            tree = _Curves(self.skin_mat.node_tree)
            for name in CREASES:
                if name in face:
                    tree.set(f'nodes["{name}"].outputs[0].default_value', face[name][:, None], frames, scalar=True)
            if self.crease_mats:
                bent = anatomy.bends(p, sk)
                for m in self.crease_mats:
                    tree = _Curves(m.node_tree)
                    for k in range(bent.shape[1]):
                        tree.set(f'nodes["bend{k}"].outputs[0].default_value', bent[:, k : k + 1], frames, scalar=True)
        if self.swing is not None:
            i = sk.index("Head")
            c, s_ = np.cos(yaw), np.sin(yaw)
            round_ = np.zeros((F, 3, 3))
            round_[:, 0, 0], round_[:, 0, 1], round_[:, 1, 0], round_[:, 1, 1], round_[:, 2, 2] = c, -s_, s_, c, 1
            head = np.einsum("fij,fj->fi", round_, p.joints(sk)[:, i]) + place
            fps = bpy.context.scene.render.fps
            _Curves(self.swing).set("location", sway(head, round_ @ p.turn[:, i], fps) * self.swing_amount, frames)


def _hang(o, sway_, shoulders, clothes=None) -> None:
    """Moves a head of hair as a whole: its ends lag behind, and what lies below the jaw goes with the shoulders and stays outside the
    clothes however the head turns."""
    tree = bpy.data.node_groups.new(f"{o.name}-hang", "GeometryNodeTree")
    tree.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    tree.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    n, l = tree.nodes, tree.links
    start, end = n.new("NodeGroupInput"), n.new("NodeGroupOutput")
    put, pos, along = n.new("GeometryNodeSetPosition"), n.new("GeometryNodeInputPosition"), n.new("GeometryNodeSplineParameter")
    blown = n.new("GeometryNodeObjectInfo")
    blown.inputs["Object"].default_value = sway_
    power, scale, add = n.new("ShaderNodeMath"), n.new("ShaderNodeVectorMath"), n.new("ShaderNodeVectorMath")
    power.operation, power.inputs[1].default_value, scale.operation = "POWER", 1.7, "SCALE"
    l.new(along.outputs["Factor"], power.inputs[0])
    l.new(blown.outputs["Location"], scale.inputs[0])
    l.new(power.outputs[0], scale.inputs["Scale"])
    at = pos.outputs[0]
    if shoulders is not None:
        info, turn, mix, loose = n.new("GeometryNodeObjectInfo"), n.new("FunctionNodeTransformPoint"), n.new("ShaderNodeMix"), n.new("GeometryNodeInputNamedAttribute")
        info.transform_space, info.inputs["Object"].default_value = "RELATIVE", shoulders
        mix.data_type, loose.data_type, loose.inputs[0].default_value = "VECTOR", "FLOAT", "loose"
        l.new(pos.outputs[0], turn.inputs[0])
        l.new(info.outputs["Transform"], turn.inputs[1])
        l.new(loose.outputs[0], mix.inputs[0])
        l.new(pos.outputs[0], mix.inputs[4])
        l.new(turn.outputs[0], mix.inputs[5])
        at = mix.outputs[1]
        rest = n.new("ShaderNodeMath")  # hair that lies on the shoulders is held there
        rest.operation, rest.inputs[1].default_value, rest.inputs[2].default_value = "MULTIPLY_ADD", -0.85, 1.0
        l.new(loose.outputs[0], rest.inputs[0])
        free = n.new("ShaderNodeMath")
        free.operation = "MULTIPLY"
        l.new(power.outputs[0], free.inputs[0])
        l.new(rest.outputs[0], free.inputs[1])
        l.new(free.outputs[0], scale.inputs["Scale"])
    l.new(at, add.inputs[0])
    l.new(scale.outputs[0], add.inputs[1])
    end_at = add.outputs[0]
    if shoulders is not None and clothes is not None:
        cloth, where, normal = n.new("GeometryNodeObjectInfo"), n.new("GeometryNodeSampleNearestSurface"), n.new("GeometryNodeSampleNearestSurface")
        cloth.transform_space, cloth.inputs["Object"].default_value = "RELATIVE", clothes
        for node, field in ((where, "GeometryNodeInputPosition"), (normal, "GeometryNodeInputNormal")):
            node.data_type = "FLOAT_VECTOR"
            l.new(cloth.outputs["Geometry"], node.inputs[0])
            l.new(n.new(field).outputs[0], node.inputs["Value"])
            l.new(end_at, node.inputs["Sample Position"])

        def vm(op, a, b=None):
            v = n.new("ShaderNodeVectorMath")
            v.operation = op
            l.new(a, v.inputs[0])
            if b is not None:
                l.new(b, v.inputs["Scale" if op == "SCALE" else 1])
            return v.outputs["Value" if op == "DOT_PRODUCT" else "Vector"]

        def fm(op, a, b, c=None):
            v = n.new("ShaderNodeMath")
            v.operation = op
            for sock, x in zip(v.inputs, (a, b, c)):
                if isinstance(x, (int, float)):
                    sock.default_value = x
                elif x is not None:
                    l.new(x, sock)
            return v.outputs[0]

        layer = n.new("FunctionNodeRandomValue")  # locks lie on one another, not all in one sheet
        curve = n.new("GeometryNodeCurveOfPoint")
        l.new(curve.outputs["Curve Index"], layer.inputs["ID"])
        depth = fm("MULTIPLY_ADD", next(x for x in layer.outputs if x.type == "VALUE"), 0.011, 0.004)
        short = fm("SUBTRACT", depth, vm("DOT_PRODUCT", vm("SUBTRACT", end_at, where.outputs[0]), normal.outputs[0]))
        near = fm("LESS_THAN", short, 0.11)  # the far side of an open collar is not something to be pushed out of
        push = fm("MULTIPLY", fm("MULTIPLY", fm("MAXIMUM", short, 0.0), near), fm("MINIMUM", fm("MULTIPLY", loose.outputs[0], 5.0), 1.0))
        end_at = vm("ADD", end_at, vm("SCALE", normal.outputs[0], push))
    l.new(start.outputs[0], put.inputs["Geometry"])
    l.new(end_at, put.inputs["Position"])
    l.new(put.outputs[0], end.inputs[0])
    o.modifiers.new("hang", "NODES").node_group = tree


def sway(head: np.ndarray, turn: np.ndarray, fps: float) -> np.ndarray:
    """How far the ends of loose hair trail the head, in the head's own directions (metres): a weight on a soft, damped spring that
    also falls to the low side when the head tilts. `head` is where the head is and `turn` which way it is turned, in the world."""
    F = len(head)
    hang = np.array([0.0, 0.05, -0.16])
    tip = head + turn @ hang
    out = np.zeros((F, 3))
    x, v = tip[0].copy(), (tip[min(1, F - 1)] - tip[0]) * fps
    stiff, damp, sub = 130.0, 13.0, 4
    dt = 1 / fps / sub
    for f in range(1, F):
        for k in range(sub):
            goal = tip[f - 1] + (tip[f] - tip[f - 1]) * (k + 1) / sub
            speed = (tip[f] - tip[f - 1]) * fps
            v += (stiff * (goal - x) - damp * (v - speed * 0.55)) * dt
            x = x + v * dt
        out[f] = x - tip[f]
    size = np.linalg.norm(out, axis=1, keepdims=True)
    out *= np.minimum(1, 0.055 / np.maximum(size, 1e-9))
    down = np.array([0.0, 0.0, -1.0])
    lean = np.swapaxes(turn, -1, -2) @ down - down
    lean[:, 1] = np.maximum(lean[:, 1], -0.25)  # bowed, it falls forward beside the face, not through it
    return (np.swapaxes(turn, -1, -2) @ out[..., None])[..., 0] + lean * 0.07


def uneven(face: dict[str, np.ndarray], t: np.ndarray, seed: int, down: np.ndarray | None = None) -> dict[str, np.ndarray]:
    """Makes an expression a living one: a little stronger on one side, never quite still, with lids that follow the eyes (`down`,
    how far they look down in radians) and skin that creases with the muscles under it."""
    rng = random.Random(seed + 17)
    out = dict(face)
    lean = rng.choice((-1, 1)) * rng.uniform(0.08, 0.2)
    slow = lambda k: hash_noise_array(seed * 0.13 + k, t * 0.9)
    for n, u in enumerate(SPLIT):
        x = out.pop(u, np.zeros(len(t)))
        shift = lean + 0.07 * slow(n)
        out[u + ".L"], out[u + ".R"] = np.clip(x * (1 + shift), 0, 1), np.clip(x * (1 - shift), 0, 1)
    for n, u in enumerate(("eyebrows-{}-up", "eyebrows-{}-inner-up", "eyebrows-{}-down", "eye-{}-slit")):
        for side, sign in (("left", 1), ("right", -1)):
            k = u.format(side)
            x = out.get(k, np.zeros(len(t)))
            out[k] = np.clip(x * (1 + sign * lean * 0.9) + 0.035 * np.maximum(slow(10 + n + sign), 0), 0, 1)
    if down is not None:
        for side in ("left", "right"):
            k = f"eye-{side}-closure"
            out[k] = np.clip(np.maximum(out.get(k, 0 * t), np.clip(down * 1.15, 0, 0.6)), 0, 1)
    top = lambda *ks: np.max([out[k] for k in ks], 0)
    out["raise"] = np.clip(top("eyebrows-left-up", "eyebrows-right-up", "eyebrows-left-inner-up", "eyebrows-right-inner-up"), 0, 1)
    out["frown"] = np.clip(top("eyebrows-left-down", "eyebrows-right-down") + 0.5 * top("eyebrows-left-inner-up", "eyebrows-right-inner-up"), 0, 1)
    out["squint"] = np.clip(top("eye-left-slit", "eye-right-slit") + 0.4 * top("mouth-corner-puller.L", "mouth-corner-puller.R"), 0, 1)
    return out


def hash_noise_array(seed: float, t: np.ndarray) -> np.ndarray:
    """timing.hash_noise for many times at once."""
    return (np.sin(t + seed * 12.9898) + 0.5 * np.sin(t * 2.3 + seed * 78.233) + 0.25 * np.sin(t * 4.7 + seed * 37.719)) / 1.75


def expression(mood: np.ndarray, names: list[str], strength: np.ndarray, blink: np.ndarray, lips: dict[str, np.ndarray] | None = None) -> dict[str, np.ndarray]:
    """Facial muscle amounts per frame. `mood` is (F, moods) with how much of each named mood shows, and `lips` what singing does to
    the mouth (see visemes.track)."""
    out = {u: np.zeros(len(blink)) for u in KEYS}
    for m, name in enumerate(names):
        for unit, amount in MOODS.get(name, {}).items():
            out[unit] += mood[:, m] * amount * strength
    lips = lips or {}
    said = np.clip(sum(lips.values()) * 2.5, 0, 1) if lips else np.zeros(len(blink))
    # Lips rest together, and give way to a mouth that opens for a feeling or a word.
    out["mouth-compression"] = np.maximum(out["mouth-compression"], np.clip(0.32 - out["mouth-open"] - out["mouth-part-later"], 0, 1)) * (1 - said)
    # Words shape the mouth; the mood still shows through in its corners, and the brows go with the big notes.
    for u in ("mouth-corner-puller", "mouth-depression"):
        out[u] *= 1 - 0.45 * said
    for u, x in lips.items():
        out[u] = np.maximum(out.get(u, 0 * x), x)
    loud = np.clip(lips.get("mouth-open", np.zeros(len(blink))) * 1.6, 0, 1)
    for s in ("left", "right"):
        out[f"eyebrows-{s}-inner-up"] = np.maximum(out[f"eyebrows-{s}-inner-up"], 0.35 * loud * strength)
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


