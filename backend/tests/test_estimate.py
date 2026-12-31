"""Estimating how long a render takes: counting the work, learning this computer's speed, and counting down."""

import json
import sys

import pytest

from app import estimate, jobs, main, render
from app.models import AnalysisData, Project, Section, Settings, Storyboard
from tests.client import make_client
from tests.test_render import FAKE_OK, _use_script, _wait


def _analysis(duration=200.0, cuts=(0, 50, 200)) -> AnalysisData:
    one = [0.5]
    return AnalysisData(
        duration=duration, bpm=120, key="C major", beats=[], downbeats=[], onsets=[], sections=[Section(start=a, end=b, label="s") for a, b in zip(cuts, cuts[1:])],
        rms=one, low=one, mid=one, high=one, spectral_centroid=one, onset_strength=one, chroma=[[0.0] * 12],
    )


def _project(**settings) -> Project:
    return Project(id="p", settings=Settings(**{"renderer": "blender", **settings}))


def _total(quality="standard", analysis=None, board=None, clip=None, kind="film", **settings) -> float:
    return estimate.seconds(estimate.work(kind, estimate.quality_of(kind, quality), _project(**settings), analysis or _analysis(), board, clip))


# ------------------------------------------------------------------ the work


def test_every_frame_is_counted_once_whatever_the_sections_do():
    for cuts in ((0, 50, 200), (0, 200), (3, 50, 120, 190), (0, 50, 50, 200)):
        assert sum(s.frames for s in estimate.work("film", "standard", _project(), _analysis(cuts=cuts), None)) == 6000
    assert sum(s.frames for s in estimate.work("film", "standard", _project(), _analysis(), None, 15)) == 450
    assert sum(s.frames for s in estimate.work("film", "standard", _project(), _analysis(duration=9, cuts=(0, 9)), None, 15)) == 270
    # A clip across a cut costs what those two scenes do.
    assert [s.frames for s in estimate.work("film", "standard", _project(), _analysis(), None, 30, 40)] == [300, 600]


def test_drafts_run_at_24_frames_a_second_and_the_rest_at_the_projects_own():
    frames = lambda kind, quality, **s: sum(x.frames for x in estimate.work(kind, estimate.quality_of(kind, quality), _project(**s), _analysis(), None))
    for kind in ("film", "drawn3d"):
        assert [frames(kind, q) for q in estimate.QUALITIES] == [200 * 24, 200 * 30, 200 * 30]
    assert frames("remotion", "fast") == 200 * 30  # it has no qualities
    assert estimate.frame_rate("film", "fast", 12) == 12


def test_length_quality_size_and_people_all_cost_time():
    assert _total(analysis=_analysis(400, (0, 50, 400))) > 1.9 * _total()
    assert _total("fast") < _total("standard") < _total("film")
    assert _total(resolution="720p") < _total()
    crowd = Storyboard.model_validate({"cast": [], "scenes": [{"section_ref": 1, "setting": "road", "crowd": 8}]})
    alone = Storyboard.model_validate({"cast": [], "scenes": [{"section_ref": 1, "setting": "road", "crowd": 0}]})
    assert _total(board=crowd) > _total(board=alone) == _total()


def test_every_kind_of_video_and_quality_has_a_starting_speed():
    for renderer in ("remotion", "slideshow", "blender"):
        for realistic in (True, False):
            kind = estimate.kind_of(renderer, realistic)
            for quality in estimate.QUALITIES:
                assert _total(quality, kind=kind, renderer=renderer) > 0 and kind in estimate.START_S


def test_the_cost_up_to_a_frame_grows_to_the_whole():
    spans = estimate.work("film", "fast", _project(), _analysis(), None)
    costs = [estimate.seconds(spans, n) for n in range(0, 6001, 500)]
    assert costs == sorted(costs) and costs[0] == 0 and costs[-1] == pytest.approx(estimate.seconds(spans))
    assert estimate.cost_at(spans, 0) == spans[0].each and estimate.cost_at(spans, 99999) == spans[-1].each


# ------------------------------------------------------------------ this computer's speed


def test_the_best_evidence_wins(tmp_path):
    speed = lambda q="standard", **k: estimate.speed(tmp_path, "film", q, **k)
    assert speed() == (1.0, "none")
    estimate.record(tmp_path, "film", "fast", "sample", 100, 300)
    assert speed() == (3.0, "other_quality") and speed("fast") == (3.0, "sample")
    estimate.record(tmp_path, "film", "standard", "clip", 100, 250)
    assert speed() == (2.5, "clip")
    for took in (200, 220, 900):  # one render shared the computer with something heavy
        estimate.record(tmp_path, "film", "standard", "render", 100, took)
    assert speed() == (2.2, "render") and speed(clip=True) == (2.5, "clip")
    assert estimate.speed(tmp_path, "remotion", None) == (1.0, "none")


