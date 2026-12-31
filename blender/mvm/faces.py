"""How the editor's face settings become MakeHuman shape targets. Each setting runs from -1 to 1, with 0 the average face."""

# setting -> the targets it moves (each a pair, "-decr"/"-incr" unless ENDS says otherwise) and how much of each a full setting uses, down and up.
SHAPES: dict[str, tuple[tuple[str, float, float], ...]] = {
    "width": (("head/head-scale-horiz", 0.45, 0.45), ("head/head-fat", 0.55, 0.55)),
    "jaw": (("chin/chin-width", 1.0, 0.5),),
    "nose_width": (("nose/nose-scale-horiz", 1.0, 1.0),),
    "nose_length": (("nose/nose-scale-vert", 0.8, 0.8),),
    "eyes": (("eyes/l-eye-scale", 0.8, 0.8), ("eyes/r-eye-scale", 0.8, 0.8)),
    "lips": (("mouth/mouth-lowerlip-volume", 0.8, 0.8), ("mouth/mouth-upperlip-volume", 0.8, 0.8), ("mouth/mouth-lowerlip-height", 0.5, 0.5), ("mouth/mouth-upperlip-height", 0.5, 0.5)),
    "cheekbones": (("cheek/l-cheek-bones", 0.9, 0.9), ("cheek/r-cheek-bones", 0.9, 0.9), ("cheek/l-cheek-volume", 0.3, 0.0), ("cheek/r-cheek-volume", 0.3, 0.0)),
    "brow": (("eyebrows/eyebrows-trans", 0.8, 0.8), ("forehead/forehead-nubian", 0.35, 0.0)),
    "chin": (("chin/chin-prominent", 0.8, 0.8), ("chin/chin-height", 0.5, 0.6)),
    "ears": (("ears/l-ear-scale", 0.7, 0.7), ("ears/r-ear-scale", 0.7, 0.7), ("ears/l-ear-wing", 0.3, 0.6), ("ears/r-ear-wing", 0.3, 0.6)),
}
ENDS = {"eyebrows/eyebrows-trans": ("down", "up")}
PAIRS = tuple(dict.fromkeys(name for pairs in SHAPES.values() for name, _, _ in pairs))


def ends(name: str) -> tuple[str, str]:
    return ENDS.get(name, ("decr", "incr"))


TARGETS = tuple(f"{name}-{way}" for name in PAIRS for way in ends(name))


def amounts(face: dict) -> dict[str, float]:
    """The targets a chosen face needs and how much of each."""
    out = {}
    for setting, pairs in SHAPES.items():
        x = max(-1.0, min(1.0, float(face.get(setting) or 0)))
        if x:
            out.update({f"{name}-{ends(name)[x > 0]}": abs(x) * (up if x > 0 else down) for name, down, up in pairs if (up if x > 0 else down)})
    return out
