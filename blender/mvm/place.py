"""Photographed places: a 360-degree HDR picture is the backdrop, the light and, laid out flat, the ground people stand on.

The ground is an ordinary matte surface whose colour is the photograph divided by the light the photograph casts, so lit by
that same light it looks exactly like the photograph - and goes darker where somebody's shadow falls on it.
"""

import json
import math

import bpy
import numpy as np

from . import assets

CAMERA_H = 1.6  # metres the panoramas were shot from, near enough
GROUND_R = 70.0
# Light level of the finished picture by time of day, and the tint when a daytime photograph has to stand in for it.
LEVEL = {"dawn": 0.95, "day": 1.6, "dusk": 0.9, "night": 0.3}
STAND_IN = {"night": (0.42, 0.58, 1.0), "dusk": (1.12, 0.88, 0.7), "dawn": (1.06, 0.9, 0.84), "day": (1.0, 1.0, 1.0)}
FOG = {"dawn": (0.82, 0.78, 0.76), "day": (0.86, 0.88, 0.9), "dusk": (0.62, 0.56, 0.58), "night": (0.3, 0.36, 0.48)}

# The colour light should have at each time of day, so that places photographed with different cameras belong to one film.
WHITE = {"dawn": (0.98, 0.99, 1.16), "day": (1.03, 1.0, 0.94), "dusk": (1.12, 0.97, 0.94), "night": (0.88, 1.0, 1.24)}
INDOORS = (1.06, 0.99, 0.92)
MATCH = 0.45  # how far each goes towards it: a place keeps some of its own colour
MOST = 1.14  # nor may a green wood or a red tent change anyone's skin by more than this


def white_balance(light, target, amount: float = MATCH) -> tuple[float, float, float]:
    """What to multiply a picture by, for light of one colour to move towards another without getting brighter or darker."""
    level = lambda c: 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    a, b = level(light), level(target)
    gain = [min(MOST, max(1 / MOST, ((t / b) / max(c / a, 1e-3)) ** amount)) for c, t in zip(light, target)]
    after = level([c / a * g for c, g in zip(light, gain)])
    return tuple(g / after for g in gain)


def measure(path, what: str = "ground_light") -> tuple[float, float, float]:
    """The light (irradiance / pi, per colour) the panorama casts on flat ground, or the average colour "around" it at eye
    height, which is what a camera sees; remembered beside the file."""
    note = path.with_suffix(".json")
    try:
        return tuple(json.loads(note.read_text())[what])
    except (OSError, ValueError, KeyError):
        pass
    img = bpy.data.images.load(str(path), check_existing=True)
    w, h = img.size
    px = np.empty(w * h * img.channels, dtype=np.float32)
    img.pixels.foreach_get(px)
    rows = px.reshape(h, w, img.channels)[..., :3].mean(1)  # rows run from straight down to straight up
    up = (np.arange(h) + 0.5) / h * np.pi - np.pi / 2
    weight = np.clip(np.sin(up), 0, None) * np.cos(up) * (np.pi / h) * 2 * np.pi / np.pi
    light = [max(float(x), 1e-4) for x in (rows * weight[:, None]).sum(0)]
    band = np.abs(up) < math.radians(35)
    # Each pixel counts for its colour, not its brightness, or the sun would be all there is.
    share = px.reshape(h, w, img.channels)[band][..., :3]
    share = share / np.maximum(share @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32), 1e-4)[..., None]
    around = (share.mean(1) * np.cos(up[band])[:, None]).sum(0) / np.cos(up[band]).sum()
    found = {"ground_light": light, "around": [float(x) for x in around]}
    note.write_text(json.dumps(found))
    return tuple(found[what])


