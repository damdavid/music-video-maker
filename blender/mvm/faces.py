"""How the editor's face settings become MakeHuman shape targets. Each setting runs from -1 to 1, with 0 the average face."""

# setting -> the targets it moves (each a "-decr"/"-incr" pair) and how much of each a full setting uses, down and up.
SHAPES: dict[str, tuple[tuple[str, float, float], ...]] = {
    "width": (("head/head-scale-horiz", 0.45, 0.45), ("head/head-fat", 0.55, 0.55)),
    "jaw": (("chin/chin-width", 1.0, 0.5),),
    "nose_width": (("nose/nose-scale-horiz", 1.0, 1.0),),
    "nose_length": (("nose/nose-scale-vert", 0.8, 0.8),),
    "eyes": (("eyes/l-eye-scale", 0.8, 0.8), ("eyes/r-eye-scale", 0.8, 0.8)),
    "lips": (("mouth/mouth-lowerlip-volume", 0.8, 0.8), ("mouth/mouth-upperlip-volume", 0.8, 0.8), ("mouth/mouth-lowerlip-height", 0.5, 0.5), ("mouth/mouth-upperlip-height", 0.5, 0.5)),
}
PAIRS = tuple(dict.fromkeys(name for pairs in SHAPES.values() for name, _, _ in pairs))
TARGETS = tuple(f"{name}-{way}" for name in PAIRS for way in ("decr", "incr"))


def amounts(face: dict) -> dict[str, float]:
    """The targets a chosen face needs and how much of each."""
    out = {}
    for setting, pairs in SHAPES.items():
        x = max(-1.0, min(1.0, float(face.get(setting) or 0)))
        if x:
            out.update({f"{name}-{'incr' if x > 0 else 'decr'}": abs(x) * (up if x > 0 else down) for name, down, up in pairs})
    return out
