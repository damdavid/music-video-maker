"""What the realistic renderer shoots: the place, the shots and when they cut. Free of bpy so it can be tested."""

import json
import math
import random
from dataclasses import dataclass
from pathlib import Path

LOCATIONS = {p["id"]: p for p in json.loads((Path(__file__).resolve().parents[2] / "shared" / "locations.json").read_text())}

TIMES = ("dawn", "day", "dusk", "night")
MOVERS = ("walk", "run")
MIN_SHOT_S = 1.2
MAX_SHOT_S = 7.0
MAX_MOVING_S = 4.5  # someone walking leaves the photographed spot behind

# How much of the picture's height each size shows (metres at the subject), the lens, and what it aims at (fraction of the person).
SIZES = {
    "wide": dict(span=4.6, lens=28.0, aim=0.62, fstop=5.6),
    "full": dict(span=2.35, lens=35.0, aim=0.53, fstop=4.0),
    "medium": dict(span=1.05, lens=50.0, aim=0.74, fstop=2.8),
    "close": dict(span=0.56, lens=75.0, aim=0.9, fstop=2.4),
    "extreme_close": dict(span=0.34, lens=90.0, aim=0.925, fstop=2.8),
}
ANGLES = ("eye", "low", "high", "profile", "behind", "over_shoulder")
MOVES = ("static", "push_in", "pull_out", "orbit", "track", "crane", "handheld")


@dataclass
class FilmShot:
    start: float
    end: float
    size: str = "medium"
    angle: str = "eye"
    move: str = "push_in"
    subject: str | None = None  # a character id; None frames everyone
    side: float = 1.0  # which way round the camera goes from the subject's front


def pick_location(scene: dict, seed: int) -> dict:
    """The scene's own place, else the best match in the catalogue for its setting, time and weather."""
    known = LOCATIONS.get(scene.get("location") or "")
    if known:
        return known
    setting, tod, weather = scene.get("setting") or "void", scene.get("time_of_day") or "night", scene.get("weather") or "clear"

    def score(p: dict) -> float:
        s = 0.0
        if p["setting"] == setting:
            s += 10
        s += 4 - 1.5 * abs(TIMES.index(p["time"]) - TIMES.index(tod)) if {p["time"], tod} != {"dawn", "dusk"} else 3.5
        s += 2.5 if p["weather"] == weather else (-3 if p["weather"] == "snow" else -1 if p["weather"] == "fog" else 0)
        return s

    best = max(score(p) for p in LOCATIONS.values())
    return random.Random(seed).choice([p for p in LOCATIONS.values() if score(p) >= best - 1e-6])


# Without a shot list: what suits each action, in the order an editor would reach for it.
AUTO = {
    "idle": (("wide", "eye", "push_in"), ("medium", "eye", "push_in"), ("close", "eye", "handheld"), ("full", "low", "orbit"), ("medium", "profile", "static"), ("close", "profile", "push_in")),
    "walk": (("wide", "eye", "track"), ("medium", "eye", "track"), ("full", "low", "track"), ("medium", "behind", "track"), ("close", "profile", "track")),
    "run": (("wide", "low", "track"), ("medium", "eye", "handheld"), ("full", "profile", "track"), ("medium", "behind", "handheld")),
    "sit": (("full", "eye", "push_in"), ("close", "eye", "push_in"), ("medium", "profile", "static"), ("wide", "high", "crane"), ("medium", "eye", "orbit")),
    "dance": (("full", "eye", "orbit"), ("medium", "low", "handheld"), ("wide", "eye", "push_in"), ("full", "low", "handheld"), ("medium", "eye", "orbit")),
    "jump": (("full", "low", "static"), ("wide", "eye", "orbit"), ("medium", "eye", "handheld")),
    "cheer": (("full", "low", "push_in"), ("medium", "eye", "handheld"), ("wide", "eye", "crane")),
    "slump": (("medium", "eye", "push_in"), ("wide", "high", "crane"), ("close", "profile", "static"), ("full", "eye", "pull_out")),
    "look_up": (("medium", "low", "push_in"), ("close", "profile", "push_in"), ("wide", "high", "crane")),
}


def auto_shots(action: str) -> list[dict]:
    return [dict(size=s, angle=a, move=m, subject=None, hold=1.0) for s, a, m in AUTO.get(action, AUTO["idle"])]


