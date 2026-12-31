"""The realistic renderer: planning for it, its endpoints, and the bpy-free logic it is built on."""

import json
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import get_args

import numpy as np
import pytest

from app import jobs, locations, main, render
from app.models import Held, Project, Scene, Settings, Shot, Storyboard
from app.storyboard import FILM_SYSTEM, SYSTEM, FilmRedo, FilmStoryboard, generate_storyboard, regenerate_scene
from tests.client import make_client
from tests.test_render import _analysis as one_section
from tests.test_storyboard import COLORS
from tests.test_style_plan import PROJECT, FakeClient, _analysis

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "blender"))
from mvm import clips, filmplan, grip, mocap, perform  # noqa: E402

FILMED = PROJECT.model_copy(update={"settings": Settings(renderer="blender")})
DAY_ROAD = next(p["id"] for p in locations.LOCATIONS if p["setting"] == "road" and p["time"] == "day")
NIGHT_CITY = next(p["id"] for p in locations.LOCATIONS if p["setting"] == "city" and p["time"] == "night")


def _film(scenes, model=FilmStoryboard, **kw):
    return model.model_validate({"cast": [{"id": "hero", "age": "old", "colors": COLORS}, {"id": "friend", "colors": COLORS}], "scenes": scenes, **kw})


def _scene(ref, location, **kw):
    return {"section_ref": ref, "setting": "road", "location": location, "characters": [{"character_id": "hero", "action": "walk"}], **kw}


# ------------------------------------------------------------------ the catalogue


def test_every_place_is_complete_uses_known_words_and_has_a_picture():
    from app.storyboard import SETTINGS, TIMES, WEATHERS

    assert len(locations.BY_ID) == len(locations.LOCATIONS)
    for p in locations.LOCATIONS:
        assert p["setting"] in SETTINGS and p["time"] in TIMES and p["weather"] in WEATHERS and p["name"] and p["look"]
        assert (ROOT / "web/public/locations" / f"{p['id']}.jpg").exists(), p["id"]
        assert p["id"] in FILM_SYSTEM
    assert {p["setting"] for p in locations.LOCATIONS} == set(SETTINGS)


# ------------------------------------------------------------------ planning


def test_a_filmed_project_gets_the_directors_brief_and_keeps_what_it_plans():
    shots = [{"size": "wide", "angle": "eye", "move": "crane", "hold": 9}, {"size": "Close", "angle": "profile", "move": "teleport", "subject": "friend"}]
    scene = _scene(0, DAY_ROAD, lighting="golden", shots=shots)
    scene["characters"][0]["manner"] = "weary"
    client = FakeClient(_film([scene, _scene(1, NIGHT_CITY), _scene(2, DAY_ROAD)], treatment=" One long walk home. "))
    board = generate_storyboard(FILMED, _analysis(), None, None, client=client)
    assert client.calls[0]["system"] == FILM_SYSTEM and "treatment" in client.calls[0]["messages"][0]["content"]
    assert board.treatment == "One long walk home." and board.cast[0].age == "old"
    first = board.scenes[0]
    assert first.location == DAY_ROAD and first.lighting == "golden" and first.characters[0].manner == "weary"
    assert [(s.size, s.angle, s.move, s.subject, s.hold) for s in first.shots] == [("wide", "eye", "crane", None, 3), ("close", "profile", "push_in", None, 1)]  # friend isn't in this scene
    assert board.scenes[1].setting == "city"  # the place decides, not the setting Claude wrote


def test_other_renderers_are_planned_as_before():
    client = FakeClient(_film([_scene(i, DAY_ROAD) for i in range(3)]))
    generate_storyboard(PROJECT, _analysis(), None, None, client=client)
    assert client.calls[0]["system"] == SYSTEM and "location" not in client.calls[0]["messages"][0]["content"].split("JSON Schema")[1]