class Place:
    """The world and ground for one scene. `turn` rotates the panorama so its best view lies behind the actors."""

    def __init__(self, scene, spec: dict, time_of_day: str, weather: str, view_yaw: float, lift: float = 1.0, people_dark: float = 0.0):
        self.path = assets.place(spec["id"])
        raw = measure(self.path)
        lum = 0.2126 * raw[0] + 0.7152 * raw[1] + 0.0722 * raw[2]
        indoors = spec["setting"] == "room"
        tint = (1.0, 1.0, 1.0)
        level = LEVEL[spec["time"]] if not indoors else 0.85 if spec["time"] != "night" else 0.6
        order = {"day": 3, "dawn": 2, "dusk": 2, "night": 1}
        if not indoors and order[time_of_day] < order[spec["time"]]:
            tint, level = STAND_IN[time_of_day], LEVEL[time_of_day] * (0.8 if time_of_day == "night" else 1.0)
        self.level = level * lift
        self.tint = tint
        seen = measure(self.path, "around")
        self.white = white_balance([c * t for c, t in zip(seen, tint)], INDOORS if indoors else WHITE[time_of_day])
        self.dark = max(0.0, min(1.0, (1.0 - self.level) / 0.7))  # how much help faces need from film lights
        self.strength = self.level / lum
        # Panorama column u looks along angle (0.5 - u) turns; the wanted one goes where the camera looks.
        self.turn = view_yaw - (0.5 - spec["view"]) * 2 * math.pi
        self.fog = 0.0 if indoors else 0.75 if weather == "fog" and spec["weather"] != "fog" else 0.0
        self.fog_color = tuple(c * self.level for c in FOG[time_of_day])
        self.wet = weather == "rain" and not indoors
        self.raw = raw
        self.people_dark = people_dark
        self._world(scene)
        self._ground(scene)

    def _panorama(self, nt, vector):
        """The photograph's colour in a direction."""
        rot = nt.nodes.new("ShaderNodeVectorRotate")
        rot.rotation_type = "Z_AXIS"
        rot.inputs["Angle"].default_value = -self.turn
        nt.links.new(vector, rot.inputs["Vector"])
        tex = nt.nodes.new("ShaderNodeTexEnvironment")
        tex.image = bpy.data.images.load(str(self.path), check_existing=True)
        nt.links.new(rot.outputs[0], tex.inputs["Vector"])
        return tex.outputs["Color"]

    def _scale(self, nt, color, by):
        node = nt.nodes.new("ShaderNodeVectorMath")
        node.operation = "MULTIPLY"
        nt.links.new(color, node.inputs[0])
        node.inputs[1].default_value = by
        return node.outputs[0]

    def _math(self, nt, op, a, b=None, clamp=False):
        node = nt.nodes.new("ShaderNodeMath")
        node.operation, node.use_clamp = op, clamp
        for sock, v in zip(node.inputs, (a, b)):
            if isinstance(v, (int, float)):
                sock.default_value = v
            elif v is not None:
                nt.links.new(v, sock)
        return node.outputs[0]

    def _mist(self, nt, color, amount, tone):
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        a, b = [s for s in mix.inputs if s.type == "RGBA" and s.enabled]
        nt.links.new(amount, next(s for s in mix.inputs if s.name == "Factor" and s.type == "VALUE"))
        nt.links.new(color, a)
        b.default_value = (*tone, 1.0)
        return next(s for s in mix.outputs if s.type == "RGBA")

    def _world(self, scene) -> None:
        world = bpy.data.worlds.new("place")
        scene.world = world
        world.use_nodes = True
        nt = world.node_tree
        nt.nodes.clear()
        ray = nt.nodes.new("ShaderNodeTexCoord").outputs["Generated"]
        color = self._scale(nt, self._panorama(nt, ray), tuple(self.strength * c for c in self.tint))
        if self.fog:  # thickest along the horizon
            sep = nt.nodes.new("ShaderNodeSeparateXYZ")
            nt.links.new(ray, sep.inputs[0])
            height = self._math(nt, "ABSOLUTE", sep.outputs[2])
            color = self._mist(nt, color, self._math(nt, "MULTIPLY", self._math(nt, "SUBTRACT", 1.0, self._math(nt, "MULTIPLY", height, 1.1), True), self.fog * 1.25, True), self.fog_color)
        bg = nt.nodes.new("ShaderNodeBackground")
        nt.links.new(color, bg.inputs["Color"])
        if self.people_dark:  # seen in full, but casting little light on anyone
            seen = nt.nodes.new("ShaderNodeLightPath").outputs["Is Camera Ray"]
            nt.links.new(self._math(nt, "ADD", self._math(nt, "MULTIPLY", seen, self.people_dark), 1.0 - self.people_dark), bg.inputs["Strength"])
        nt.links.new(bg.outputs[0], nt.nodes.new("ShaderNodeOutputWorld").inputs["Surface"])
        world.use_sun_shadow = True
        world.sun_angle = math.radians(1.0)

    def _ground(self, scene) -> None:
        mesh = bpy.data.meshes.new("ground")
        n = 48
        ring = [(GROUND_R * math.cos(math.tau * i / n), GROUND_R * math.sin(math.tau * i / n), 0.0) for i in range(n)]
        mesh.from_pydata([(0.0, 0.0, 0.0), *ring], [], [(0, 1 + i, 1 + (i + 1) % n) for i in range(n)])
        self.ground = bpy.data.objects.new("ground", mesh)
        scene.collection.objects.link(self.ground)
        mat = bpy.data.materials.new("ground")
        mat.use_nodes = True
        nt = mat.node_tree
        bsdf = nt.nodes["Principled BSDF"]
        at = nt.nodes.new("ShaderNodeTexCoord").outputs["Object"]
        down = nt.nodes.new("ShaderNodeVectorMath")
        down.operation = "ADD"
        nt.links.new(at, down.inputs[0])
        down.inputs[1].default_value = (0.0, 0.0, -CAMERA_H)
        photo = self._panorama(nt, down.outputs[0])
        far = nt.nodes.new("ShaderNodeVectorMath")
        far.operation = "LENGTH"
        nt.links.new(at, far.inputs[0])
        dist = far.outputs["Value"]
        lit = 1.0 - self.people_dark
        albedo = self._scale(nt, photo, tuple((0.55 if self.wet else 1.0) / r for r in self.raw))
        if self.fog:
            haze = self._math(nt, "MULTIPLY", self._math(nt, "DIVIDE", dist, 26.0), self.fog * 1.25, True)
            albedo = self._mist(nt, albedo, haze, tuple(c / max(self.level, 1e-3) for c in self.fog_color))
        cap = nt.nodes.new("ShaderNodeVectorMath")
        cap.operation = "MINIMUM"
        nt.links.new(albedo, cap.inputs[0])
        cap.inputs[1].default_value = (1.0, 1.0, 1.0)
        nt.links.new(cap.outputs[0], bsdf.inputs["Base Color"])
        if self.people_dark:  # what the dimmed light no longer shows, the ground gives off itself
            nt.links.new(self._scale(nt, photo, tuple(self.strength * c * (1 - lit) for c in self.tint)), bsdf.inputs["Emission Color"])
            bsdf.inputs["Emission Strength"].default_value = 1.0
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
        bsdf.inputs["Roughness"].default_value = 1.0
        if self.wet:  # a wet sheen, with standing water in patches
            noise = nt.nodes.new("ShaderNodeTexNoise")
            noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 0.55, 4.0
            nt.links.new(at, noise.inputs["Vector"])
            pool = self._math(nt, "MULTIPLY", self._math(nt, "SUBTRACT", noise.outputs[0], 0.52), 8.0, True)
            nt.links.new(self._math(nt, "SUBTRACT", 0.5, self._math(nt, "MULTIPLY", pool, 0.36)), bsdf.inputs["Roughness"])
            bsdf.inputs["Specular IOR Level"].default_value = 0.22
        # Its edge melts into the backdrop, which shows the same photograph.
        nt.links.new(self._math(nt, "SUBTRACT", 1.0, self._math(nt, "DIVIDE", self._math(nt, "SUBTRACT", dist, GROUND_R * 0.35), GROUND_R * 0.6), True), bsdf.inputs["Alpha"])
        mat.surface_render_method = "DITHERED"
        mesh.materials.append(mat)

    def stand_at(self, frame: int, x: float, y: float) -> None:
        """From this frame on (until the next cut) the photograph was taken from here: under the camera."""
        self.ground.location = (x, y, 0.0)
        self.ground.keyframe_insert("location", frame=frame)
        for fc in _fcurves(self.ground):
            for k in fc.keyframe_points:
                k.interpolation = "CONSTANT"


