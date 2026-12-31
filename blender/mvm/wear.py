"""Hats, accessories, the newer outfits' details and held items for a Figure, built from simple solids."""

import math

import bmesh
import bpy
from mathutils import Vector

from . import headwear, materials
from .body import FORE_ARM, SHOULDER_X, SHOULDER_Z, TORSO_LEN, UPPER_ARM

# Made of cloth on a lifelike figure (see human.py); the simple figure keeps its plain colours.
CLOTHS = ("hatmain", "hatband", "hatpom", "hatbrim", "scarf", "pack", "packpocket", "strap", "plume", "armor-leather", "umbrella-main", "flag-main", "sash")
# The guitar's far arm in 3D: [upper, lower] angles and how far it swings out to the side (degrees).
GUITAR_ARM = (40.0, 30.0)
GUITAR_ABDUCT = 62.0


def _solid_mesh(key: str, build):
    # Looked up in Blender each time: a film clears Blender between scenes, which frees every mesh made before.
    mesh = bpy.data.meshes.get(f"mvm-{key}")
    if mesh is None:
        bm = bmesh.new()
        build(bm)
        mesh = bpy.data.meshes.new(f"mvm-{key}")
        bm.to_mesh(mesh)
        bm.free()
        for poly in mesh.polygons:
            poly.use_smooth = True
        mesh.materials.append(None)  # one slot, linked per object, so every part can share the mesh
    return mesh


def _cylinder(bm):
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=24, radius1=1.0, radius2=1.0, depth=1.0)


def _cone(bm):
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=24, radius1=1.0, radius2=0.0, depth=1.0)


def _frustum(bm):
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=24, radius1=1.0, radius2=0.84, depth=1.0)


def _cube(bm):
    bmesh.ops.create_cube(bm, size=1.0)


def _sphere(bm):
    bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=12, radius=1.0)


def _dome(bm):
    _sphere(bm)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z < -1e-4], context="VERTS")


def _torus(ratio: float):
    def build(bm):
        major, minor = 32, 8
        rings = []
        for i in range(major):
            a = math.tau * i / major
            ring = []
            for j in range(minor):
                b = math.tau * j / minor
                r = 1.0 + ratio * math.cos(b)
                ring.append(bm.verts.new((r * math.cos(a), r * math.sin(a), ratio * math.sin(b))))
            rings.append(ring)
        for i in range(major):
            for j in range(minor):
                bm.faces.new((rings[i][j], rings[i][(j + 1) % minor], rings[(i + 1) % major][(j + 1) % minor], rings[(i + 1) % major][j]))

    return build


def _shaped(make):
    def build(bm):
        points, faces = make()
        verts = [bm.verts.new(p) for p in points]
        for f in faces:
            bm.faces.new([verts[i] for i in f])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    return build


SHAPES = {"cyl": _cylinder, "cone": _cone, "frustum": _frustum, "cube": _cube, "sphere": _sphere, "dome": _dome, "capcrown": _shaped(headwear.crown), "cappeak": _shaped(headwear.peak), "capstrap": _shaped(headwear.strap)}


def part(name: str, parent, shape: str, loc, scale, mat, rot=(0.0, 0.0, 0.0)):
    """A solid placed in the parent's frame. `scale` is the radii for a sphere, cylinder or cone (its last value is the full length) and the full sizes for a cube."""
    mesh = _solid_mesh(shape, SHAPES[shape]) if shape in SHAPES else _solid_mesh(shape, _torus(float(shape.split(":")[1])))
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = parent
    obj.location = loc
    obj.scale = scale
    obj.rotation_euler = rot
    obj.material_slots[0].link = "OBJECT"
    obj.material_slots[0].material = mat
    return obj


def torus(name: str, parent, loc, major: float, minor: float, mat, rot=(0.0, 0.0, 0.0)):
    return part(name, parent, f"torus:{round(minor / major, 3)}", loc, (major, major, major), mat, rot)


def between(name: str, parent, a, b, radius: float, mat, shape: str = "cyl"):
    """A cylinder (or cone) running from point a to point b in the parent's frame."""
    a, b = Vector(a), Vector(b)
    d = b - a
    obj = part(name, parent, shape, (a + b) / 2, (radius, radius, d.length), mat)
    obj.rotation_mode = "QUATERNION"
    obj.rotation_quaternion = d.to_track_quat("Z", "Y")
    return obj


def thread(name: str, parent, points, radius: float, mat):
    """A thin line through the points: a seam, a row of stitches or a wire."""
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions, curve.bevel_depth, curve.bevel_resolution, curve.use_fill_caps = "3D", radius, 2, True
    line = curve.splines.new("POLY")
    line.points.add(len(points) - 1)
    line.points.foreach_set("co", [x for p in points for x in (*p, 1.0)])
    line.use_smooth = True
    curve.materials.append(mat)
    obj = bpy.data.objects.new(name, curve)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = parent
    return obj


def _mat(fig, name: str, color: str, rough: float = 0.6, metal: float = 0.0):
    if getattr(fig, "real", False) and name in CLOTHS and (getattr(fig, "hat", None) in ("beanie", "cap") or not name.startswith("hat")):
        return materials.cloth(f"{fig.name}-{name}", color, 0.9, folds=0.12 if getattr(fig, "hat", None) == "cap" and name.startswith("hat") else 1.0)  # a cap is stiff
    return materials.principled(f"{fig.name}-{name}", color, rough, metal)


def _shade(color: str, d: int) -> str:
    h = color.lstrip("#")
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(h[i : i + 2], 16) + d)) for i in (0, 2, 4))


# ------------------------------------------------------------------ hats