@pytest.mark.parametrize(
    "place, asked, got",
    [
        (DAY_ROAD, ("night", "rain"), ("night", "rain")),  # a day photograph can be darkened and rained on
        (NIGHT_CITY, ("day", "clear"), ("night", "clear")),  # a night one can't be brightened
        (DAY_ROAD, ("day", "snow"), ("day", "clear")),  # snow has to be lying there already
        ("moon_base", ("dusk", "fog"), ("dusk", "fog")),  # an unknown place leaves the choice to the renderer
    ],
)
def test_time_and_weather_are_kept_to_what_the_place_can_show(place, asked, got):
    draft = _film([_scene(i, place, time_of_day=asked[0], weather=asked[1]) for i in range(3)])
    scene = generate_storyboard(FILMED, _analysis(), None, None, client=FakeClient(draft)).scenes[0]
    assert (scene.time_of_day, scene.weather) == got and scene.location == (place if place in locations.BY_ID else None)


def test_the_people_behind_are_dressed_and_directed_with_known_words_only():
    scenes = [
        _scene(0, DAY_ROAD, crowd=5, crowd_outfits=["Robe", "toga", "armor"], crowd_colors="earthy", crowd_action="Cross Arms", crowd_attention="lead"),
        _scene(1, NIGHT_CITY, crowd_colors="plaid", crowd_action="hug", crowd_attention="moon"),
        _scene(2, DAY_ROAD),
    ]
    first, second, third = generate_storyboard(FILMED, _analysis(), None, None, client=FakeClient(_film(scenes))).scenes
    assert (first.crowd_outfits, first.crowd_colors, first.crowd_action, first.crowd_attention) == (["robe", "armor"], "earthy", "cross_arms", "lead")
    for s in (second, third):  # left to the renderer
        assert (s.crowd_outfits, s.crowd_colors, s.crowd_action, s.crowd_attention) == ([], None, None, None)


def test_the_renderer_knows_every_choice_for_the_people_behind():
    from app.models import CrowdAction, CrowdColors

    source = (ROOT / "blender" / "mvm" / "film.py").read_text()
    block = source.split("CROWD_COLORS = {")[1].split("\n}")[0]
    assert set(re.findall(r'^    "(\w+)":', block, re.M)) == set(get_args(CrowdColors))
    # Each is either recorded, directed by gesture, or plain standing.
    gestures = (ROOT / "blender" / "mvm" / "direct.py").read_text()
    assert all(a in clips.TAKES or f'"{a}"' in gestures for a in get_args(CrowdAction))


def test_someone_sitting_on_the_ground_touches_it_with_their_feet_where_they_were():
    H = 1.75
    names = ["Hips", "LeftUpLeg", "LeftLeg", "LeftFoot", "RightUpLeg", "RightLeg", "RightFoot"]
    # Knees up in front, hips floating a hand's breadth too high.
    leg = lambda x: [[x, 0, 0.21], [x, -0.3, 0.5], [x, -0.65, 0.1]]
    head = np.array([[0, 0, 0.21], *leg(0.1), *leg(-0.1)])
    sk = perform.Skeleton(names, [-1, 0, 1, 2, 0, 4, 5], head, head + np.array([0, 0, 0.1]))
    p = perform.Performance(np.tile(np.eye(3), (60, 7, 1, 1)), np.tile(head[0], (60, 1)))
    feet = [sk.index("LeftFoot"), sk.index("RightFoot")]
    before = p.joints(sk)[:, feet, 2]
    perform.sit_down(p, sk, H)
    assert abs(np.median(p.hips[:, 2]) - perform.SEAT_UNDER * H) < 0.01
    assert np.abs(p.joints(sk)[:, feet, 2] - before).max() < 0.01


def test_redoing_a_filmed_scene_keeps_it_filmed():
    board = Storyboard.model_validate({"cast": [{"id": "hero", "colors": COLORS}], "scenes": [{"section_ref": 1, "setting": "road"}]})
    client = FakeClient(FilmRedo.model_validate({"scene": _scene(1, NIGHT_CITY, shots=[{"size": "close"}])}))
    redo = regenerate_scene(FILMED, _analysis(), None, None, board, 1, client)
    assert client.calls[0]["system"] == FILM_SYSTEM and redo.scene.location == NIGHT_CITY and redo.scene.shots[0].size == "close"