def _fcurves(obj):
    anim = obj.animation_data
    bag = anim.action.layers[0].strips[0].channelbag(anim.action_slot)
    return bag.fcurves


def import_model(asset: str, name: str):
    """A scanned object under one empty, standing on the ground at the origin; returns (empty, size)."""
    path = assets.model(asset)
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path))
    new = [o for o in bpy.data.objects if o not in before]
    bpy.context.view_layer.update()
    clouds = []
    for o in new:
        if o.type == "MESH":
            co = np.empty(len(o.data.vertices) * 3, dtype=np.float32)
            o.data.vertices.foreach_get("co", co)
            m = np.array(o.matrix_world)
            clouds.append(co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3])
    corners = np.concatenate(clouds)
    lo, hi = corners.min(0), corners.max(0)
    root = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(root)
    middle = (lo + hi) / 2
    for o in new:
        if o.parent is None:
            o.parent = root
            o.location = (o.location.x - middle[0], o.location.y - middle[1], o.location.z - lo[2])
    return root, hi - lo, corners - np.array([middle[0], middle[1], lo[2]])


def bench(name: str):
    """A park bench of real boards on iron legs, facing -Y; its seat is SEAT_H high."""
    from . import materials
    from .world import box

    root = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(root)
    wood, iron = materials.planks(f"{name}-wood"), materials.principled(f"{name}-iron", "#1c1f22", 0.45, 0.7)
    made = [box(f"{name}-seat{k}", (0, -0.17 + 0.115 * k, SEAT_H - 0.02), (1.7, 0.1, 0.035), wood) for k in range(4)]
    for k in range(3):
        o = box(f"{name}-back{k}", (0, 0.27 + 0.03 * k, SEAT_H + 0.16 + 0.125 * k), (1.7, 0.03, 0.1), wood)
        o.rotation_euler.x = -0.22
        made.append(o)
    for x in (-0.7, 0.7):
        made += [box(f"{name}-leg", (x, y, SEAT_H / 2 - 0.02), (0.045, 0.045, SEAT_H - 0.04), iron) for y in (-0.17, 0.2)]
        made.append(box(f"{name}-rail", (x, 0.01, SEAT_H - 0.05), (0.045, 0.44, 0.03), iron))
        post = box(f"{name}-post", (x, 0.31, SEAT_H + 0.22), (0.04, 0.03, 0.52), iron)
        post.rotation_euler.x = -0.22
        made.append(post)
    for o in made:
        o.parent = root
    return root


SEAT_H = 0.46
