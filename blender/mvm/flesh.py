"""The materials of a lifelike person seen up close: skin, eyes, hair, and cloth that creases as they move.

Patterns are laid out by the "rest" attribute (where a point is on the figure at rest), so freckles and folds stay put on a body
that moves. Values that change during a scene are nodes with a name, keyed by human.Human.animate.
"""

import bpy

from . import materials
from .materials import _gray, _new, _rgba, _tex, average


class Nodes:
    """A short way to write shader arithmetic."""

    def __init__(self, mat):
        self.nodes, self.links = mat.node_tree.nodes, mat.node_tree.links

    def plug(self, sock, v) -> None:
        if hasattr(v, "is_output"):
            self.links.new(v, sock)
        else:
            sock.default_value = v

    def math(self, op: str, a, b=0.0, c=None, clamp: bool = False):
        n = self.nodes.new("ShaderNodeMath")
        n.operation, n.use_clamp = op, clamp
        self.plug(n.inputs[0], a)
        self.plug(n.inputs[1], b)
        if c is not None:
            self.plug(n.inputs[2], c)
        return n.outputs[0]

    def add(self, a, b):
        return self.math("ADD", a, b)

    def mul(self, *xs):
        out = xs[0]
        for x in xs[1:]:
            out = self.math("MULTIPLY", out, x)
        return out

    def ramp(self, v, a: float, b: float, lo: float = 0.0, hi: float = 1.0):
        n = self.nodes.new("ShaderNodeMapRange")
        n.interpolation_type = "SMOOTHSTEP"
        self.plug(n.inputs["Value"], v)
        for k, x in (("From Min", a), ("From Max", b), ("To Min", lo), ("To Max", hi)):
            self.plug(n.inputs[k], x)
        return n.outputs[0]

    def attr(self, name: str, kind: str = "GEOMETRY"):
        n = self.nodes.new("ShaderNodeAttribute")
        n.attribute_name, n.attribute_type = name, kind
        return n

    def split(self, v):
        n = self.nodes.new("ShaderNodeSeparateXYZ")
        self.links.new(v, n.inputs[0])
        return n.outputs[0], n.outputs[1], n.outputs[2]

    def vec(self, x, y, z):
        n = self.nodes.new("ShaderNodeCombineXYZ")
        for s, v in zip(n.inputs, (x, y, z)):
            self.plug(s, v)
        return n.outputs[0]

    def noise(self, v, scale: float, detail: float = 2.0, rough: float = 0.5):
        n = self.nodes.new("ShaderNodeTexNoise")
        self.links.new(v, n.inputs["Vector"])
        n.inputs["Scale"].default_value, n.inputs["Detail"].default_value, n.inputs["Roughness"].default_value = scale, detail, rough
        return n.outputs[0]

    def cells(self, v, scale: float):
        """Distance to the nearest of many scattered points, and a random number for each point."""
        n = self.nodes.new("ShaderNodeTexVoronoi")
        self.links.new(v, n.inputs["Vector"])
        n.inputs["Scale"].default_value = scale
        x, y, _ = self.split(n.outputs["Color"])
        return n.outputs["Distance"], x, y

    def mix(self, a, b, k, blend: str = "MIX"):
        n = self.nodes.new("ShaderNodeMix")
        n.data_type, n.blend_type = "RGBA", blend
        for sock, v in ((n.inputs[0], k), (n.inputs[6], a), (n.inputs[7], b)):
            self.plug(sock, (*v[:3], 1.0) if isinstance(v, tuple) else v)
        return n.outputs[2]

    def tint(self, color, by: tuple, k):
        """The colour multiplied by `by`, as far as `k` says."""
        return self.mix(color, by, k, "MULTIPLY")

    def bump(self, height, distance: float, strength=1.0, normal=None):
        n = self.nodes.new("ShaderNodeBump")
        n.inputs["Distance"].default_value = distance
        self.plug(n.inputs["Strength"], strength)
        self.links.new(height, n.inputs["Height"])
        if normal is not None:
            self.links.new(normal, n.inputs["Normal"])
        return n.outputs[0]

    def value(self, name: str, v: float = 0.0):
        n = self.nodes.new("ShaderNodeValue")
        n.name = n.label = name
        n.outputs[0].default_value = v
        return n.outputs[0]


def pin(mat) -> None:
    """Lays a material's patterns out by the figure at rest instead of by where the moving surface is."""
    if mat is None or not mat.use_nodes:
        return
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    moving = [l for l in links if l.from_node.type == "TEX_COORD" and l.from_socket.name == "Object"]
    if moving:
        rest = Nodes(mat).attr("rest").outputs["Vector"]
        for to in [l.to_socket for l in moving]:
            links.new(rest, to)