def add_hat(fig, hat: str, colors: dict) -> None:
    H = fig.h
    main = _mat(fig, "hatmain", colors["accent"], *((0.35, 0.9) if hat == "helmet" else (0.7, 0.0)))
    band = _mat(fig, "hatband", _shade(colors["accent"], -50), 0.6)
    head, n = fig.head, f"{fig.name}-hat"
    # The skull is about 0.047 H wide and 0.062 H deep, topping out at 0.145 H; hats sit on the hair, a touch larger.
    if hat == "cowboy":
        part(f"{n}-brim", head, "cyl", (0, 0.0, 0.106 * H), (0.13 * H, 0.108 * H, 0.005 * H), main)
        part(f"{n}-curlL", head, "sphere", (0.118 * H, 0.0, 0.112 * H), (0.024 * H, 0.07 * H, 0.006 * H), main, (0, math.radians(-30), 0))
        part(f"{n}-curlR", head, "sphere", (-0.118 * H, 0.0, 0.112 * H), (0.024 * H, 0.07 * H, 0.006 * H), main, (0, math.radians(30), 0))
        part(f"{n}-crown", head, "frustum", (0, 0.004 * H, 0.14 * H), (0.06 * H, 0.074 * H, 0.066 * H), main)
        part(f"{n}-band", head, "cyl", (0, 0.004 * H, 0.116 * H), (0.062 * H, 0.076 * H, 0.012 * H), band)
    elif hat == "beanie":
        part(f"{n}-dome", head, "dome", (0, 0.004 * H, 0.1 * H), (0.056 * H, 0.071 * H, 0.054 * H), main)
        part(f"{n}-cuff", head, "cyl", (0, 0.004 * H, 0.1 * H), (0.058 * H, 0.073 * H, 0.02 * H), band)
        part(f"{n}-pom", head, "sphere", (0, 0.004 * H, 0.158 * H), (0.016 * H,) * 3, _mat(fig, "hatpom", _shade(colors["accent"], 40), 0.9))
    elif hat == "cap":
        # A baseball cap: six panels with a button on top, a curved peak with rows of stitching, and a strap at the back.
        for shape, mat in (("capcrown", main), ("cappeak", band), ("capstrap", band)):
            part(f"{n}-{shape}", head, shape, (0, 0, 0), (H, H, H), mat)
        sewn = _mat(fig, "hatsewn", _shade(colors["accent"], -28), 0.9)
        for line in headwear.seams():
            thread(f"{n}-seam", head, line * H, 0.0005 * H, sewn)
        for line in headwear.stitches():
            thread(f"{n}-stitch", head, line * H, 0.00028 * H, sewn)
        for x, y, z in headwear.eyelets():
            out = Vector((x / headwear.RX**2, (y - headwear.MID) / headwear.RY**2, (z - 0.095) / 0.061**2))
            torus(f"{n}-eyelet", head, (x * H, y * H, z * H), 0.0019 * H, 0.0006 * H, sewn, out.to_track_quat("Z", "Y").to_euler())
        part(f"{n}-button", head, "sphere", (0, headwear.MID * H, headwear.TOP * H), (0.0062 * H, 0.0062 * H, 0.003 * H), band)
    elif hat == "top_hat":
        part(f"{n}-brim", head, "cyl", (0, 0.0, 0.108 * H), (0.082 * H, 0.094 * H, 0.005 * H), main)
        part(f"{n}-crown", head, "cyl", (0, 0.004 * H, 0.16 * H), (0.054 * H, 0.068 * H, 0.1 * H), main)
        part(f"{n}-band", head, "cyl", (0, 0.004 * H, 0.122 * H), (0.056 * H, 0.07 * H, 0.016 * H), band)
    elif hat == "beret":
        part(f"{n}-body", head, "sphere", (-0.006 * H, 0.0, 0.118 * H), (0.075 * H, 0.09 * H, 0.03 * H), main, (math.radians(-6), 0, math.radians(-8)))
        part(f"{n}-stem", head, "sphere", (-0.012 * H, 0.0, 0.148 * H), (0.007 * H,) * 3, band)
    elif hat == "helmet":
        # An ancient crested helmet: a dome that comes down over the back of the head, cheek guards, a nose guard and a plume.
        part(f"{n}-dome", head, "sphere", (0, 0.006 * H, 0.098 * H), (0.056 * H, 0.072 * H, 0.062 * H), main)
        part(f"{n}-back", head, "sphere", (0, 0.04 * H, 0.056 * H), (0.05 * H, 0.04 * H, 0.05 * H), main)
        part(f"{n}-brow", head, "cyl", (0, 0.004 * H, 0.112 * H), (0.058 * H, 0.074 * H, 0.012 * H), band)
        for sx in (-1, 1):
            part(f"{n}-cheek", head, "sphere", (sx * 0.05 * H, -0.006 * H, 0.062 * H), (0.008 * H, 0.03 * H, 0.04 * H), main)
        part(f"{n}-nose", head, "cube", (0, -0.066 * H, 0.09 * H), (0.008 * H, 0.004 * H, 0.05 * H), band)
        plume = _mat(fig, "plume", colors["top"], 0.85)
        for k in range(7):
            u = k / 6
            part(f"{n}-plume", head, "sphere", (0, (-0.03 + 0.1 * u) * H, (0.168 + 0.03 * math.sin(math.pi * u)) * H), (0.008 * H, 0.018 * H, (0.02 + 0.016 * math.sin(math.pi * u)) * H), plume)
    elif hat == "BoM-headband":
        part(f"{n}-band", head, "cyl", (0, 0.004 * H, 0.106 * H), (0.056 * H, 0.071 * H, 0.013 * H), main)
    elif hat == "BoM-headscarf":
        cloth = _mat(fig, "hatscarf", "#e6dcc6", 0.9)
        part(f"{n}-dome", head, "dome", (0, 0.004 * H, 0.1 * H), (0.056 * H, 0.071 * H, 0.054 * H), cloth)
        part(f"{n}-cord", head, "cyl", (0, 0.004 * H, 0.104 * H), (0.058 * H, 0.073 * H, 0.01 * H), main)
        part(f"{n}-fall", head, "sphere", (0, 0.045 * H, 0.05 * H), (0.058 * H, 0.034 * H, 0.085 * H), cloth)
    elif hat == "sun_hat":
        part(f"{n}-brim", head, "cyl", (0, 0.0, 0.106 * H), (0.17 * H, 0.17 * H, 0.004 * H), _mat(fig, "hatbrim", _shade(colors["accent"], 25), 0.8))
        part(f"{n}-crown", head, "sphere", (0, 0.004 * H, 0.112 * H), (0.058 * H, 0.074 * H, 0.05 * H), main)
        part(f"{n}-band", head, "cyl", (0, 0.004 * H, 0.108 * H), (0.06 * H, 0.076 * H, 0.012 * H), band)