def test_storyboards_from_before_the_film_fields_still_load():
    scene = Scene.model_validate({"section_ref": 0, "setting": "road"})
    assert scene.location is None and scene.shots == [] and scene.lighting is None
    assert Project.model_validate({"id": "p", "settings": {"renderer": "blender"}}).settings.quality == "standard"


# ------------------------------------------------------------------ endpoints


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "PROJECTS_DIR", tmp_path / "projects")
    (tmp_path / "projects").mkdir()
    monkeypatch.setenv("MUSIC_VIDEO_MAKER_ASSETS", str(tmp_path / "assets"))
    monkeypatch.setattr(render, "find_blender", lambda: "/opt/blender")
    monkeypatch.setattr(jobs, "JOBS", {})
    monkeypatch.setattr(jobs, "_busy_checks", [])
    client = make_client()
    pid = client.post("/projects", files={"audio": ("a.mp3", b"x")}).json()["id"]
    (tmp_path / "projects" / pid / "analysis.json").write_text(one_section().model_dump_json())
    return client, pid, tmp_path


def test_the_pack_is_reported_missing_until_it_is_there(api):
    client, _, tmp = api
    assert client.get("/realism").json()["ready"] is False
    (tmp / "assets").mkdir()
    (tmp / "assets" / "core.json").write_text("{}")
    assert client.get("/realism").json() == {"ready": True, "blender": True, "downloading": False, "stage": "", "progress": 0, "error": None}


def test_a_failed_download_says_why(monkeypatch):
    lines = [json.dumps({"stage": "Downloading anatomy", "progress": 0.1}) + "\n", "noise\n", json.dumps({"error": "no network"}) + "\n"]
    monkeypatch.setattr(render.subprocess, "Popen", lambda *a, **k: SimpleNamespace(stdout=iter(lines), wait=lambda: 1))
    job = jobs.ProcessJob(project_id="")
    with pytest.raises(RuntimeError, match="no network"):
        render.download_realism(job)
    assert job.stage == "Downloading anatomy"


def test_a_single_frame_is_filmed_and_leaves_nothing_behind(api, monkeypatch):
    client, pid, tmp = api
    seen = {}

    def blender(cmd, **kw):
        seen["cmd"] = cmd
        seen["props"] = json.loads(Path(cmd[cmd.index("--props") + 1]).read_text())
        Path(cmd[cmd.index("--out") + 1]).write_bytes(b"PNG")
        return SimpleNamespace(stdout="")

    monkeypatch.setattr(render.still, "__defaults__", (blender,))
    res = client.post(f"/projects/{pid}/render/still?t=9999")
    assert res.status_code == 200 and res.content == b"PNG" and res.headers["content-type"] == "image/png"
    assert float(seen["cmd"][seen["cmd"].index("--still") + 1]) < one_section().duration  # kept inside the song
    assert seen["props"]["audioPath"].endswith("audio.mp3")
    assert list((tmp / "projects" / pid / "out").iterdir()) == []


def test_a_frame_that_fails_gives_blenders_reason_and_is_refused_during_a_render(api, monkeypatch):
    client, pid, _ = api
    failed = SimpleNamespace(stdout='Blender 5\n{"type": "error", "message": "no such place"}\n')
    monkeypatch.setattr(render.still, "__defaults__", (lambda cmd, **kw: failed,))
    assert client.post(f"/projects/{pid}/render/still?t=1").json()["detail"] == "no such place"
    monkeypatch.setattr(jobs, "_busy_checks", [lambda: True])
    assert client.post(f"/projects/{pid}/render/still?t=1").status_code == 409


# ------------------------------------------------------------------ shots, places and motion


