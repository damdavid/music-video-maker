"""Lyrics as 3D text hung in front of the camera at the focus distance, so depth of field never softens them."""

import os

import bpy
from mathutils import Vector

from . import materials
from .rules import PAN_EXTRA, cover_crop, title_layout
from .timing import FADES, REVEAL_LEAD, appear_times, line_fade_out, line_words

FONT_CANDIDATES = (
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Avenir Next.ttc",
    "/Library/Fonts/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)
DEPTH = 3.0  # metres in front of the camera the text is laid out at (rescaled per frame to the focus distance)
TEXT_MAX_M = 3.5  # the furthest the text is hung from the camera, so a wide shot's lower third is not below the ground
REF_LENS = 42.0  # the lens the layout is designed for; other lenses rescale the text so it keeps its size on screen
SENSOR = 36.0
SIZE = 0.15
ROW_HEIGHT = 0.21
GAP = 0.09


def frame_extent(width: int, height: int) -> tuple[float, float]:
    """Half the visible width and height, in metres, at DEPTH with the reference lens."""
    long = DEPTH * SENSOR / 2 / REF_LENS
    return (long, long * height / width) if width >= height else (long * width / height, long)


def _font():
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            try:
                return bpy.data.fonts.load(path)
            except RuntimeError:
                continue
    return None


def _rgba_sockets(node):
    return [s for s in node.inputs if s.type == "RGBA" and s.enabled]


def _word_material(name: str, base: str, hi: str, t0: float, t1: float, fps: int, fade: tuple[float, float, float, float], scene=None):
    """Emission that fades in with the line, turns to the highlight colour as the word is sung, and fades out.
    With a `scene`, a soft tint from the lyric cues (scene["mvm_tint"] = r, g, b, amount) is mixed in through drivers."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = 4.0
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    mat.surface_render_method = "BLENDED"
    a0, a1, b0, b1 = fade
    for frame, value in ((a0 - 1, 0.0), (a0, 0.0), (a1, peak), (b0, peak), (b1, 0.0), (b1 + 1, 0.0)):
        mix.inputs["Fac"].default_value = value
        mix.inputs["Fac"].keyframe_insert("default_value", frame=frame)
    rgb = materials._rgba(base)
    hrgb = materials._rgba(hi)
    target = em.inputs["Color"]
    if scene is not None:
        tint = nt.nodes.new("ShaderNodeMix")
        tint.data_type = "RGBA"
        tint.blend_type = "MIX"
        a, b = _rgba_sockets(tint)
        factor = next(s for s in tint.inputs if s.name == "Factor" and s.type == "VALUE")
        nt.links.new(next(o for o in tint.outputs if o.type == "RGBA"), em.inputs["Color"])
        target = a
        # The cue tint rides on scene["mvm_tint"], which the caller keys per frame; each material reads it through drivers.
        for sock, channels in ((factor, [(None, 3)]), (b, [(i, i) for i in range(3)])):
            idx = list(tint.inputs).index(sock)
            for sub, comp in channels:
                path = f'nodes["{tint.name}"].inputs[{idx}].default_value'
                fc = nt.driver_add(path, sub) if sub is not None else nt.driver_add(path)
                fc.driver.type = "AVERAGE"
                var = fc.driver.variables.new()
                var.type = "SINGLE_PROP"
                var.targets[0].id_type = "SCENE"
                var.targets[0].id = scene
                var.targets[0].data_path = f'["mvm_tint"][{comp}]'
    for frame, color in ((a0 - 1, rgb), (t0 * fps - 1, rgb), (t0 * fps + 2, hrgb)):
        target.default_value = color
        target.keyframe_insert("default_value", frame=frame)
    return mat


def build(scene, cam_obj, lines: list[dict], fps: int, palette: tuple[str, str], max_frame: int, size: tuple[int, int], fade_mode: str = "gentle"):
    """Returns the anchor empty, parented to the camera, whose location and scale are keyed per frame by the caller."""
    anchor = bpy.data.objects.new("lyrics-anchor", None)
    scene.collection.objects.link(anchor)
    anchor.parent = cam_obj
    font = _font()
    base, hi = palette
    appears = appear_times(lines)
    half_w, half_h = frame_extent(*size)
    max_width, y_base = half_w * 1.7, -half_h * 0.62
    for li, line in enumerate(lines):
        start_f = appears[li] * fps
        if start_f > max_frame:
            break
        words = line_words(line)
        objs = []
        for wi, w in enumerate(words):
            curve = bpy.data.curves.new(f"w{li}-{wi}", "FONT")
            curve.body = w["text"]
            curve.size = SIZE
            curve.extrude = 0.004
            curve.align_x = "CENTER"
            if font:
                curve.font = font
            obj = bpy.data.objects.new(f"w{li}-{wi}", curve)
            scene.collection.objects.link(obj)
            obj.parent = anchor
            objs.append(obj)
        bpy.context.view_layer.update()
        widths = [o.dimensions.x for o in objs]
        # Wrap into rows that fit the frame.
        rows, row, row_w = [], [], 0.0
        for i, wd in enumerate(widths):
            need = wd + (GAP if row else 0)
            if row and row_w + need > max_width:
                rows.append((row, row_w))
                row, row_w, need = [], 0.0, wd
            row.append(i)
            row_w += need
        rows.append((row, row_w))
        for ri, (idxs, rw) in enumerate(rows):
            x = -rw / 2
            y = y_base - ri * ROW_HEIGHT
            for i in idxs:
                obj = objs[i]
                obj.location = Vector((x + widths[i] / 2, y, -DEPTH))
                x += widths[i] + GAP
        timings = FADES[fade_mode]
        # A line fades in over its lead-in, however slowly the setting would like to take.
        in_f = min(timings["fade_in"], max(line["start"] - appears[li], 0.05)) * fps
        out_s, out_len, handoff = line_fade_out(line["end"], appears[li + 1] if li + 1 < len(lines) else None, fade_mode)
        out_f = max(out_s * fps, start_f + in_f + 1)
        fade = (start_f, start_f + in_f, out_f, out_f + out_len * fps)
        for obj, w in zip(objs, words):
            mat = _word_material(f"{obj.name}-m", base, hi, w["start"], w["end"], fps, fade, scene)
            obj.data.materials.append(mat)
            obj.hide_render = True
            if handoff:
                # The old line rises a little as it clears, like the new one coming in beneath it.
                for frame, lift in ((int(out_f), 0.0), (int(fade[3]), timings["lift"])):
                    base_y = obj.location.y
                    obj.location.y = base_y + lift
                    obj.keyframe_insert("location", frame=frame, index=1)
                    obj.location.y = base_y
            for frame, hidden in ((0, True), (int(start_f) - 2, False), (int(fade[3]) + 2, True)):
                obj.hide_render = hidden
                obj.keyframe_insert("hide_render", frame=max(frame, 0))
    return anchor



def _fade_shader(name: str, fade: tuple[float, float, float, float], peak: float = 1.0):
    """Emission that fades in over frames a0..a1 to `peak` (1 is fully opaque), holds, and fades out over b0..b1; returns the material and its emission node."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = 4.0
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    mat.surface_render_method = "BLENDED"
    a0, a1, b0, b1 = fade
    for frame, value in ((a0 - 1, 0.0), (a0, 0.0), (a1, peak), (b0, peak), (b1, 0.0), (b1 + 1, 0.0)):
        mix.inputs["Fac"].default_value = value
        mix.inputs["Fac"].keyframe_insert("default_value", frame=frame)
    return mat, em


def fade_material(name: str, color: str, fade: tuple[float, float, float, float], peak: float = 1.0):
    mat, em = _fade_shader(name, fade, peak)
    em.inputs["Color"].default_value = materials._rgba(color)
    return mat


def fade_image_material(name: str, image, fade: tuple[float, float, float, float]):
    mat, em = _fade_shader(name, fade)
    tex = mat.node_tree.nodes.new("ShaderNodeTexImage")
    tex.image = image
    tex.extension = "CLIP"
    mat.node_tree.links.new(tex.outputs["Color"], em.inputs["Color"])
    em.inputs["Strength"].default_value = 2.0  # a picture isn't a light; this keeps it near its own brightness after AgX
    return mat


def _quad(scene, parent, name: str, width: float, height: float, y: float, z: float, uv: tuple[float, float, float, float] = (0.0, 1.0, 0.0, 1.0)):
    """A flat rectangle facing the camera, `width` by `height` metres, centred `y` up and `z` along the camera's axis."""
    u0, u1, v0, v1 = uv
    hw, hh = width / 2, height / 2
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([(-hw, -hh, 0.0), (hw, -hh, 0.0), (hw, hh, 0.0), (-hw, hh, 0.0)], [], [(0, 1, 2, 3)])
    uvs = mesh.uv_layers.new(name="UVMap")
    for loop, corner in zip(uvs.data, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
        loop.uv = corner
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    obj.parent = parent
    obj.location = (0.0, y, z)
    return obj


def _cover_plane(scene, parent, path: str, width: float, height: float, y: float, z: float, fade: tuple[float, float, float, float]):
    """The cover picture on a plane, cropped to the plane's shape; None if the file can't be read."""
    try:
        image = bpy.data.images.load(path, check_existing=True)
    except RuntimeError:
        return None
    if image.size[0] < 1 or image.size[1] < 1:
        return None
    obj = _quad(scene, parent, "title-cover", width, height, y, z, cover_crop(*image.size, width / height))
    obj.data.materials.append(fade_image_material("title-cover", image, fade))
    return obj


def _scripted(fcurve, expression: str) -> None:
    fcurve.driver.type = "SCRIPTED"
    fcurve.driver.expression = expression


def _panning_cover(scene, parent, path: str, width: float, height: float, z: float, fade: tuple[float, float, float, float]):
    """The cover filling a width x height frame and drifting from the picture's bottom to its top over the card.

    The plane is PAN_EXTRA taller than the frame and slides down over it while the texture window climbs the picture's own overflow;
    both ride a driver on the frame number, so the motion is steady however the fade is keyed.
    """
    try:
        image = bpy.data.images.load(path, check_existing=True)
    except RuntimeError:
        return None
    if image.size[0] < 1 or image.size[1] < 1:
        return None
    box_h = height * (1 + PAN_EXTRA)
    u0, u1, v0, v1 = cover_crop(*image.size, width / box_h)
    window = v1 - v0
    obj = _quad(scene, parent, "title-cover", width, box_h, 0.0, z, (u0, u1, 0.0, window))
    mat = fade_image_material("title-cover", image, fade)
    nt = mat.node_tree
    tex = next(n for n in nt.nodes if n.type == "TEX_IMAGE")
    coords = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.vector_type = "POINT"
    nt.links.new(coords.outputs["UV"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], tex.inputs["Vector"])
    obj.data.materials.append(mat)
    start, end = fade[0], fade[3]
    progress = f"min(max((frame - {start!r}) / {max(end - start, 1.0)!r}, 0), 1)"
    _scripted(nt.driver_add(mapping.inputs["Location"].path_from_id() + ".default_value", 1), f"{1 - window!r} * {progress}")
    _scripted(obj.driver_add("location", 1), f"{height * PAN_EXTRA / 2!r} * (1 - 2 * {progress})")
    return obj


def build_title(scene, cam_obj, title: str, artist: str, window_s: float, fps: int, palette: tuple[str, str], size: tuple[int, int], start_s: float = 0.0, cover_path: str | None = None, cover_layout: str = "above", cover_pan: bool = False):
    """The song title and artist (over or above a cover picture, if given), centred in front of the camera, fading in and out over `window_s` seconds from `start_s`."""
    anchor = bpy.data.objects.new("title-anchor", None)
    scene.collection.objects.link(anchor)
    anchor.parent = cam_obj
    font = _font()
    half_w, half_h = frame_extent(*size)
    start = start_s * fps
    end = (start_s + window_s) * fps
    fade_len = min(0.9, window_s / 3) * fps
    fade = (start, start + fade_len, end - fade_len, end)
    base, accent = palette
    made = []  # the text, which shrinks to fit the frame
    pictures = []  # the cover and what dims it, which don't
    cover = None
    if cover_path and cover_layout == "full":
        # Oversized a little so no edge shows; the dim layer sits between the picture and the text.
        if cover_pan:
            cover = _panning_cover(scene, anchor, cover_path, half_w * 2.04, half_h * 2.04, -DEPTH - 0.02, fade)
        else:
            cover = _cover_plane(scene, anchor, cover_path, half_w * 2.04, half_h * 2.04, 0.0, -DEPTH - 0.02, fade)
        if cover:
            dim = _quad(scene, anchor, "title-dim", half_w * 2.04, half_h * 2.04, 0.0, -DEPTH - 0.01)
            dim.data.materials.append(fade_material("title-dim", "#000000", fade, peak=0.4))
            pictures.append(dim)
    elif cover_path:
        above = title_layout(half_w, half_h, "above")
        cover = _cover_plane(scene, anchor, cover_path, above["cover_side"], above["cover_side"], above["cover_y"], -DEPTH, fade)
    if cover:
        pictures.append(cover)
    layout = title_layout(half_w, half_h, cover_layout if cover else None)
    for text, text_size, y, color in ((title, SIZE * 1.9, layout["title_y"], base), (artist, SIZE * 0.85, layout["artist_y"], accent)):
        if not text.strip():
            continue
        curve = bpy.data.curves.new("title-text", "FONT")
        curve.body = text
        curve.size = text_size
        curve.extrude = 0.004
        curve.align_x = "CENTER"
        curve.align_y = "CENTER"
        if font:
            curve.font = font
        obj = bpy.data.objects.new("title-text", curve)
        scene.collection.objects.link(obj)
        obj.parent = anchor
        obj.location = (0.0, y, -DEPTH)
        curve.materials.append(fade_material(f"title-{len(made)}", color, fade))
        made.append(obj)
    bpy.context.view_layer.update()
    max_width = half_w * 1.7
    for obj in made:
        if obj.dimensions.x > max_width:
            obj.scale = (max_width / obj.dimensions.x,) * 3  # a long title shrinks to fit the frame
    for obj in made + pictures:
        for frame, hidden in ((0, True), (int(start) - 2, False), (int(end) + 2, True)):
            obj.hide_render = hidden
            obj.keyframe_insert("hide_render", frame=max(frame, 0))
    return anchor
