import json
import sys
import time
from pathlib import Path

import pytest

from app import main, render
from app.models import AnalysisData, Line, Lyrics, Meta, Project, Section, Settings, StylePlan
from tests.client import make_client

FAKE_OK = """
import json, sys
a = sys.argv
out = a[a.index("--out") + 1]
props = json.load(open(a[a.index("--props") + 1]))
print(json.dumps({"type": "stage", "stage": "bundling", "progress": 0.05}), flush=True)
print("some stray log line", flush=True)
print(json.dumps({"type": "stage", "stage": "rendering", "progress": 0.5}), flush=True)
open(out, "wb").write(json.dumps({"seconds": a[a.index("--seconds") + 1] if "--seconds" in a else None, "lyrics": props["lyrics"] is not None}).encode())
print(json.dumps({"type": "done", "out": out, "width": 1920, "height": 1080, "fps": 30}), flush=True)
"""

FAKE_FAIL = 'import json; print(json.dumps({"type": "error", "message": "Chrome exploded"}), flush=True); raise SystemExit(1)'
FAKE_CRASH = 'import sys; sys.stderr.write("Traceback: boom\\n"); raise SystemExit(3)'


def _analysis() -> AnalysisData:
    flat = [0.5] * 60
    return AnalysisData(
        duration=2.0, bpm=120, key="C major", beats=[], downbeats=[], onsets=[], sections=[Section(start=0, end=2, label="s")],
        rms=flat, low=flat, mid=flat, high=flat, spectral_centroid=flat, onset_strength=flat, chroma=[[0.0] * 12] * 60,
    )


def _wait(client, pid, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        st = client.get(f"/projects/{pid}/render").json()
        if st["state"] in ("done", "error", "cancelled"):
            return st
        time.sleep(0.05)
    raise AssertionError("render did not finish")


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "PROJECTS_DIR", tmp_path)
    render.JOBS.clear()
    client = make_client()
    pid = client.post("/projects", files={"audio": ("a.mp3", b"x")}, data={"lyrics_text": "la"}).json()["id"]
    (tmp_path / pid / "analysis.json").write_text(_analysis().model_dump_json())
    return client, pid, tmp_path


def _use_script(monkeypatch, tmp_path, source):
    script = tmp_path / "fake_render.py"
    script.write_text(source)
    monkeypatch.setattr(render, "render_command", lambda props, out, seconds, renderer="remotion", *_: [sys.executable, str(script), "--props", str(props), "--out", str(out)] + (["--seconds", str(seconds)] if seconds else []))


def test_build_props_respects_lyric_toggle_and_audio_url():
    lyrics = Lyrics(lines=[Line(start=0, end=1, text="hi")])
    on = render.build_props(Project(id="p", settings=Settings(lyric_video=True)), _analysis(), lyrics, None)
    off = render.build_props(Project(id="p", settings=Settings(lyric_video=False)), _analysis(), lyrics, None)
    assert on["lyrics"]["lines"][0]["text"] == "hi" and off["lyrics"] is None
    assert on["audioSrc"].endswith("/projects/p/audio") and on["plan"] is None
    plan = StylePlan.model_validate({"global": {"palette": ["#000000", "#ffffff"], "font_family": "Inter", "typography_style": "bold", "background_preset": "tunnel"}, "sections": []})
    assert render.build_props(Project(id="p"), _analysis(), None, plan)["plan"]["global"]["background_preset"] == "tunnel"


def test_render_flow_reports_progress_and_serves_file(api, monkeypatch):
    client, pid, tmp = api
    _use_script(monkeypatch, tmp, FAKE_OK)
    assert client.get(f"/projects/{pid}/render").status_code == 404
    assert client.get(f"/projects/{pid}/render/video").status_code == 404

    started = client.post(f"/projects/{pid}/render")
    assert started.status_code == 202 and started.json()["clip"] is False
    final = _wait(client, pid)
    assert final["state"] == "done" and final["progress"] == 1 and (final["width"], final["height"], final["fps"]) == (1920, 1080, 30)

    video = client.get(f"/projects/{pid}/render/video")
    assert video.status_code == 200 and video.headers["content-type"] == "video/mp4"
    assert json.loads(video.content)["seconds"] is None
    assert not list((tmp / pid / "out").glob(".props-*"))  # props file removed


def test_clip_render_passes_seconds_and_uses_separate_file(api, monkeypatch):
    client, pid, tmp = api
    _use_script(monkeypatch, tmp, FAKE_OK)
    assert client.post(f"/projects/{pid}/render?seconds=15").json()["clip"] is True
    _wait(client, pid)
    assert json.loads(client.get(f"/projects/{pid}/render/video?clip=true").content)["seconds"] == "15.0"
    assert client.get(f"/projects/{pid}/render/video").status_code == 404  # full video untouched
    assert client.post(f"/projects/{pid}/render?seconds=0").status_code == 422
    assert client.post(f"/projects/{pid}/render?seconds=5&start=-1").status_code == 422


