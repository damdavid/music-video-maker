"""Directs a person for a scene: a recorded take, then what the storyboard asks for on top - gestures, things held, touching, looks. Only numpy."""

import numpy as np

from . import perform
from .perform import Performance, Skeleton, about, aim_arm, bow, curl, look, turn_z

X, Y = np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])
# Where the right wrist goes to carry each thing, in heights, for someone facing -Y (their right is -X); None lets the arm hang.
GRIPS = {
    "umbrella": (-0.10, -0.15, 0.70), "suitcase": None, "microphone": (-0.035, -0.125, 0.825), "flowers": (-0.05, -0.17, 0.66), "lantern": (-0.15, -0.2, 0.63),
    "book": (-0.04, -0.19, 0.67), "phone": (-0.05, -0.2, 0.77), "flag": (-0.13, -0.2, 0.7), "balloon": (-0.14, -0.14, 0.68), "cup": (-0.07, -0.16, 0.72),
    "sword": (-0.17, -0.16, 0.58), "shield": (-0.13, -0.17, 0.66),
}
ELBOW_OUT = {"microphone": (0.9, 0.2, -0.7), "phone": (0.4, 0.2, -1.0)}


def chest_point(p: Performance, sk: Skeleton, at) -> np.ndarray:
    """A place given for someone standing straight, carried along with the chest as they move."""
    i = sk.index("Spine1")
    return p.joints(sk)[:, i] + np.einsum("fij,j->fi", p.turn[:, i], np.asarray(at, dtype=float) - sk.head[i])


def _breath(t: np.ndarray, period: float, phase: float = 0.0) -> np.ndarray:
    return np.sin(2 * np.pi * t / period + phase)


def gesture(p: Performance, sk: Skeleton, H: float, action: str, t: np.ndarray, since: np.ndarray, energy: np.ndarray, phase: float) -> None:
    """What the arms and back do for actions there is no recording of. They ease in over the first second and never hold quite still."""
    on = np.clip((since - 0.25) / 0.9, 0, 1)
    on = on * on * (3 - 2 * on)
    drift = np.stack([_breath(t, 5.3, phase), _breath(t, 4.1, phase + 1), _breath(t, 3.7, phase + 2)], 1) * 0.008 * H
    if action == "reach":
        far = 0.9 + 0.1 * _breath(t, 6.0, phase)
        bow(p, sk, 0.12 * on)
        target = chest_point(p, sk, (-0.05 * H, -0.36 * H, 0.86 * H)) + drift
        shoulder = p.joints(sk)[:, sk.index("RightArm")]
        aim_arm(p, sk, "Right", shoulder + (target - shoulder) * far[:, None], on, (0.5, 0.1, -1.0))
    elif action == "point":
        aim_arm(p, sk, "Right", chest_point(p, sk, (-0.09 * H, -0.42 * H, 0.83 * H)) + drift, on, (0.6, 0.0, -1.0))
    elif action == "cross_arms":
        # Forearms folded across the ribs, one over the other, each hand resting at the other elbow.
        aim_arm(p, sk, "Left", chest_point(p, sk, (-0.025 * H, -0.11 * H, 0.665 * H)), on, (1.0, 0.1, -0.45))
        aim_arm(p, sk, "Right", chest_point(p, sk, (0.025 * H, -0.15 * H, 0.69 * H)), on, (1.0, 0.1, -0.45))
    elif action == "look_up":
        bow(p, sk, -0.07 * on)
    elif action == "slump":
        bow(p, sk, 0.16 * on)
    elif action == "lean":
        bow(p, sk, -0.05, 0.0)
        aim_arm(p, sk, "Left", chest_point(p, sk, (-0.025 * H, -0.11 * H, 0.655 * H)), on * 0.95, (1.0, 0.1, -0.45))
        aim_arm(p, sk, "Right", chest_point(p, sk, (0.025 * H, -0.15 * H, 0.68 * H)), on * 0.95, (1.0, 0.1, -0.45))
    elif action == "idle":  # the pulse of the song shows a little in the shoulders
        bow(p, sk, 0.012 * energy * _breath(t, 2.4, phase))


def nod(p: Performance, sk: Skeleton, beat: np.ndarray, energy: np.ndarray, amount: float) -> None:
    """The head and neck keep time with the music."""
    dip = amount * energy * np.maximum(np.cos(2 * np.pi * beat), 0) ** 2
    for name, k in (("Neck", 0.3), ("Neck1", 0.6), ("Head", 1.0)):
        i = sk.index(name)
        p.turn[:, i] = about(p.turn[:, i] @ X, dip * k) @ p.turn[:, i]


