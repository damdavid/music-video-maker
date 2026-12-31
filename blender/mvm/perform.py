"""Turns recorded takes into a performance on our own skeleton: looping, planted feet, directed arms and gaze. Only numpy.

A performance is, per frame, how far each bone is turned from its rest pose (in the character's own space, facing -Y) and
where the hips are. Metres throughout.
"""

import math
from dataclasses import dataclass

import numpy as np

from .mocap import FPS, Clip, orthonormal

UP = np.array([0.0, 0.0, 1.0])
# Limbs are lined up with the performer's; everything else turns by as much as the performer's does.
ALIGNED = {
    "LeftUpLeg": "LeftLeg", "LeftLeg": "LeftFoot", "RightUpLeg": "RightLeg", "RightLeg": "RightFoot",
    "LeftArm": "LeftForeArm", "LeftForeArm": "LeftHand", "RightArm": "RightForeArm", "RightForeArm": "RightHand",
}
# Bones the recordings don't have, or have only as noise, and whose turn they copy.
COPIES = {"LeftEye": "Head", "RightEye": "Head", "LeftHand": "LeftForeArm", "RightHand": "RightForeArm", "LThumb": "LeftHand", "RThumb": "RightHand", "LeftFingerBase": "LeftHand", "RightFingerBase": "RightHand", "LeftHandFinger1": "LeftHand", "RightHandFinger1": "RightHand"}
SOLES = ("LeftFoot", "LeftToeBase", "RightFoot", "RightToeBase")


@dataclass
class Skeleton:
    names: list[str]  # parents before children
    parents: list[int]
    head: np.ndarray  # (B, 3)
    tail: np.ndarray

    def index(self, name: str) -> int:
        return self.names.index(name)

    def dir(self, name: str) -> np.ndarray:
        i = self.index(name)
        return _unit(self.tail[i] - self.head[i])

    def length(self, a: str, b: str) -> float:
        return float(np.linalg.norm(self.head[self.index(a)] - self.head[self.index(b)]))


@dataclass
class Performance:
    turn: np.ndarray  # (F, B, 3, 3)
    hips: np.ndarray  # (F, 3)
    held: list | None = None  # what the right hand holds: (how much per frame, how, the hand), see direct.carry
    flat: dict | None = None  # hands lying flat on something: side -> which way the fingers point

    def joints(self, sk: Skeleton) -> np.ndarray:
        """(F, B, 3) where each bone starts."""
        out = np.zeros((len(self.turn), len(sk.names), 3))
        for b, p in enumerate(sk.parents):
            out[:, b] = self.hips if p < 0 else out[:, p] + np.einsum("fij,j->fi", self.turn[:, p], sk.head[b] - sk.head[p])
        return out

    def tips(self, sk: Skeleton, joints: np.ndarray | None = None) -> np.ndarray:
        j = self.joints(sk) if joints is None else joints
        return j + np.einsum("fbij,bj->fbi", self.turn, sk.tail - sk.head)


