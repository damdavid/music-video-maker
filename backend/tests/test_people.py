"""The numbers behind lifelike people: mouth shapes for sung words, hair, eyes and folds. None of it needs Blender."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "blender"))
from mvm import anatomy, assets, strands, visemes  # noqa: E402

FPS = 30


# ------------------------------------------------------------------ singing


@pytest.mark.parametrize("word, said", [("time", "T AA EE M"), ("baby", "M AE EE M EE"), ("love", "L UH F"), ("fire", "F AA EE R"), ("Moon,", "M OO T"), ("mmm", "M"), ("don't", "T AA T")])
def test_words_become_the_sounds_a_face_shows(word, said):
    assert visemes.sounds(word) == said.split()


def test_any_word_can_be_sung():
    for w in ("愛して", "señorita", "Привет", "123", "", "x", "rhythm", "…"):
        assert all(s in visemes.SHAPES for s in visemes.sounds(w))
    assert visemes.sounds("愛して") and not visemes.sounds("…")


def test_sounds_fill_the_word_and_vowels_hold_the_note():
    parts = visemes.timed("time", 2.0, 4.0)
    assert parts[0][0] == 2.0 and parts[-1][1] == pytest.approx(4.0)
    assert all(a[1] == pytest.approx(b[0]) for a, b in zip(parts, parts[1:]))
    long = max(parts, key=lambda p: p[1] - p[0])
    assert long[2] == "AA" and all(b - a <= 0.09 for a, b, s in parts if s not in visemes.VOWELS)
    assert visemes.timed("time", 2.0, 2.0) == []


def test_lips_meet_on_m_and_part_on_the_vowel():
    t = np.arange(0, 3, 1 / FPS)
    face = visemes.track([{"text": "mama", "start": 1.0, "end": 2.0}], t, FPS)
    at = lambda s: int(round(s * FPS))
    assert set(face) == set(visemes.UNITS) and all(len(x) == len(t) and x.min() >= 0 and x.max() <= 1.01 for x in face.values())
    assert face["mouth-compression"][at(1.0)] > 0.5 and face["mouth-open"][at(1.0)] < 0.12
    assert face["mouth-open"][at(1.25)] > 0.25
    assert all(x[at(0.5)] == 0 and x[at(2.6)] == 0 for x in face.values())


def test_every_muscle_singing_uses_is_in_the_pack():
    assert set(visemes.UNITS) - {"tongue"} <= set(assets.UNITS)


# ------------------------------------------------------------------ hair, on a ball for a head


@pytest.fixture(scope="module")
def head():
    n, m, r, c = 40, 60, 0.1, np.array([0.0, 0.0, 1.6])
    a, b = np.meshgrid(np.linspace(0.02, np.pi - 0.02, n), np.linspace(0, 2 * np.pi, m, endpoint=False), indexing="ij")
    v = (np.stack([np.sin(a) * np.sin(b), -np.sin(a) * np.cos(b), np.cos(a)], -1) * r + c).reshape(-1, 3)
    i, j = np.meshgrid(np.arange(n - 1), np.arange(m), indexing="ij")
    p, q, s, t = (i * m + j).ravel(), ((i + 1) * m + j).ravel(), ((i + 1) * m + (j + 1) % m).ravel(), (i * m + (j + 1) % m).ravel()
    h = strands.Head(v, np.concatenate([np.stack([p, q, s], 1), np.stack([p, s, t], 1)]), np.zeros(len(v)), 1.6, 1.7, 1.5, 0.0)
    return h, strands.Field((-0.2, -0.2, 1.05), (0.2, 0.2, 1.75), 0.012, lambda x: np.linalg.norm(x - c, axis=1) - r)


@pytest.mark.parametrize("style", strands.STYLES)
def test_hair_grows_from_the_scalp_and_stays_out_of_the_head(head, style):
    h, field = head
    hair = strands.grow(style, h, field, 3, count=700)
    n, k, _ = hair.points.shape
    assert n > 300 and np.isfinite(hair.points).all() and hair.loose.shape == (n, k)
    scalp = hair.points[: n // 2, 0]
    assert np.abs(field.at(scalp)).max() < 0.004
    u, round_ = h.where(scalp)
    assert not ((round_ < 25) & (u < 0.35)).any()  # none on the face
    assert field.at(hair.points.reshape(-1, 3)).min() > -0.006
    assert (strands.grow(style, h, field, 3, count=700).points == hair.points).all()


def test_only_long_hair_rests_on_the_shoulders(head):
    h, field = head
    grown = {s: strands.grow(s, h, field, 3, count=400) for s in ("long", "short", "buzz", "bun")}
    assert grown["long"].loose.max() > 0.9 and all(grown[s].loose.max() == 0 for s in ("short", "buzz", "bun"))
    with pytest.raises(ValueError):
        strands.grow("mullet", h, field, 3)


def test_beards_keep_to_their_places():
    mouth = dict(nose=0.48, chin=-1.1)
    at = lambda kind, u, x: float(strands.beard_area(kind, np.array([u]), np.array([x]), mouth)[0])
    assert at("mustache", 0.28, 0.2) > 0.8 and at("mustache", -0.7, 0.0) == 0
    assert at("goatee", -0.7, 0.0) > 0.8 and at("goatee", -0.2, 1.4) < 0.05
    assert at("beard", -0.2, 1.3) > 0.8 and all(at(k, 1.6, 0.3) == 0 for k in strands.FACIAL)


# ------------------------------------------------------------------ eyes


def test_the_clear_front_of_the_eye_covers_the_iris():
    ball, faces, info = anatomy.eyeball(0.012)
    front, over = anatomy.cornea(0.012)
    for p, f in ((ball, faces), (front, over)):
        f = np.array(f)
        out = np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]])
        assert (np.sum(out * p[f].mean(1), 1) > -1e-12).all()  # inside-out surfaces make pupils grey
    iris = ball[info[:, 0] < 1]
    assert -front[:, 1].min() > -iris[:, 1].min() + 0.0005 and np.hypot(front[:, 0], front[:, 2]).max() > np.hypot(iris[:, 0], iris[:, 2]).max()
