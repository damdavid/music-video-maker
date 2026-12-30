"""Making a cast member from a photo, keeping them when the scenes are planned again, and the face settings the renderer reads."""

import base64
import sys
from pathlib import Path

import pytest

from app import main, portrait
from app.models import Character, FaceShape, Project, Settings, Storyboard
from app.portrait import NoPerson, Portrait, character_from_photo
from app.storyboard import FilmStoryboard, generate_storyboard
from tests.client import make_client
from tests.test_storyboard import COLORS
from tests.test_style_plan import PROJECT, FakeClient, _analysis

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "blender"))
from mvm import assets, faces  # noqa: E402

JPEG = b"\xff\xd8\xff" + b"photo"
FILMED = PROJECT.model_copy(update={"settings": Settings(renderer="blender")})


def _portrait(face=None, **character):
    return Portrait.model_validate({"character": {"id": "Someone Famous", "name": "Someone Famous", "gender": "female", "colors": COLORS, **character}, "face": face or {}})


def test_the_photo_goes_to_claude_as_a_picture_and_comes_back_as_a_character():
    client = FakeClient(_portrait({"jaw": 0.4, "eyes": 3}, age="middle", hair="Long", accessories=["glasses", "monocle"]))
    made = character_from_photo(JPEG, "image/jpeg", client)
    picture, text = client.calls[0]["messages"][0]["content"]
    assert picture == {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(JPEG).decode()}}
    assert text["type"] == "text" and "JSON Schema" in text["text"] and client.calls[0]["system"] == portrait.SYSTEM
    # What isn't allowed is repaired, and nobody is named.
    assert (made.gender, made.age, made.hair, made.accessories) == ("female", "middle", "long", ["glasses"])
    assert made.face == FaceShape(jaw=0.4, eyes=1) and made.keep and made.name == ""


@pytest.mark.parametrize("answer", [Portrait(person_visible=False), Portrait()])
def test_a_photo_without_a_person_makes_nobody(answer):
    with pytest.raises(NoPerson):
        character_from_photo(JPEG, "image/jpeg", FakeClient(answer))


def _post(monkeypatch, data, answer=None):
    client = FakeClient(answer or _portrait())
    main.app.dependency_overrides[main.claude_client] = lambda: client
    try:
        return make_client().post("/characters/from-photo", files={"photo": ("a.jpg", data, "image/jpeg")}), client
    finally:
        main.app.dependency_overrides.clear()


def test_the_endpoint_returns_the_character_and_keeps_no_photo(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "PROJECTS_DIR", tmp_path)
    res, _ = _post(monkeypatch, JPEG)
    assert res.status_code == 200 and Character.model_validate(res.json()).face == FaceShape()
    assert list(tmp_path.rglob("*")) == []


def test_the_endpoint_refuses_what_it_cannot_use_before_asking_claude(monkeypatch):
    for data, status in ((b"not a picture", 415), (JPEG + b"0" * portrait.MAX_BYTES, 413)):
        res, client = _post(monkeypatch, data)
        assert res.status_code == status and client.calls == []
    res, _ = _post(monkeypatch, JPEG, Portrait(person_visible=False))
    assert res.status_code == 422 and "make out a person" in res.json()["detail"]
    assert make_client().post("/characters/from-photo", files={"photo": ("a.jpg", JPEG)}, headers={"X-Anthropic-Key": ""}).status_code == 401


def test_kept_characters_survive_planning_and_claude_is_told_about_them():
    kept = Character.model_validate({"id": "char_1", "name": "Me", "colors": {**COLORS, "hair": "#123456"}, "face": {"lips": 0.5}, "keep": True})
    scene = {"section_ref": 0, "setting": "road", "location": "nowhere", "characters": [{"character_id": "char_1"}, {"character_id": "friend"}]}
    draft = FilmStoryboard.model_validate({"cast": [{"id": "char_1", "name": "Changed", "colors": COLORS}, {"id": "friend", "colors": COLORS}], "scenes": [scene]})
    client = FakeClient(draft)
    board = generate_storyboard(FILMED, _analysis(), None, None, client=client, kept=[kept])
    assert board.cast[0] == kept and [c.id for c in board.cast] == ["char_1", "friend"]
    assert [c.character_id for c in board.scenes[0].characters] == ["char_1", "friend"]
    assert "already cast" in client.calls[0]["messages"][0]["content"]


def test_only_the_characters_marked_keep_are_passed_on(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "PROJECTS_DIR", tmp_path)
    (tmp_path / "p1").mkdir()
    cast = [{"id": "me", "colors": COLORS, "keep": True}, {"id": "other", "colors": COLORS}]
    (tmp_path / "p1" / "project.json").write_text(Project(id="p1").model_dump_json())
    (tmp_path / "p1" / "analysis.json").write_text(_analysis().model_dump_json())
    (tmp_path / "p1" / "storyboard.json").write_text(Storyboard.model_validate({"cast": cast}).model_dump_json())
    seen = {}
    monkeypatch.setattr(main, "generate_storyboard", lambda *a, **kw: seen.update(kw) or Storyboard())
    assert make_client().post("/projects/p1/storyboard/generate").status_code == 200
    assert [c.id for c in seen["kept"]] == ["me"]


# ------------------------------------------------------------------ the renderer's side


def test_every_face_setting_moves_shapes_the_pack_has():
    assert set(faces.SHAPES) == set(FaceShape.model_fields)
    assert set(faces.TARGETS) <= set(assets.TARGETS) and len(assets.TARGETS) == len(set(assets.TARGETS))
    for name in faces.SHAPES:
        down, up = faces.amounts({name: -1}), faces.amounts({name: 0.5})
        assert down and up and all(t.endswith("-decr") for t in down) and all(t.endswith("-incr") and 0 < x <= 0.5 for t, x in up.items())
    assert faces.amounts({}) == faces.amounts({"jaw": 0, "eyes": None}) == {}
    assert faces.amounts({"jaw": -9}) == faces.amounts({"jaw": -1})


def test_an_older_pack_gets_the_missing_shapes_only_when_a_face_is_chosen(monkeypatch, tmp_path):
    monkeypatch.setattr(assets, "MPFB", tmp_path)
    got = []
    monkeypatch.setattr(assets, "_get", lambda url, dest, *a: got.append(dest) or dest)
    assets.fetch_faces([{"id": "a"}, {"id": "b", "face": None}])
    assert got == []
    assets.fetch_faces([{"id": "a"}, {"id": "b", "face": {"jaw": 0.2}}])
    assert {p.relative_to(tmp_path / "targets").as_posix() for p in got} == {f"{t}.target.gz" for t in faces.TARGETS}
