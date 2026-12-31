"""The numbers behind lifelike people: mouth shapes for sung words, hair, eyes and folds. None of it needs Blender."""

import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "blender"))
from mvm import anatomy, assets, headwear, robes, strands, visemes  # noqa: E402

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


# ------------------------------------------------------------------ what is worn on the head


def test_a_cap_has_a_peak_in_front_and_an_opening_behind():
    v, faces = headwear.crown()
    assert np.isfinite(v).all() and max(max(f) for f in faces) == len(v) - 1
    assert v[:, 2].max() == headwear.TOP and np.abs(v[:, 0]).max() < 0.056
    behind = np.abs(np.arctan2(v[:, 0], v[:, 1] - headwear.MID)) < 0.1  # clear above the strap
    assert v[behind, 2].min() > headwear.band(np.pi) + 0.8 * headwear.GAP_HIGH
    peak, faces = headwear.peak()
    assert np.isfinite(peak).all() and max(max(f) for f in faces) == len(peak) - 1
    assert peak[:, 1].min() < headwear.MID - headwear.RY - 0.04 and peak[:, 1].max() < 0  # only ever in front
    edge = peak[np.abs(peak[:, 1] + 0.08) < 0.004]
    assert edge[np.abs(edge[:, 0]).argmin(), 2] > edge[np.abs(edge[:, 0]).argmax(), 2] + 0.005  # curved down at the sides


def test_hair_stays_under_a_cap_and_hangs_free_below_it():
    rng = np.random.default_rng(1)
    p = rng.uniform((-0.1, -0.1, 0.0), (0.1, 0.1, 0.2), (4000, 3))
    q = headwear.tuck(p)
    a = np.arctan2(q[:, 0] / headwear.RX, -(q[:, 1] - headwear.MID) / headwear.RY)
    over = q[:, 2] > headwear.band(a)
    assert np.hypot(q[over, 0] / headwear.RX, (q[over, 1] - headwear.MID) / headwear.RY).max() < 0.96
    assert q[:, 2].max() < headwear.TOP
    low = p[:, 2] < 0.05
    assert np.allclose(q[low], p[low])


def test_glasses_rest_on_the_ear_and_never_run_through_it():
    # A flat-sided head 0.07 out, with an ear standing out from it between y 0.08 and 0.12, up to z 1.62.
    y, z = (g.ravel() for g in np.meshgrid(np.linspace(-0.02, 0.2, 90), np.linspace(1.5, 1.75, 100)))
    ear = (y > 0.08) & (y < 0.12) & (z < 1.62) & (z > 1.56)
    skull = np.stack([np.where(ear, 0.09, 0.07), y, z], 1)
    surface = lambda b, c: 0.09 if 0.08 < b < 0.12 and 1.56 < c < 1.62 else 0.07
    arm = headwear.temple(skull, ear.astype(float), 1.75, (0.068, 0.0, 1.6), surface, 0.002)
    assert np.allclose(arm[0, 1:], (0.0, 1.6))
    over = (arm[:, 1] > 0.08) & (arm[:, 1] < 0.115)
    assert over.any() and (arm[over, 2] > 1.612).all()  # over it, not through it
    assert arm[-1, 1] > 0.12 and arm[-1, 2] < 1.6  # and down behind
    assert (arm[:, 0] > 0.07).all()  # outside the skin all the way


# ------------------------------------------------------------------ clothes cut to the body


@pytest.fixture(scope="module")
def form():
    """A plain body: shoulders, a narrower waist, wider hips, a neck, and gaps where the arms would be."""
    z = np.linspace(0.03, 0.9, 88)
    a = np.arange(96) / 96 * robes.TURN
    side = np.interp(z, [0.03, 0.5, 0.62, 0.75, 0.81, 0.86, 0.9], [0.09, 0.1, 0.08, 0.105, 0.1, 0.035, 0.035])
    r = side[:, None] * (1 - 0.35 * np.cos(a)[None] ** 2)
    r[(z > 0.74) & (z < 0.8), 20:28] = np.nan
    return robes.Form(z, robes.fill(r), np.zeros(88))


