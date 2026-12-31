"""Shared materials, cached by name so thousands of objects don't each get their own."""

import bpy


def _rgba(hex_color: str) -> tuple[float, float, float, float]:
    h = hex_color.lstrip("#")
    srgb = [int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    # Blender takes linear colour in node sockets.
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb]
    return (*lin, 1.0)


def principled(name: str, color: str, roughness: float = 0.6, metallic: float = 0.0, sss: float = 0.0, emission: float = 0.0, specular: float = 0.5):
    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    rgba = _rgba(color)
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Specular IOR Level"].default_value = specular
    if sss:
        bsdf.inputs["Subsurface Weight"].default_value = sss
        bsdf.inputs["Subsurface Radius"].default_value = (1.0, 0.35, 0.2)
        bsdf.inputs["Subsurface Scale"].default_value = 0.02
    if emission:
        bsdf.inputs["Emission Color"].default_value = rgba
        bsdf.inputs["Emission Strength"].default_value = emission
    return mat


def emissive(name: str, color: str, strength: float):
    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    em = nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = _rgba(color)
    em.inputs["Strength"].default_value = strength
    out = nodes.new("ShaderNodeOutputMaterial")
    links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


def textured(name: str, c1: str, c2: str, scale: float = 6.0, roughness: float = 0.85, bump: float = 0.3, detail: float = 8.0):
    """A surface that varies between two colours with a noise texture, with matching bumps, for ground and walls."""
    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = nodes["Principled BSDF"]
    coord = nodes.new("ShaderNodeTexCoord")
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = detail
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = _rgba(c1)
    ramp.color_ramp.elements[1].color = _rgba(c2)
    bmp = nodes.new("ShaderNodeBump")
    bmp.inputs["Strength"].default_value = bump
    links.new(coord.outputs["Object"], noise.inputs["Vector"])
    links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    links.new(noise.outputs["Fac"], bmp.inputs["Height"])
    links.new(bmp.outputs["Normal"], bsdf.inputs["Normal"])
    bsdf.inputs["Roughness"].default_value = roughness
    return mat


def ground(name: str, c1: str, c2: str, scale: float, roughness: float, bump: float, detail: float, weather: str = "clear"):
    """`textured`, wet and darker in rain, and white under snow."""
    if weather == "rain":
        dark = lambda h: "#%02x%02x%02x" % tuple(int(int(h.lstrip("#")[i : i + 2], 16) * 0.62) for i in (0, 2, 4))
        return textured(f"{name}-wet", dark(c1), dark(c2), scale, min(roughness, 0.22), bump * 0.6, detail)
    if weather == "snow":
        return textured(f"{name}-snow", "#cfd9e6", "#f3f6fa", scale * 0.7, 0.85, 0.55, detail)
    return textured(name, c1, c2, scale, roughness, bump, detail)


