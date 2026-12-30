"""Recorded human motion (CMU motion capture, BVH) as joint rotations over time. Only numpy, so it can be tested outside Blender.

A clip is stored at 30 fps as world rotations per joint plus the hips' path. Everything is in Blender's axes (Z up, the
performer facing -Y) and in the performer's own units; `Clip.leg` is their leg length, so whoever plays the clip can scale
the path to their own legs and their feet stay planted.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np

FPS = 30
# BVH is Y up and faces +Z; Blender is Z up and our people face -Y.
AXES = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [0.0, 1.0, 0.0]])
LEFT_LEG = ("LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase")
FEET = ("LeftFoot", "LeftToeBase", "RightFoot", "RightToeBase")


@dataclass
class Clip:
    names: list[str]
    parents: list[int]
    offsets: np.ndarray  # (J, 3) each joint from its parent with every rotation at zero
    rot: np.ndarray  # (F, J, 3, 3) world rotation of each joint
    root: np.ndarray  # (F, 3) the hips' path
    leg: float
    tpose: np.ndarray  # (J, 3, 3) world rotation of each joint standing with arms out, which everything is measured from

    @property
    def frames(self) -> int:
        return len(self.rot)

    def index(self, name: str) -> int:
        return self.names.index(name)

    def positions(self) -> np.ndarray:
        """(F, J, 3) where every joint is."""
        out = np.zeros((self.frames, len(self.names), 3))
        for j, p in enumerate(self.parents):
            out[:, j] = self.root if p < 0 else out[:, p] + np.einsum("fij,j->fi", self.rot[:, p], self.offsets[j])
        return out

    def cut(self, a: int, b: int) -> "Clip":
        return Clip(self.names, self.parents, self.offsets, self.rot[a:b], self.root[a:b], self.leg, self.tpose)


def _axis_rot(axis: str, deg: np.ndarray) -> np.ndarray:
    r = np.radians(deg)
    c, s, o, i = np.cos(r), np.sin(r), np.zeros_like(r), np.ones_like(r)
    rows = {"X": [i, o, o, o, c, -s, o, s, c], "Y": [c, o, s, o, i, o, -s, o, c], "Z": [c, -s, o, s, c, o, o, o, i]}[axis]
    return np.stack(rows, -1).reshape(*r.shape, 3, 3)


def parse_bvh(text: str) -> Clip:
    """A clip from BVH text at 120 fps, thinned to 30. The first frame is a T-pose added by the files' maker; it is kept apart as the pose the rest is measured from."""
    head, motion = text.split("MOTION", 1)
    names, parents, offsets, channels, stack = [], [], [], [], []
    current, in_end = -1, False
    for line in head.splitlines():
        w = line.split()
        if not w:
            continue
        if w[0] in ("ROOT", "JOINT"):
            names.append(w[1])
            parents.append(current)
            offsets.append([0.0, 0.0, 0.0])
            channels.append([])
            current = len(names) - 1
        elif w[0] == "End":
            in_end = True
        elif w[0] == "OFFSET" and not in_end:
            offsets[current] = [float(x) for x in w[1:4]]
        elif w[0] == "CHANNELS":
            channels[current] = w[2:]
        elif w[0] == "{":
            stack.append(in_end)
        elif w[0] == "}":
            if stack.pop():
                in_end = False
            else:
                current = parents[current]
    rows = motion.strip().splitlines()[2:]
    data = np.array([np.array(r.split(), dtype=float) for r in rows[:1] + rows[1::4]])
    rot = np.zeros((len(data), len(names), 3, 3))
    root = np.zeros((len(data), 3))
    c = 0
    for j, chans in enumerate(channels):
        local = np.broadcast_to(np.eye(3), (len(data), 3, 3))
        for ch in chans:
            if ch.endswith("rotation"):
                local = local @ _axis_rot(ch[0], data[:, c])
            elif parents[j] < 0:
                root[:, "XYZ".index(ch[0])] = data[:, c]
            c += 1
        rot[:, j] = local if parents[j] < 0 else rot[:, parents[j]] @ local
    off = np.array(offsets)
    leg = float(sum(np.linalg.norm(off[names.index(n)]) for n in LEFT_LEG[1:3]))
    rot = AXES @ rot @ AXES.T
    return Clip(names, parents, off @ AXES.T, rot[1:], (root @ AXES.T)[1:], leg, rot[0])


def save(path: Path, clip: Clip) -> None:
    """Rotations are kept as their first two columns, which is enough to rebuild them."""
    np.savez_compressed(path, names=np.array(clip.names), parents=clip.parents, offsets=clip.offsets.astype(np.float32), rot=clip.rot[..., :2].astype(np.float16), root=clip.root.astype(np.float32), leg=clip.leg, tpose=clip.tpose.astype(np.float32))


def load(path: Path) -> Clip:
    with np.load(path) as z:
        two = z["rot"].astype(np.float64)
        return Clip([str(n) for n in z["names"]], [int(p) for p in z["parents"]], z["offsets"].astype(np.float64), orthonormal(two[..., 0], two[..., 1]), z["root"].astype(np.float64), float(z["leg"]), z["tpose"].astype(np.float64))


def orthonormal(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Rotation matrices whose first column points along x and second as near to y as it can."""
    x = x / np.linalg.norm(x, axis=-1, keepdims=True)
    y = y - np.sum(x * y, -1, keepdims=True) * x
    y = y / np.linalg.norm(y, axis=-1, keepdims=True)
    return np.stack([x, y, np.cross(x, y)], -1)