def test_every_ancient_outfit_the_app_offers_can_be_cut_and_the_other_way_round():
    from app.storyboard import HATS, OUTFITS

    assert {o for o in OUTFITS if o.startswith(robes.PREFIX)} == set(robes.LOOKS)
    assert {h for h in HATS if h.startswith(robes.PREFIX)} == {"BoM-headscarf", "BoM-headband"}


@pytest.mark.parametrize("outfit", robes.LOOKS)
def test_garments_hang_clear_of_the_body_and_of_each_other(form, outfit):
    look = robes.LOOKS[outfit]
    for k, layer in enumerate(look.layers):
        cloth, table = robes.tube(form, layer, look.belt[1], 7 + k)
        assert np.isfinite(cloth.points).all() and max(max(f) for f in cloth.faces) < len(cloth.points)
        assert (table >= robes.around(form.r, 2) + 0.9 * layer.ease).all()  # never inside the body
        assert cloth.points[:, 2].min() == pytest.approx(layer.hem, abs=1e-6)
        front = cloth.points[(cloth.points[:, 1] < 0) & (cloth.points[:, 2] < 0.7)]
        gap = np.abs(front[:, 0]).min()
        assert gap > 0.025 if layer.open else gap < 0.01
        assert (cloth.neck > -1e-9).all()


def test_a_belt_draws_the_cloth_in(form):
    belted, loose = (robes.hang(form, robes.Layer("top", 0.06, belt=b), 0.605)[np.abs(form.z - 0.605).argmin(), 24] for b in (True, False))
    assert belted < loose - 0.01


def test_a_cord_and_a_foot_outline_close():
    v, f = robes.cord(np.array([[np.sin(a), np.cos(a), 0] for a in np.arange(20) / 20 * robes.TURN]), 0.1, closed=True)
    assert len(f) == 160 and max(max(x) for x in f) == len(v) - 1
    p = np.random.default_rng(2).uniform(-1, 1, (300, 2))
    h = robes.hull(np.vstack([p, [[2, 0], [-2, 0], [0, 2], [0, -2]]]))
    assert len(h) == 4


def test_rectangular_glasses_are_wider_than_they_are_high():
    p = np.array(headwear.rectangle(0.0128, 0.0083, 0.0024))
    assert np.abs(p[:, 0]).max() == pytest.approx(0.0128) and np.abs(p[:, 1]).max() == pytest.approx(0.0083)
    assert np.allclose(p[0], p[-1])


def test_strands_on_their_own_are_left_out():
    rng = np.random.default_rng(1)
    line = np.linspace(0, 1, 30)[None, :, None] * np.array([0, 0, -0.3])
    bunch = rng.uniform(-0.015, 0.015, (3000, 1, 3)) + line
    stray = bunch[:5] + np.linspace(0, 1, 30)[None, :, None] * np.array([[[0.14, 0, 0]], [[-0.14, 0, 0]], [[0, 0.14, 0]], [[0, -0.14, 0]], [[0.1, 0.1, 0.1]]])
    kept = strands._together(np.concatenate([bunch, stray]))
    assert kept[:3000].mean() > 0.97 and not kept[3000:].any()


def test_guides_caught_at_the_neck_are_told_from_hair_that_curves_over_the_head():
    a = np.linspace(0, math.pi / 2, 20)
    over = np.stack([np.sin(a), 0 * a, np.cos(a)], 1)
    back_and_forth = np.stack([np.arange(20) % 2, np.arange(20) * 0.1, 0 * a], 1)
    assert strands._crumpled(np.stack([over, back_and_forth])).tolist() == [False, True]


def test_frazzled_hair_is_short_but_stands_up_on_top(head):
    h, field = head
    end = {s: strands.grow(s, h, field, 3, male=True, count=1500).points for s in ("short", "frazzled")}
    off = {s: np.percentile(field.at(p[:, -1]), 90) for s, p in end.items()}
    assert off["frazzled"] > 1.4 * off["short"]
    assert np.linalg.norm(np.diff(end["frazzled"], axis=1), axis=2).sum(1).max() < 0.11
