"""How long a render will take: a rough amount of work per scene, corrected by how fast this computer has really been.

The work is counted in seconds on the computer the numbers below were measured on. Every finished render, and every
measurement of a few frames, records how many real seconds one of those took here; that ratio is what makes the estimate good.
"""

import json
import os
import platform
import statistics
import subprocess
import threading
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.models import AnalysisData, Project, QualityEstimate, RenderEstimate, Storyboard, TimeRange
from app.projects_store import write_atomic

HISTORY = ".render_times.json"
KEEP = 80
# Raise this when a change to the renderers makes old timings misleading; they are then ignored.
VERSION = 2

QUALITIES = ("fast", "standard", "film")
# Seconds for one 1080p frame: (whole video, short clip, which uses fewer samples).
FRAME_S = {
    ("film", "fast"): (0.8, 0.65),
    ("film", "standard"): (2.6, 1.4),
    ("film", "film"): (6.5, 4.2),
    ("drawn3d", "fast"): (0.5, 0.35),
    ("drawn3d", "standard"): (1.0, 0.5),
    ("drawn3d", "film"): (1.0, 0.5),  # the drawn world has no traced version
    ("remotion", None): (0.025, 0.025),
    ("slideshow", None): (0.025, 0.025),
}
DRAFT_FPS = 24
REFERENCE_CORES = 18  # the browser renderer shares its frames out over the cores
START_S = {"film": 8.0, "drawn3d": 15.0, "remotion": 7.0, "slideshow": 7.0}
BUILD_S = 3.0  # making one filmed scene before its first frame
FIXED = 0.3  # the part of a frame's time that doesn't depend on its size
PIXELS = 1920 * 1080
# How far off an estimate may be, by where the speed came from: the range runs from likely / (1 + x) to likely * (1 + x).
SPREAD = {"render": 0.15, "sample": 0.3, "clip": 0.35, "other_quality": 0.5, "none": 1.2}


@dataclass(frozen=True)
class Span:
    """Consecutive frames that cost about the same."""

    frames: int
    build: float
    each: float


def machine() -> str:
    """The computer, as shown to the user and used to tell its timings from another one's."""
    return _machine()


@lru_cache(maxsize=1)
def _machine() -> str:
    name = ""
    try:
        if platform.system() == "Darwin":
            name = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True, timeout=5).stdout.strip()
        elif platform.system() == "Linux":
            name = next((x.split(":", 1)[1].strip() for x in Path("/proc/cpuinfo").read_text().splitlines() if x.startswith("model name")), "")
    except (OSError, subprocess.SubprocessError):
        pass
    parts = [name or platform.processor() or platform.machine(), f"{os.cpu_count() or 1} cores"]
    try:
        parts.append(f"{round(os.sysconf('SC_PHYS_PAGES') * os.sysconf('SC_PAGE_SIZE') / 2**30)} GB memory")
    except (AttributeError, OSError, ValueError):
        pass  # Windows
    return ", ".join(parts)


def kind_of(renderer: str, realistic: bool) -> str:
    return ("film" if realistic else "drawn3d") if renderer == "blender" else renderer


def quality_of(kind: str, quality: str | None) -> str | None:
    return quality if kind in ("film", "drawn3d") else None


def frame_rate(kind: str, quality: str | None, fps: int) -> int:
    """Drafts run at the cinema's 24 frames a second: a fifth fewer to make than the project's usual 30."""
    return min(fps, DRAFT_FPS) if quality_of(kind, quality) == "fast" else fps


def work(kind: str, quality: str | None, project: Project, analysis: AnalysisData, board: Storyboard | None, clip: float | None = None, begin: float = 0.0) -> list[Span]:
    """The frames of the video (or of `clip` seconds of it from `begin`), scene by scene, with what each should cost."""
    s = project.settings
    each = FRAME_S[(kind, quality)][clip is not None]
    if quality is None:
        each *= REFERENCE_CORES / (os.cpu_count() or REFERENCE_CORES)
    short = 720 if s.resolution == "720p" else 1080
    pixels = short * short * (1.0 if s.aspect == "1:1" else 16 / 9)
    each *= FIXED + (1 - FIXED) * pixels / PIXELS
    fps = frame_rate(kind, quality, s.fps)
    total = max(1, round(analysis.duration * fps))
    lo = min(round(begin * fps), total - 1) if clip is not None else 0
    hi = min(total, lo + max(1, round(clip * fps))) if clip is not None else total
    if kind != "film" or not analysis.sections:
        return [Span(hi - lo, 0.0, each)]
    scenes = {x.section_ref: x for x in board.scenes} if board else {}
    starts = [0, *(min(total, round(x.start * fps)) for x in analysis.sections[1:]), total]
    spans = []
    for i, (a, b) in enumerate(zip(starts, starts[1:])):
        a, b = max(a, lo), min(b, hi)
        if b <= a:
            continue
        scene = scenes.get(i)
        behind = (scene.crowd if scene.crowd is not None else 1) if scene else 0
        people = max(0, len(scene.characters) - 1) if scene else 0
        spans.append(Span(b - a, BUILD_S, each * (1 + 0.04 * min(behind, 8) + 0.12 * people)))
    return spans