def windows(name: str, wall: str, lit: str, density: float = 0.45, seed: float = 1.0):
    """A building face: dark glass in a grid of panes, a random share of them lit from within."""
    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = nodes["Principled BSDF"]
    coord = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    mapping.inputs["Location"].default_value = (seed * 7.0, seed * 3.0, 0.0)
    brick = nodes.new("ShaderNodeTexBrick")
    brick.offset = 0.0
    brick.inputs["Scale"].default_value = 0.4
    brick.inputs["Mortar Size"].default_value = 0.16
    brick.inputs["Mortar Smooth"].default_value = 0.0
    brick.inputs["Brick Width"].default_value = 1.5
    brick.inputs["Row Height"].default_value = 1.6
    brick.inputs["Color1"].default_value = (1, 1, 1, 1)
    brick.inputs["Color2"].default_value = (0, 0, 0, 1)
    brick.inputs["Color2"].default_value = (0, 0, 0, 1)
    # The brick colour is random per pane, so thresholding it lights panes at random.
    split = nodes.new("ShaderNodeSeparateColor")
    on = nodes.new("ShaderNodeMath")
    on.operation = "GREATER_THAN"
    on.inputs[1].default_value = 1.0 - density
    pane = nodes.new("ShaderNodeMath")
    pane.operation = "MULTIPLY"
    inside = nodes.new("ShaderNodeMath")  # 1 inside a pane, 0 in the gaps between them
    inside.operation = "SUBTRACT"
    inside.inputs[0].default_value = 1.0
    glow = nodes.new("ShaderNodeMath")
    glow.operation = "MULTIPLY"
    glow.inputs[1].default_value = 2.5
    mix = nodes.new("ShaderNodeMixRGB")
    mix.inputs["Color1"].default_value = _rgba(wall)
    mix.inputs["Color2"].default_value = _rgba("#06090e")
    # A wall varies along x on its front and along y on its sides, and always along z; the brick texture wants (u, v).
    xyz = nodes.new("ShaderNodeSeparateXYZ")
    across = nodes.new("ShaderNodeMath")
    across.operation = "ADD"
    uv = nodes.new("ShaderNodeCombineXYZ")
    links.new(coord.outputs["Object"], xyz.inputs["Vector"])
    links.new(xyz.outputs["X"], across.inputs[0])
    links.new(xyz.outputs["Y"], across.inputs[1])
    links.new(across.outputs[0], uv.inputs["X"])
    links.new(xyz.outputs["Z"], uv.inputs["Y"])
    links.new(uv.outputs["Vector"], mapping.inputs["Vector"])
    links.new(mapping.outputs["Vector"], brick.inputs["Vector"])
    links.new(brick.outputs["Color"], split.inputs["Color"])
    links.new(split.outputs["Red"], on.inputs[0])
    links.new(on.outputs[0], pane.inputs[0])
    links.new(brick.outputs["Fac"], inside.inputs[1])
    links.new(inside.outputs[0], pane.inputs[1])
    links.new(pane.outputs[0], glow.inputs[0])
    links.new(glow.outputs[0], bsdf.inputs["Emission Strength"])
    # Between the panes (the mortar) is the wall; inside them is dark glass.
    links.new(inside.outputs[0], mix.inputs["Fac"])
    links.new(mix.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Emission Color"].default_value = _rgba(lit)
    bsdf.inputs["Roughness"].default_value = 0.35
    return mat


def hair(name: str, color: str):
    """Hair: glossy, with the colour varying a little from lock to lock so a head of it doesn't read as one flat plastic."""
    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = nodes["Principled BSDF"]
    coord = nodes.new("ShaderNodeTexCoord")
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 140.0
    noise.inputs["Detail"].default_value = 1.0
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (0.55, 0.55, 0.55, 1)
    ramp.color_ramp.elements[1].color = (1.25, 1.25, 1.25, 1)
    mix = nodes.new("ShaderNodeMixRGB")
    mix.blend_type = "MULTIPLY"
    mix.inputs["Fac"].default_value = 1.0
    mix.inputs["Color1"].default_value = _rgba(color)
    links.new(coord.outputs["Object"], noise.inputs["Vector"])
    links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], mix.inputs["Color2"])
    links.new(mix.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.34
    bsdf.inputs["Coat Weight"].default_value = 0.25
    bsdf.inputs["Coat Roughness"].default_value = 0.25
    bsdf.inputs["Specular IOR Level"].default_value = 0.7
    return mat


# ------------------------------------------------------------------ photographed surfaces (the realism pack)


def _image(path, data: bool = False):
    img = bpy.data.images.load(str(path), check_existing=True)
    if data:
        img.colorspace_settings.name = "Non-Color"
    return img


def _new(name: str):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    return mat, mat.node_tree.nodes, mat.node_tree.links, mat.node_tree.nodes["Principled BSDF"]


def _tex(nodes, path, data: bool = False):
    node = nodes.new("ShaderNodeTexImage")
    node.image = _image(path, data)
    return node


def _op(nodes, kind: str, a=None, b=None, clamp: bool = False):
    node = nodes.new("ShaderNodeMath")
    node.operation, node.use_clamp = kind, clamp
    for sock, v in ((node.inputs[0], a), (node.inputs[1], b)):
        if isinstance(v, (int, float)):
            sock.default_value = v
        elif v is not None:
            node.id_data.links.new(v, sock)
    return node.outputs[0]


def _scaled(nodes, links, color, factor):
    """A colour times a number (or a per-pixel value)."""
    v = nodes.new("ShaderNodeVectorMath")
    v.operation = "SCALE"
    if isinstance(color, tuple):
        v.inputs[0].default_value = color[:3]
    else:
        links.new(color, v.inputs[0])
    if isinstance(factor, (int, float)):
        v.inputs["Scale"].default_value = factor
    else:
        links.new(factor, v.inputs["Scale"])
    return v.outputs[0]


def _times(nodes, links, a, b):
    v = nodes.new("ShaderNodeVectorMath")
    v.operation = "MULTIPLY"
    links.new(a, v.inputs[0])
    if isinstance(b, tuple):
        v.inputs[1].default_value = b[:3]
    else:
        links.new(b, v.inputs[1])
    return v.outputs[0]


def _gray(nodes, links, color):
    bw = nodes.new("ShaderNodeRGBToBW")
    links.new(color, bw.inputs[0])
    return bw.outputs[0]


def _normal(nodes, links, path, strength: float):
    tex = _tex(nodes, path, data=True)
    n = nodes.new("ShaderNodeNormalMap")
    n.inputs["Strength"].default_value = strength
    links.new(tex.outputs["Color"], n.inputs["Color"])
    return n.outputs[0]


_pixels: dict = {}


def average(path, uvs=None) -> tuple[float, float, float]:
    """The average linear colour of a picture, or of it at some texture coordinates."""
    import numpy as np

    img = _image(path)
    if str(path) not in _pixels:
        w, h = img.size
        px = np.empty(w * h * img.channels, dtype=np.float32)
        img.pixels.foreach_get(px)
        px = px.reshape(h, w, img.channels)[::4, ::4]
        _pixels[str(path)] = np.where(px <= 0.04045, px / 12.92, ((px + 0.055) / 1.055) ** 2.4) if img.colorspace_settings.name == "sRGB" else px
    px = _pixels[str(path)]
    if uvs is None:
        return tuple(float(x) for x in px[..., :3].reshape(-1, 3).mean(0))
    h, w = px.shape[:2]
    at = px[(uvs[:, 1] % 1 * (h - 1)).astype(int), (uvs[:, 0] % 1 * (w - 1)).astype(int), :3]
    return tuple(float(x) for x in at.mean(0))


def photo(name: str, maps: dict, roughness: float, tint: str | None = None):
    """A surface straight from its photographs."""
    mat, nodes, links, bsdf = _new(name)
    links.new(_tex(nodes, maps["color"]).outputs["Color"], bsdf.inputs["Base Color"])
    if "normal" in maps:
        links.new(_normal(nodes, links, maps["normal"], 1.0), bsdf.inputs["Normal"])
    bsdf.inputs["Roughness"].default_value = roughness
    return mat


def _weave(nodes, links, scale: float, strength: float, normal=None):
    """The fine grain of cloth, as bumps on top of any wrinkles."""
    coord = nodes.new("ShaderNodeTexCoord")
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = scale, 3.0
    links.new(coord.outputs["Object"], noise.inputs["Vector"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = strength, 0.001
    links.new(noise.outputs[0], bump.inputs["Height"])
    if normal is not None:
        links.new(normal, bump.inputs["Normal"])
    return bump.outputs[0]


def _cloth_look(bsdf) -> None:
    bsdf.inputs["Specular IOR Level"].default_value = 0.25
    bsdf.inputs["Sheen Weight"].default_value = 0.25
    bsdf.inputs["Sheen Roughness"].default_value = 0.4


def cloth(name: str, color: str, roughness: float = 0.85, folds: float = 1.0):
    """Plain woven cloth, a little uneven in colour and with soft folds."""
    mat, nodes, links, bsdf = _new(name)
    coord = nodes.new("ShaderNodeTexCoord")
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 7.0, 4.0
    stretch = nodes.new("ShaderNodeMapping")
    stretch.inputs["Scale"].default_value = (2.2, 2.2, 0.25)  # folds hang downward
    links.new(coord.outputs["Object"], stretch.inputs["Vector"])
    links.new(stretch.outputs[0], noise.inputs["Vector"])
    creases = nodes.new("ShaderNodeBump")
    creases.inputs["Strength"].default_value, creases.inputs["Distance"].default_value = 0.8 * folds, 0.03
    links.new(noise.outputs[0], creases.inputs["Height"])
    links.new(_scaled(nodes, links, _rgba(color), _op(nodes, "ADD", _op(nodes, "MULTIPLY", noise.outputs[0], 0.5 * folds), 0.95 - 0.25 * folds)), bsdf.inputs["Base Color"])
    links.new(_weave(nodes, links, 900.0, 0.25, creases.outputs[0]), bsdf.inputs["Normal"])
    bsdf.inputs["Roughness"].default_value = roughness
    _cloth_look(bsdf)
    return mat


def garment(name: str, maps: dict, color: str, uvs, plain: bool = False, amount: float = 1.0):
    """A photographed garment dyed another colour: its light and dark stay, its hue is replaced. `plain` drops the print and keeps only the folds."""
    mat, nodes, links, bsdf = _new(name)
    tex = _tex(nodes, maps["color"])
    base = tex.outputs["Color"]
    if amount > 0:
        r, g, b = average(maps["color"], uvs)
        mean = max(0.2126 * r + 0.7152 * g + 0.0722 * b, 0.02)
        if plain:
            shade = _gray(nodes, links, _tex(nodes, maps["ao"], data=True).outputs["Color"]) if "ao" in maps else _op(nodes, "ADD", 1.0, 0.0)
        else:
            shade = _op(nodes, "MINIMUM", _op(nodes, "DIVIDE", _gray(nodes, links, base), mean), 1.8)
        base = _scaled(nodes, links, _rgba(color), shade)
    links.new(base, bsdf.inputs["Base Color"])
    wrinkles = _normal(nodes, links, maps["normal"], 1.2) if "normal" in maps else None
    links.new(_weave(nodes, links, 700.0, 0.2, wrinkles), bsdf.inputs["Normal"])
    bsdf.inputs["Roughness"].default_value = 0.85
    _cloth_look(bsdf)
    return mat


def skin(name: str, path, color: str, freckle: float = 0.5):
    """Photographed skin moved toward the character's colour, with light scattering under it, pores, and shinier nose and brow."""
    mat, nodes, links, bsdf = _new(name)
    tex = _tex(nodes, path)
    have, want = average(path), _rgba(color)
    # Part of the way only: the photograph's own variation is what makes it skin.
    ratio = tuple(max(0.35, min(1.9, (w / max(h, 0.01)) ** 0.7)) for w, h in zip(want, have))
    toned = _times(nodes, links, tex.outputs["Color"], ratio)
    links.new(toned, bsdf.inputs["Base Color"])
    coord = nodes.new("ShaderNodeTexCoord")
    pores = nodes.new("ShaderNodeTexVoronoi")
    pores.inputs["Scale"].default_value = 420.0
    links.new(coord.outputs["Object"], pores.inputs["Vector"])
    patches = nodes.new("ShaderNodeTexNoise")
    patches.inputs["Scale"].default_value, patches.inputs["Detail"].default_value = 14.0, 4.0
    links.new(coord.outputs["Object"], patches.inputs["Vector"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = 0.07, 0.0006
    links.new(pores.outputs["Distance"], bump.inputs["Height"])
    links.new(bump.outputs[0], bsdf.inputs["Normal"])
    links.new(_op(nodes, "ADD", _op(nodes, "MULTIPLY", patches.outputs[0], 0.3), 0.36), bsdf.inputs["Roughness"])
    bsdf.inputs["Subsurface Weight"].default_value = 0.12
    bsdf.inputs["Subsurface Radius"].default_value = (1.0, 0.36, 0.18)
    bsdf.inputs["Subsurface Scale"].default_value = 0.012
    bsdf.inputs["Specular IOR Level"].default_value = 0.42
    return mat


def eye(name: str, path):
    """A wet eye: the photographed iris under a clear, sharp shine."""
    mat, nodes, links, bsdf = _new(name)
    links.new(_scaled(nodes, links, _tex(nodes, path).outputs["Color"], 0.85), bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.25
    bsdf.inputs["Coat Weight"].default_value, bsdf.inputs["Coat Roughness"].default_value = 1.0, 0.03
    return mat


def cutout(name: str, path, color: str, amount: float = 1.0):
    """Something drawn on see-through cards: lashes and brows."""
    mat, nodes, links, bsdf = _new(name)
    links.new(_tex(nodes, path).outputs["Alpha"], bsdf.inputs["Alpha"])
    bsdf.inputs["Base Color"].default_value = tuple(c * 0.6 for c in _rgba(color)[:3]) + (1.0,)
    bsdf.inputs["Roughness"].default_value = 0.7
    mat.surface_render_method = "DITHERED"
    return mat


def hair_cards(name: str, path, color: str):
    """Photographed strands on see-through cards, dyed the character's hair colour."""
    mat, nodes, links, bsdf = _new(name)
    tex = _tex(nodes, path)
    r, g, b = average(path)
    mean = max(0.2126 * r + 0.7152 * g + 0.0722 * b, 0.01)
    shade = _op(nodes, "MINIMUM", _op(nodes, "ADD", _op(nodes, "MULTIPLY", _op(nodes, "DIVIDE", _gray(nodes, links, tex.outputs["Color"]), mean), 0.75), 0.15), 2.4)
    links.new(_scaled(nodes, links, _rgba(color), shade), bsdf.inputs["Base Color"])
    links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
    bsdf.inputs["Roughness"].default_value = 0.58
    bsdf.inputs["Specular IOR Level"].default_value = 0.22
    # Fine strands across the cards, so light breaks up instead of sliding over a smooth shell.
    coord = nodes.new("ShaderNodeTexCoord")
    stretch = nodes.new("ShaderNodeMapping")
    stretch.inputs["Scale"].default_value = (420.0, 420.0, 9.0)
    links.new(coord.outputs["Object"], stretch.inputs["Vector"])
    strands = nodes.new("ShaderNodeTexNoise")
    strands.inputs["Scale"].default_value, strands.inputs["Detail"].default_value = 1.0, 2.0
    links.new(stretch.outputs[0], strands.inputs["Vector"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = 0.55, 0.002
    links.new(strands.outputs[0], bump.inputs["Height"])
    links.new(bump.outputs[0], bsdf.inputs["Normal"])
    mat.surface_render_method = "DITHERED"
    return mat


def planks(name: str, asset: str = "brown_planks_03", scale: float = 1.2):
    """Real wood boards, projected on whatever shape wears them."""
    from . import assets

    maps = assets.texture(asset)
    mat, nodes, links, bsdf = _new(name)
    coord = nodes.new("ShaderNodeTexCoord")
    size = nodes.new("ShaderNodeMapping")
    size.inputs["Scale"].default_value = (scale,) * 3
    links.new(coord.outputs["Object"], size.inputs["Vector"])
    for key, sock in (("color", "Base Color"), ("rough", "Roughness")):
        tex = _tex(nodes, maps[key], data=key != "color")
        tex.projection, tex.projection_blend = "BOX", 0.2
        links.new(size.outputs[0], tex.inputs["Vector"])
        links.new(tex.outputs["Color"], bsdf.inputs[sock])
    return mat


def beaten_metal(name: str, color: str):
    """Hammered, slightly tarnished metal."""
    mat, nodes, links, bsdf = _new(name)
    coord = nodes.new("ShaderNodeTexCoord")
    dents = nodes.new("ShaderNodeTexVoronoi")
    dents.inputs["Scale"].default_value = 38.0
    stain = nodes.new("ShaderNodeTexNoise")
    stain.inputs["Scale"].default_value, stain.inputs["Detail"].default_value = 9.0, 5.0
    links.new(coord.outputs["Object"], dents.inputs["Vector"])
    links.new(coord.outputs["Object"], stain.inputs["Vector"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = 0.35, 0.004
    links.new(dents.outputs["Distance"], bump.inputs["Height"])
    links.new(bump.outputs[0], bsdf.inputs["Normal"])
    links.new(_scaled(nodes, links, _rgba(color), _op(nodes, "ADD", _op(nodes, "MULTIPLY", stain.outputs[0], 0.9), 0.35)), bsdf.inputs["Base Color"])
    links.new(_op(nodes, "ADD", _op(nodes, "MULTIPLY", stain.outputs[0], 0.35), 0.2), bsdf.inputs["Roughness"])
    bsdf.inputs["Metallic"].default_value = 0.95
    return mat
