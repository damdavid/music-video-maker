"""Runs a renderer (Remotion via video/render.mjs, which also draws the slideshow, or Blender via blender/render.py) as a background job and tracks its progress."""

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app import estimate, jobs, pictures
from app.models import AnalysisData, CastPicture, Character, Lyrics, Project, RealismStatus, RenderStatus, Storyboard, StylePlan

VIDEO_DIR = Path(__file__).resolve().parents[2] / "video"
BLENDER_DIR = Path(__file__).resolve().parents[2] / "blender"
MAC_BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"
# Headless Chrome fetches the audio from here, so it must be the backend's own address, not the Vite proxy's.
BACKEND_URL = os.environ.get("MUSIC_VIDEO_MAKER_BACKEND_URL", "http://127.0.0.1:8000")
ERROR_TAIL_LINES = 12
SAMPLE_BUDGET_S = 60  # stop starting new scenes after this; the first may take longer
SAMPLE_TIMEOUT_S = 1800


class RenderBusy(RuntimeError):
    pass


@dataclass
class RenderJob:
    project_id: str
    output: Path
    clip: bool
    state: str = "queued"
    progress: float = 0.0
    error: str | None = None
    width: int | None = None
    height: int | None = None
    fps: int | None = None
    begin: float = 0.0
    countdown: estimate.Countdown | None = None
    elapsed: float = 0.0

    @property
    def active(self) -> bool:
        return self.state not in ("done", "error")

    def status(self) -> RenderStatus:
        running = self.countdown if self.active else None
        return RenderStatus(
            state=self.state, progress=self.progress, clip=self.clip, start=self.begin, error=self.error, width=self.width, height=self.height, fps=self.fps,
            elapsed=running.elapsed() if running else self.elapsed, remaining=running.left() if running else None,
        )


JOBS: dict[str, RenderJob] = {}
jobs.register_busy_check(lambda: any(j.active for j in JOBS.values()))


def build_props(
    project: Project, analysis: AnalysisData, lyrics: Lyrics | None, plan: StylePlan | None, storyboard: Storyboard | None = None
) -> dict:
    return {
        "analysis": analysis.model_dump(),
        "lyrics": lyrics.model_dump() if lyrics and project.settings.lyric_video else None,
        "plan": plan.model_dump(by_alias=True) if plan else None,
        "meta": project.meta.model_dump(),
        "storyboard": storyboard.model_dump() if storyboard else None,
        "settings": project.settings.model_dump(),
        "audioSrc": f"{BACKEND_URL}/projects/{project.id}/audio",
    }


def picture_props(project: Project, folder: Path) -> dict:
    """Each picture by URL (Remotion's browser fetches it) and by file path (Blender reads it)."""

    def ref(name: str) -> dict:
        return {"src": f"{BACKEND_URL}/projects/{project.id}/pictures/{name}", "path": str(folder / pictures.FOLDER / name)}

    have = project.pictures
    return {"cover": ref(have.cover) if have.cover else None, "slides": [ref(n) for n in have.slides]}


def find_blender() -> str | None:
    return os.environ.get("MUSIC_VIDEO_MAKER_BLENDER") or shutil.which("blender") or (MAC_BLENDER if Path(MAC_BLENDER).exists() else None)


def render_command(props_path: Path, out: Path, seconds: float | None, renderer: str = "remotion", begin: float = 0.0) -> list[str]:
    if renderer == "blender":
        blender = find_blender()
        if not blender:
            raise RuntimeError("Blender was not found; install it (brew install --cask blender) or set MUSIC_VIDEO_MAKER_BLENDER")
        cmd = [blender, "-b", "--factory-startup", "--python", str(BLENDER_DIR / "render.py"), "--", "--props", str(props_path), "--out", str(out)]
    else:
        node = shutil.which("node")
        if not node:
            raise RuntimeError("node is not on PATH; it is required to render video")
        cmd = [node, str(VIDEO_DIR / "render.mjs"), "--props", str(props_path), "--out", str(out)]
    return cmd + ["--seconds", str(seconds), *(["--from", str(begin)] if begin else [])] if seconds else cmd


def _apply(job: RenderJob, event: dict) -> None:
    if event.get("type") == "stage":
        job.state = event["stage"]
        job.progress = max(job.progress, min(float(event["progress"]), 0.999))
        if job.countdown and "frame" in event:
            job.countdown.frame(int(event["frame"]))
    elif event.get("type") == "done":
        job.state, job.progress = "done", 1.0
        job.width, job.height, job.fps = event.get("width"), event.get("height"), event.get("fps")
    elif event.get("type") == "error":
        job.state, job.error = "error", event.get("message", "render failed")