# Lip colour, how much of it, eye shadow, how much, eyeliner, blush.
MAKEUP = {
    "none": None,
    "natural": ((0.42, 0.115, 0.10), 0.4, (0.24, 0.13, 0.09), 0.3, 0.35, 0.25),
    "evening": ((0.36, 0.012, 0.02), 0.85, (0.10, 0.055, 0.045), 0.7, 0.9, 0.45),
    "dramatic": ((0.10, 0.008, 0.018), 0.92, (0.02, 0.02, 0.028), 0.92, 1.0, 0.35),
}


def skin(name: str, path, color: str, hair: str | None, age: float, freckles: float, makeup: str = "none", stubble: float = 0.0, seed: int = 0):
    """Photographed skin toned to the character's colour, with what a close-up shows: uneven colour, freckles, moles and spots, pores,
    lines that deepen with age and expression, makeup, the shadow of a beard, and the scalp under the hair.
    `age` runs 0 (young) to 1 (old); `freckles` 0 to 1."""
    mat, nodes, links, bsdf = _new(name)
    g = Nodes(mat)
    want, have = _rgba(color), average(path)
    ratio = tuple(max(0.35, min(1.9, (w / max(h, 0.01)) ** 0.7)) for w, h in zip(want, have))
    rest = g.attr("rest").outputs["Vector"]
    # Every person's own pattern: the same noise from another place.
    shift = nodes.new("ShaderNodeVectorMath")
    links.new(rest, shift.inputs[0])
    shift.inputs[1].default_value = (seed % 97 * 0.37, seed % 89 * 0.41, seed % 83 * 0.43)
    own = shift.outputs[0]
    lips, cheek, nose = g.split(g.attr("face1").outputs["Vector"])
    ear, forehead, frown = g.split(g.attr("face2").outputs["Vector"])
    crow, under, shade = g.split(g.attr("face3").outputs["Vector"])
    liner, beard, scalp = g.split(g.attr("face4").outputs["Vector"])
    pale = max(0.0, min(1.0, (0.2126 * want[0] + 0.7152 * want[1] + 0.0722 * want[2] - 0.05) / 0.4))  # flushes and freckles show less on dark skin

    c = materials._times(nodes, links, _tex(nodes, path).outputs["Color"], ratio)
    blotch, fine = g.noise(own, 26.0, 3.0), g.noise(own, 95.0, 3.0)
    c = g.tint(c, (0.86, 0.8, 0.78), g.ramp(blotch, 0.42, 0.72, 0.0, 0.55))
    c = g.tint(c, (1.0, 0.86, 0.83), g.ramp(fine, 0.45, 0.7, 0.0, 0.45))
    red = g.math("MULTIPLY", g.add(g.add(g.mul(cheek, 0.75), g.mul(nose, 0.8)), g.mul(ear, 0.7)), g.ramp(blotch, 0.25, 0.65, 0.4, 1.0), clamp=True)
    c = g.tint(c, (0.98, 0.79, 0.77), g.mul(red, 0.15 + 0.25 * pale))
    c = g.tint(c, (0.74, 0.68, 0.74), g.mul(under, 0.35 + 0.35 * age))
    # Freckles: small, soft and unlike each other, thickest over the nose and cheeks.
    if freckles > 0.02:
        d, r1, r2 = g.cells(own, 330.0)
        sun = g.math("ADD", g.math("MAXIMUM", g.mul(cheek, 1.25), g.mul(nose, 1.1)), g.mul(forehead, 0.35), clamp=True)
        there = g.mul(g.ramp(r1, 1.0 - 0.75 * freckles, 1.02 - 0.7 * freckles), g.ramp(d, 0.2, 0.5, 1.0, 0.0), g.ramp(r2, 0.0, 1.0, 0.35, 1.0))
        c = g.tint(c, (0.66, 0.46, 0.34), g.mul(there, g.add(sun, 0.12), 0.5 + 0.45 * pale))
    d, r1, _ = g.cells(own, 21.0)
    c = g.tint(c, (0.3, 0.19, 0.15), g.mul(g.ramp(r1, 0.80, 0.81), g.ramp(d, 0.018, 0.034, 1.0, 0.0), 0.85, g.math("SUBTRACT", 1.0, lips)))
    d, r1, _ = g.cells(own, 48.0)
    spots = g.mul(g.ramp(r1, 0.86, 0.87), g.ramp(d, 0.03, 0.12, 1.0, 0.0), g.math("SUBTRACT", 1.0, lips))
    c = g.tint(c, (1.0, 0.66, 0.62), g.mul(spots, 0.5))
    if age > 0.6:  # sun spots
        d, r1, _ = g.cells(own, 90.0)
        c = g.tint(c, (0.72, 0.56, 0.44), g.mul(g.ramp(r1, 0.72, 0.74), g.ramp(d, 0.1, 0.42, 1.0, 0.0), 0.55))
    lip_lines = g.noise(_stretch(g, own, (900.0, 900.0, 60.0)), 1.0, 2.0)
    c = g.tint(c, (0.86, 0.75, 0.77), g.mul(lips, 0.4))  # any redder is lipstick in warm light
    c = g.tint(c, (0.8, 0.66, 0.66), g.mul(lips, g.ramp(lip_lines, 0.45, 0.75), 0.5))
    look = MAKEUP.get(makeup or "none")
    if look:
        lip, lip_k, lid, lid_k, line_k, blush = look
        c = g.mix(c, lip, g.mul(lips, lip_k))
        c = g.mix(c, lid, g.mul(shade, lid_k * 0.85))
        c = g.tint(c, (1.0, 0.62, 0.6), g.mul(cheek, blush))
        c = g.mix(c, (0.006, 0.005, 0.006), g.mul(liner, line_k))
    if hair:
        dark = tuple(x * 0.55 for x in _rgba(hair)[:3])
        c = g.mix(c, dark, g.mul(scalp, g.ramp(fine, 0.2, 0.7, 0.5, 0.8)))
        if stubble > 0:
            d, r1, _ = g.cells(own, 780.0)
            dots = g.mul(g.ramp(d, 0.18, 0.42, 1.0, 0.0), g.ramp(r1, 0.2, 0.25))
            c = g.mix(c, dark, g.mul(beard, g.add(g.mul(dots, 0.8), 0.32), stubble))
    links.new(c, bsdf.inputs["Base Color"])

    # Relief: pores, larger on the nose and cheeks, over a finer net, and lines.
    d, _, _ = g.cells(own, 1050.0)
    open_ = g.math("ADD", g.add(nose, g.mul(cheek, 0.7)), g.add(g.mul(forehead, 0.4), 0.35), clamp=True)
    n1 = g.bump(g.ramp(d, 0.0, 0.5), 0.00028, g.mul(open_, 0.75))
    n1 = g.bump(g.noise(own, 1500.0, 3.0, 0.65), 0.00012, 0.5, n1)
    n1 = g.bump(lip_lines, 0.0006, g.mul(lips, 0.7), n1)
    x, _, z = g.split(rest)
    warp = g.noise(own, 34.0, 2.0)
    lifted, knit, squint = g.value("raise"), g.value("frown"), g.value("squint")
    waves = lambda v: g.math("POWER", g.math("ABSOLUTE", g.math("SINE", v)), 0.35)  # flat skin with narrow furrows
    across = waves(g.add(g.mul(z, 360.0), g.mul(warp, 9.0)))
    n1 = g.bump(across, 0.0016, g.math("MULTIPLY", forehead, g.add(g.mul(lifted, 0.75), max(0.0, age - 0.25) * 0.75), clamp=True), n1)
    upright = waves(g.add(g.mul(g.math("ABSOLUTE", x), 330.0), g.add(g.mul(warp, 2.5), 0.4)))
    n1 = g.bump(upright, 0.0016, g.math("MULTIPLY", frown, g.add(g.mul(knit, 0.9), max(0.0, age - 0.3) * 0.5), clamp=True), n1)
    fan = waves(g.add(g.mul(z, 620.0), g.mul(warp, 7.0)))
    n1 = g.bump(fan, 0.001, g.math("MULTIPLY", g.add(crow, g.mul(under, 0.35)), g.add(g.mul(squint, 0.7), max(0.0, age - 0.2) * 0.8), clamp=True), n1)
    if age > 0.55:
        n1 = g.bump(g.noise(_stretch(g, own, (120.0, 120.0, 240.0)), 1.0, 4.0, 0.6), 0.0014, (age - 0.5) * 0.7, n1)
    links.new(n1, bsdf.inputs["Normal"])

    oily = g.math("ADD", g.mul(nose, 0.5), g.mul(forehead, 0.35), clamp=True)
    rough = g.math("SUBTRACT", g.ramp(fine, 0.2, 0.8, 0.42, 0.6), g.add(g.mul(oily, 0.12), g.mul(lips, 0.12 + (0.08 if look else 0.0))))
    links.new(g.math("ADD", rough, g.mul(scalp, 0.35), clamp=True), bsdf.inputs["Roughness"])
    links.new(g.ramp(scalp, 0.1, 0.7, 0.4, 0.0), bsdf.inputs["Specular IOR Level"])
    bsdf.inputs["Subsurface Weight"].default_value = 0.35
    bsdf.inputs["Subsurface Radius"].default_value = (1.0, 0.34, 0.16)
    bsdf.inputs["Subsurface Scale"].default_value = 0.0055
    return mat