def test_the_shot_words_are_the_same_in_the_app_and_the_renderer():
    fields = Shot.model_json_schema()["properties"]
    words = lambda name: set(json.loads(json.dumps(fields[name])).get("enum") or Shot.model_json_schema()["$defs"][fields[name]["$ref"].split("/")[-1]]["enum"]) if "$ref" in fields[name] else set(fields[name]["enum"])
    assert words("size") == set(filmplan.SIZES) and words("angle") == set(filmplan.ANGLES) and words("move") == set(filmplan.MOVES)


def test_a_shot_list_covers_the_scene_in_order_and_cuts_on_downbeats():
    beats = [i * 2.0 for i in range(20)]
    shots = [{"size": "wide", "hold": 2}, {"size": "medium"}, {"size": "close"}]
    cuts = filmplan.cut(0, 20, shots, beats, 2.0, 0.4, "idle", seed=1)
    assert cuts[0].start == 0 and cuts[-1].end == 20 and all(a.end == b.start for a, b in zip(cuts, cuts[1:]))
    assert [c.size for c in cuts[:3]] == ["wide", "medium", "close"]
    assert all(c.start in beats for c in cuts) and all(c.end - c.start >= filmplan.MIN_SHOT_S for c in cuts)
    assert len(filmplan.cut(0, 20, shots, beats, 2.0, 0.4, "idle", seed=1, cuts=False)) == 1


def test_a_scene_without_a_place_gets_one_that_fits():
    for setting in ("road", "city", "field", "room", "shore", "forest", "void"):
        assert filmplan.pick_location({"setting": setting, "time_of_day": "day", "weather": "clear"}, seed=3)["setting"] == setting
    assert filmplan.pick_location({"setting": "road", "location": NIGHT_CITY}, seed=3)["id"] == NIGHT_CITY


def test_every_action_and_manner_has_recorded_motion():
    from app.storyboard import ACTIONS, MANNERS

    for action in ACTIONS:
        for manner in (None, *MANNERS):
            assert clips.take_for(action, manner, 0) in clips.CLIPS, (action, manner)


def test_rotations_stay_rotations():
    turned = mocap.orthonormal(np.array([[0.0, 2.0, 0.0]]), np.array([[0.3, 1.0, 1.0]]))
    assert np.allclose(turned @ np.swapaxes(turned, -1, -2), np.eye(3), atol=1e-9)


@pytest.mark.skipif(render.find_blender() is None, reason="needs Blender")
def test_shared_shapes_survive_blender_being_cleared_between_scenes(tmp_path):
    """A film clears Blender before each scene, which frees every mesh; a shape used in two scenes has to be made again."""
    script = tmp_path / "check.py"
    script.write_text(
        f"import sys; sys.path.insert(0, {str(render.BLENDER_DIR)!r})\n"
        "import bpy\n"
        "from mvm import figure, wear\n"
        "for scene in range(3):\n"
        "    bpy.ops.wm.read_factory_settings(use_empty=True)\n"
        "    for _ in range(2):\n"
        "        made = [wear._solid_mesh(k, b) for k, b in wear.SHAPES.items()] + [figure._sphere()]\n"
        "        assert all(len(m.vertices) for m in made)\n"
        "    assert len(bpy.data.meshes) == len(made)  # shared within a scene, not copied\n"
        "print('SHAPES OK')\n"
    )
    done = subprocess.run([render.find_blender(), "-b", "--factory-startup", "--python", str(script)], capture_output=True, text=True, timeout=120)
    assert "SHAPES OK" in done.stdout, done.stdout + done.stderr


def test_everything_that_can_be_held_has_a_grip_the_wrist_can_make():
    assert set(grip.HOLDS) == set(get_args(Held)) - {"guitar"}
    rng = np.random.default_rng(3)
    for handed in (1.0, -1.0):
        hand = grip.Hand(np.zeros(3), [], np.zeros(0), np.array([0.0, 0, -1]), np.array([0.0, -1, 0]), np.array([handed, 0, 0]))
        forearm = rng.normal(size=(200, 3))
        forearm /= np.linalg.norm(forearm, axis=1, keepdims=True)
        for kind, hold in grip.HOLDS.items():
            turn = grip.turn_hand(hand, hold, forearm, np.broadcast_to(np.eye(3), (200, 3, 3)))
            assert np.allclose(turn @ np.swapaxes(turn, -1, -2), np.eye(3), atol=1e-6), kind
            assert np.allclose(np.linalg.det(turn), 1), kind  # never a mirrored hand
            bent = np.degrees(np.arccos(np.clip(np.sum((turn @ hand.along) * forearm, 1), -1, 1)))
            assert bent.max() < 51, kind