# ------------------------------------------------------------------ accessories


def add_accessories(fig, accessories: list[str], colors: dict) -> None:
    H, head = fig.h, fig.head
    n = f"{fig.name}-acc"
    ink = _mat(fig, "frame", "#16161c", 0.35, 0.6)
    eye_x, eye_z, front = 0.0185 * (0.95 if fig.gender == "female" else 1.0) * H, 0.098 * H, -0.0555 * H
    # A lifelike head is measured (see Human._handles), since faces differ in width; the simple figure's is always the same.
    fit = getattr(fig, "head_fit", None)
    if fit:
        eye_x = fit[0] * H
    ear_x = fit[2] * H if fit else 0.05 * H

    def frame(half: float, thick: float) -> None:
        """What holds a pair of lenses: the bridge, and an arm to each ear."""
        arm = [(0.0465 * H, 0.0, 0.092 * H)]
        if fit:  # round the corner, along the temple, over the top of the ear and down behind it
            corner = (max(fit[1] * H + 0.0018 * H, eye_x + half), front + 0.006 * H, eye_z)
            over = fig.temple(corner, thick)
            arm = [corner, (max(corner[0], ear_x - 0.004 * H), 0.0, 0.092 * H)] if over is None else over
        for sx in (-1, 1):
            thread(f"{n}-arm", head, [(sx * (eye_x + half), front, eye_z), *((sx * x, y, z) for x, y, z in arm)], thick, ink)
        between(f"{n}-bridge", head, (-eye_x + half, front, eye_z), (eye_x - half, front, eye_z), thick, ink)

    for a in accessories:
        if a == "glasses":
            for sx in (-1, 1):
                torus(f"{n}-lens", head, (sx * eye_x, front, eye_z), 0.0105 * H, 0.0013 * H, ink, (math.radians(90), 0, 0))
            frame(0.0105 * H, 0.0011 * H)
        elif a == "rectangular_glasses":
            for sx in (-1, 1):
                rim = [(sx * eye_x + x * H, front, eye_z - 0.0006 * H + z * H) for x, z in headwear.rectangle(0.0128, 0.0083, 0.0024)]
                thread(f"{n}-lens", head, rim, 0.0014 * H, ink)
            frame(0.0128 * H, 0.0012 * H)
        elif a == "sunglasses":
            glass = materials.principled(f"{fig.name}-shade", "#101018", 0.12, 0.2)
            for sx in (-1, 1):
                part(f"{n}-lens", head, "sphere", (sx * eye_x, front, eye_z), (0.0125 * H, 0.0022 * H, 0.0095 * H), glass)
            frame(0.0125 * H, 0.0012 * H)
        elif a == "headphones":
            cup = _mat(fig, "cups", colors["accent"], 0.4)
            wide = ear_x + 0.001 * H if fit else 0.058 * H
            pts = [Vector((math.cos(k * math.pi / 10) * -wide, 0.0, 0.07 * H + math.sin(k * math.pi / 10) * 0.075 * H)) for k in range(11)]
            for p0, p1 in zip(pts, pts[1:]):
                between(f"{n}-band", head, p0, p1, 0.0045 * H, ink)
            for sx in (-1, 1):
                part(f"{n}-cup", head, "cyl", (sx * (wide + 0.002 * H), 0.004 * H, 0.078 * H), (0.021 * H, 0.021 * H, 0.016 * H), cup, (0, math.radians(90), 0))
        elif a == "scarf":
            cloth = _mat(fig, "scarf", colors["accent"], 0.9)
            torus(f"{n}-wrap", fig.spine, (0, 0.004 * H, (TORSO_LEN + 0.002) * H), 0.043 * H, 0.015 * H, cloth)
            part(f"{n}-tail", fig.spine, "sphere", (0.03 * H, -0.052 * H, (TORSO_LEN - 0.05) * H), (0.014 * H, 0.006 * H, 0.055 * H), cloth, (math.radians(-6), 0, math.radians(8)))
        elif a == "backpack":
            pack = _mat(fig, "pack", colors["accent"], 0.75)
            part(f"{n}-pack", fig.spine, "sphere", (0, 0.098 * H, 0.2 * H), (0.075 * H, 0.04 * H, 0.085 * H), pack)
            part(f"{n}-pocket", fig.spine, "sphere", (0, 0.133 * H, 0.17 * H), (0.05 * H, 0.014 * H, 0.04 * H), _mat(fig, "packpocket", _shade(colors["accent"], -35), 0.8))