def _stretch(g: Nodes, v, by: tuple):
    n = g.nodes.new("ShaderNodeVectorMath")
    n.operation = "MULTIPLY"
    g.links.new(v, n.inputs[0])
    n.inputs[1].default_value = by
    return n.outputs[0]


# Outer and inner colour of each iris, linear.
IRIS = {
    "brown": ((0.055, 0.022, 0.009), (0.135, 0.055, 0.018)),
    "dark_brown": ((0.018, 0.008, 0.005), (0.045, 0.018, 0.008)),
    "amber": ((0.16, 0.065, 0.012), (0.3, 0.13, 0.025)),
    "hazel": ((0.075, 0.062, 0.022), (0.19, 0.088, 0.022)),
    "green": ((0.055, 0.085, 0.04), (0.15, 0.13, 0.045)),
    "blue": ((0.042, 0.095, 0.17), (0.12, 0.19, 0.26)),
    "gray": ((0.085, 0.105, 0.12), (0.18, 0.2, 0.21)),
}


def eye(name: str, kind: str, seed: int = 0, age: float = 0.0):
    """The ball of the eye: white that reddens towards the corners with a few fine veins, and an iris of fibres around the pupil."""
    mat, nodes, links, bsdf = _new(name)
    g = Nodes(mat)
    r, ca, sa = g.split(g.attr("iris").outputs["Vector"])
    outer, inner = IRIS[kind]
    way = g.vec(g.add(ca, seed % 31), sa, g.mul(r, 0.22))
    fibre, coarse = g.noise(way, 19.0, 3.0, 0.7), g.noise(way, 4.5, 2.0)
    pupil = 0.4
    iris = g.mix(inner, outer, g.ramp(g.add(r, g.mul(coarse, 0.3)), 0.62, 0.98))
    iris = g.mix(iris, tuple(min(x * 2.6, 0.9) for x in inner), g.mul(g.ramp(fibre, 0.52, 0.76), 0.65))
    iris = g.mix(iris, tuple(x * 0.25 for x in outer), g.mul(g.ramp(fibre, 0.5, 0.3), 0.7))
    iris = g.mix(iris, tuple(x * 0.12 for x in outer), g.ramp(r, 0.84, 1.0, 0.0, 0.9))  # the dark ring round it
    iris = g.mix((0.0015, 0.0015, 0.0015), iris, g.ramp(g.add(r, g.mul(g.math("SUBTRACT", coarse, 0.5), 0.05)), pupil - 0.03, pupil + 0.045))
    white = g.mix((0.62, 0.575, 0.54), (0.5, 0.33, 0.28), g.ramp(g.math("ABSOLUTE", g.mul(ca, r)), 1.15, 2.1, 0.0, 0.75))
    vein = g.math("ABSOLUTE", g.math("SUBTRACT", g.noise(g.vec(g.mul(ca, r), g.add(g.mul(sa, r), seed % 17), 0.0), 5.0, 5.0, 0.62), 0.5))
    white = g.mix(white, (0.42, 0.075, 0.055), g.mul(g.ramp(vein, 0.0, 0.02, 1.0, 0.0), g.ramp(r, 1.2, 1.9, 0.0, 0.5 + 0.2 * age)))
    white = g.tint(white, (0.45, 0.4, 0.4), g.ramp(g.mul(sa, r), 0.5, 1.25, 0.0, 0.75))  # the upper lid's shadow
    c = g.mix(iris, white, g.ramp(r, 0.95, 1.07))
    links.new(c, bsdf.inputs["Base Color"])
    links.new(g.ramp(r, 0.95, 1.05, 0.5, 0.16), bsdf.inputs["Roughness"])
    links.new(g.ramp(r, 0.95, 1.05, 0.0, 0.35), bsdf.inputs["Specular IOR Level"])  # over the iris only the clear front shines
    bsdf.inputs["Subsurface Weight"].default_value = 0.08
    bsdf.inputs["Subsurface Scale"].default_value = 0.002
    return mat


