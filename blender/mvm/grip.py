"""How a hand holds things: fingers closed round an item finger by finger, and which way the hand turns to hold it. Only numpy.

The motion rig moves all four fingers as one, so a closed hand is modelled on the resting mesh instead (Human keeps it as a
shape key) and the item is fixed to the hand. Lengths are in metres; the hand is described by a frame at rest:
`along` the fingers, `thumb` across the palm toward the thumb (the line a held handle lies on) and `palm`, out of the palm.
"""

from dataclasses import dataclass

import numpy as np

from .perform import about


@dataclass(frozen=True)
class Hold:
    """How one kind of thing is held. Directions are for someone facing -Y (their right is -X), and turn with the chest."""

    at: tuple  # where the middle of the grip goes, in heights
    radius: float  # of what the fingers close round, in heights; for a flat thing, half its thickness
    axis: tuple | None = None  # which way the handle points, on the thumb's side
    palm: tuple | None = None  # for flat things: which way the palm faces
    bends: tuple | None = None  # for flat things: how far each finger joint bends (degrees)
    out: float = 0.004  # flat things: how far the middle lies beyond the knuckles, in heights
    lean: float = 0.0  # flat things: how far the top leans from the thumb's side toward the fingertips (degrees)
    hangs: bool = False  # swings upright from a handle instead of turning with the hand
    pole: tuple = (0.35, 0.5, -1.0)  # where the elbow points


HOLDS = {
    "microphone": Hold((-0.012, -0.142, 0.845), 0.0078, axis=(0.1, 0.62, 0.78), pole=(0.55, 0.15, -1.0)),
    "umbrella": Hold((-0.10, -0.17, 0.70), 0.005, axis=(0.12, 0.05, 1.0)),
    "flag": Hold((-0.13, -0.21, 0.70), 0.0055, axis=(-0.12, -0.1, 1.0)),
    "sword": Hold((-0.17, -0.18, 0.59), 0.0085, axis=(-0.3, -0.3, 1.0)),
    "flowers": Hold((-0.05, -0.18, 0.66), 0.0085, axis=(0.05, -0.15, 1.0)),
    "balloon": Hold((-0.14, -0.16, 0.68), 0.004, axis=(0.0, 0.0, 1.0)),
    "cup": Hold((-0.06, -0.18, 0.72), 0.0195, axis=(0.05, 0.05, 1.0)),
    "lantern": Hold((-0.14, -0.21, 0.66), 0.005, axis=(1.0, -0.2, 0.0), hangs=True),
    "suitcase": Hold((-0.155, -0.015, 0.4), 0.0065, axis=(0.0, -1.0, 0.0), hangs=True),
    "shield": Hold((-0.13, -0.19, 0.66), 0.007, axis=(0.0, 0.0, 1.0)),
    "phone": Hold((-0.02, -0.2, 0.78), 0.0027, palm=(0.0, 0.75, 0.65), bends=(3, 24, 78), out=0.01, lean=35.0, pole=(0.9, 0.1, -0.7)),
    "book": Hold((-0.03, -0.21, 0.7), 0.0065, palm=(0.0, 0.75, 0.65), bends=(0, 4, 5), out=0.034, lean=35.0, pole=(0.9, 0.1, -0.7)),
}

SIDEWAYS = np.radians(28)  # how far a wrist bends toward the thumb or little finger
FORWARD = np.radians(50)  # and toward or away from the palm
MOST = np.radians((100, 112, 80))  # how far each finger joint closes


@dataclass
class Hand:
    """A resting hand: the wrist, each finger's joints (thumb first, root to tip) and the vertices that belong to each finger."""

    wrist: np.ndarray
    fingers: list  # five (4, 3) arrays
    owner: np.ndarray  # per vertex: 0 thumb .. 4 little finger, -1 not part of the hand
    along: np.ndarray
    thumb: np.ndarray
    palm: np.ndarray


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def read_hand(verts: np.ndarray, wrist: np.ndarray, fingers: list, in_hand: np.ndarray, is_thumb: np.ndarray) -> Hand:
    knuckles = np.array([f[0] for f in fingers[1:]])
    along = _unit(knuckles[1:3].mean(0) - wrist)
    across = knuckles[0] - knuckles[3]
    across = _unit(across - (across @ along) * along)
    normal = np.cross(along, across)
    # The palm is the side the resting fingers already bend toward.
    if sum((f[3] - f[1]) @ normal for f in fingers[1:]) < 0:
        normal = -normal
    owner = np.full(len(verts), -1)
    ids = np.nonzero(in_hand)[0]
    gap = np.stack([_to_chain(verts[ids], f)[0] for f in fingers[1:]], 1)
    owner[ids] = gap.argmin(1) + 1
    owner[is_thumb] = 0
    return Hand(wrist, fingers, owner, along, across, normal)