def seconds(spans: list[Span], upto: int | None = None) -> float:
    """The cost of the spans, or of their first `upto` frames."""
    left = upto if upto is not None else sum(s.frames for s in spans)
    out = 0.0
    for s in spans:
        if left <= 0:
            break
        out += s.build + min(left, s.frames) * s.each
        left -= s.frames
    return out


def cost_at(spans: list[Span], frame: int) -> float:
    """What one frame costs in the span holding this frame."""
    for s in spans:
        if frame < s.frames:
            return s.each
        frame -= s.frames
    return spans[-1].each


# ------------------------------------------------------------------ what this computer has shown

_lock = threading.Lock()


def _load(root: Path) -> list[dict]:
    try:
        data = json.loads((root / HISTORY).read_text())
    except (OSError, ValueError):
        return []
    good = lambda r: isinstance(r, dict) and isinstance(r.get("ratio"), (int, float)) and r["ratio"] > 0
    return [r for r in data if good(r)] if isinstance(data, list) else []


def record(root: Path, kind: str, quality: str | None, source: str, predicted: float, actual: float) -> None:
    """Keeps how long something really took against what it should have. Losing one is no reason to fail a render."""
    if predicted <= 0 or actual <= 0:
        return
    row = dict(at=round(time.time()), machine=machine(), version=VERSION, kind=kind, quality=quality, source=source, ratio=round(actual / predicted, 4))
    try:
        with _lock:
            write_atomic(root / HISTORY, json.dumps([*_load(root), row][-KEEP:], indent=1))
    except OSError:
        pass


def speed(root: Path, kind: str, quality: str | None, clip: bool = False) -> tuple[float, str]:
    """Real seconds per second of counted work, and where that comes from (a key of SPREAD)."""
    mine = [r for r in _load(root) if r.get("machine") == machine() and r.get("version") == VERSION and r.get("kind") == kind]
    same = [r for r in mine if r.get("quality") == quality]
    for source in ("clip", "render", "sample") if clip else ("render", "sample", "clip"):
        found = [r["ratio"] for r in same if r.get("source") == source][-3:]
        if found:
            return (statistics.median(found) if source == "render" else found[-1]), source
    if mine:
        return mine[-1]["ratio"], "other_quality"
    return 1.0, "none"


def _range(likely: float, basis: str) -> TimeRange:
    x = 1 + SPREAD[basis]
    return TimeRange(low=likely / x, likely=likely, high=likely * x)


def estimate(root: Path, kind: str, project: Project, analysis: AnalysisData, board: Storyboard | None, clip: float, begin: float = 0.0) -> RenderEstimate:
    rows = []
    for quality in QUALITIES if quality_of(kind, "fast") else (None,):
        ranges = []
        for length in (None, clip):
            ratio, basis = speed(root, kind, quality, length is not None)
            ranges.append(_range(ratio * (START_S[kind] + seconds(work(kind, quality, project, analysis, board, length, begin))), basis))
        rows.append(QualityEstimate(quality=quality, basis=speed(root, kind, quality)[1], video=ranges[0], clip=ranges[1]))
    return RenderEstimate(machine=machine(), qualities=rows)


# ------------------------------------------------------------------ while it runs


class Countdown:
    """The time left in a render, from its own speed so far; before there is enough of that, from the estimate."""

    TRUST = {"render": 0.08, "sample": 0.05, "clip": 0.04, "other_quality": 0.02, "none": 0.005}

    def __init__(self, spans: list[Span], ratio: float, basis: str, clock=time.monotonic) -> None:
        self.spans, self.ratio, self.clock = spans, ratio, clock
        self.total = seconds(spans)
        self.frames = sum(s.frames for s in spans)
        self.prior = self.TRUST[basis] * self.total  # how much finished work the estimate counts for
        self.began = clock()
        self.first: tuple[float, float] | None = None  # when the first frame was finished, and the work done by then
        self.last = (self.began, 0.0)
        self.kept = 0.0  # work an earlier, interrupted run had already finished

    def frame(self, n: int) -> None:
        now, done = self.clock(), seconds(self.spans, min(n, self.frames))
        self.last = (now, done)
        self.first = self.first or (now, done)

    def resume(self, frames: int) -> None:
        """Another run carries on after this many frames; the time spent stuck says nothing about its speed."""
        self.first, self.kept = None, seconds(self.spans, min(frames, self.frames))

    def elapsed(self) -> float:
        return self.clock() - self.began

    def left(self) -> float:
        """Getting ready isn't counted as speed: it can take minutes the first time and says nothing about the frames."""
        if self.first is None:
            return self.ratio * (self.total - self.kept)
        at, done = self.last
        ratio = (self.ratio * self.prior + at - self.first[0]) / (self.prior + done - self.first[1])
        # Between frames it runs on, but not for longer than a frame should take: a render that is stuck is not getting closer.
        n = int(self.frames * done / self.total) if self.total else 0
        return max(0.0, ratio * (self.total - done) - min(self.clock() - at, max(5.0, 2 * ratio * cost_at(self.spans, n))))