def wet(name: str):
    """Clear and shining: the front of the eye, and the water along its lower lid. Light goes straight through, which both engines do cheaply."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    clear, shine = nodes.new("ShaderNodeBsdfTransparent"), nodes.new("ShaderNodeBsdfGlossy")
    shine.inputs["Roughness"].default_value = 0.03
    fres, mix, out = nodes.new("ShaderNodeFresnel"), nodes.new("ShaderNodeMixShader"), nodes.new("ShaderNodeOutputMaterial")
    fres.inputs["IOR"].default_value = 1.38
    links.new(fres.outputs[0], mix.inputs[0])
    links.new(clear.outputs[0], mix.inputs[1])
    links.new(shine.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], out.inputs["Surface"])
    mat.surface_render_method = "BLENDED"
    return mat


def hair(name: str, color: str, rough: float = 0.3):
    """Hair as fibres that light passes along and through. The traced renderer has a real model of a hair; the quick one gets a close stand-in."""
    mat, nodes, links, bsdf = _new(name)
    g = Nodes(mat)
    base = _rgba(color)
    info = nodes.new("ShaderNodeHairInfo")
    tone = g.attr("tone").outputs["Fac"]
    at = info.outputs["Intercept"]
    c = g.mix(tuple(x * 0.55 for x in base), tuple(min(1.0, x * 1.5 + 0.004) for x in base), tone)
    c = g.mix(tuple(x * 0.4 for x in base), c, g.ramp(at, 0.0, 0.35, 0.25, 1.0))  # darker at the roots, where hair shades itself
    c = g.tint(c, (1.12, 1.0, 0.9), g.ramp(at, 0.6, 1.0, 0.0, 0.5))
    links.new(c, bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.52
    links.new(g.ramp(at, 0.08, 0.4, 0.0, 0.22), bsdf.inputs["Specular IOR Level"])  # no shine at the parting and crown
    bsdf.inputs["Specular Tint"].default_value = (*(min(1.0, x * 1.8 + 0.25) for x in base[:3]), 1.0)
    quick = next(n for n in nodes if n.type == "OUTPUT_MATERIAL")
    quick.target = "EEVEE"
    fibre = nodes.new("ShaderNodeBsdfHairPrincipled")
    fibre.parametrization = "COLOR"
    links.new(g.tint(c, (0.45, 0.42, 0.4), 1.0), fibre.inputs["Color"])  # many fibres scatter far more light than one surface
    fibre.inputs["Roughness"].default_value, fibre.inputs["IOR"].default_value = rough, 1.3
    fibre.inputs["Radial Roughness"].default_value = 0.35
    fibre.inputs["Random Roughness"].default_value = 0.2
    traced = nodes.new("ShaderNodeOutputMaterial")
    traced.target = "CYCLES"
    links.new(fibre.outputs[0], traced.inputs["Surface"])
    return mat


def crease(mat) -> None:
    """Adds folds to a cloth that deepen as the joint under them bends (the "bend0".. values, one per anatomy.FOLDS)."""
    from .anatomy import FOLDS

    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is None or not mat.node_tree.nodes:
        return
    g = Nodes(mat)
    rest = g.attr("rest").outputs["Vector"]
    masks = [*g.split(g.attr("fold1").outputs["Vector"]), *g.split(g.attr("fold2").outputs["Vector"]), *g.split(g.attr("fold3").outputs["Vector"])]
    along = masks.pop()
    total = None
    for k in range(len(FOLDS)):
        x = g.mul(masks[k], g.value(f"bend{k}"))
        total = x if total is None else g.add(total, x)
    warp = g.noise(rest, 9.0, 2.0)
    broken = g.noise(rest, 16.0, 2.0)
    wave = g.math("SINE", g.add(g.mul(along, 210.0), g.mul(warp, 16.0)))
    ridge = g.mul(g.math("POWER", g.add(g.mul(wave, 0.5), 0.5), 1.6), g.ramp(broken, 0.3, 0.6))
    old = bsdf.inputs["Normal"].links[0].from_socket if bsdf.inputs["Normal"].links else None
    g.links.new(g.bump(ridge, 0.011, g.math("MULTIPLY", total, 0.9, clamp=True), old), bsdf.inputs["Normal"])


def whisker(name: str, color: str):
    """Beard hair, which is modelled as thin solid hairs so it can move with the jaw."""
    mat, nodes, links, bsdf = _new(name)
    g = Nodes(mat)
    base = _rgba(color)
    tone, _, _ = g.split(g.attr("tone3").outputs["Vector"])
    links.new(g.mix(tuple(x * 0.45 for x in base), tuple(min(1.0, x * 1.35 + 0.006) for x in base), tone), bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.45
    bsdf.inputs["Specular IOR Level"].default_value = 0.35
    return mat
