"""One cast member alone in a plain studio, for the cast page: the same person a film would show, full length and close up."""

import math

import bpy
import numpy as np
from mathutils import Vector

from . import assets, clips, direct, mocap, perform
from .human import KEYS, uneven

FPS = 24
FRAME = 12
LENS, SENSOR = 85.0, 36.0
SIZES = {"full": (520, 960), "face": (760, 960)}
# Where the light comes from (degrees round from the front, and up), its watts, size in metres and colour.
LIGHTS = ((-45, 35, 90, 1.2, (1.0, 0.95, 0.89)), (150, 45, 80, 0.8, (0.86, 0.92, 1.0)), (55, 12, 26, 2.0, (1.0, 1.0, 1.0)))


def build(character: dict):
    """An empty scene with the person standing in it. Returns the scene and the person."""
    from .film import cast_member

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = FPS
    who = cast_member("p", character)
    t = np.arange(FPS) / FPS
    take = clips.take_for("idle", None, 1)
    p = perform.play(mocap.load(assets.MOTION / f"{take}.npz"), who.sk, t + 1.0, clips.CLIPS[take][3], "idle", 0.5)
    perform.clear_hips(p, who.sk, who.arms_out)
    for side in ("Left", "Right"):
        perform.curl(p, who.sk, side, 0.22)
    n = len(t)
    # Looking level and a little toward the camera, wherever the recorded person happened to look.
    eyes = perform.look(p, who.sk, np.tile([0.6, -6.0, 0.92 * who.h], (n, 1)), 1.0)
    direct.settle(p, who.sk)
    who.animate(0, p, eyes, uneven({k: np.zeros(n) for k in KEYS}, t, 1), np.zeros((n, 3)), np.zeros(n))

    world = scene.world = bpy.data.worlds.new("studio")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.36, 0.38, 0.41, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.55
    _backdrop(scene)
    middle = Vector((0, 0, 0.75 * who.h))
    for around, up, watts, size, color in LIGHTS:
        light = bpy.data.lights.new("studio", "AREA")
        light.energy, light.size, light.color = watts, size, color
        o = bpy.data.objects.new("studio", light)
        scene.collection.objects.link(o)
        a, e = math.radians(around), math.radians(up)
        o.location = middle + 2.4 * Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))
        o.rotation_euler = (middle - o.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
    scene.collection.objects.link(scene.camera)
    scene.camera.data.lens, scene.camera.data.sensor_width, scene.camera.data.clip_start = LENS, SENSOR, 0.01
    scene.frame_set(FRAME)
    bpy.context.view_layer.update()
    return scene, who


def _backdrop(scene) -> None:
    """A floor that curves up into the wall behind, like a photographer's paper roll."""
    r, back = 1.5, 2.5
    line = [(-9.0, 0.0), (back, 0.0)] + [(back + r * math.sin(a), r - r * math.cos(a)) for a in np.linspace(0, math.pi / 2, 12)[1:]] + [(back + r, 9.0)]
    mesh = bpy.data.meshes.new("backdrop")
    mesh.from_pydata([(x, y, z) for y, z in line for x in (-12.0, 12.0)], [], [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(len(line) - 1)])
    mesh.shade_smooth()
    paper = bpy.data.materials.new("backdrop")
    paper.use_nodes = True
    shader = paper.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value, shader.inputs["Roughness"].default_value = (0.2, 0.215, 0.235, 1), 1.0
    mesh.materials.append(paper)
    scene.collection.objects.link(bpy.data.objects.new("backdrop", mesh))


def distance(cover: float) -> float:
    """How far the camera stands to see `cover` metres from top to bottom (the pictures are taller than wide)."""
    return cover * LENS / SENSOR


def aim(scene, who, view: str) -> None:
    """Points the camera: `full` has room for a tall hat and the feet, `face` follows the way the head is turned."""
    head = who.arm.matrix_world @ who.arm.pose.bones["Head"].matrix
    turned = head.to_3x3() @ who.arm.data.bones["Head"].matrix_local.to_3x3().inverted()
    ahead = turned @ Vector((0, -1, 0))
    eyes = sum(((who.arm.matrix_world @ who.arm.pose.bones[f"{s}Eye"].head) for s in ("Left", "Right")), Vector()) / 2
    facing = math.atan2(ahead.x, -ahead.y) + math.radians(18)
    if view == "face":
        at, cover = eyes + Vector((0, 0, -0.03)), 0.33 * who.h
    else:
        at, cover = Vector((eyes.x, eyes.y, 0.54 * who.h)), 1.28 * who.h
    camera = scene.camera
    camera.location = at + distance(cover) * Vector((math.sin(facing), -math.cos(facing), 0.02))
    camera.rotation_euler = (at - camera.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.resolution_x, scene.render.resolution_y = SIZES[view]
    scene.render.resolution_percentage = 100