def shot_length(intensity: float, bar_len: float, action: str) -> float:
    """How long a shot runs on average: restless in loud sections, patient in quiet ones, in whole bars where that fits."""
    bars = 1 if intensity >= 0.7 else 2 if intensity >= 0.35 else 3
    top = MAX_MOVING_S if action in MOVERS else MAX_SHOT_S
    length = bars * (bar_len if bar_len > 0 else 2.0)
    while length > top and bars > 1:
        bars -= 1
        length = bars * bar_len
    while length < 1.6:
        length *= 2
    return min(max(length, MIN_SHOT_S), top)


def cut(start: float, end: float, shots: list[dict], downbeats: list[float], bar_len: float, intensity: float, action: str, seed: int, cuts: bool = True) -> list[FilmShot]:
    """Lays a scene's shot list over its time, cutting on downbeats. The list is run through again, from the other side, if the scene outlasts it."""
    specs = shots or auto_shots(action)
    rng = random.Random(seed)
    first = rng.choice((-1.0, 1.0))
    as_shot = lambda s, a, b, side: FilmShot(a, b, s.get("size") or "medium", s.get("angle") or "eye", s.get("move") or "push_in", s.get("subject"), side)
    if not cuts:
        return [as_shot(specs[0], start, end, first)]
    span = end - start
    each = shot_length(intensity, bar_len, action)
    top = MAX_MOVING_S if action in MOVERS else MAX_SHOT_S
    count = max(1, round(span / each))
    if shots:  # someone chose these: show every one of them if there is time
        count = max(count, min(len(shots), int(span / MIN_SHOT_S)), 1)
    count = max(count, math.ceil(span / top - 0.05))
    picked = [specs[i % len(specs)] for i in range(count)]
    weights = [min(max(float(s.get("hold") or 1.0), 0.5), 3.0) for s in picked]
    total = sum(weights)
    grid = sorted(d for d in downbeats if start < d < end)
    marks, at = [start], start
    for w in weights[:-1]:
        at += span * w / total
        near = min(grid, key=lambda d: abs(d - at), default=at)
        t = near if abs(near - at) <= max(bar_len, 0.1) * 0.6 else at
        if t - marks[-1] >= MIN_SHOT_S and end - t >= MIN_SHOT_S:
            marks.append(t)
    marks.append(end)
    return [as_shot(picked[i], marks[i], marks[i + 1], first * (1 if (i + i // max(len(specs), 1)) % 2 == 0 else -1)) for i in range(len(marks) - 1)]


def framing(shot: FilmShot, height: float, head: float, spread: float, aspect: float) -> dict:
    """Lens, distance and aim height for a shot. `head` is how high the head is (lower when seated); `spread` is the width of the group."""
    s = SIZES[shot.size]
    span = s["span"] * height / 1.75
    half_v = (18.0 if aspect < 1 else 18.0 / aspect) / s["lens"]
    half_h = half_v * aspect
    if aspect < 1:
        span *= 1.25  # a tall picture shows as much of the person as a wide one, with some air
    dist = span / (2 * half_v)
    if spread > 0:  # everyone in the picture
        dist = max(dist, (spread + 0.7) / (2 * half_h))
    top = 0.93 * height
    drop = top - head  # seated or bowed
    aim = s["aim"] * height - drop * (0.55 if shot.size in ("wide", "full") else 1.0)
    return dict(lens=s["lens"], dist=max(dist, 0.9), aim=max(aim, 0.35), fstop=s["fstop"])


def swing(angle: str, side: float, heading: float, pick: float) -> float:
    """Where the camera stands, as an angle round the subject from the audience's side (radians). `heading` is the way they face, the same way round."""
    off = {"eye": 14 + 30 * pick, "low": 12 + 30 * pick, "high": 18 + 30 * pick, "profile": 72 + 14 * pick, "behind": 145 + 22 * pick, "over_shoulder": 150.0}[angle]
    # Of the two ways round, usually the one nearer the audience, so the viewer keeps their bearings; `side` breaks near ties.
    a, b = heading + math.radians(off), heading - math.radians(off)
    if angle in ("eye", "low", "high") and abs(heading) < 0.5:
        return a if side > 0 else b
    return a if abs(a) < abs(b) else b


def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


