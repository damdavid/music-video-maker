"""Where things are on a person: the parts of the face that take colour, creases and hair, the eyeball, and where cloth folds. Only numpy.

Everything is per vertex of MakeHuman's base mesh or of a garment on it, so it holds for any body and any face.
"""

from dataclasses import dataclass

import numpy as np

BODY_VERTS = 13380
# The edge of each lower eyelid, from the outer corner to the inner one, on the base mesh's lash strips.
LID_L, LID_R = range(14751, 14760), range(14876, 14885)
LASHES_UP = ((14742, 14751), (14867, 14876))


@dataclass
class Landmarks:
    """Heights and half widths on one face, in metres on the figure at rest."""

    eye: float
    eye_x: float
    eye_y: float
    brow: float
    top: float
    lips: float
    mouth: float  # full width
    nose_base: float
    chin: float
    front: float  # how far forward the lips are


def landmarks(at: np.ndarray, eyes: np.ndarray, upper: np.ndarray, lower: np.ndarray, nose: np.ndarray, chin: np.ndarray, brow: np.ndarray) -> Landmarks:
    """`at` is every body vertex in place; the rest say how much each belongs to a feature."""
    part = lambda m, k=0.3: at[: len(m)][m > m.max() * k]
    up, low, n = part(upper), part(lower), part(nose)
    lips = (up[:, 2].min() + low[:, 2].max()) / 2
    return Landmarks(
        eye=float(eyes[:, 2].mean()), eye_x=float(np.abs(eyes[:, 0]).mean()), eye_y=float(eyes[:, 1].min()), brow=float(part(brow)[:, 2].mean()), top=float(at[:BODY_VERTS, 2].max()),
        lips=float(lips), mouth=float(np.ptp(up[:, 0])), nose_base=float(n[:, 2].min()), chin=float(part(chin)[:, 2].min()), front=float(up[:, 1].min()),
    )


def _near(p: np.ndarray, at, size) -> np.ndarray:
    return np.exp(-np.sum(((p - np.asarray(at)) / np.asarray(size)) ** 2, 1))


def _ramp(v, a, b):
    x = np.clip((v - a) / (b - a), 0, 1)
    return x * x * (3 - 2 * x)


def regions(at: np.ndarray, m: Landmarks, ear: np.ndarray, upper: np.ndarray, lower: np.ndarray, lash: np.ndarray, head: np.ndarray) -> dict[str, np.ndarray]:
    """How much each body vertex belongs to each region of the face, 0 to 1. `head` is its share of the head bone."""
    p, x = at, np.abs(at[:, 0])
    q = np.stack([x, p[:, 1], p[:, 2]], 1)
    S = (m.top - m.eye) / 0.12
    front = head * (1 - _ramp(p[:, 1], m.eye_y + 0.03 * S, m.eye_y + 0.075 * S))
    lips = np.clip(np.maximum(upper / upper.max(), lower / lower.max()) * 2.2 - 0.25, 0, 1)
    d = np.min(np.linalg.norm(at[:, None] - lash[None], axis=2), 1) if len(at) < 4000 else np.concatenate([np.min(np.linalg.norm(at[i : i + 4000, None] - lash[None], axis=2), 1) for i in range(0, len(at), 4000)])
    above = _ramp(p[:, 2], m.eye - 0.001, m.eye + 0.004)
    return {
        "lips": lips * front,
        "cheek": _near(q, (m.eye_x * 1.35, m.eye_y + 0.012 * S, m.eye - 0.034 * S), (0.024 * S, 0.04 * S, 0.02 * S)) * front,
        "nose": _near(q, (0, m.front - 0.006, m.nose_base + 0.012 * S), (0.016 * S, 0.025 * S, 0.016 * S)) * front,
        "ear": np.clip(ear * 1.5, 0, 1),
        "forehead": _near(q, (0, m.eye_y, m.brow + 0.03 * S), (0.05 * S, 0.06 * S, 0.02 * S)) * front,
        "frown": _near(q, (0, m.eye_y - 0.01, m.brow - 0.002), (0.011 * S, 0.03 * S, 0.014 * S)) * front,
        "crow": _near(q, (m.eye_x + 0.024 * S, m.eye_y + 0.016 * S, m.eye - 0.001), (0.014 * S, 0.03 * S, 0.016 * S)) * front,
        "under": _near(q, (m.eye_x, m.eye_y, m.eye - 0.015 * S), (0.017 * S, 0.03 * S, 0.006 * S)) * front,
        "shade": (1 - _ramp(d, 0.003, 0.013 * S)) * above * front,
        "liner": (1 - _ramp(d, 0.001, 0.0032)) * (0.35 + 0.65 * above) * front,
    }