def _run(job: RenderJob, props: dict, seconds: float | None, on_done: Callable[[float], None] | None = None) -> None:
    out_dir = job.output.parent
    props_path = out_dir / f".props-{job.output.stem}.json"
    log_path = out_dir / "render.log"
    proc: subprocess.Popen | None = None
    try:
        props_path.write_text(json.dumps(props))
        with log_path.open("w") as log:
            renderer = props.get("settings", {}).get("renderer", "remotion")
            proc = subprocess.Popen(
                render_command(props_path, job.output, seconds, renderer, job.begin),
                cwd=BLENDER_DIR if renderer == "blender" else VIDEO_DIR,
                stdout=subprocess.PIPE,
                stderr=log,
                text=True,
            )
            assert proc.stdout is not None
            for line in proc.stdout:
                try:
                    event = json.loads(line)
                    if isinstance(event, dict):
                        _apply(job, event)
                except (KeyError, TypeError, ValueError):
                    continue  # stray non-protocol output
            code = proc.wait()
        if job.state != "done" and job.error is None:
            tail = "\n".join(log_path.read_text().splitlines()[-ERROR_TAIL_LINES:])
            job.state, job.error = "error", f"renderer exited with code {code}" + (f": {tail}" if tail else "")
        elif job.state == "done" and not job.output.exists():
            job.state, job.error = "error", "renderer reported success but wrote no file"
        if job.countdown:
            job.elapsed = job.countdown.elapsed()
        if job.state == "done" and on_done:
            on_done(job.elapsed)
    except Exception as e:  # keep the job inspectable rather than dying silently in the thread
        job.state, job.error = "error", f"{type(e).__name__}: {e}"
    finally:
        if proc is not None and proc.poll() is None:
            proc.kill()
            proc.wait()
        props_path.unlink(missing_ok=True)


def start(project_id: str, out_dir: Path, props: dict, seconds: float | None, countdown: estimate.Countdown | None = None, on_done: Callable[[float], None] | None = None, begin: float = 0.0) -> RenderJob:
    """`seconds` renders only that much, from `begin`. `on_done` is told how many seconds a finished render took."""
    with jobs.lock:
        if jobs.any_active():
            raise RenderBusy("another job is in progress")  # renders and the analysis pipeline each saturate the CPU
        out_dir.mkdir(exist_ok=True)
        clip = seconds is not None
        job = RenderJob(project_id=project_id, output=out_dir / ("preview.mp4" if clip else "video.mp4"), clip=clip, begin=begin if clip else 0.0, countdown=countdown)
        job.output.unlink(missing_ok=True)
        JOBS[project_id] = job
    threading.Thread(target=_run, args=(job, props, seconds, on_done), daemon=True).start()
    return job


def latest(project_id: str) -> RenderJob | None:
    return JOBS.get(project_id)


def measure(job: jobs.ProcessJob, out_dir: Path, props: dict) -> list[dict]:
    """Times a few frames of the project's own scenes with the real renderer: its "sample" events, each with the frames and their seconds."""
    settings = props["settings"]
    out_dir.mkdir(exist_ok=True)
    props_path, log_path = out_dir / ".props-sample.json", out_dir / "sample.log"
    samples, error = [], None
    job.report("getting ready", 0.0)
    try:
        props_path.write_text(json.dumps(props))
        with log_path.open("w") as log:
            proc = subprocess.Popen(
                [*render_command(props_path, out_dir / ".sample.mp4", None, settings["renderer"]), "--sample", str(SAMPLE_BUDGET_S)],
                cwd=BLENDER_DIR if settings["renderer"] == "blender" else VIDEO_DIR, stdout=subprocess.PIPE, stderr=log, text=True,
            )
            watchdog = threading.Timer(SAMPLE_TIMEOUT_S, proc.kill)
            watchdog.start()
            try:
                assert proc.stdout is not None
                for line in proc.stdout:
                    for event in _events(line):
                        if event.get("type") == "sample":
                            samples.append(event)
                        elif event.get("type") == "stage":
                            job.report("timing frames", float(event["progress"]))
                        elif event.get("type") == "error":
                            error = event.get("message")
                proc.wait()
            finally:
                watchdog.cancel()
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        if not samples:
            raise RuntimeError(error or "no frames could be timed; see sample.log in the project's out folder")
        return samples
    finally:
        props_path.unlink(missing_ok=True)
        (out_dir / ".sample.mp4").unlink(missing_ok=True)