def test_timings_from_another_computer_or_an_older_renderer_are_ignored(tmp_path, monkeypatch):
    estimate.record(tmp_path, "film", "fast", "render", 100, 500)
    monkeypatch.setattr(estimate, "machine", lambda: "a different computer")
    assert estimate.speed(tmp_path, "film", "fast")[1] == "none"
    monkeypatch.undo()
    monkeypatch.setattr(estimate, "VERSION", estimate.VERSION + 1)
    assert estimate.speed(tmp_path, "film", "fast")[1] == "none"


def test_a_damaged_or_long_history_does_no_harm(tmp_path):
    (tmp_path / estimate.HISTORY).write_text('[{"ratio": "x"}, 5, {"ratio": -1}]')
    assert estimate.speed(tmp_path, "film", "fast") == (1.0, "none")
    (tmp_path / estimate.HISTORY).write_text("{nonsense")
    for _ in range(estimate.KEEP + 5):
        estimate.record(tmp_path, "film", "fast", "render", 100, 100)
    assert len(json.loads((tmp_path / estimate.HISTORY).read_text())) == estimate.KEEP
    estimate.record(tmp_path / "missing", "film", "fast", "render", 100, 100)  # nowhere to write


def test_better_evidence_gives_a_narrower_range(tmp_path):
    widths = []
    for source in (None, "sample", "render"):
        if source:
            estimate.record(tmp_path, "film", "standard", source, 100, 200)
        row = next(q for q in estimate.estimate(tmp_path, "film", _project(), _analysis(), None, 15).qualities if q.quality == "standard")
        assert row.video.low < row.video.likely < row.video.high and row.clip.likely < row.video.likely
        widths.append(row.video.high / row.video.low)
    assert widths == sorted(widths, reverse=True)


# ------------------------------------------------------------------ counting down


def _run(true_ratio: float, assumed: float, basis: str, setup=30.0):
    """A pretend render that is `true_ratio` as slow as counted; gives (share done, time left it said, time really left)."""
    now = [0.0]
    spans = estimate.work("film", "standard", _project(), _analysis(), None)
    c = estimate.Countdown(spans, assumed, basis, clock=lambda: now[0])
    end = setup + true_ratio * c.total
    seen = []
    for n in range(1, c.frames + 1, 20):
        now[0] = setup + true_ratio * estimate.seconds(spans, n)
        c.frame(n)
        seen.append((n / c.frames, c.left(), end - now[0]))
    return seen


@pytest.mark.parametrize("true, assumed, basis", [(1.0, 1.0, "render"), (3.0, 1.0, "none"), (0.4, 1.0, "other_quality"), (1.3, 1.0, "render")])
def test_the_countdown_finds_the_real_speed(true, assumed, basis):
    for done, said, real in _run(true, assumed, basis):
        if done > 0.3:
            assert said == pytest.approx(real, rel=0.15, abs=30)


def test_the_countdown_moves_between_frames_and_never_goes_below_zero():
    now = [0.0]
    c = estimate.Countdown([estimate.Span(100, 0, 1.0)], 1.0, "none", clock=lambda: now[0])
    assert c.left() == 100
    now[0] = 400.0  # a slow first start says nothing about the frames
    c.frame(1)
    assert c.left() == pytest.approx(99)
    now[0] = 403.0
    assert c.left() == pytest.approx(96) and c.elapsed() == 403
    now[0] = 9999.0  # stuck: it is no nearer the end than one late frame
    assert c.left() == pytest.approx(94)
    c.frame(100)
    assert c.left() == 0


def test_the_countdown_leaves_out_what_an_earlier_run_finished():
    now = [0.0]
    c = estimate.Countdown([estimate.Span(100, 0, 1.0)], 1.0, "none", clock=lambda: now[0])
    c.frame(1)
    now[0] = 5000.0  # frozen, and started again
    c.resume(60)
    assert c.left() == 40
    c.frame(61)
    now[0] = 5010.0
    c.frame(71)
    assert c.left() == pytest.approx(29) and c.elapsed() == 5010


# ------------------------------------------------------------------ the routes