def eyeball(radius: float, iris: float = 0.5, rings: int = 34, around: int = 48) -> tuple[np.ndarray, list, np.ndarray]:
    """One eye looking along -y about the origin: points, faces, and per point (distance from the pupil's middle where the iris ends
    at 1, sideways, up). The iris is a shallow dish set back behind the clear front, which is what gives an eye its depth."""
    edge = np.arcsin(iris)
    a = np.concatenate([np.linspace(0, 1, 12) * edge, edge + (np.linspace(0, 1, rings - 11)[1:]) ** 1.2 * (np.pi * 0.72 - edge)])
    flat = np.cos(edge)
    pts, info = [], []
    for k, t in enumerate(a):
        r = np.sin(t)
        depth = np.cos(t) if t > edge + 1e-6 else flat - 0.035 * (1 - (t / edge) ** 2) - 0.02 * (1 - _ramp(np.array(t / edge), 0.86, 1.0))
        ang = np.linspace(0, 2 * np.pi, around, endpoint=False)
        pts.append(np.stack([np.cos(ang) * r, np.full(around, -depth), np.sin(ang) * r], 1) * radius)
        info.append(np.stack([np.full(around, np.sin(min(t, np.pi / 2)) / iris if t < np.pi / 2 else 2.2), np.cos(ang), np.sin(ang)], 1))
    faces = [(k * around + i, (k + 1) * around + i, (k + 1) * around + (i + 1) % around, k * around + (i + 1) % around) for k in range(len(a) - 1) for i in range(around)]
    return np.concatenate(pts), faces, np.concatenate(info)


def cornea(radius: float, iris: float = 0.5, rings: int = 14, around: int = 40) -> tuple[np.ndarray, list]:
    """The clear front of the eye: a tighter curve than the ball, meeting it just outside the iris."""
    edge = np.arcsin(min(iris * 1.12, 0.95))
    a = np.linspace(0, edge, rings)
    lift = 1.004 + 0.085 * (1 - (a / edge) ** 2) ** 1.3
    ang = np.linspace(0, 2 * np.pi, around, endpoint=False)
    pts = np.concatenate([np.stack([np.cos(ang) * np.sin(t), np.full(around, -np.cos(t)), np.sin(ang) * np.sin(t)], 1) * h * radius for t, h in zip(a, lift)])
    faces = [(k * around + i, (k + 1) * around + i, (k + 1) * around + (i + 1) % around, k * around + (i + 1) % around) for k in range(rings - 1) for i in range(around)]
    return pts, faces


# Joints that crease cloth, each with the bone it bends and how far along and around it the folds reach (metres).
FOLDS = ("LeftForeArm", "RightForeArm", "LeftLeg", "RightLeg", "Spine", "LeftArm", "RightArm")


def folds(p: np.ndarray, sk) -> tuple[np.ndarray, np.ndarray]:
    """Per point of a garment at rest: how much each joint in FOLDS creases it, and its distance along the nearest bent bone."""
    amount = np.zeros((len(p), len(FOLDS)))
    along = np.zeros(len(p))
    best = np.zeros(len(p))
    for k, name in enumerate(FOLDS):
        i = sk.index(name)
        head, d = sk.head[i], sk.dir(name)
        rel = p - head
        run = rel @ d
        off = np.linalg.norm(rel - run[:, None] * d, axis=1)
        reach, wide = {"Spine": (0.085, 0.3), "LeftArm": (0.07, 0.11), "RightArm": (0.07, 0.11), "LeftLeg": (0.095, 0.13), "RightLeg": (0.095, 0.13)}.get(name, (0.075, 0.09))
        a = np.exp(-((run / reach) ** 2)) * (1 - _ramp(off, wide * 0.75, wide))
        amount[:, k] = a
        along = np.where(a > best, run, along)
        best = np.maximum(best, a)
    return amount, along


def bends(p, sk) -> np.ndarray:
    """(F, FOLDS): how far each of those joints is bent in a performance, 0 at rest to 1 fully."""
    turn = lambda n: p.turn[:, sk.index(n)]

    def angle(a: str, b: str) -> np.ndarray:
        rel = np.swapaxes(turn(a), -1, -2) @ turn(b)
        return np.degrees(np.arccos(np.clip((np.trace(rel, axis1=1, axis2=2) - 1) / 2, -1, 1)))

    pairs = (("LeftArm", "LeftForeArm", 95), ("RightArm", "RightForeArm", 95), ("LeftUpLeg", "LeftLeg", 85), ("RightUpLeg", "RightLeg", 85), ("Hips", "Spine1", 32), ("Spine1", "LeftArm", 90), ("Spine1", "RightArm", 90))
    return np.stack([np.clip(angle(a, b) / full, 0, 1) for a, b, full in pairs], 1)