def carry(p: Performance, sk: Skeleton, H: float, kind: str, held: np.ndarray, t: np.ndarray, beat: np.ndarray, energy: np.ndarray, guitar=None) -> None:
    """Puts the arms where an item needs them while it is held (`held` is 0..1 per frame)."""
    if kind == "guitar" and guitar is not None:
        neck, strings = guitar
        strum = np.sin(2 * np.pi * beat) * (0.012 + 0.02 * energy) * H
        fret = np.round(beat / 4) % 3 * 0.012 * H
        aim_arm(p, sk, "Left", chest_point(p, sk, neck) + np.stack([-fret, 0 * t, 0 * t], 1), held, (0.8, 0.3, -1.0))
        aim_arm(p, sk, "Right", chest_point(p, sk, np.asarray(strings) + np.array([-0.06, -0.035, 0.05]) * H) + np.stack([0 * t, 0 * t, strum], 1), held, (1.0, 0.4, -0.5))
        curl(p, sk, "Left", 0.22 + 0.4 * held)
        return
    grip = GRIPS.get(kind)
    if grip is not None:
        sway = np.stack([0.006 * _breath(t, 3.1), 0.006 * _breath(t, 2.6), 0.008 * _breath(t, 2.2)], 1) * H
        aim_arm(p, sk, "Right", chest_point(p, sk, np.array(grip) * H) + sway, held, ELBOW_OUT.get(kind, (0.35, 0.5, -1.0)))
    curl(p, sk, "Right", 0.25 + 0.4 * held)


def to_world(points: np.ndarray, yaw: np.ndarray, place: np.ndarray) -> np.ndarray:
    return np.einsum("fij,fj->fi", turn_z(yaw), points) + place


def to_own(points: np.ndarray, yaw: np.ndarray, place: np.ndarray) -> np.ndarray:
    return np.einsum("fji,fj->fi", turn_z(yaw), points - place)


def touch(kind: str, a: dict, b: dict) -> None:
    """Makes a pair's hands meet. a and b: dict(p, sk, h, yaw, place); a is the one the contact was set on."""

    def joint(o, name):
        return to_world(o["p"].joints(o["sk"])[:, o["sk"].index(name)], o["yaw"], o["place"])

    def reach(o, side, target, pole=(0.4, 0.3, -1.0)):
        aim_arm(o["p"], o["sk"], side, to_own(target, o["yaw"], o["place"]), 1.0, pole)

    def near(o, other):
        """The arm on the other person's side."""
        own = to_own(joint(other, "Spine1"), o["yaw"], o["place"])[:, 0].mean()
        return "Left" if own > 0 else "Right"

    if kind == "hug":
        for o in (a, b):
            bow(o["p"], o["sk"], 0.1)
        backs = {}
        for me, other in ((a, b), (b, a)):
            s, y, pl = other["sk"], other["yaw"], other["place"]
            backs[id(me)] = [to_world(chest_point(other["p"], s, np.array(at) * other["h"]), y, pl) for at in ((0.08, 0.075, 0.73), (-0.08, 0.075, 0.64))]
        for me in (a, b):
            left, right = backs[id(me)]  # their left side is by my right arm
            across = to_own(right, me["yaw"], me["place"]) - to_own(left, me["yaw"], me["place"])
            across[:, 2] = 0
            reach(me, "Right", left, (1.0, 0.0, -0.4))
            reach(me, "Left", right, (1.0, 0.0, -0.4))
            me["p"].flat = {"Right": across, "Left": -across}  # laid on once the arms have settled
    elif kind == "hold_hands":
        sa, sb = near(a, b), near(b, a)
        meet = (joint(a, f"{sa}UpLeg") + joint(b, f"{sb}UpLeg")) / 2
        meet[:, 2] = 0.47 * min(a["h"], b["h"])
        reach(a, sa, meet)
        reach(b, sb, meet)
        for o, s in ((a, sa), (b, sb)):
            curl(o["p"], o["sk"], s, 0.5)
    elif kind == "high_five":
        meet = (joint(a, "Head") + joint(b, "Head")) / 2
        meet[:, 2] += 0.02 * a["h"]
        reach(a, "Right", meet, (0.8, 0.0, -0.8))
        reach(b, "Right", meet + 0.0, (0.8, 0.0, -0.8))
    elif kind == "arm_around":
        sa, sb = near(a, b), near(b, a)
        over = joint(b, f"{'Right' if sb == 'Left' else 'Left'}Arm") * 0.75 + joint(b, f"{sb}Arm") * 0.25
        back = turn_z(b["yaw"]) @ Y
        reach(a, sa, over + back * 0.09 * b["h"], (0.6, 0.6, -0.6))
        waist = joint(a, "Hips") + turn_z(a["yaw"]) @ Y * 0.09 * a["h"]
        waist[:, 2] += 0.07 * a["h"]
        reach(b, sb, waist, (0.6, 0.6, -0.8))


def gaze(p: Performance, sk: Skeleton, target: np.ndarray | None, action: str, t: np.ndarray, phase: float, strength: float = 0.85) -> np.ndarray:
    """Head and eyes. With nobody to look at, the eyes still wander as people's do. Returns the eyes' (yaw, pitch)."""
    n = len(t)
    if target is None:
        eyes = np.zeros((n, 2))
    else:
        eyes = look(p, sk, target, strength)
    # Small quick jumps between looks that last a second or so.
    step = np.floor(t / 1.3 + phase)
    jump = np.stack([np.sin(step * 12.9898 + phase) * 0.11, np.sin(step * 78.233 + phase) * 0.05], 1)
    if action in ("slump",):
        jump[:, 1] -= 0.2
    return eyes + jump * (0.35 if target is not None else 1.0)


def settle(p: Performance, sk: Skeleton) -> None:
    perform.shrug(p, sk)
    perform.soften(p, sk)
    for side, fingers in (p.flat or {}).items():
        perform.lay_hand(p, sk, side, fingers)
        curl(p, sk, side, 0.12)