def test_a_closed_finger_goes_round_the_handle_and_not_through_it():
    centre, start = np.array([0.0, 0.02]), np.array([0.005, 0.0])
    at, heading = start, grip._wrap(start, (0.03, 0.025, 0.025), centre, 0.02, 1.0, grip.MOST, 0.0)
    for d, length in zip(heading, (0.03, 0.025, 0.025)):
        steps = at + np.linspace(0, length, 20)[:, None] * d
        assert np.linalg.norm(steps - centre, axis=1).min() > 0.0195
        at = at + length * d
    assert heading[-1][0] < 0  # and comes back toward the palm


PERSON = {"id": "char_1", "name": "Ana", "facial_hair": "stubble", "colors": {"body": "#e0b090", "hair": "#2a1a14", "top": "#3b6ea8", "bottom": "#222a44", "accent": "#f1c40f"}}


def test_a_cast_member_is_filmed_alone_and_the_pictures_are_kept(api, monkeypatch, tmp_path):
    client, pid, tmp = api
    (tmp_path / "pack").mkdir()
    (tmp_path / "pack" / "core.json").write_text("{}")
    monkeypatch.setenv("MUSIC_VIDEO_MAKER_ASSETS", str(tmp_path / "pack"))
    seen = {}

    def blender(cmd, **kw):
        out = Path(cmd[cmd.index("--out") + 1])
        seen.update(json.loads(Path(cmd[cmd.index("--props") + 1]).read_text()), portrait="--portrait" in cmd)
        for view in render.VIEWS:
            (out.parent / f"{out.stem}-{view}.png").write_bytes(view.encode())
        return SimpleNamespace(stdout="")

    assert client.get(f"/projects/{pid}/cast/pictures").json() == []
    assert client.get(f"/projects/{pid}/cast/char_1/face.png").status_code == 404
    monkeypatch.setattr(render.picture_cast, "__defaults__", (blender,))
    made = client.post(f"/projects/{pid}/cast/picture", json=PERSON).json()
    assert seen["portrait"] and seen["character"]["facial_hair"] == "stubble"  # what was sent, though nothing was saved
    assert client.get(f"/projects/{pid}/cast/pictures").json() == [made] and made["character"]["name"] == "Ana"
    assert client.get(f"/projects/{pid}/cast/char_1/face.png").content == b"face"
    assert sorted(p.name for p in (tmp / "projects" / pid / "out" / "cast").iterdir()) == ["char_1-face.png", "char_1-full.png", "char_1.json"]

    # One that fails says why and leaves the earlier pictures alone.
    monkeypatch.setattr(render.picture_cast, "__defaults__", (lambda cmd, **kw: SimpleNamespace(stdout='{"type": "error", "message": "no hair"}'),))
    assert client.post(f"/projects/{pid}/cast/picture", json=PERSON).json()["detail"] == "no hair"
    assert client.get(f"/projects/{pid}/cast/char_1/full.png").content == b"full"
    monkeypatch.setattr(jobs, "_busy_checks", [lambda: True])
    assert client.post(f"/projects/{pid}/cast/picture", json=PERSON).status_code == 409


def test_cast_pictures_need_the_realistic_people_and_a_proper_id(api, monkeypatch, tmp_path):
    client, pid, _ = api
    monkeypatch.setenv("MUSIC_VIDEO_MAKER_ASSETS", str(tmp_path / "nothing"))
    assert "downloaded" in client.post(f"/projects/{pid}/cast/picture", json=PERSON).json()["detail"]
    assert client.post(f"/projects/{pid}/cast/picture", json={**PERSON, "id": "../x"}).status_code == 422