def test_a_clip_can_start_anywhere_but_keeps_its_length(api, monkeypatch):
    client, pid, _ = api
    seen = []
    monkeypatch.setattr(render, "start", lambda p, out, props, seconds, countdown, done, begin: seen.append((seconds, begin, countdown.frames)) or render.RenderJob(project_id=p, output=out / "v.mp4", clip=True, begin=begin))
    length, fps = _analysis().duration, 30
    assert client.post(f"/projects/{pid}/render?seconds=1&start=0.5").json()["start"] == 0.5
    client.post(f"/projects/{pid}/render?seconds=1&start=9999")
    client.post(f"/projects/{pid}/render?seconds=100&start=1")
    client.post(f"/projects/{pid}/render?start=1")  # the whole video has no start
    assert seen == [(1, 0.5, fps), (1, length - 1, fps), (100, 0, length * fps), (None, 0, length * fps)]


def test_the_start_reaches_either_renderer(monkeypatch):
    monkeypatch.setattr(render, "find_blender", lambda: "blender")
    for renderer in ("blender", "remotion"):
        cmd = render.render_command(Path("p"), Path("o"), 30, renderer, 62.0)
        assert cmd[cmd.index("--seconds") + 1] == "30" and cmd[cmd.index("--from") + 1] == "62.0"
        assert "--from" not in render.render_command(Path("p"), Path("o"), 30, renderer)


def test_renderer_error_message_is_surfaced(api, monkeypatch):
    client, pid, tmp = api
    _use_script(monkeypatch, tmp, FAKE_FAIL)
    client.post(f"/projects/{pid}/render")
    final = _wait(client, pid)
    assert final["state"] == "error" and final["error"] == "Chrome exploded"


def test_crash_without_protocol_message_reports_exit_code_and_stderr(api, monkeypatch):
    client, pid, tmp = api
    _use_script(monkeypatch, tmp, FAKE_CRASH)
    client.post(f"/projects/{pid}/render")
    final = _wait(client, pid)
    assert final["state"] == "error" and "code 3" in final["error"] and "boom" in final["error"]


def test_second_render_is_rejected_while_one_is_active(api, monkeypatch):
    client, pid, tmp = api
    _use_script(monkeypatch, tmp, "import time; time.sleep(1.5)")
    assert client.post(f"/projects/{pid}/render").status_code == 202
    assert client.post(f"/projects/{pid}/render").status_code == 409
    _wait(client, pid)  # exits without a done event -> error, freeing the slot
    assert client.post(f"/projects/{pid}/render").status_code == 202
    _wait(client, pid)


def test_render_requires_analysis(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "PROJECTS_DIR", tmp_path)
    client = make_client()
    pid = client.post("/projects", files={"audio": ("a.mp3", b"x")}).json()["id"]
    assert client.post(f"/projects/{pid}/render").status_code == 409


FAKE_ODD_LINES = """
import json, sys
a = sys.argv
out = a[a.index("--out") + 1]
for line in ("42", "null", "[1, 2]", '"text"', json.dumps({"type": "stage", "stage": "rendering", "progress": None})):
    print(line, flush=True)
open(out, "wb").write(b"ok")
print(json.dumps({"type": "done", "width": 1, "height": 1, "fps": 30}), flush=True)
"""


def test_valid_json_that_is_not_an_event_is_ignored(api, monkeypatch):
    client, pid, tmp = api
    _use_script(monkeypatch, tmp, FAKE_ODD_LINES)
    client.post(f"/projects/{pid}/render")
    final = _wait(client, pid)
    assert final["state"] == "done", final


def test_an_unexpected_failure_kills_the_renderer(api, monkeypatch):
    import os

    client, pid, tmp = api
    pid_file = tmp / "child.pid"
    _use_script(monkeypatch, tmp, f'import json, os, time; open({str(pid_file)!r}, "w").write(str(os.getpid())); print(json.dumps({{"type": "stage", "stage": "bundling", "progress": 0.1}}), flush=True); time.sleep(30)')

    def explode(job, event):
        raise RuntimeError("bug in the progress parser")

    monkeypatch.setattr(render, "_apply", explode)
    client.post(f"/projects/{pid}/render")
    final = _wait(client, pid)
    assert final["state"] == "error" and "bug in the progress parser" in final["error"]
    child = int(pid_file.read_text())
    end = time.time() + 5
    while time.time() < end:
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            return
        time.sleep(0.05)
    raise AssertionError("renderer still running")


# ------------------------------------------------------------------ renders that freeze, and stopping one