def _to_chain(x: np.ndarray, joints: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Distance to a finger's centre line, and how far along it; before the root that goes on, negative."""
    best, where, start = np.full(len(x), np.inf), np.zeros(len(x)), 0.0
    for k in range(3):
        d = joints[k + 1] - joints[k]
        L = np.linalg.norm(d)
        t = (x - joints[k]) @ d / L
        t = np.clip(t, -np.inf if k == 0 else 0.0, np.inf if k == 2 else L)
        gap = np.linalg.norm(x - joints[k] - t[:, None] * d / L, axis=1)
        closer = gap < best
        best, where = np.where(closer, gap, best), np.where(closer, start + t, where)
        start += L
    return best, where


def _thickness(verts: np.ndarray, hand: Hand, f: int) -> float:
    gap, s = _to_chain(verts[hand.owner == f], hand.fingers[f])
    root = np.linalg.norm(hand.fingers[f][1] - hand.fingers[f][0])
    return float(np.median(gap[s > root]))


def _swing(a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, float]:
    """The axis and angle that turn direction a into b."""
    n = np.cross(a, b)
    s = np.linalg.norm(n)
    return (n / s if s > 1e-9 else np.array([1.0, 0, 0])), float(np.arctan2(s, a @ b))


def _bend(x: np.ndarray, joints: np.ndarray, dirs: list, soft: float) -> np.ndarray:
    """Bends a finger so its bones point along `dirs`. Slices across the finger stay whole, so it doesn't thin at the joints."""
    _, s = _to_chain(x, joints)
    out = x.copy()
    lengths = [np.linalg.norm(joints[k + 1] - joints[k]) for k in range(3)]
    rest = [_unit(joints[k + 1] - joints[k]) for k in range(3)]
    marks = [0.0, lengths[0], lengths[0] + lengths[1]]
    turned = np.eye(3)
    steps = []
    for k in range(3):
        axis, angle = _swing(turned @ rest[k], dirs[k])
        # Seen from the bone before, so the joints can be applied from the tip inward.
        steps.append((turned.T @ axis, angle))
        turned = about(axis[None], np.array([angle]))[0] @ turned
    for k in (2, 1, 0):
        w = np.clip((s - marks[k]) / soft + 0.5, 0, 1)
        w = w * w * (3 - 2 * w)
        axis, angle = steps[k]
        m = about(np.broadcast_to(axis, (len(x), 3)), angle * w)
        out = np.einsum("vij,vj->vi", m, out - joints[k]) + joints[k]
    return out


def _wrap(start: np.ndarray, lengths, centre: np.ndarray, radius: float, sense: float, most, first: float) -> list:
    """Directions (2D) of bones laid round a circle, each touching it. `first` is the direction the chain comes from."""
    at, heading, out = start.copy(), first, []
    for L, limit in zip(lengths, most):
        to = centre - at
        D = np.linalg.norm(to)
        angle = np.arctan2(to[1], to[0]) - sense * np.arcsin(min(radius / max(D, 1e-9), 1.0))
        turn = (angle - heading + np.pi) % (2 * np.pi) - np.pi
        heading += sense * np.clip(sense * turn, 0.0, limit)
        d = np.array([np.cos(heading), np.sin(heading)])
        out.append(d)
        at = at + L * d
    return out


def close(verts: np.ndarray, hand: Hand, hold: Hold, H: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The mesh with the hand closed on an item, where the middle of the item's grip is, and the item's axes there (as columns).

    An item is built with Z along its handle toward the thumb and -Y facing out of the palm.
    """
    e = np.stack([hand.along, hand.palm], 1)  # the plane the fingers close in
    flat = lambda p: (p - hand.wrist) @ e
    r = hold.radius * H
    knuckle = np.array([flat(f[0]) for f in hand.fingers[1:]]).mean(0)
    skin = float(np.mean([_thickness(verts, hand, f) for f in range(1, 5)]))
    level = np.array([f[0] @ hand.thumb for f in hand.fingers[1:]])
    if hold.bends is None:
        # Thin handles lie against the palm just short of the knuckles; wide ones further out, so the thumb can get round them.
        centre = knuckle + np.array([np.interp(hold.radius, (0.009, 0.0195), (-0.007, 0.011)) * H, r + skin * 1.25])
    else:
        centre = knuckle + np.array([hold.out * H, r + skin * 1.55])
    out = verts.copy()
    for f in range(1, 5):
        j = hand.fingers[f]
        lengths = [np.linalg.norm(j[k + 1] - j[k]) for k in range(3)]
        if hold.bends is None:
            two = _wrap(flat(j[0]), lengths, centre, r + skin * 0.92, 1.0, MOST, 0.0)
        else:
            a = np.cumsum(np.radians(hold.bends))
            two = [np.array([np.cos(x), np.sin(x)]) for x in a]
        ids = hand.owner == f
        dirs = [e @ d for d in two]
        # Closed fingers lie side by side, where resting ones have gaps.
        dirs[0] = _unit(dirs[0] - 0.24 * (level[f - 1] - level.mean()) / lengths[0] * hand.thumb)
        out[ids] = _bend(verts[ids], j, dirs, 1.5 * skin)
    # The thumb closes the other way, onto the item just above the first finger.
    j, ids = hand.fingers[0], hand.owner == 0
    pad = _thickness(verts, hand, 0)
    top = hand.wrist + (level[0] + 0.0105 * H - hand.wrist @ hand.thumb) * hand.thumb
    if hold.bends is None:
        goal = centre + (r + pad * 0.9) * np.array([0.45, 0.89])
    else:
        goal = np.array([knuckle[0] + 0.006 * H, centre[1] + r + pad * 0.9])
    goal = top + e @ goal
    if hold.bends is not None:
        goal = goal - 0.008 * H * hand.thumb
    base = _unit(j[1] - j[0])
    tip = np.linalg.norm(j[3] - j[2])
    mid = np.linalg.norm(j[2] - j[1])
    to = goal - j[1]
    D = np.clip(np.linalg.norm(to), abs(mid - tip) + 1e-4, (mid + tip) * 0.995)
    ahead = _unit(to)
    # Its middle joint stands away from the item.
    away = hand.palm * 0.8 + hand.thumb * 0.6 - hand.along * 0.4
    away = _unit(away - (away @ ahead) * ahead)
    cos = np.clip((mid**2 + D**2 - tip**2) / (2 * mid * D), -1, 1)
    knee = j[1] + mid * (ahead * cos + away * np.sqrt(1 - cos**2))
    dirs = [base, _unit(knee - j[1]), _unit(j[1] + ahead * D - knee)]
    if hold.bends is None and hold.radius > 0.012:  # too wide to reach over: the thumb lies round the near side
        rise = (top - j[1]) @ hand.thumb / (mid + tip)
        dirs[1:] = [_unit(e @ d + rise * hand.thumb) for d in _wrap(flat(j[1]), (mid, tip), centre, r + pad * 0.95, -1.0, (np.pi, np.pi), np.pi / 2)]
    out[ids] = _bend(verts[ids], j, dirs, 1.5 * pad)
    middle = hand.wrist + e @ centre + (level.mean() - hand.wrist @ hand.thumb) * hand.thumb
    z = hand.thumb
    if hold.lean:
        z = np.cos(np.radians(hold.lean)) * hand.thumb + np.sin(np.radians(hold.lean)) * hand.along
    y = -hand.palm
    return out, middle, np.stack([np.cross(y, z), y, z], 1)


def _limit(a: np.ndarray, forearm: np.ndarray, most: float) -> np.ndarray:
    """Direction a moved until it is within `most` of square to the forearm."""
    s = np.sum(a * forearm, 1, keepdims=True)
    side = _unit(a - s * forearm)
    s = np.clip(s, -np.sin(most), np.sin(most))
    return side * np.sqrt(1 - s**2) + s * forearm


def turn_hand(hand: Hand, hold: Hold, forearm: np.ndarray, chest: np.ndarray) -> np.ndarray:
    """How the hand is turned from rest, per frame, to hold the item the way it should be held without breaking the wrist."""
    rest = np.stack([hand.along, hand.thumb, hand.palm], 1)
    handed = np.sign(np.linalg.det(rest))
    if hold.palm is None:
        thumb = _limit(chest @ _unit(np.array(hold.axis, dtype=float)), forearm, SIDEWAYS)
        along = _unit(forearm - np.sum(forearm * thumb, 1, keepdims=True) * thumb)
        palm = np.cross(along, thumb) * handed
    else:
        palm = _limit(chest @ _unit(np.array(hold.palm, dtype=float)), forearm, FORWARD)
        along = _unit(forearm - np.sum(forearm * palm, 1, keepdims=True) * palm)
        thumb = np.cross(palm, along) * handed
    return np.stack([along, thumb, palm], 2) @ rest.T