# ------------------------------------------------------------------ outfit details


def add_outfit_details(fig, outfit: str, colors: dict) -> None:
    H, spine = fig.h, fig.spine
    n = f"{fig.name}-fit"
    top = colors["top"]
    if outfit == "jacket":
        cloth = _mat(fig, "jacketcollar", _shade(top, -18), 0.85)
        part(f"{n}-collar", spine, "sphere", (0, 0.006 * H, (TORSO_LEN - 0.006) * H), (0.074 * H, 0.058 * H, 0.022 * H), cloth)
        part(f"{n}-zip", spine, "cube", (0, -0.0805 * H, 0.17 * H), (0.004 * H, 0.002 * H, 0.2 * H), _mat(fig, "zip", "#c9c9cf", 0.3, 0.9))
    elif outfit == "suit":
        shirt = _mat(fig, "shirt", "#f2efe8", 0.7)
        tie = _mat(fig, "tie", colors["accent"], 0.6)
        part(f"{n}-shirt", spine, "sphere", (0, -0.062 * H, (TORSO_LEN - 0.055) * H), (0.026 * H, 0.02 * H, 0.06 * H), shirt)
        part(f"{n}-tie", spine, "cone", (0, -0.0815 * H, (TORSO_LEN - 0.11) * H), (0.012 * H, 0.004 * H, 0.1 * H), tie, (math.pi, 0, 0))
        for sx in (-1, 1):
            part(f"{n}-lapel", spine, "sphere", (sx * 0.03 * H, -0.075 * H, (TORSO_LEN - 0.075) * H), (0.012 * H, 0.008 * H, 0.06 * H), _mat(fig, "lapel", _shade(top, -22), 0.85), (0, math.radians(sx * 12), math.radians(-sx * 14)))
    elif outfit == "armor":
        # A bronze cuirass over the chest and belly, a rim at the neck, shoulder guards, bracers, greaves, and a ring of leather strips at the hips.
        metal = _mat(fig, "armor", colors["accent"], 0.32, 0.85)
        leather = _mat(fig, "armor-leather", colors["bottom"], 0.8)
        shoulder_x = SHOULDER_X * fig.gender_scale() * H
        if not getattr(fig, "real", False):  # a lifelike figure's breastplate is shaped to the body instead
            part(f"{n}-chest", spine, "sphere", (0, -0.008 * H, 0.185 * H), (0.126 * H, 0.09 * H, 0.118 * H), metal)
            part(f"{n}-belly", spine, "sphere", (0, -0.004 * H, 0.085 * H), (0.108 * H, 0.078 * H, 0.07 * H), metal)
            part(f"{n}-rim", spine, "torus:0.14", (0, 0.004 * H, (TORSO_LEN - 0.012) * H), (0.058 * H, 0.05 * H, 0.058 * H), metal)
        part(f"{n}-belt", spine, "torus:0.1", (0, 0, 0.012 * H), (0.114 * H, 0.084 * H, 0.114 * H), leather)
        for sx in (-1, 1) if not getattr(fig, "real", False) else ():
            part(f"{n}-pauldron", spine, "sphere", (sx * shoulder_x, 0, SHOULDER_Z * H), (0.054 * H, 0.054 * H, 0.046 * H), metal)
        for side in ("L", "R"):
            part(f"{n}-bracer", fig.elbow[side], "cyl", (0, 0, -0.08 * H), (0.027 * H, 0.027 * H, 0.11 * H), metal)
            part(f"{n}-greave", fig.knee[side], "cyl", (0, 0, -0.12 * H), (0.035 * H, 0.037 * H, 0.17 * H), metal)
        for k in range(14):
            a = math.tau * k / 14
            part(f"{n}-strip", fig.pelvis, "cube", (0.126 * H * math.cos(a), 0.096 * H * math.sin(a), -0.045 * H), (0.036 * H, 0.006 * H, 0.12 * H), leather, (0, 0, a - math.pi / 2))
    elif outfit == "robe":
        # A sash knotted at the waist, with its ends hanging; the robe's skirt is the Figure's flared panel.
        sash = _mat(fig, "sash", colors["accent"], 0.7)
        part(f"{n}-sash", spine, "torus:0.14", (0, 0, 0.075 * H), (0.1 * H, 0.078 * H, 0.1 * H), sash)
        part(f"{n}-knot", spine, "sphere", (0.03 * H, -0.078 * H, 0.075 * H), (0.018 * H, 0.01 * H, 0.016 * H), sash)
        for dx, lean in ((0.02, 4), (0.045, -5)):
            part(f"{n}-end", spine, "sphere", (dx * H, -0.082 * H, 0.012 * H), (0.011 * H, 0.004 * H, 0.06 * H), sash, (0, math.radians(lean), 0))
        part(f"{n}-neck", spine, "sphere", (0, -0.062 * H, (TORSO_LEN - 0.05) * H), (0.022 * H, 0.014 * H, 0.05 * H), _mat(fig, "robeneck", _shade(top, -30), 0.85))
    elif outfit == "overalls":
        denim = _mat(fig, "bib", colors["bottom"], 0.85)
        part(f"{n}-bib", spine, "sphere", (0, -0.066 * H, 0.19 * H), (0.075 * H, 0.016 * H, 0.1 * H), denim)
        for sx in (-1, 1):
            between(f"{n}-strap", spine, (sx * 0.05 * H, -0.07 * H, 0.27 * H), (sx * 0.065 * H, 0.0, (TORSO_LEN - 0.01) * H), 0.008 * H, denim)