FINISH_CHECK = """
import sys; sys.path.insert(0, {blender!r})
import bpy, numpy as np
from mvm import grade, place, rules

def film(out, words_first=False, grain=0.0, vignette=0.0, words=True):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene, over = bpy.context.scene, bpy.data.scenes.new("words")
    for s in (scene, over):
        s.render.engine, s.render.resolution_x, s.render.resolution_y = "BLENDER_EEVEE", 160, 90
        s.camera = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
        s.collection.objects.link(s.camera)
    over.render.film_transparent = True
    scene.world = bpy.data.worlds.new("w")
    scene.world.color = (0.2, 0.2, 0.2)
    glow = bpy.data.materials.new("glow")
    glow.use_nodes = True
    glow.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = 3.0
    bar = bpy.data.meshes.new("bar")
    bar.from_pydata([(-1, -.3, -5), (1, -.3, -5), (1, .3, -5), (-1, .3, -5)], [], [(0, 1, 2, 3)])
    bar.materials.append(glow)
    bar = bpy.data.objects.new("bar", bar)
    over.collection.objects.link(bar)
    for f, x in ((10, -1.0), (12, 1.0)):  # the words move, so a frame that shows another's words is noticed
        bar.location.x = x
        bar.keyframe_insert("location", frame=f)
    g = grade.Grade(scene, film=True, words=over if words else None, grain=grain, vignette=vignette)
    for f in (10, 12):
        g.key(f, rules.blend_grades("none", "none", 1.0))
    if words_first:
        g.words_first(out, 10, 13)
        assert not any(n.bl_idname == "CompositorNodeRLayers" and n.scene == over for n in g.group.nodes)
    got = []
    for f in (12, 10, 12):
        scene.frame_set(f)
        scene.render.filepath = out + "/still.png"
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(out + "/still.png", check_existing=False)
        got.append(np.array(img.pixels[:]).reshape(90, 160, 4)[..., :3])
    return got

out = {out!r}
before, after = film(out), film(out, words_first=True)
assert abs(before[0] - before[1]).max() > 0.2, "the words should move"
assert all(abs(a - b).max() < 0.03 for a, b in zip(before, after)), [abs(a - b).max() for a, b in zip(before, after)]
plain, grainy = film(out, words=False), film(out, words=False, grain=1.0, vignette=1.0)
assert abs(plain[0] - plain[1]).max() < 0.01
assert (grainy[0] == grainy[2]).all() and (grainy[0] != grainy[1]).any(), "each frame has grain of its own, the same every time"
middle, corner = (slice(35, 55), slice(70, 90)), (slice(0, 6), slice(0, 6))
assert grainy[0][middle].std() > 0.01 and abs(grainy[0][middle].mean() - plain[0][middle].mean()) < 0.03
assert grainy[0][corner].mean() < 0.8 * plain[0][corner].mean()
level = lambda c: c[0] * 0.2126 + c[1] * 0.7152 + c[2] * 0.0722
blue = (0.7, 1.0, 1.6)
fixed = [c * w for c, w in zip(blue, place.white_balance(blue, (1.0, 1.0, 1.0)))]
assert abs(level(fixed) - level(blue)) < 1e-6 and 1 < fixed[2] / fixed[0] < blue[2] / blue[0]
assert np.allclose(place.white_balance(blue, blue), 1)
print("FINISH OK")
"""


def test_the_film_finish_and_words_drawn_first(tmp_path):
    if not render.find_blender():
        pytest.skip("needs Blender")
    script = tmp_path / "check.py"
    script.write_text(FINISH_CHECK.format(blender=str(render.BLENDER_DIR), out=str(tmp_path)))
    done = subprocess.run([render.find_blender(), "-b", "--factory-startup", "--python", str(script)], capture_output=True, text=True, timeout=120)
    assert "FINISH OK" in done.stdout, done.stdout[-3000:] + done.stderr[-3000:]
