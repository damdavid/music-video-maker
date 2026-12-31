"""The cover and slide pictures: storing, serving, bundling, and what is handed to the renderers."""

import io
import json
import zipfile

import pytest

from app import main, pictures, projects_store, render
from app.models import Pictures, Project, Settings
from tests.client import make_client

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20
JPG = b"\xff\xd8\xff\xe0" + b"0" * 20
WEBP = b"RIFF\x00\x00\x00\x00WEBP" + b"0" * 20


@pytest.fixture
def api(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    monkeypatch.setattr(main, "PROJECTS_DIR", root)
    client = make_client()
    pid = client.post("/projects", files={"audio": ("song.mp3", b"audio")}).json()["id"]
    return client, root, pid


def put_cover(client, pid, data=PNG, name="c.png"):
    return client.put(f"/projects/{pid}/pictures/cover", files={"picture": (name, data)})


def add_slides(client, pid, *datas):
    return client.post(f"/projects/{pid}/pictures/slides", files=[("files", (f"s{i}.png", d)) for i, d in enumerate(datas)])


def test_the_type_comes_from_the_bytes_not_the_filename():
    assert [pictures.sniff(b) for b in (PNG, JPG, WEBP, b"GIF89a....", b"<svg/>", b"")] == ["png", "jpg", "webp", "gif", None, None]


def test_a_cover_is_stored_served_replaced_and_removed(api):
    client, root, pid = api
    first = put_cover(client, pid, PNG, "whatever.txt").json()["cover"]
    assert pictures.NAME.match(first) and (root / pid / "pictures" / first).read_bytes() == PNG
    assert client.get(f"/projects/{pid}/pictures/{first}").headers["content-type"] == "image/png"
    second = put_cover(client, pid, JPG).json()["cover"]
    assert second != first and not (root / pid / "pictures" / first).exists()
    assert client.get(f"/projects/{pid}").json()["pictures"]["cover"] == second
    assert client.delete(f"/projects/{pid}/pictures/cover").json() == {"cover": None, "slides": []}
    assert not (root / pid / "pictures" / second).exists()


def test_files_that_are_not_pictures_or_are_too_big_are_refused_and_nothing_is_kept(api, monkeypatch):
    client, root, pid = api
    assert put_cover(client, pid, b"<svg onload=alert(1)/>", "x.png").status_code == 415
    assert add_slides(client, pid, PNG, b"not an image").status_code == 415
    assert not (root / pid / "pictures").exists() or not list((root / pid / "pictures").iterdir())
    monkeypatch.setattr(pictures, "MAX_BYTES", 10)
    assert put_cover(client, pid, PNG).status_code == 413


def test_slides_are_added_in_order_reordered_and_removed(api):
    client, root, pid = api
    a, b, c = add_slides(client, pid, PNG, JPG, WEBP).json()["slides"]
    assert [n.rsplit(".", 1)[1] for n in (a, b, c)] == ["png", "jpg", "webp"]
    assert client.put(f"/projects/{pid}/pictures/slides/order", json=[c, a, b]).json()["slides"] == [c, a, b]
    assert client.put(f"/projects/{pid}/pictures/slides/order", json=[c, a]).status_code == 422  # must be the same set
    assert client.put(f"/projects/{pid}/pictures/slides/order", json=[c, a, "slide-00000000.png"]).status_code == 422
    assert client.delete(f"/projects/{pid}/pictures/slides/{a}").json()["slides"] == [c, b]
    assert not (root / pid / "pictures" / a).exists()
    assert client.delete(f"/projects/{pid}/pictures/slides/{a}").status_code == 404


def test_a_slideshow_has_a_size_limit(api, monkeypatch):
    client, _, pid = api
    monkeypatch.setattr(pictures, "MAX_SLIDES", 2)
    assert add_slides(client, pid, PNG, PNG).status_code == 200
    assert add_slides(client, pid, PNG).status_code == 422


def test_only_pictures_the_project_lists_are_served(api, tmp_path):
    client, root, pid = api
    name = put_cover(client, pid).json()["cover"]
    (root / pid / "pictures" / "slide-deadbeef.png").write_bytes(PNG)  # on disk but not in the project
    assert client.get(f"/projects/{pid}/pictures/slide-deadbeef.png").status_code == 404
    assert client.get(f"/projects/{pid}/pictures/..%2Faudio.mp3").status_code == 404
    assert client.get(f"/projects/{pid}/pictures/{name}").status_code == 200


def test_a_project_file_cannot_name_a_path_as_a_picture():
    for bad in ({"cover": "../audio.mp3"}, {"slides": ["/etc/passwd"]}, {"cover": "cover-1234abcd.svg"}):
        with pytest.raises(ValueError):
            Pictures(**bad)
    assert Project.model_validate({"id": "p"}).pictures == Pictures()  # projects saved before pictures existed


def test_pictures_survive_edits_to_the_other_settings(api):
    client, _, pid = api
    name = put_cover(client, pid).json()["cover"]
    client.put(f"/projects/{pid}/settings", json=Settings(renderer="slideshow").model_dump())
    client.put(f"/projects/{pid}/meta", json={"title": "T"})
    assert client.get(f"/projects/{pid}").json()["pictures"]["cover"] == name


def test_save_as_and_export_import_carry_the_pictures(api, tmp_path):
    client, root, pid = api
    cover = put_cover(client, pid).json()["cover"]
    (slide,) = add_slides(client, pid, JPG).json()["slides"]
    dest = tmp_path / "copies"
    dest.mkdir()

    copy = client.post(f"/projects/{pid}/save-as", json={"location": str(dest), "name": "copy"}).json()
    folder = projects_store.resolve(root, copy["id"])
    assert (folder / "pictures" / cover).read_bytes() == PNG and (folder / "pictures" / slide).read_bytes() == JPG

    bundle = client.get(f"/projects/{pid}/export").content
    assert {f"pictures/{cover}", f"pictures/{slide}"} <= set(zipfile.ZipFile(io.BytesIO(bundle)).namelist())
    got = client.post("/projects/import", files={"bundle": ("x.mvm", bundle)}, data={"location": str(dest)}).json()
    assert got["pictures"] == {"cover": cover, "slides": [slide]}
    assert (projects_store.resolve(root, got["id"]) / "pictures" / slide).read_bytes() == JPG


def _zip(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_a_bundle_cannot_smuggle_files_or_dangling_pictures(api):
    client, root, _ = api
    manifest = json.dumps({"format": "mvm", "version": 1}).encode()
    project = json.dumps({"id": "abc", "pictures": {"cover": "cover-aaaaaaaa.png", "slides": ["slide-bbbbbbbb.png", "slide-cccccccc.png"]}}).encode()
    bundle = _zip({"manifest.json": manifest, "project.json": project, "pictures/slide-bbbbbbbb.png": PNG, "pictures/../evil.png": PNG, "pictures/notes.txt": b"x"})
    r = client.post("/projects/import", files={"bundle": ("x.mvm", bundle)})
    assert r.status_code == 200, r.text
    assert r.json()["pictures"] == {"cover": None, "slides": ["slide-bbbbbbbb.png"]}  # the ones that weren't carried are dropped
    folder = projects_store.resolve(root, r.json()["id"])
    assert sorted(p.name for p in (folder / "pictures").iterdir()) == ["slide-bbbbbbbb.png"]
    traversal = json.dumps({"id": "abc", "pictures": {"cover": "../../audio.mp3"}}).encode()
    assert client.post("/projects/import", files={"bundle": ("x.mvm", _zip({"manifest.json": manifest, "project.json": traversal}))}).status_code == 422


def test_the_render_gets_each_picture_by_url_and_by_path(api, tmp_path, monkeypatch):
    from tests.test_style_plan import _analysis

    client, root, pid = api
    seen = {}
    monkeypatch.setattr(render, "start", lambda pid, out, props, seconds, *_: seen.update(props=props) or render.RenderJob(project_id=pid, output=out / "v.mp4", clip=False))
    (root / pid / "analysis.json").write_text(_analysis().model_dump_json())
    cover = put_cover(client, pid).json()["cover"]
    assert client.post(f"/projects/{pid}/render").status_code == 202
    assert seen["props"]["pictures"] == {
        "cover": {"src": f"{render.BACKEND_URL}/projects/{pid}/pictures/{cover}", "path": str(root / pid / "pictures" / cover)},
        "slides": [],
    }


def test_the_slideshow_will_not_render_without_slides(api, monkeypatch):
    from tests.test_style_plan import _analysis

    client, root, pid = api
    monkeypatch.setattr(render, "start", lambda pid, out, props, seconds, *_: render.RenderJob(project_id=pid, output=out / "v.mp4", clip=False))
    (root / pid / "analysis.json").write_text(_analysis().model_dump_json())
    client.put(f"/projects/{pid}/settings", json=Settings(renderer="slideshow").model_dump())
    refused = client.post(f"/projects/{pid}/render")
    assert refused.status_code == 422 and "slide" in refused.json()["detail"]
    add_slides(client, pid, PNG)
    assert client.post(f"/projects/{pid}/render").status_code == 202