# ------------------------------------------------------------------ held items


def _guitar_body(name: str, parent, k: float, sides, top):
    """An acoustic guitar's body: the waisted outline, 9 cm deep, lying along Z with its faces along Y."""
    points = ((-0.25, 0.0), (-0.24, 0.085), (-0.2, 0.152), (-0.135, 0.185), (-0.06, 0.175), (0.01, 0.138), (0.065, 0.122), (0.125, 0.134), (0.175, 0.138), (0.215, 0.116), (0.24, 0.066), (0.248, 0.0))
    full = [*points, *[(z, -x) for z, x in reversed(points[1:-1])]]
    ring, n = [], len(full)
    for i in range(n):  # a smooth curve through the points
        a, b, c, e = (full[(i + q) % n] for q in (-1, 0, 1, 2))
        for q in range(6):
            u = q / 6
            z, x = (0.5 * (2 * b[w] + (c[w] - a[w]) * u + (2 * a[w] - 5 * b[w] + 4 * c[w] - e[w]) * u**2 + (3 * b[w] - a[w] - 3 * c[w] + e[w]) * u**3) for w in (0, 1))
            ring.append((x * k, z * k))
    bm = bmesh.new()
    d = 0.046 * k
    front, back = ([bm.verts.new((x, y, z)) for x, z in ring] for y in (-d, d))
    for face in (list(reversed(front)), back):
        bm.faces.new(face).material_index = 1
    for i in range(len(ring)):
        q = (i + 1) % len(ring)
        bm.faces.new((front[i], front[q], back[q], back[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(sides)
    mesh.materials.append(top)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = parent
    bevel = obj.modifiers.new("edge", "BEVEL")
    bevel.width, bevel.segments = 0.004 * k, 2
    return obj


class Held:
    """Something carried in the near (right) hand, or a guitar slung on the body. The grip stays upright as the arm swings."""

    def __init__(self, fig, kind: str, colors: dict):
        self.fig, self.kind, self.colors = fig, kind, colors
        before = set(bpy.data.objects)
        self.grip = None
        self.tilt = 0.0
        self.tilt_y = 0.0
        H = fig.h
        if kind == "guitar":
            self._guitar()
        else:
            from .figure import pivot  # figure.py imports this module for the wearables

            self.grip = pivot(f"{fig.name}-grip", fig.wrist["R"], (0.0, 0.0, -0.03 * H))
            self._build(kind)
        self.objects = list(set(bpy.data.objects) - before)
        self.visible = True

    def _build(self, kind: str) -> None:
        fig, g, H, c = self.fig, self.grip, self.fig.h, self.colors
        n = f"{fig.name}-{kind}"
        accent = _mat(fig, f"{kind}-main", c["accent"], 0.55)
        dark = _mat(fig, f"{kind}-dark", _shade(c["bottom"], -15), 0.5, 0.3)
        real = getattr(fig, "real", False)  # held in a closed hand (see grip.py), so handles have to be where the fingers are
        if kind == "umbrella":
            self.tilt_y = 12.0  # leans over the head, which is toward the middle of the body
            between(f"{n}-shaft", g, (0, 0, -0.09 * H), (0, 0, 0.62 * H), 0.004 * H, dark)
            part(f"{n}-canopy", g, "cone", (0, 0, 0.61 * H), (0.21 * H, 0.21 * H, 0.1 * H), accent)
            part(f"{n}-tip", g, "sphere", (0, 0, 0.665 * H), (0.008 * H,) * 3, dark)
            torus(f"{n}-hook", g, (0.014 * H, 0, -0.095 * H), 0.014 * H, 0.0035 * H, dark, (math.radians(90), 0, 0))
        elif kind == "suitcase" and real:
            for sx in (-1, 1):
                between(f"{n}-post", g, (sx * 0.032 * H, 0, 0.0), (sx * 0.038 * H, 0, -0.034 * H), 0.004 * H, dark)
            between(f"{n}-handle", g, (-0.034 * H, 0, 0), (0.034 * H, 0, 0), 0.0065 * H, dark)
            part(f"{n}-case", g, "cube", (0, 0, -0.105 * H), (0.23 * H, 0.055 * H, 0.15 * H), accent)
            for sx in (-1, 1):
                part(f"{n}-strap", g, "cube", (sx * 0.07 * H, 0, -0.105 * H), (0.014 * H, 0.0575 * H, 0.1525 * H), dark)
        elif kind == "suitcase":
            part(f"{n}-case", g, "cube", (0, 0, -0.145 * H), (0.1 * H, 0.04 * H, 0.08 * H), accent)
            torus(f"{n}-handle", g, (0, 0, -0.098 * H), 0.024 * H, 0.004 * H, dark, (math.radians(90), 0, 0))
            part(f"{n}-latch", g, "cube", (0, -0.0205 * H, -0.145 * H), (0.03 * H, 0.002 * H, 0.012 * H), _mat(fig, "latch", "#d8c070", 0.3, 0.9))
        elif kind == "microphone":
            between(f"{n}-handle", g, (0, 0, -0.045 * H), (0, 0, 0.052 * H), (0.0078 if real else 0.0072) * H, dark)
            part(f"{n}-ball", g, "sphere", (0, 0, 0.062 * H), (0.0135 * H,) * 3, _mat(fig, "micball", "#b9bcc6", 0.35, 0.8))
        elif kind == "flowers" and real:
            stem = _mat(fig, "stem", "#3f7a3f", 0.8)
            between(f"{n}-stems", g, (0, 0, -0.05 * H), (0, 0, 0.03 * H), 0.0085 * H, stem)
            part(f"{n}-wrap", g, "cone", (0, 0, 0.058 * H), (0.034 * H, 0.034 * H, 0.075 * H), _mat(fig, "wrap", "#f2ecdb", 0.8), (math.pi, 0, 0))
            for k, (dx, dy, dz, col) in enumerate(((0, 0, 0.125, "#e05a8a"), (0.022, 0.008, 0.112, "#f1c4d6"), (-0.022, -0.006, 0.114, "#e9b949"), (0.004, -0.022, 0.11, "#c8506e"), (-0.004, 0.022, 0.112, "#f4ead8"))):
                between(f"{n}-stem", g, (0, 0, 0.04 * H), (dx * H, dy * H, dz * H), 0.002 * H, stem)
                part(f"{n}-bloom", g, "sphere", (dx * H, dy * H, (dz + 0.004) * H), (0.017 * H, 0.017 * H, 0.012 * H), _mat(fig, f"bloom{k}", col, 0.7))
        elif kind == "flowers":
            self.tilt = -10.0
            part(f"{n}-wrap", g, "cone", (0, 0, 0.0), (0.03 * H, 0.03 * H, 0.08 * H), _mat(fig, "wrap", "#f2ecdb", 0.8), (math.pi, 0, 0))
            for k, (dx, dy, dz, col) in enumerate(((0, 0, 0.095, "#e05a8a"), (0.02, 0.006, 0.085, "#f1c4d6"), (-0.02, -0.004, 0.088, "#3fb59a"))):
                between(f"{n}-stem", g, (0, 0, 0.03 * H), (dx * H, dy * H, dz * H), 0.002 * H, _mat(fig, "stem", "#3f7a3f", 0.8))
                part(f"{n}-bloom", g, "sphere", (dx * H, dy * H, (dz + 0.008) * H), (0.017 * H, 0.017 * H, 0.011 * H), _mat(fig, f"bloom{k}", col, 0.7))
        elif kind == "lantern":
            glow = materials.emissive(f"{fig.name}-lantern-glow", "#ffcf7a", 10.0)
            if real:  # a bar to hold, and wires down to the lid
                between(f"{n}-bar", g, (-0.03 * H, 0, 0), (0.03 * H, 0, 0), 0.005 * H, dark)
                for sx in (-1, 1):
                    between(f"{n}-wire", g, (sx * 0.029 * H, 0, 0), (sx * 0.022 * H, 0, -0.065 * H), 0.0015 * H, dark)
            else:
                between(f"{n}-rope", g, (0, 0, 0.0), (0, 0, -0.06 * H), 0.002 * H, dark)
            part(f"{n}-cap", g, "cyl", (0, 0, -0.065 * H), (0.026 * H, 0.026 * H, 0.008 * H), dark)
            part(f"{n}-glass", g, "cyl", (0, 0, -0.1 * H), (0.022 * H, 0.022 * H, 0.062 * H), glow)
            part(f"{n}-base", g, "cyl", (0, 0, -0.136 * H), (0.026 * H, 0.026 * H, 0.008 * H), dark)
            light = bpy.data.lights.new(f"{n}-light", "POINT")
            light.energy, light.color, light.shadow_soft_size, light.use_shadow = 18.0, (1.0, 0.78, 0.45), 0.05 * H, False
            lamp = bpy.data.objects.new(f"{n}-lamp", light)
            bpy.context.scene.collection.objects.link(lamp)
            lamp.parent, lamp.location = g, (0, 0, -0.1 * H)
        elif kind == "book":
            self.tilt = -16.0
            if real:
                part(f"{n}-cover", g, "cube", (0, 0, 0.022 * H), (0.085 * H, 0.013 * H, 0.125 * H), accent)
                part(f"{n}-pages", g, "cube", (-0.002 * H, 0, 0.022 * H), (0.085 * H, 0.0095 * H, 0.121 * H), _mat(fig, "pages", "#f2ecdb", 0.9))
                return
            part(f"{n}-cover", g, "cube", (0, -0.002 * H, 0.04 * H), (0.1 * H, 0.012 * H, 0.15 * H), accent)
            part(f"{n}-pages", g, "cube", (0, -0.004 * H, 0.04 * H), (0.09 * H, 0.009 * H, 0.14 * H), _mat(fig, "pages", "#f2ecdb", 0.9))
        elif kind == "phone":
            self.tilt = -14.0
            if real:
                part(f"{n}-body", g, "cube", (0, 0, 0.012 * H), (0.041 * H, 0.0048 * H, 0.085 * H), _mat(fig, "phonebody", "#15151c", 0.3, 0.5))
                part(f"{n}-screen", g, "cube", (0, -0.0025 * H, 0.012 * H), (0.038 * H, 0.0006 * H, 0.081 * H), materials.emissive(f"{fig.name}-screen", "#bfe3ff", 2.0))
                return
            part(f"{n}-body", g, "cube", (0, -0.004 * H, 0.03 * H), (0.034 * H, 0.005 * H, 0.068 * H), _mat(fig, "phonebody", "#15151c", 0.3, 0.5))
            part(f"{n}-screen", g, "cube", (0, -0.0072 * H, 0.03 * H), (0.03 * H, 0.001 * H, 0.06 * H), materials.emissive(f"{fig.name}-screen", "#bfe3ff", 2.0))
        elif kind == "flag":
            between(f"{n}-pole", g, (0, 0, -0.1 * H), (0, 0, 0.7 * H), 0.005 * H, dark)
            part(f"{n}-cloth", g, "cube", (-0.15 * H, 0, 0.62 * H), (0.3 * H, 0.003 * H, 0.17 * H), accent)
            part(f"{n}-finial", g, "sphere", (0, 0, 0.71 * H), (0.01 * H,) * 3, _mat(fig, "finial", _shade(c["accent"], 30), 0.4, 0.5))
        elif kind == "shield":
            # Face on to the side of the arm, like a round shield strapped to the forearm.
            self.tilt = 0.0
            if real:  # a bar across the back to hold; the disc stands off the knuckles, facing out from the back of the hand
                from .figure import pivot

                bar = _mat(fig, "shield-bar", _shade(c["bottom"], -15), 0.6)
                between(f"{n}-bar", g, (0, 0, -0.05 * H), (0, 0, 0.05 * H), 0.007 * H, bar)
                for sz in (-1, 1):
                    between(f"{n}-post", g, (0, 0, sz * 0.05 * H), (0, 0.045 * H, sz * 0.06 * H), 0.006 * H, bar)
                g = pivot(f"{n}-face", g, (0, 0, 0))
                g.rotation_euler = (0, 0, math.radians(-90))
                g.location = (0, -0.012 * H, 0)
            rim = _mat(fig, "shield-rim", _shade(c["accent"], -35), 0.4, 0.8)
            part(f"{n}-disc", g, "cyl", (-0.06 * H, 0, 0.0), (0.17 * H, 0.17 * H, 0.014 * H), accent, (0, math.radians(90), 0))
            torus(f"{n}-rim", g, (-0.066 * H, 0, 0.0), 0.17 * H, 0.012 * H, rim, (0, math.radians(90), 0))
            part(f"{n}-boss", g, "sphere", (-0.075 * H, 0, 0.0), (0.03 * H, 0.04 * H, 0.04 * H), _mat(fig, "shield-boss", _shade(c["accent"], 30), 0.3, 0.9))
            for rot in (0.0, math.pi / 2):
                part(f"{n}-spoke", g, "cube", (-0.0705 * H, 0, 0.0), (0.004 * H, 0.26 * H, 0.016 * H), rim, (rot, 0, 0))
        elif kind == "sword":
            self.tilt = 9.0  # leans a little forward
            steel = _mat(fig, "steel", "#cfd5de", 0.25, 0.9)
            gold = _mat(fig, "swordgold", "#d9b24a", 0.35, 0.8)
            part(f"{n}-blade", g, "cube", (0, 0, 0.37 * H), (0.026 * H, 0.006 * H, 0.62 * H), steel)
            part(f"{n}-tip", g, "cone", (0, 0, 0.7 * H), (0.013 * H, 0.004 * H, 0.06 * H), steel)
            part(f"{n}-guard", g, "cube", (0, 0, 0.058 * H), (0.11 * H, 0.016 * H, 0.016 * H), gold)
            part(f"{n}-grip", g, "cyl", (0, 0, 0.0), (0.008 * H, 0.008 * H, 0.1 * H), dark)
            part(f"{n}-pommel", g, "sphere", (0, 0, -0.055 * H), (0.016 * H,) * 3, gold)
        elif kind == "balloon":
            between(f"{n}-string", g, (0, 0, 0.0), (0.02 * H, 0, 0.4 * H), 0.0012 * H, _mat(fig, "string", "#20202a", 0.6))
            part(f"{n}-balloon", g, "sphere", (0.02 * H, 0, 0.47 * H), (0.065 * H, 0.065 * H, 0.08 * H), _mat(fig, "balloon", c["accent"], 0.2))
        elif kind == "cup":
            if real:  # a tumbler: an ear would go through the hand that is round it
                part(f"{n}-mug", g, "cyl", (0, 0, 0.004 * H), (0.0195 * H, 0.0195 * H, 0.06 * H), accent)
                part(f"{n}-drink", g, "cyl", (0, 0, 0.0342 * H), (0.017 * H, 0.017 * H, 0.0006 * H), _mat(fig, "drink", "#3a2114", 0.2))
                return
            part(f"{n}-mug", g, "cyl", (0, 0, 0.0), (0.02 * H, 0.02 * H, 0.04 * H), accent)
            torus(f"{n}-ear", g, (0.022 * H, 0, 0.0), 0.011 * H, 0.0035 * H, accent, (math.radians(90), 0, 0))

    def _guitar(self) -> None:
        """Slung across the body, face to the front, with the neck running out to the left hand."""
        from mathutils import Euler, Matrix

        fig, H, c = self.fig, self.fig.h, self.colors
        wood = _mat(fig, "guitar", c["accent"], 0.4)
        dark = _mat(fig, "guitar-dark", _shade(c["bottom"], -25), 0.5)
        # Where the far hand ends up, in the spine's frame, from the same rotations Figure.apply gives the arm.
        sh = Vector((SHOULDER_X * fig.gender_scale() * H, 0.0, SHOULDER_Z * H))
        upper = Euler((math.radians(-GUITAR_ARM[0]), math.radians(-GUITAR_ABDUCT), 0.0), "XYZ").to_matrix()
        fore = Euler((math.radians(-GUITAR_ARM[1]), 0.0, 0.0), "XYZ").to_matrix()
        hand = sh + upper @ Vector((0.0, 0.0, -UPPER_ARM * H)) + upper @ fore @ Vector((0.0, 0.0, -(FORE_ARM + 0.03) * H))
        centre = Vector((0.0, -0.105 * H, 0.04 * H))
        self.neck, self.strings = hand, centre  # where the hands go, in the spine's frame
        axis = (hand - centre).normalized()
        front = Vector((0.0, -1.0, 0.0))
        y_axis = (front - axis * front.dot(axis)).normalized()  # the thin direction: the guitar's face looks to the front
        x_axis = y_axis.cross(axis)
        quat = Matrix((x_axis, y_axis, axis)).transposed().to_quaternion()
        body = _guitar_body(f"{fig.name}-guitar-body", fig.spine, H / 1.75, wood, _mat(fig, "guitar-top", _shade(c["accent"], 28), 0.3))
        body.location, body.rotation_mode, body.rotation_quaternion = centre, "QUATERNION", quat

        def put(name, shape, at, size, mat, rot=None):
            """Placed in the guitar's own frame: across the strings, out of its face (toward -y), along the neck."""
            k = H / 1.75
            o = part(f"{fig.name}-guitar-{name}", fig.spine, shape, centre + quat @ (Vector(at) * k), tuple(v * k for v in size), mat)
            o.rotation_mode = "QUATERNION"
            o.rotation_quaternion = quat @ rot if rot else quat
            return o

        # The face is on the side turned to the audience.
        out = -1.0 if (quat @ Vector((0.0, -1.0, 0.0))).dot(front) > 0 else 1.0
        flat = Euler((math.radians(90), 0, 0)).to_quaternion()
        reach = max((hand - centre).length / (H / 1.75) + 0.1, 0.6)
        black, metal = _mat(fig, "guitar-hole", "#0c0806", 0.5), _mat(fig, "guitar-metal", "#cfcabb", 0.25, 0.9)
        put("neck", "cube", (0, out * 0.036, (0.2 + reach) / 2), (0.05, 0.024, reach - 0.2), _mat(fig, "guitar-neck", "#5b3a22", 0.45))
        put("board", "cube", (0, out * 0.05, (0.13 + reach) / 2), (0.052, 0.006, reach - 0.13), dark)
        put("head", "cube", (0, out * 0.03, reach + 0.08), (0.074, 0.018, 0.17), _mat(fig, "guitar-neck", "#5b3a22", 0.45))
        put("hole", "cyl", (0, out * 0.0475, 0.09), (0.047, 0.047, 0.002), black, flat)
        put("bridge", "cube", (0, out * 0.051, -0.11), (0.13, 0.01, 0.026), dark)
        for k in range(6):
            x = (k - 2.5) * 0.0075
            put(f"string{k}", "cyl", (x, out * 0.058, (reach - 0.11) / 2), (0.0008 + 0.0002 * k, 0.0008 + 0.0002 * k, reach + 0.11), metal)
            put(f"peg{k}", "cyl", ((0.045 if k % 2 else -0.045), out * 0.03, reach + 0.03 + 0.045 * (k // 2)), (0.006, 0.006, 0.02), metal, Euler((0, math.radians(90), 0)).to_quaternion())
        strap = _mat(fig, "strap", "#171a2b", 0.8)
        between(f"{fig.name}-guitar-strap", fig.spine, (-SHOULDER_X * 0.7 * H, -0.075 * H, (TORSO_LEN - 0.01) * H), (0.04 * H, -0.09 * H, 0.04 * H), 0.004 * H, strap)

    def update(self, pose) -> None:
        """Keep the grip upright whatever the arm is doing: the arm's swing is undone about the sideways axis."""
        if self.grip is not None:
            self.grip.rotation_euler = (math.radians(pose.arm_r[0] + pose.arm_r[1] + self.tilt), math.radians(self.tilt_y), 0.0)

    def key(self, frame: int) -> None:
        if self.grip is not None:
            self.grip.keyframe_insert("rotation_euler", frame=frame)

    def show(self, frame: int, on: bool) -> None:
        """Put it in or out of sight from this frame on (an item handed over at a lyric line appears when it is)."""
        for obj in self.objects:
            obj.hide_render = not on
            obj.keyframe_insert("hide_render", frame=frame)
        self.visible = on


# ------------------------------------------------------------------ lyric symbols


def _extruded(name: str, outline, color: str, depth: float):
    """A thin solid from a flat outline in the XZ plane, `depth` thick along Y, facing -Y."""
    bm = bmesh.new()
    front = [bm.verts.new((x, -depth / 2, z)) for x, z in outline]
    back = [bm.verts.new((x, depth / 2, z)) for x, z in outline]
    bm.faces.new(list(reversed(front)))
    bm.faces.new(back)
    n = len(outline)
    for i in range(n):
        bm.faces.new((front[i], front[(i + 1) % n], back[(i + 1) % n], back[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(materials.principled(f"symbol-{color}", color, 0.45, emission=0.6))
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


class SymbolRig:
    """A symbol's solids under one empty, which is placed, sized and turned toward the camera each frame it is on."""

    def __init__(self, name: str):
        from .figure import pivot
        from .symbols import SYMBOLS

        before = set(bpy.data.objects)
        self.root = pivot(f"symbol-{name}", None)
        for i, (outline, color) in enumerate(SYMBOLS[name]):
            part_obj = _extruded(f"symbol-{name}-{i}", outline, color, 0.07)
            part_obj.parent = self.root
            part_obj.location.y = -0.004 * i  # later layers sit a hair in front of earlier ones
        self.objects = list(set(bpy.data.objects) - before)
        self.shown = None

    def hide(self, frame: int) -> None:
        """Scale to nothing; keys only when it changes."""
        if self.shown is not False:
            self.root.scale = (0.0, 0.0, 0.0)
            self.root.keyframe_insert("scale", frame=frame)
            self.shown = False

    def place(self, frame: int, location, size: float, yaw: float) -> None:
        self.root.location = location
        self.root.scale = (size, size, size)
        self.root.rotation_euler = (0.0, 0.0, yaw)
        for prop in ("location", "scale", "rotation_euler"):
            self.root.keyframe_insert(prop, frame=frame)
        self.shown = True
