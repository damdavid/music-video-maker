"""Reads MakeHuman's CC0 data: the base body, the shape changes applied to it, garments fitted to it, and its skeleton. Only numpy.

The base mesh is in decimetres, Y up, facing +Z. Everything returned is in Blender's axes, still in decimetres.
"""

import gzip
import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np

from .mocap import AXES


@dataclass
class Obj:
    verts: np.ndarray
    uvs: np.ndarray
    faces: list[tuple[int, ...]]
    face_uvs: list[tuple[int, ...]]
    groups: list[str]  # per face


def read_obj(path: Path) -> Obj:
    verts, uvs, faces, fuv, groups, group = [], [], [], [], [], ""
    for line in path.read_text(errors="replace").splitlines():
        w = line.split()
        if not w:
            continue
        if w[0] == "v":
            verts.append([float(x) for x in w[1:4]])
        elif w[0] == "vt":
            uvs.append([float(x) for x in w[1:3]])
        elif w[0] == "g":
            group = w[1] if len(w) > 1 else ""
        elif w[0] == "f":
            parts = [p.split("/") for p in w[1:]]
            faces.append(tuple(int(p[0]) - 1 for p in parts))
            fuv.append(tuple(int(p[1]) - 1 if len(p) > 1 and p[1] else 0 for p in parts))
            groups.append(group)
    return Obj(np.array(verts) @ AXES.T, np.array(uvs or [[0.0, 0.0]]), faces, fuv, groups)


def read_target(path: Path, n: int) -> np.ndarray:
    """A shape change as an offset per vertex."""
    out = np.zeros((n, 3))
    with gzip.open(path, "rt", errors="replace") as f:
        for line in f:
            w = line.split()
            if len(w) == 4 and w[0].isdigit():
                out[int(w[0])] = [float(x) for x in w[1:]]
    return out @ AXES.T


@dataclass
class Garment:
    """Clothing, hair, eyes or teeth: a mesh whose every vertex hangs off three vertices of the body, so it follows any body and any face."""

    obj: Obj
    refs: np.ndarray  # (N, 3) body vertices
    bary: np.ndarray  # (N, 3)
    offset: np.ndarray  # (N, 3)
    scale: list[tuple[int, int, float] | None]  # per axis: two body vertices and the distance the offsets were made for
    hides: np.ndarray  # body vertices it covers, so skin can't poke through

    def fit(self, body: np.ndarray) -> np.ndarray:
        base = np.einsum("nk,nkd->nd", self.bary, body[self.refs])
        # Offsets are stored per axis of the original data (x, y up, z forward) and stretch with the body.
        mh = body @ AXES  # back to the original axes, for measuring
        size = np.array([abs(mh[s[0], a] - mh[s[1], a]) / s[2] if s else 1.0 for a, s in enumerate(self.scale)])
        return base + (self.offset * size) @ AXES.T

    def follow(self, per_body_vertex: np.ndarray) -> np.ndarray:
        """Something known per body vertex (skin weights, a facial expression's offsets) carried over to this mesh."""
        return np.einsum("nk,nkd->nd", self.bary, per_body_vertex[self.refs])


def read_garment(path: Path) -> Garment:
    obj_file, refs, bary, offs, hides, mode = None, [], [], [], [], ""
    scale: list = [None, None, None]
    for line in path.read_text(errors="replace").splitlines():
        w = line.split()
        if not w or w[0].startswith("#"):
            continue
        if w[0] == "obj_file":
            obj_file = w[1]
        elif w[0] in ("x_scale", "y_scale", "z_scale"):
            scale["xyz".index(w[0][0])] = (int(w[1]), int(w[2]), float(w[3]))
        elif w[0] in ("verts", "delete_verts"):
            mode = w[0]
        elif not (w[0][0].isdigit() or w[0][0] == "-"):
            continue  # some files put a setting between a section's title and its rows
        elif mode == "verts":
            if len(w) == 1:
                refs.append([int(w[0])] * 3), bary.append([1.0, 0.0, 0.0]), offs.append([0.0] * 3)
            else:
                refs.append([int(x) for x in w[:3]]), bary.append([float(x) for x in w[3:6]])
                offs.append([float(x) for x in w[6:9]] if len(w) >= 9 else [0.0] * 3)
        elif mode == "delete_verts":
            i = 0
            while i < len(w):
                if i + 2 < len(w) and w[i + 1] == "-":
                    hides += range(int(w[i]), int(w[i + 2]) + 1)
                    i += 3
                else:
                    hides.append(int(w[i]))
                    i += 1
    return Garment(read_obj(path.parent / obj_file), np.array(refs), np.array(bary), np.array(offs), scale, np.array(sorted(set(hides)), dtype=int))


@dataclass
class Base:
    obj: Obj
    joints: dict[str, np.ndarray]  # name -> the body vertices whose middle is the joint
    bones: dict[str, dict]
    weights: np.ndarray  # (V, bones)
    order: list[str] = field(default_factory=list)  # parents first

    def joint(self, spec: dict, body: np.ndarray) -> np.ndarray:
        if spec["strategy"] == "CUBE":
            return body[self.joints[spec["cube_name"]]].mean(0)
        if spec["strategy"] == "VERTEX":
            return body[spec["vertex_index"]]
        return body[spec["vertex_indices"]].mean(0)


@lru_cache(maxsize=1)
def load_base(folder: Path) -> Base:
    obj = read_obj(folder / "base.obj")
    joints: dict[str, set] = {}
    for f, g in zip(obj.faces, obj.groups):
        if g.startswith("joint-"):
            joints.setdefault(g, set()).update(f)
    rig = json.loads((folder / "rig.json").read_text())
    bones = rig.get("bones", rig)
    order: list[str] = []
    while len(order) < len(bones):
        order += [n for n, b in bones.items() if n not in order and (not b["parent"] or b["parent"] in order)]
    weights = np.zeros((len(obj.verts), len(order)))
    for name, rows in json.loads((folder / "weights.json").read_text())["weights"].items():
        if name in order and rows:
            idx, w = np.array(rows).T
            weights[idx.astype(int), order.index(name)] = w
    total = weights.sum(1, keepdims=True)
    weights = np.where(total > 0, weights / np.where(total > 0, total, 1), 0)
    return Base(obj, {k: np.array(sorted(v)) for k, v in joints.items()}, bones, weights, order)