def _unit(v: np.ndarray) -> np.ndarray:
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def between(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """The smallest rotation taking direction a to direction b."""
    a, b = _unit(a), _unit(b)
    v, c = np.cross(a, b), float(a @ b)
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k / max(1.0 + c, 1e-6)


# From the hip joint down to what someone sits on, in heights.
SEAT_UNDER = 0.055


def turn_z(rad) -> np.ndarray:
    c, s = np.cos(rad), np.sin(rad)
    o, i = np.zeros_like(c), np.ones_like(c)
    return np.stack([c, -s, o, s, c, o, o, o, i], -1).reshape(*np.shape(c), 3, 3)


def about(axis: np.ndarray, rad: np.ndarray) -> np.ndarray:
    """Rotation about a (per-frame) axis by a (per-frame) angle."""
    a, rad = _unit(axis), np.asarray(rad)
    x, y, z = np.moveaxis(a, -1, 0)
    o = np.zeros_like(x)
    k = np.stack([o, -z, y, z, o, -x, -y, x, o], -1).reshape(*x.shape, 3, 3)
    s, c = np.sin(rad)[..., None, None], np.cos(rad)[..., None, None]
    return np.eye(3) + s * k + (1 - c) * (k @ k)


def mix(a: np.ndarray, b: np.ndarray, k) -> np.ndarray:
    """Part of the way from one rotation to another."""
    k = np.asarray(k, dtype=float)
    k = k.reshape(*k.shape, *([1] * (a.ndim - k.ndim)))
    m = a + (b - a) * k
    return orthonormal(m[..., 0], m[..., 1])


def smooth(x: np.ndarray, frames: float) -> np.ndarray:
    """Averages a per-frame signal over about this many frames either side."""
    n = max(int(round(frames)), 0)
    if n == 0 or len(x) < 2:
        return x
    w = np.hanning(2 * n + 3)[1:-1]
    pad = np.concatenate([np.repeat(x[:1], n, 0), x, np.repeat(x[-1:], n, 0)])
    flat = pad.reshape(len(pad), -1)
    return np.stack([np.convolve(flat[:, i], w / w.sum(), "valid") for i in range(flat.shape[1])], -1).reshape(x.shape)


# ------------------------------------------------------------------ takes


def retarget(clip: Clip, sk: Skeleton) -> Performance:
    F = clip.frames
    turn = np.zeros((F, len(sk.names), 3, 3))
    for b, name in enumerate(sk.names):
        src = name if name in clip.names else COPIES.get(name, "Hips")
        if name in COPIES:
            turn[:, b] = turn[:, sk.index(COPIES[name])]
            continue
        j = clip.index(src)
        turn[:, b] = clip.rot[:, j] @ clip.tpose[j].T
        if name in ALIGNED:
            c = clip.index(ALIGNED[name])
            turn[:, b] = turn[:, b] @ between(sk.dir(name), clip.tpose[j] @ clip.offsets[c])
    leg = sk.length("LeftUpLeg", "LeftLeg") + sk.length("LeftLeg", "LeftFoot")
    return Performance(turn, clip.root * (leg / clip.leg))


def split(turn: np.ndarray, axis: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """A rotation as a swing of `axis` to its new direction, and how far (radians) it first spins about that axis."""
    to = turn @ axis
    v, c = np.cross(np.broadcast_to(axis, to.shape), to), to @ axis
    x, y, z = np.moveaxis(v, -1, 0)
    o = np.zeros_like(x)
    k = np.stack([o, -z, y, z, o, -x, -y, x, o], -1).reshape(*x.shape, 3, 3)
    swing = np.eye(3) + k + (k @ k) / np.maximum(1 + c, 1e-3)[..., None, None]
    rest = np.swapaxes(swing, -1, -2) @ turn
    side = _unit(np.cross(axis, UP if abs(axis[2]) < 0.9 else np.array([1.0, 0, 0])))
    w = rest @ side
    return swing, np.arctan2(np.cross(np.broadcast_to(side, w.shape), w) @ axis, w @ side)


def shrug(p: Performance, sk: Skeleton) -> None:
    """Collarbones follow the arms, which the recordings leave out: down when the arms hang, up when they reach."""
    chest = p.turn[:, sk.index("Spine1")]
    for side in ("Left", "Right"):
        arm = np.swapaxes(chest, -1, -2) @ p.turn[:, sk.index(f"{side}Arm")]
        lift = (arm @ sk.dir(f"{side}Arm"))[:, 2]  # -1 hanging .. 1 overhead
        angle = np.interp(lift, [-1, -0.5, 0.2, 1.0], [-0.3, -0.12, 0.1, 0.42]) * (1 if side == "Left" else -1)
        p.turn[:, sk.index(f"{side}Shoulder")] = chest @ about(np.broadcast_to(np.array([0.0, -1.0, 0.0]), (len(angle), 3)), angle)


def soften(p: Performance, sk: Skeleton, upper: float = 0.3) -> None:
    """Upper arms twist less than the recording says (the forearm does most of it, and the shoulder's skin would balloon), and hands
    sit as they do on people: thumb forward when the arm hangs, thumb up when the forearm is level. Call after everything but curl."""
    chest = p.turn[:, sk.index("Spine1")]
    ahead = chest @ np.array([0.0, -1.0, 0.0])
    for side in ("Left", "Right"):
        a, f, h = (sk.index(f"{side}{n}") for n in ("Arm", "ForeArm", "Hand"))
        axis = sk.dir(f"{side}Arm")
        swing, twist = split(np.swapaxes(chest, -1, -2) @ p.turn[:, a], axis)
        p.turn[:, a] = chest @ swing @ about(np.broadcast_to(axis, (len(twist), 3)), twist * upper)
        along, out, _ = hand_rest(sk, side)
        lower = p.turn[:, f] @ sk.dir(f"{side}ForeArm")
        up = np.broadcast_to(UP, lower.shape)
        level = 1 - np.abs(lower[:, 2:])
        thumb = ahead * (1.05 - level) + up * level
        want = orthonormal(lower, thumb) @ orthonormal(along, out).T
        # A raised hand keeps the way the performer held it.
        k = np.clip((0.75 - lower[:, 2]) / 0.4, 0, 1)
        before = p.turn[:, h].copy()
        p.turn[:, h] = mix(p.turn[:, h], want, k)
        # The forearm's skin turns half way with the hand.
        _, roll = split(np.swapaxes(p.turn[:, f], -1, -2) @ p.turn[:, h], sk.dir(f"{side}ForeArm"))
        p.turn[:, f] = p.turn[:, f] @ about(np.broadcast_to(sk.dir(f"{side}ForeArm"), (len(roll), 3)), np.clip(roll, -1.6, 1.6) * 0.5)
        change = p.turn[:, h] @ np.swapaxes(before, -1, -2)
        for n in ("LThumb", "LeftFingerBase", "LeftHandFinger1") if side == "Left" else ("RThumb", "RightFingerBase", "RightHandFinger1"):
            i = sk.index(n)
            p.turn[:, i] = change @ p.turn[:, i]


def flat_feet(p: Performance, sk: Skeleton) -> None:
    """A foot that is down and still lies flat on the ground, whatever the marker noise says."""
    joints, tips = p.joints(sk), p.tips(sk)
    for side in ("Left", "Right"):
        f, t = sk.index(f"{side}Foot"), sk.index(f"{side}ToeBase")
        toe = joints[:, t]
        speed = np.linalg.norm(np.gradient(toe[:, :2], axis=0), axis=1) * FPS if len(toe) > 1 else np.zeros(len(toe))
        height = np.minimum(joints[:, f, 2] - sk.head[f, 2], tips[:, t, 2] - sk.tail[t, 2] + 0.03)
        down = smooth(np.clip(1.6 - height / 0.04, 0, 1) * np.clip(1.8 - speed / 0.35, 0, 1), 2)
        ahead = p.turn[:, f] @ np.array([0.0, -1.0, 0.0])
        level = turn_z(np.arctan2(ahead[:, 0], -ahead[:, 1]))
        p.turn[:, f] = mix(p.turn[:, f], level, down)
        # Toes bend at most a little against the foot; the recordings often fling them about.
        p.turn[:, t] = mix(p.turn[:, f], p.turn[:, t], 0.25 * (1 - down))


def grounded(p: Performance, sk: Skeleton, airborne: bool = False) -> Performance:
    """Stands the performance on the floor. When it leaves the ground on purpose, only the lowest moments around each frame touch."""
    joints = p.joints(sk)
    ids = [sk.index(n) for n in SOLES]
    low = np.min(np.concatenate([joints[:, ids, 2] - sk.head[ids, 2], (p.tips(sk, joints)[:, ids, 2] - sk.tail[ids, 2])], 1), 1)
    if airborne:
        n = FPS
        pad = np.concatenate([np.repeat(low[:1], n), low, np.repeat(low[-1:], n)])
        low = np.array([pad[i : i + 2 * n + 1].min() for i in range(len(low))])
        low = smooth(low, 8)
    else:
        low = smooth(low, 1.5)
    hips = p.hips.copy()
    hips[:, 2] -= low
    return Performance(p.turn, hips)


def sit_down(p: Performance, sk: Skeleton, H: float) -> None:
    """Lowers someone sitting on the ground until they touch it, the legs folding up a little so the feet stay where they are."""
    drop = max(0.0, float(np.median(p.hips[:, 2])) - SEAT_UNDER * H)
    joints = p.joints(sk)
    for side in ("Left", "Right"):
        hip, foot = joints[:, sk.index(f"{side}UpLeg")], joints[:, sk.index(f"{side}Foot")]
        leg = foot - hip
        far = np.linalg.norm(leg, axis=1)
        flat = np.stack([leg[:, 0], leg[:, 1], 0 * far], 1)
        side_axis = np.cross(_unit(flat), np.array([0.0, 0.0, 1.0]))
        lift = np.arcsin(np.clip((leg[:, 2] + drop) / far, -1, 1)) - np.arcsin(np.clip(leg[:, 2] / far, -1, 1))
        for name in ("UpLeg", "Leg"):
            i = sk.index(f"{side}{name}")
            p.turn[:, i] = about(side_axis, lift) @ p.turn[:, i]
    p.hips[:, 2] -= drop


def _spread(p: Performance) -> np.ndarray:
    return p.turn[:, :, :, :2].reshape(len(p.turn), -1)


def cycle(p: Performance, shortest: int, blend: int = 6) -> tuple[Performance, np.ndarray]:
    """The stretch of a take that repeats best, its end eased into its start, and how far it travels each time round."""
    x = _spread(p)
    v = np.gradient(x, axis=0)
    F = len(x)
    shortest = min(shortest, F - 2)
    feel = np.concatenate([x, 3 * v], 1)
    d = np.sqrt(np.maximum((feel**2).sum(1)[:, None] + (feel**2).sum(1)[None] - 2 * feel @ feel.T, 0))
    i, j = np.indices((F, F))
    # A slightly worse join is worth it for a longer stretch: it repeats less often.
    cost = np.where((j - i >= shortest) & (i + blend < F), d * (1 + 0.15 * shortest / np.maximum(j - i, 1)), np.inf)
    a, b = np.unravel_index(np.argmin(cost), cost.shape)
    travel = p.hips[b] - p.hips[a]
    travel[2] = 0.0
    turn, hips = p.turn[a:b].copy(), p.hips[a:b].copy()
    n = min(blend, a, b - a)
    for k in range(n):  # the last frames lean toward what came just before the start
        w = (k + 1) / (n + 1)
        turn[-n + k] = mix(turn[-n + k], p.turn[a - n + k], w)
        hips[-n + k] = hips[-n + k] * (1 - w) + (p.hips[a - n + k] + travel) * w
    return Performance(turn, hips), travel


def _at(p: Performance, where: np.ndarray, travel: np.ndarray | None = None) -> Performance:
    """The performance at fractional frames; past the end it starts again, `travel` further on."""
    F = len(p.turn)
    if travel is None:
        where = np.clip(where, 0, F - 1.001)
    lap = np.floor(where / F)
    u = where - lap * F
    i = np.floor(u).astype(int) % F
    j = (i + 1) % F
    k = u - np.floor(u)
    wrap = np.zeros(3) if travel is None else travel
    hips = p.hips[i] * (1 - k)[:, None] + (p.hips[j] + ((j < i)[:, None] * wrap)) * k[:, None]
    return Performance(mix(p.turn[i], p.turn[j], k), hips + lap[:, None] * wrap)


def _back_and_forth(x: np.ndarray, length: float, ease: float = 12.0) -> np.ndarray:
    """0..length..0 with soft turns, so a take can run on by playing backwards."""
    u = np.abs((x % (2 * length)) - length)
    u = length - u
    e = min(ease, length / 3)
    soft = lambda d: np.where(d < e, d * d / (2 * e) + e / 2, d)
    return np.clip(length - soft(length - soft(u)), 0, length)


def fit_tempo(period_s: float, beat_len: float, lo: float = 0.88, hi: float = 1.14) -> float:
    """How much faster to play something with this period so it lands on the beat, or 1 if that would look rushed or slow."""
    if beat_len <= 0 or period_s <= 0:
        return 1.0
    rates = [period_s / (n * beat_len) for n in (0.5, 1, 2, 3, 4, 6, 8, 12, 16, 24, 32)]
    best = min(rates, key=lambda r: abs(np.log(r)))
    return float(best) if lo <= best <= hi else 1.0


def pace(p: Performance, seconds: float) -> float:
    """Metres a second over the whole performance."""
    return float(np.linalg.norm(p.hips[-1, :2] - p.hips[0, :2]) / max(seconds, 1e-3))


def play(clip: Clip, sk: Skeleton, t: np.ndarray, kind: str, action: str, beat_len: float = 0.0, offset: float = 0.0, speed: float | None = None) -> Performance:
    """The take at times t (seconds from the character's start), repeating as needed, facing -Y and starting at the origin."""
    base = retarget(clip, sk)
    base = grounded(base, sk, airborne=action in ("jump", "run"))
    flat_feet(base, sk)
    base = grounded(base, sk, airborne=action in ("jump", "run"))
    shrug(base, sk)
    moving = action in ("walk", "run")
    if kind == "loop" or action == "dance":
        one, travel = cycle(base, 24 if action == "walk" else 15 if action == "run" else int(0.55 * clip.frames), 6 if moving else 12)
        if not moving:
            travel = np.zeros(3)
            drift = np.linspace(0, 1, len(one.hips))[:, None] * (one.hips[-1] - one.hips[0])
            drift[:, 2] = 0
            one = Performance(one.turn, one.hips - drift)
        rate = fit_tempo(len(one.turn) / FPS / (2 if moving else 1), beat_len)
        if moving and speed:  # keeping pace with someone
            rate = speed / max(np.linalg.norm(travel) / (len(one.turn) / FPS), 0.1)
        out = _at(one, (t * rate + offset) * FPS, travel)
        ahead = travel if moving else None
    else:
        out = _at(base, _back_and_forth((t + offset) * FPS, len(base.turn) - 1.01))
        ahead = None
    if ahead is not None and np.linalg.norm(ahead) > 0.1:
        yaw = np.arctan2(ahead[0], -ahead[1])
    else:  # the way the chest faces on the whole
        fwd = -(out.turn[:, sk.index("Spine1")] @ np.array([0.0, 1.0, 0.0])).mean(0)
        yaw = np.arctan2(fwd[0], -fwd[1])
    r = turn_z(-yaw)
    hips = out.hips @ r.T
    middle = hips[0].copy() if moving else hips.mean(0)
    middle[2] = 0
    return Performance(r @ out.turn, hips - middle)


# ------------------------------------------------------------------ direction on top of a take


def _frame(upper: np.ndarray, normal: np.ndarray) -> np.ndarray:
    return orthonormal(upper, normal)


def aim_arm(p: Performance, sk: Skeleton, side: str, target: np.ndarray, weight, pole=(0.0, 0.6, -1.0), joints: np.ndarray | None = None) -> None:
    """Moves a hand's wrist to a point (per frame, in the character's space). `pole` is where the elbow points, relative to the chest."""
    names = (f"{side}Arm", f"{side}ForeArm", f"{side}Hand")
    a, f, h = (sk.index(n) for n in names)
    joints = p.joints(sk) if joints is None else joints
    chest = p.turn[:, sk.index("Spine1")]
    S = joints[:, a]
    U, L = sk.length(names[0], names[1]), sk.length(names[1], names[2])
    to = target - S
    d = np.clip(np.linalg.norm(to, axis=1), 0.12, (U + L) * 0.985)
    to = _unit(to)
    side_x = 1.0 if side == "Left" else -1.0
    bend = chest @ _unit(np.array([pole[0] * side_x, pole[1], pole[2]]))
    bend = _unit(bend - np.sum(bend * to, 1, keepdims=True) * to)
    cos = np.clip((U * U + d * d - L * L) / (2 * U * d), -1, 1)
    upper = to * cos[:, None] + bend * np.sqrt(1 - cos**2)[:, None]
    lower = _unit(S + to * d[:, None] - (S + upper * U))
    normal = np.cross(upper, lower)
    rest_u, rest_l = sk.dir(names[0]), sk.dir(names[1])
    rest_n = np.cross(rest_u, rest_l)
    k = np.broadcast_to(np.asarray(weight, dtype=float), (len(p.turn),))
    new_u = _frame(upper, normal) @ _frame(rest_u, rest_n).T
    new_l = _frame(lower, normal) @ _frame(rest_l, rest_n).T
    p.turn[:, a] = mix(p.turn[:, a], new_u, k)
    p.turn[:, f] = mix(p.turn[:, f], new_l, k)
    for n in (h, *(sk.index(x) for x in (("LThumb", "LeftFingerBase", "LeftHandFinger1") if side == "Left" else ("RThumb", "RightFingerBase", "RightHandFinger1")))):
        p.turn[:, n] = p.turn[:, f]


def hand_rest(sk: Skeleton, side: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """At rest: which way the fingers point, which way the thumb sticks out, and which way the palm faces."""
    long = "Left" if side == "Left" else "Right"
    hand, thumb = sk.index(f"{long}Hand"), sk.index("LThumb" if side == "Left" else "RThumb")
    along = _unit(sk.tail[sk.index(f"{long}HandFinger1")] - sk.head[hand])
    out = sk.tail[thumb] - sk.head[hand]
    out = _unit(out - (out @ along) * along)
    return along, out, np.cross(along, out) * (1 if side == "Left" else -1)


def lay_hand(p: Performance, sk: Skeleton, side: str, fingers: np.ndarray) -> None:
    """Turns a hand so its fingers point one way (per frame), thumb up, lying flat."""
    along, out, _ = hand_rest(sk, side)
    fingers = _unit(fingers)
    turn = orthonormal(fingers, np.broadcast_to(UP, fingers.shape)) @ orthonormal(along, out).T
    for n in (f"{side}Hand", *(("LThumb", "LeftFingerBase", "LeftHandFinger1") if side == "Left" else ("RThumb", "RightFingerBase", "RightHandFinger1"))):
        p.turn[:, sk.index(n)] = turn


def set_hand(p: Performance, sk: Skeleton, side: str, turn: np.ndarray, weight: np.ndarray) -> None:
    """Turns a hand, fingers and all, and lets the forearm's skin take up half of the twist."""
    f = sk.index(f"{side}ForeArm")
    for n in (f"{side}Hand", *(("LThumb", "LeftFingerBase", "LeftHandFinger1") if side == "Left" else ("RThumb", "RightFingerBase", "RightHandFinger1"))):
        p.turn[:, sk.index(n)] = mix(p.turn[:, sk.index(n)], turn, weight)
    axis = sk.dir(f"{side}ForeArm")
    _, roll = split(np.swapaxes(p.turn[:, f], -1, -2) @ p.turn[:, sk.index(f"{side}Hand")], axis)
    p.turn[:, f] = p.turn[:, f] @ about(np.broadcast_to(axis, (len(roll), 3)), np.clip(roll, -1.6, 1.6) * 0.5 * weight)


def curl(p: Performance, sk: Skeleton, side: str, amount) -> None:
    """Closes the fingers toward the palm, 0 (as the hand rests) to 1 (a fist round something)."""
    names = ("LeftFingerBase", "LeftHandFinger1", "LThumb") if side == "Left" else ("RightFingerBase", "RightHandFinger1", "RThumb")
    base, tip, thumb = (sk.index(n) for n in names)
    hand = p.turn[:, sk.index(f"{side}Hand")]
    along, out, palm = hand_rest(sk, side)
    k = np.broadcast_to(np.asarray(amount, dtype=float), (len(p.turn),))
    n = len(k)
    axis = np.broadcast_to(np.cross(along, palm), (n, 3))
    p.turn[:, base] = hand @ about(axis, 1.2 * k)
    p.turn[:, tip] = hand @ about(axis, 2.5 * k)
    # The thumb folds across to meet them.
    p.turn[:, thumb] = hand @ about(np.broadcast_to(along, (n, 3)), 0.5 * k * (1 if side == "Left" else -1)) @ about(axis, 0.5 * k)


def look(p: Performance, sk: Skeleton, target: np.ndarray, weight, most: float = 62.0) -> np.ndarray:
    """Turns the neck and head toward a point; returns what is left for the eyes, (yaw, pitch) per frame in radians."""
    joints = p.joints(sk)
    chest = p.turn[:, sk.index("Spine1")]
    head = sk.index("Head")
    want = np.einsum("fji,fj->fi", chest, _unit(target - joints[:, head]))
    yaw, pitch = np.arctan2(want[:, 0], -want[:, 1]), np.arcsin(np.clip(want[:, 2], -1, 1))
    lim = np.radians(most)
    k = np.broadcast_to(np.asarray(weight, dtype=float), yaw.shape)
    hy, hp = smooth(np.clip(yaw, -lim, lim), 5) * 0.86, smooth(np.clip(pitch, -0.6, 0.6), 5) * 0.8
    facing = lambda s: chest @ turn_z(hy * s) @ about(np.broadcast_to(np.array([1.0, 0, 0]), (len(yaw), 3)), -hp * s)
    for name, share in (("Neck", 0.3), ("Neck1", 0.6), ("Head", 1.0)):
        i = sk.index(name)
        # A little of the recorded head stays in, so a look is never a locked stare.
        p.turn[:, i] = mix(p.turn[:, i], facing(share), 0.88 * k)
    now = p.turn[:, head]
    rest = np.einsum("fji,fj->fi", now, _unit(target - p.joints(sk)[:, head]))
    eye = np.stack([np.clip(np.arctan2(rest[:, 0], -rest[:, 1]), -0.5, 0.5), np.clip(np.arcsin(np.clip(rest[:, 2], -1, 1)), -0.3, 0.3)], 1)
    return eye * k[:, None]


def clear_hips(p: Performance, sk: Skeleton, angle: float) -> None:
    """Holds both arms out from the sides by `angle` (radians), so the hands of a broad person pass their hips and not through them."""
    if angle <= 0:
        return
    for side, sign in (("Left", 1.0), ("Right", -1.0)):
        c, s = math.cos(sign * angle), math.sin(sign * angle)
        out = np.array([[c, 0.0, -s], [0.0, 1.0, 0.0], [s, 0.0, c]])
        # Only as far as the arm hangs: a raised one is clear already.
        i = sk.index(f"{side}Arm")
        hang = np.clip(-(p.turn[:, i] @ sk.dir(f"{side}Arm"))[:, 2], 0, 1)[:, None, None]
        turn = mix(np.broadcast_to(np.eye(3), p.turn[:, i].shape), np.broadcast_to(out, p.turn[:, i].shape), hang[:, 0, 0])
        for k, name in enumerate(sk.names):
            j = k
            while j >= 0 and j != i:
                j = sk.parents[j]
            if j == i:
                p.turn[:, k] = turn @ p.turn[:, k]


def bow(p: Performance, sk: Skeleton, pitch, roll=0.0) -> None:
    """Tips the upper body forward (radians) from the waist, hips staying put, and the head with it."""
    k = np.broadcast_to(np.asarray(pitch, dtype=float), (len(p.turn),))
    r = np.broadcast_to(np.asarray(roll, dtype=float), k.shape)
    hips = p.turn[:, 0]
    x, y = hips @ np.array([1.0, 0, 0]), hips @ np.array([0.0, 1.0, 0])
    lower = {"LowerBack": 0.35, "Spine": 0.7}
    legs = {"Hips", "LHipJoint", "RHipJoint", "LeftUpLeg", "RightUpLeg", "LeftLeg", "RightLeg", "LeftFoot", "RightFoot", "LeftToeBase", "RightToeBase"}
    for i, name in enumerate(sk.names):
        if name not in legs:
            s = lower.get(name, 1.0)
            p.turn[:, i] = about(y, r * s) @ about(x, k * s) @ p.turn[:, i]


def join(a: Performance, b: Performance, k: np.ndarray) -> Performance:
    """Eases from one performance to another, per frame."""
    return Performance(mix(a.turn, b.turn, k), a.hips + (b.hips - a.hips) * k[:, None])


def local(p: Performance, sk: Skeleton) -> np.ndarray:
    """Each bone's turn relative to its parent's."""
    out = p.turn.copy()
    for b, q in enumerate(sk.parents):
        if q >= 0:
            out[:, b] = np.swapaxes(p.turn[:, q], -1, -2) @ p.turn[:, b]
    return out