FAKE_FRAMES = FAKE_OK.replace('"progress": 0.5}', '"progress": 0.5, "frame": 1}')
FAKE_SAMPLE = """
import json, sys
assert "--sample" in sys.argv
quality = json.load(open(sys.argv[sys.argv.index("--props") + 1]))["settings"]["quality"]
print(json.dumps({"type": "stage", "stage": "rendering", "progress": 0.5}), flush=True)
for q in ("fast", quality):
    print(json.dumps({"type": "sample", "section": 0, "quality": q, "build": 1, "frames": [10, 20], "seconds": [4.0, 4.0]}), flush=True)
print(json.dumps({"type": "done"}), flush=True)
"""


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "PROJECTS_DIR", tmp_path)
    render.JOBS.clear()
    jobs.JOBS.clear()
    client = make_client()
    pid = client.post("/projects", files={"audio": ("a.mp3", b"x")}, data={"lyrics_text": "la"}).json()["id"]
    (tmp_path / pid / "analysis.json").write_text(_analysis().model_dump_json())
    return client, pid, tmp_path


def _measured(client, pid):
    import time

    for _ in range(200):
        m = client.get(f"/projects/{pid}/render/estimate").json()["measuring"]
        if m["state"] in ("done", "error"):
            return m
        time.sleep(0.05)
    raise AssertionError("measuring did not finish")


def test_a_finished_render_improves_the_next_estimate(api, monkeypatch):
    client, pid, tmp = api
    _use_script(monkeypatch, tmp, FAKE_FRAMES)
    before = client.get(f"/projects/{pid}/render/estimate").json()
    assert [q["basis"] for q in before["qualities"]] == ["none"] and before["machine"] and before["measuring"] is None
    client.post(f"/projects/{pid}/render")
    done = _wait(client, pid)
    assert done["state"] == "done" and done["elapsed"] > 0 and done["remaining"] is None
    after = client.get(f"/projects/{pid}/render/estimate").json()["qualities"][0]
    assert after["basis"] == "render" and after["video"]["likely"] == pytest.approx(done["elapsed"], abs=0.1)
    assert len(client.get("/projects").json()) == 1  # the history isn't taken for a project


def test_a_failed_render_teaches_nothing(api, monkeypatch):
    client, pid, tmp = api
    _use_script(monkeypatch, tmp, "raise SystemExit(3)")
    client.post(f"/projects/{pid}/render")
    assert _wait(client, pid)["state"] == "error" and not (tmp / estimate.HISTORY).exists()


def test_a_running_render_says_how_long_is_left(api, monkeypatch):
    client, pid, tmp = api
    _use_script(monkeypatch, tmp, 'import json, time; print(json.dumps({"type": "stage", "stage": "rendering", "progress": 0.1, "frame": 5}), flush=True); time.sleep(1.5)')
    started = client.post(f"/projects/{pid}/render").json()
    assert started["remaining"] > 0 and started["elapsed"] >= 0
    assert client.post(f"/projects/{pid}/render/estimate").status_code == 409  # timing beside a render would mislead
    _wait(client, pid)


def test_timing_a_few_frames(api, monkeypatch):
    client, pid, tmp = api
    project = client.get(f"/projects/{pid}").json()
    client.put(f"/projects/{pid}/settings", json={**project["settings"], "renderer": "blender", "quality": "film"})
    monkeypatch.setattr(render, "realism_status", lambda: type("S", (), {"ready": True})())
    monkeypatch.setattr(render, "BLENDER_DIR", tmp)
    _use_script(monkeypatch, tmp, FAKE_SAMPLE)
    assert client.post(f"/projects/{pid}/render/estimate").status_code == 202
    assert _measured(client, pid)["state"] == "done"
    rows = {q["quality"]: q for q in client.get(f"/projects/{pid}/render/estimate").json()["qualities"]}
    assert {k: v["basis"] for k, v in rows.items()} == {"fast": "sample", "standard": "other_quality", "film": "sample"}
    for q, frames in (("fast", 4800), ("film", 6000)):  # 4 seconds a frame
        assert rows[q]["video"]["likely"] == pytest.approx(4 * frames, rel=0.05)
    assert not list((tmp / pid / "out").glob(".*sample*"))


def test_a_failed_timing_says_why(api, monkeypatch):
    client, pid, tmp = api
    _use_script(monkeypatch, tmp, 'import json; print(json.dumps({"type": "error", "message": "no graphics"}))')
    client.post(f"/projects/{pid}/render/estimate")
    m = _measured(client, pid)
    assert m["state"] == "error" and "no graphics" in m["error"]
