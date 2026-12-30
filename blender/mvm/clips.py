"""Which recorded takes play for which action, by how the character carries themselves. Free of bpy.

Each clip: the CMU take, the seconds of it to use, and whether it can repeat ("loop") or is played through and back ("sway").
"""

import random

CLIPS = {
    "stand": ("82_08", 0.3, 7.4, "sway"),
    "stand_wait": ("40_10", 1.0, 9.0, "sway"),
    "stand_calm": ("77_02", 0.3, 7.0, "sway"),
    "talk": ("18_08", 7.5, 16.5, "sway"),
    "walk": ("35_01", 0.0, 3.0, "loop"),
    "walk_firm": ("07_01", 0.0, 2.6, "loop"),
    "walk_light": ("08_01", 0.0, 2.3, "loop"),
    "walk_heavy": ("82_10", 1.2, 4.7, "loop"),
    "run": ("09_01", 0.0, 1.2, "loop"),
    "sit": ("86_15", 19.0, 29.0, "sway"),
    "sit_lean": ("14_30", 11.5, 17.0, "sway"),
    "sit_ground": ("82_05", 0.3, 11.0, "sway"),
    "wave": ("111_37", 0.0, 2.3, "sway"),
    "dance_salsa": ("60_01", 0.3, 5.4, "sway"),
    "dance_step": ("61_03", 2.0, 14.5, "sway"),
    "dance_loose": ("111_05", 0.6, 6.5, "sway"),
    "dance_turn": ("55_01", 1.0, 13.5, "sway"),
    "cheer": ("79_69", 1.1, 5.9, "sway"),
    "joy": ("80_43", 0.8, 7.0, "sway"),
    "grief": ("79_71", 0.8, 8.4, "sway"),
    "jump": ("13_39", 0.3, 2.7, "loop"),
}
# Per action, the takes by manner; "" is the usual one. Actions left out stand still and have their arms directed instead.
TAKES = {
    "idle": {"": ("stand", "stand_wait", "stand_calm"), "tender": ("stand_calm",), "restless": ("stand_wait",), "joyful": ("talk",)},
    "walk": {"": ("walk", "walk_firm"), "confident": ("walk_firm",), "joyful": ("walk_light",), "weary": ("walk_heavy",), "tender": ("walk",), "restless": ("walk_light",)},
    "run": {"": ("run",)},
    "sit": {"": ("sit", "sit_lean"), "weary": ("sit_lean",), "tender": ("sit_lean",)},
    "wave": {"": ("wave",)},
    "dance": {"": ("dance_salsa", "dance_step", "dance_loose"), "tender": ("dance_turn",), "joyful": ("dance_step",), "confident": ("dance_salsa",), "restless": ("dance_loose",)},
    "jump": {"": ("jump",), "weary": ("jump",)},
    "cheer": {"": ("cheer", "joy")},
    "slump": {"": ("grief",)},
}
STANDING = TAKES["idle"]


def take_for(action: str, manner: str | None, seed: int) -> str:
    """The clip a character plays: by action and manner, varied by seed so two people never move in step."""
    options = TAKES.get(action, STANDING)
    picks = options.get(manner or "") or options[""]
    return random.Random(seed).choice(picks)