# ------------------------------------------------------------------ the realistic renderer's assets and single frames

PACK_KEY = ("", "realism")  # the download belongs to no project
STILL_TIMEOUT_S = 900  # the very first film-quality frame waits several minutes for the graphics programs to be compiled


def assets_dir() -> Path:
    return Path(os.environ.get("MUSIC_VIDEO_MAKER_ASSETS") or BLENDER_DIR / "assets")


def realism_status() -> RealismStatus:
    job = jobs.JOBS.get(PACK_KEY)
    status = RealismStatus(ready=(assets_dir() / "core.json").exists(), blender=find_blender() is not None)
    if job:
        status.downloading, status.stage, status.progress, status.error = job.active, job.stage, job.progress, job.error
    return status


def download_realism(job: jobs.ProcessJob) -> str | None:
    """Runs blender/fetch_assets.py, passing its progress on."""
    proc = subprocess.Popen([sys.executable, str(BLENDER_DIR / "fetch_assets.py")], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    error = None
    assert proc.stdout is not None
    for line in proc.stdout:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if "error" in event:
            error = event["error"]
        else:
            job.report(event["stage"], float(event["progress"]))
    if proc.wait() != 0 or error:
        raise RuntimeError(error or "the download stopped before it finished")
    return None


_still_lock = threading.Lock()


def still(out_dir: Path, props: dict, at: float, run: Callable = subprocess.run) -> bytes:
    """One finished frame of the realistic video as PNG. Takes a few seconds, so only one is made at a time, and none during a render."""
    if jobs.any_active() or not _still_lock.acquire(blocking=False):
        raise RenderBusy("another job is in progress")
    props_path, out = out_dir / ".props-still.json", out_dir / ".still.png"
    try:
        out_dir.mkdir(exist_ok=True)
        out.unlink(missing_ok=True)
        props_path.write_text(json.dumps(props))
        done = run([*render_command(props_path, out, None, "blender"), "--still", f"{at:.3f}"], cwd=BLENDER_DIR, capture_output=True, text=True, timeout=STILL_TIMEOUT_S)
        if not out.exists():
            raise RuntimeError(_why(done.stdout))
        return out.read_bytes()
    finally:
        props_path.unlink(missing_ok=True)
        out.unlink(missing_ok=True)
        _still_lock.release()


VIEWS = ("full", "face")


def _why(stdout: str) -> str:
    errors = [e["message"] for e in _events(stdout) if e.get("type") == "error"]
    return errors[0] if errors else "Blender made no picture"


def picture_cast(folder: Path, character: Character, run: Callable = subprocess.run) -> CastPicture:
    """Pictures of one cast member as a film shows them, kept with what they were made from. One at a time, and none during a render."""
    if not realism_status().ready:
        raise RuntimeError("the realistic people have not been downloaded yet; get them in Video settings")
    if jobs.any_active() or not _still_lock.acquire(blocking=False):
        raise RenderBusy("something else is being rendered; try again when it has finished")
    props_path, out = folder / f".props-{character.id}.json", folder / f".{character.id}.png"
    made = {v: folder / f".{character.id}-{v}.png" for v in VIEWS}
    try:
        folder.mkdir(parents=True, exist_ok=True)
        for p in made.values():
            p.unlink(missing_ok=True)
        props_path.write_text(json.dumps({"character": character.model_dump(mode="json")}))
        done = run([*render_command(props_path, out, None, "blender"), "--portrait", "1"], cwd=BLENDER_DIR, capture_output=True, text=True, timeout=STILL_TIMEOUT_S)
        if not all(p.exists() for p in made.values()):
            raise RuntimeError(_why(done.stdout))
        picture = CastPicture(character=character, made=time.time_ns() // 1_000_000)
        for v, p in made.items():
            p.replace(folder / f"{character.id}-{v}.png")
        (folder / f"{character.id}.json").write_text(picture.model_dump_json())
        return picture
    finally:
        for p in (props_path, *made.values()):
            p.unlink(missing_ok=True)
        _still_lock.release()


def cast_pictures(folder: Path) -> list[CastPicture]:
    """The pictures made so far. One that can't be read (from another version of the app) counts as not made."""
    out = []
    for p in sorted(folder.glob("[!.]*.json")):
        try:
            out.append(CastPicture.model_validate_json(p.read_text()))
        except ValueError:
            continue
    return out


def _events(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            out.append(event)
    return out