# Films 3 stretches of 10 frames, keeping them beside the output as blender/render.py does; `FREEZE` says when it hangs.
FAKE_FILM = """
import json, pathlib, sys, time
a = sys.argv
out = pathlib.Path(a[a.index("--out") + 1])
kept = pathlib.Path(str(out) + ".parts"); kept.mkdir(exist_ok=True)
say = lambda **e: print(json.dumps(e), flush=True)
runs = kept.parent / "runs"
runs.write_text((runs.read_text() if runs.exists() else "") + ("careful " if "--careful" in a else "plain "))
n = len(list(kept.iterdir()))
if n: say(type="kept", frames=n * 10, resumed=True)
for k in range(n, 3):
    say(type="stage", stage="rendering", progress=(k + 1) / 4, frame=k * 10 + 5)
    if FREEZE: time.sleep(60)
    (kept / str(k)).write_text(""); say(type="kept", frames=(k + 1) * 10)
out.write_text("whole")
[p.unlink() for p in kept.iterdir()]; kept.rmdir()
say(type="done", width=2, height=1, fps=30)
"""


@pytest.fixture
def film(api, monkeypatch):
    client, pid, tmp = api
    settings = client.get(f"/projects/{pid}").json()["settings"]
    client.put(f"/projects/{pid}/settings", json={**settings, "renderer": "blender"})
    for name, value in {"WATCH_S": 0.05, "STALLED_S": 0.2, "FROZEN_S": 1.0, "IDLE_SHARE": 0.2}.items():
        monkeypatch.setattr(render, name, value)

    def use(freeze):
        script = tmp / "fake_film.py"
        script.write_text(FAKE_FILM.replace("FREEZE", freeze))
        monkeypatch.setattr(render, "render_command", lambda props, out, *_: [sys.executable, str(script), "--props", str(props), "--out", str(out)])

    return client, pid, tmp / pid / "out", use


def test_a_frozen_film_is_restarted_and_carries_on(film):
    client, pid, out, use = film
    use('k == 1 and "--careful" not in a')
    client.post(f"/projects/{pid}/render")
    end, stalled = time.time() + 5, False
    while time.time() < end and not stalled:
        stalled = client.get(f"/projects/{pid}/render").json()["stalled"]
    final = _wait(client, pid)
    assert stalled and final["state"] == "done" and final["restarts"] == 1 and not final["stalled"]
    assert (out / "runs").read_text() == "plain careful " and (out / "video.mp4").read_text() == "whole"
    assert not (out.parent.parent / ".render_times.json").exists()  # it says nothing about this computer's speed


def test_a_film_that_keeps_freezing_gives_up_but_keeps_what_it_has(film, monkeypatch):
    client, pid, out, use = film
    monkeypatch.setattr(render, "RESTARTS", 1)
    use("k == 1")
    client.post(f"/projects/{pid}/render")
    final = _wait(client, pid)
    assert final["state"] == "error" and "froze" in final["error"] and final["kept"] == pytest.approx(10 / 30)
    use("False")
    client.post(f"/projects/{pid}/render")
    assert _wait(client, pid)["state"] == "done"


def test_a_busy_renderer_that_says_nothing_is_left_alone(film, monkeypatch):
    client, pid, out, use = film
    use("sum(range(10**8)) < 0")  # works for a while without a word
    monkeypatch.setattr(render, "_work_done", lambda _: time.monotonic())
    client.post(f"/projects/{pid}/render")
    final = _wait(client, pid, 40)
    assert final["state"] == "done" and final["restarts"] == 0


def test_cancelling_stops_the_renderer_and_keeps_the_last_video(film):
    client, pid, out, use = film
    assert client.post(f"/projects/{pid}/render/cancel").status_code == 404
    out.mkdir(exist_ok=True)
    (out / "video.mp4").write_text("the last one")
    use("k == 1")
    client.post(f"/projects/{pid}/render")
    end = time.time() + 5
    while time.time() < end and not client.get(f"/projects/{pid}/render").json()["kept"]:
        time.sleep(0.02)
    stopped = client.post(f"/projects/{pid}/render/cancel").json()
    assert stopped["state"] == "cancelled" and stopped["error"] is None and stopped["kept"] > 0
    assert render.JOBS[pid].proc.poll() is not None
    assert (out / "video.mp4").read_text() == "the last one" and not list(out.glob(".props-*"))
    assert client.post(f"/projects/{pid}/render/cancel").json()["state"] == "cancelled"  # twice does no harm
    use("False")
    client.post(f"/projects/{pid}/render")
    assert _wait(client, pid)["state"] == "done" and (out / "video.mp4").read_text() == "whole"


def test_the_renderers_helpers_are_stopped_with_it():
    import subprocess

    nested = f"import subprocess, sys, time; p = subprocess.Popen(['{sys.executable}', '-c', 'import time; time.sleep(60)']); print(p.pid, flush=True); time.sleep(60)"
    proc = subprocess.Popen([sys.executable, "-c", nested], stdout=subprocess.PIPE, text=True)
    child = int(proc.stdout.readline())
    assert render._work_done(proc.pid) is not None
    render._kill(proc)
    proc.wait()
    end = time.time() + 5
    while time.time() < end and any(p == child and "defunct" not in name for p, _, _, name in render._processes()):
        time.sleep(0.05)
    assert all(p != child or "defunct" in name for p, _, _, name in render._processes())
