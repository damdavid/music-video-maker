"""Colour grading, the beat flash and a film's finish, as one compositor chain that is keyed over the video."""

import os

import bpy

from . import materials

SAT_RANGE = (0.0, 2.0)
# The finish is measured on a 1080-line picture, so it looks the same at any size.
SOFTEN = (1.3, 0.55)  # a computer's edges are sharper than a lens can draw: the blur's radius and how much of it is mixed in
GRAIN = (1.7, 4.0)  # the size of a grain, and stops of light between the darkest and the brightest at full strength
VIGNETTE = (0.3, 1.8)  # where it begins, on the way from the middle to a corner, and stops lost in the corners at full strength


class Grade:
    """Render Layers -> hue/saturation -> brightness/contrast -> colour balance (the tint) -> exposure (the flash) -> output.
    A film adds bloom and the place's white balance in front, and softening, vignette and grain after. Words go over all of it."""

    def __init__(self, scene, film: bool = False, words=None, white=(1.0, 1.0, 1.0), grain: float = 0.0, vignette: float = 0.0):
        self.scene = scene
        self.words = self._sheet = None
        self.group = bpy.data.node_groups.new("mvm-grade", "CompositorNodeTree")
        scene.compositing_node_group = self.group
        scene.render.use_compositing = True
        nodes, links = self.group.nodes, self.group.links
        self.group.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
        src = nodes.new("CompositorNodeRLayers")
        self.hue = nodes.new("CompositorNodeHueSat")
        self.bc = nodes.new("CompositorNodeBrightContrast")
        self.balance = nodes.new("CompositorNodeColorBalance")
        self.exposure = nodes.new("CompositorNodeExposure")
        out = nodes.new("NodeGroupOutput")
        chain = [src.outputs["Image"], self.hue.inputs["Image"]], [self.hue.outputs["Image"], self.bc.inputs["Image"]], [self.bc.outputs["Image"], self.balance.inputs["Image"]], [self.balance.outputs["Image"], self.exposure.inputs["Image"]], [self.exposure.outputs["Image"], out.inputs[0]]
        for a, b in chain:
            links.new(a, b)
        if film:  # lamps, sky and wet ground bloom a little, as through a real lens
            glare = nodes.new("CompositorNodeGlare")
            for name, value in (("Type", "Bloom"), ("Threshold", 2.0), ("Strength", 0.1), ("Size", 0.5)):
                glare.inputs[name].default_value = value
            links.new(src.outputs["Image"], glare.inputs["Image"])
            balance = nodes.new("CompositorNodeColorBalance")
            next(i for i in balance.inputs if i.name == "Gain" and i.type == "RGBA").default_value = (*white, 1.0)
            links.new(glare.outputs["Image"], balance.inputs["Image"])
            links.new(balance.outputs["Image"], self.hue.inputs["Image"])
        picture = self.exposure.outputs["Image"]
        if film:
            picture = self._finish(picture, scene.render.resolution_y / 1080 * scene.render.resolution_percentage / 100, grain, vignette)
            links.new(picture, out.inputs[0])
        if words is not None:  # lyrics from their own scene, over the graded picture, with a soft shadow so they read on a bright sky
            text = nodes.new("CompositorNodeRLayers")
            text.scene = words
            blur = nodes.new("CompositorNodeBlur")
            blur.inputs["Size"].default_value = (scene.render.resolution_y / 90,) * 2
            links.new(text.outputs["Alpha"], blur.inputs["Image"])
            shade = nodes.new("CompositorNodeExposure")
            depth = nodes.new("ShaderNodeMath")
            depth.operation = "MULTIPLY"
            depth.inputs[1].default_value = -2.2
            links.new(blur.outputs["Image"], depth.inputs[0])
            links.new(depth.outputs[0], shade.inputs["Exposure"])
            links.new(picture, shade.inputs["Image"])
            over = nodes.new("CompositorNodeAlphaOver")
            links.new(shade.outputs["Image"], over.inputs["Background"])
            links.new(text.outputs["Image"], over.inputs["Foreground"])
            links.new(over.outputs[0], out.inputs[0])
            self.words, self._text = words, text
        self._last = None

    def words_first(self, folder: str, a: int, b: int, step: int = 1) -> None:
        """Draws the words of frames a to b - 1 (or every `step`th) into files and lays those over the picture, instead of drawing them with every frame.
        Going back and forth between two scenes makes Cycles start again from nothing each frame: slow, and on a Mac one start in
        some dozens never ends."""
        if self.words is None:
            return
        r = self.words.render
        r.image_settings.file_format, r.image_settings.color_mode, r.image_settings.color_depth = "OPEN_EXR", "RGBA", "16"
        r.image_settings.exr_codec = "ZIP"
        r.filepath = os.path.join(folder, "words-######")
        self.words.frame_start, self.words.frame_end, self.words.frame_step = a, b - 1, step
        bpy.ops.render.render(animation=True, scene=self.words.name)
        image = bpy.data.images.load(os.path.join(folder, f"words-{a:06d}.exr"))
        image.source = "SEQUENCE"
        drawn = self.group.nodes.new("CompositorNodeImage")
        drawn.image = image
        drawn.frame_start, drawn.frame_duration, drawn.frame_offset, drawn.use_auto_refresh = a, b - a, a - 1, True
        for link in list(self.group.links):
            if link.from_node == self._text:
                self.group.links.new(drawn.outputs[link.from_socket.name], link.to_socket)
        self.group.nodes.remove(self._text)
        self.words = None

    def _finish(self, picture, scale: float, grain: float, vignette: float):
        """What a lens and film do to a picture. The grain is a pure function of the frame, so any stretch of a film can be made on its own."""
        nodes, links = self.group.nodes, self.group.links

        def math(op, a, b, clamp=False):
            node = nodes.new("ShaderNodeMath")
            node.operation, node.use_clamp = op, clamp
            for sock, v in zip(node.inputs, (a, b)):
                if isinstance(v, (int, float)):
                    sock.default_value = v
                else:
                    links.new(v, sock)
            return node.outputs[0]

        def vector(op, a, b):
            node = nodes.new("ShaderNodeVectorMath")
            node.operation = op
            links.new(a, node.inputs[0])
            if isinstance(b, tuple):
                node.inputs[1].default_value = b
            else:
                links.new(b, node.inputs[1])
            return node

        blur = nodes.new("CompositorNodeBlur")
        blur.inputs["Size"].default_value = (SOFTEN[0] * scale,) * 2
        links.new(picture, blur.inputs["Image"])
        mix = nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        next(s for s in mix.inputs if s.name == "Factor" and s.type == "VALUE").default_value = SOFTEN[1]
        a, b = [s for s in mix.inputs if s.type == "RGBA"]
        links.new(picture, a)
        links.new(blur.outputs["Image"], b)
        picture = next(s for s in mix.outputs if s.type == "RGBA")
        if grain <= 0 and vignette <= 0:
            return picture

        where = nodes.new("CompositorNodeImageCoordinates")
        links.new(picture, where.inputs["Image"])
        stops = 0.0
        if vignette > 0:
            middle = vector("SUBTRACT", where.outputs["Normalized"], (0.5, 0.5, 0.0))
            away = vector("LENGTH", middle.outputs[0], (0.0, 0.0, 0.0)).outputs["Value"]
            edge = math("MULTIPLY", math("SUBTRACT", away, VIGNETTE[0] * 0.5**0.5), 1 / ((1 - VIGNETTE[0]) * 0.5**0.5), clamp=True)
            stops = math("MULTIPLY", math("MULTIPLY", edge, edge), -VIGNETTE[1] * vignette)
        if grain > 0:
            layer = nodes.new("ShaderNodeCombineXYZ")
            self._sheet = layer.inputs[2]
            size = 1 / (GRAIN[0] * max(scale, 0.6))
            noise = nodes.new("ShaderNodeTexNoise")
            noise.noise_dimensions = "3D"  # across, down and from sheet to sheet
            noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 1.0, 1.0
            turned = nodes.new("ShaderNodeVectorRotate")  # or the noise lines up with the pixels and shows as a grid
            turned.rotation_type, turned.inputs["Angle"].default_value = "Z_AXIS", 0.6
            links.new(vector("MULTIPLY", where.outputs["Pixel"], (size, size, 0.0)).outputs[0], turned.inputs["Vector"])
            links.new(vector("ADD", turned.outputs[0], layer.outputs[0]).outputs[0], noise.inputs["Vector"])
            stops = math("ADD", stops, math("MULTIPLY", math("SUBTRACT", noise.outputs[0], 0.5), GRAIN[1] * grain))
        light = nodes.new("CompositorNodeExposure")
        links.new(picture, light.inputs["Image"])
        links.new(stops, light.inputs["Exposure"])
        return light.outputs["Image"]

    def key(self, frame: int, g: dict, flash: float = 0.0) -> None:
        """Sets and keys the chain for one frame from grade parameters (see rules.blend_grades) and a flash amount."""
        sat = max(SAT_RANGE[0], min(SAT_RANGE[1], g["saturate"] * (1.0 - 0.5 * g["sepia"])))
        tint = materials._rgba(g["tint"])[:3]
        peak = max(tint) or 1.0
        amount = min(1.0, g["tint_amount"] * 2.0)
        gain = [1.0 + (c / peak - 1.0) * amount for c in tint]
        values = (
            (self.hue.inputs["Hue"], 0.5 + g["hue"] / 360.0),
            (self.hue.inputs["Saturation"], sat),
            (self.bc.inputs["Contrast"], (g["contrast"] - 1.0) * 100.0),
            (self.bc.inputs["Brightness"], (g["brightness"] - 1.0) * 100.0 * 0.4),
            (self.exposure.inputs["Exposure"], flash * 4.0),
        )
        for sock, v in values:
            sock.default_value = v
            sock.keyframe_insert("default_value", frame=frame)
        if self._sheet:  # new grain every frame
            self._sheet.default_value = frame * 7.37 % 1000
            self._sheet.keyframe_insert("default_value", frame=frame)
        gain_sock = next(i for i in self.balance.inputs if i.name == "Gain" and i.type == "RGBA")
        gain_sock.default_value = (*gain, 1.0)
        gain_sock.keyframe_insert("default_value", frame=frame)
