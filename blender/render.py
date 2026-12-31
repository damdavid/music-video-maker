"""Renders the project to MP4 with Blender and reports progress as JSON lines on stdout, like video/render.mjs.

Run: blender -b --factory-startup --python blender/render.py -- --props props.json --out video.mp4 [--seconds N [--from T]] [--still T] [--sample SECONDS] [--portrait 1]

With the realism pack installed (blender/fetch_assets.py) each section is built and rendered on its own and the pieces are
joined; without it, or with MVM_STYLE=drawn, the simpler drawn world of mvm/scene.py is rendered in one go.
Both are filmed in short stretches kept beside --out until the video is whole, so a render that was interrupted carries on from
the last finished one when it is started again with nothing changed.
--sample makes no video: for about that many seconds it times frames of the project's own scenes, for backend/app/estimate.py.
--portrait makes pictures of one cast member (props is {"character": ...}), named after --out: out.png gives out-full.png and out-face.png.
"""

import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mvm import assets, filmplan  # noqa: E402
from mvm import scene as scene_builder  # noqa: E402

BUILD_SHARE = 0.15  # of the progress bar; frames take the rest
ENCODE_SHARE = 0.03
# Samples per pixel (preview clips and stills, full video) and whether light is traced for real.
QUALITY = {"fast": (8, 12, False), "standard": (24, 64, False), "film": (32, 64, True)}

STRETCH = 60  # frames filmed in one go: what an interrupted render can lose
PARENT = os.getppid()


def emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def arg(name: str):
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return argv[argv.index(f"--{name}") + 1] if f"--{name}" in argv else None


def _gpu() -> bool:
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("METAL", "OPTIX", "CUDA", "HIP", "ONEAPI"):
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue
        prefs.refresh_devices()
        found = [d for d in prefs.devices if d.type == kind]
        if found:
            for d in prefs.devices:
                d.use = d.type == kind
            return True
    return False


def setup_render(scene, preview: bool, quality: str = "standard") -> None:
    draft, full, traced = QUALITY.get(quality, QUALITY["standard"])
    # MVM_SAMPLES overrides the quality: fewer samples render faster and look noisier.
    samples = int(os.environ.get("MVM_SAMPLES", draft if preview else full))
    for o in scene.objects:
        kind = o.get("mvm_hair")
        if kind == "hair":
            o.hide_render, o.visible_shadow = quality == "fast", traced
        elif kind == "hairdraft":
            o.hide_render, o.visible_shadow = quality != "fast", False
        elif kind == "hairshade":
            o.hide_render, o.visible_camera = traced, False
    # Rounding everyone's skin and clothes off again for every frame takes longer than drawing them, so drafts leave it out.
    scene.render.use_simplify, scene.render.simplify_subdivision_render = quality == "fast", 0
    if traced:
        scene.render.engine = "CYCLES"
        c = scene.cycles
        c.device = "GPU" if _gpu() else "CPU"
        c.samples, c.use_adaptive_sampling, c.adaptive_threshold = samples, True, 0.03
        c.use_denoising = True
        c.max_bounces, c.diffuse_bounces, c.glossy_bounces, c.transparent_max_bounces = 5, 2, 2, 12
        c.sample_clamp_indirect = 4.0
        scene.render.use_persistent_data = True
    else:
        scene.render.engine = "BLENDER_EEVEE"
        scene.eevee.taa_render_samples = samples
        scene.eevee.use_raytracing = True
        scene.eevee.shadow_pool_size = "1024"  # many lights and trees overflow the default
    scene.render.use_motion_blur = os.environ.get("MVM_MOTION_BLUR", "1") != "0"
    scene.render.motion_blur_shutter = 0.4
    # The shutter opens on the frame, so the first frame after a cut never catches the shot before it.
    scene.render.motion_blur_position = "START"
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast" if "AgX - Medium High Contrast" in [e.identifier for e in scene.view_settings.bl_rna.properties["look"].enum_items] else "None"


def write_still(scene, frame: int, out: str) -> None:
    scene.frame_set(frame)
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out
    bpy.ops.render.render(write_still=True)


def write_video(scene, out: str, on_frame) -> None:
    scene.render.image_settings.media_type = "VIDEO"  # Blender 5 offers FFMPEG only once the output is video
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.ffmpeg.constant_rate_factor = "HIGH"
    scene.render.ffmpeg.audio_codec = "NONE"
    scene.render.filepath = out
    bpy.app.handlers.render_post.clear()

    def shot(s, *_):
        if os.getppid() != PARENT:  # nobody is waiting for this any more, and whoever starts it again must not find it still filming
            os._exit(1)
        on_frame(s.frame_current)

    bpy.app.handlers.render_post.append(shot)
    bpy.ops.render.render(animation=True)
    bpy.app.handlers.render_post.clear()


def time_frames(scene, frames: list[int], section: int, build: float, qualities, traced=lambda: None) -> None:
    """How long these frames take at each quality. The first is made twice and counted once: it also loads the scene into the renderer."""
    for quality in qualities:
        setup_render(scene, False, quality)
        if QUALITY[quality][2]:
            traced()  # what a film does before it films a scene
        took = []
        for f in [frames[0], *frames]:
            start = time.monotonic()
            scene.frame_set(f)
            bpy.ops.render.render()
            took.append(time.monotonic() - start)
        emit({"type": "sample", "section": section, "quality": quality, "build": round(build, 3), "frames": frames, "seconds": [round(x, 3) for x in took[1:]]})


def sample(props: dict, budget: float, drawn: bool) -> None:
    began = time.monotonic()
    if drawn:
        n, _ = scene_builder.build(props, None, lambda *_: None)
        time_frames(bpy.context.scene, [int(n * x) for x in (0.2, 0.4, 0.6, 0.8)], 0, time.monotonic() - began, ("fast", "standard"))
        return
    from mvm.film import Film

    assets.fetch_extras()
    film = Film(props, None)
    # Film is timed only when it is chosen, and then in one scene: the first frame of a scene unlike any before it can wait minutes
    # for the graphics programs to be compiled (the frame time_frames doesn't count).
    qualities = [q for q in QUALITY if q != "film" or (props.get("settings") or {}).get("quality") == "film"]
    order = sample_order(len(film.parts))[: 1 if "film" in qualities else None]
    for n, k in enumerate(order):
        i, a, b = film.parts[k]
        assets.place(filmplan.pick_location(film.scene_for(i), film.seed + 101 * i)["id"])  # a download is not render time
        start = time.monotonic()
        film.build(k)
        frames = [int(a + (b - a) * x) for x in (0.3, 0.75)]
        with tempfile.TemporaryDirectory() as folder:
            time_frames(film.scene, frames, i, time.monotonic() - start, qualities, lambda: film.grade.words_first(folder, frames[0], frames[1] + 1, max(1, frames[1] - frames[0])))
        spent = time.monotonic() - began
        emit({"type": "stage", "stage": "rendering", "progress": min(0.99, max(spent / budget, (n + 1) / len(order)))})
        if spent * (n + 2) / (n + 1) > budget:  # no time for another
            return


def sample_order(n: int) -> list[int]:
    """Sections spread over the song, each next one far from those before it."""
    left, order = set(range(n)), []
    while left:
        k = n // 2 if not order else max(sorted(left), key=lambda x: min(abs(x - y) for y in order))
        left.discard(k)
        order.append(k)
    return order


def finish(silent: str, out: str, audio: str | None, seconds: float, start: float = 0.0) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if audio and ffmpeg and os.path.exists(audio):
        cmd = [ffmpeg, "-y", "-v", "error", "-i", silent, "-ss", f"{start:.3f}", "-i", audio, "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", f"{seconds:.3f}", out]
        subprocess.run(cmd, check=True)
        os.remove(silent)
    else:
        os.replace(silent, out)


def window(n_frames: int, fps: int, seconds: float | None, start: float) -> tuple[int, int]:
    """The first frame to render and the one after the last."""
    if seconds is None:
        return 0, n_frames
    lo = min(int(round(start * fps)), n_frames - 1)
    return lo, min(n_frames, lo + max(1, int(round(seconds * fps))))


def split(a: int, b: int, joinable: bool) -> list[tuple[int, int]]:
    return [(n, min(b, n + STRETCH)) for n in range(a, b, STRETCH)] if joinable else [(a, b)]


class Kept:
    """The finished stretches of a video, in a folder beside it. They are used again only for exactly the same video."""

    def __init__(self, out: str, what: list) -> None:
        self.folder = out + ".parts"
        self.done = 0
        h = hashlib.sha256(json.dumps([what, bpy.app.version_string, {k: v for k, v in os.environ.items() if k.startswith("MVM_")}], sort_keys=True).encode())
        here = os.path.dirname(os.path.abspath(__file__))
        for path in sorted(glob.glob(os.path.join(here, "**", "*.py"), recursive=True)):
            with open(path, "rb") as f:
                h.update(f.read())
        stamp = os.path.join(self.folder, "key")
        try:
            with open(stamp) as f:
                same = f.read() == h.hexdigest()
        except OSError:
            same = False
        if not same:
            self.clear()
            os.makedirs(self.folder)
            with open(stamp, "w") as f:
                f.write(h.hexdigest())

    def path(self, a: int) -> str:
        return os.path.join(self.folder, f"{a:07d}.mp4")

    def words(self) -> str:
        """An empty folder for the words of the scene being filmed."""
        folder = os.path.join(self.folder, "words")
        shutil.rmtree(folder, ignore_errors=True)
        os.makedirs(folder)
        return folder

    def count(self, stretches: list[tuple[int, int, int]]) -> None:
        self.starts = [a for _, a, _ in stretches]
        self.done = sum(b - a for _, a, b in stretches if os.path.exists(self.path(a)))
        if self.done:
            emit({"type": "kept", "frames": self.done, "resumed": True})

    def shoot(self, scene, a: int, b: int, on_frame) -> None:
        scene.frame_start, scene.frame_end = a, b - 1
        unfinished = os.path.join(self.folder, "unfinished.mp4")
        write_video(scene, unfinished, on_frame)
        os.replace(unfinished, self.path(a))
        self.done += b - a
        emit({"type": "kept", "frames": self.done})

    def join(self, silent: str, ffmpeg: str | None) -> None:
        if len(self.starts) == 1:
            os.replace(self.path(self.starts[0]), silent)
            return
        listing = os.path.join(self.folder, "list.txt")
        with open(listing, "w") as f:
            f.writelines("file '" + os.path.abspath(self.path(a)).replace("'", "'\\''") + "'\n" for a in self.starts)
        subprocess.run([ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", listing, "-c", "copy", silent], check=True)

    def clear(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)


def render_film(props: dict, out: str, seconds: float | None, still: float | None, start: float = 0.0) -> tuple[int, int, int]:
    from mvm.film import Film

    assets.fetch_extras()
    film = Film(props, None)
    quality = (props.get("settings") or {}).get("quality") or "standard"
    if still is not None:
        frame = min(int(still * film.fps), film.n_frames - 1)
        part = next(k for k, (_, a, b) in enumerate(film.parts) if a <= frame < b)
        film.build(part, only=frame)
        setup_render(film.scene, True, quality)
        write_still(film.scene, frame, out)
        return (*film.size, film.fps)
    ffmpeg = shutil.which("ffmpeg")
    # A clip builds its scenes whole and films only a stretch of them, so it shows exactly what the finished video will.
    lo, hi = window(film.n_frames, film.fps, seconds, start)
    parts = [(k, max(a, lo), min(b, hi)) for k, (_, a, b) in enumerate(film.parts) if a < hi and b > lo]
    known = {filmplan.pick_location(film.scene_for(i), film.seed + 101 * i)["id"] for i in (film.parts[k][0] for k, _, _ in parts)}
    if len(parts) > 1 and not ffmpeg:
        raise RuntimeError("ffmpeg is needed to join the scenes of the video; install it (brew install ffmpeg)")
    for n, place in enumerate(sorted(known)):  # fetched up front, so a missing connection fails before hours of rendering
        emit({"type": "stage", "stage": "bundling", "progress": 0.02 * n / len(known)})
        assets.place(place)
    stretches = [(k, *s) for k, a, b in parts for s in split(a, b, bool(ffmpeg))]
    kept = Kept(out, [props, lo, hi, seconds is not None])
    kept.count(stretches)
    ready = None  # the scene that is built
    for k, a, b in stretches:
        if os.path.exists(kept.path(a)):
            continue
        at = lambda n: 0.02 + (0.98 - ENCODE_SHARE) * (n - lo) / (hi - lo)
        if ready != k:
            film.build(k, lambda p, a=a, first=ready is None: emit({"type": "stage", "stage": "bundling" if first else "rendering", "progress": at(a)}))
            setup_render(film.scene, seconds is not None, quality)
            ready = k
            if QUALITY.get(quality, QUALITY["standard"])[2]:
                film.grade.words_first(kept.words(), a, max(end for part, _, end in stretches if part == k))
        kept.shoot(film.scene, a, b, lambda f: emit({"type": "stage", "stage": "rendering", "progress": at(f + 1), "frame": f + 1 - lo}))
    emit({"type": "stage", "stage": "encoding", "progress": 1 - ENCODE_SHARE})
    silent = out + ".silent.mp4"
    kept.join(silent, ffmpeg)
    finish(silent, out, props.get("audioPath"), (hi - lo) / film.fps, lo / film.fps)
    kept.clear()
    return (*film.size, film.fps)


def render_drawn(props: dict, out: str, seconds: float | None, still: float | None, start: float = 0.0) -> tuple[int, int, int]:
    n_frames, fps = scene_builder.build(
        props, (still + 0.2) if still is not None else start + seconds if seconds is not None else None,
        lambda stage, p: emit({"type": "stage", "stage": "bundling", "progress": p * BUILD_SHARE}),
    )
    scene = bpy.context.scene
    quality = (props.get("settings") or {}).get("quality") or "standard"
    setup_render(scene, seconds is not None or still is not None, "standard" if quality == "film" else quality)
    size = (scene.render.resolution_x, scene.render.resolution_y, fps)
    if still is not None:
        write_still(scene, int(still * fps), out)
        return size
    silent = out + ".silent.mp4"
    lo, hi = window(n_frames, fps, seconds, start)
    ffmpeg = shutil.which("ffmpeg")
    stretches = [(0, *s) for s in split(lo, hi, bool(ffmpeg))]
    kept = Kept(out, [props, lo, hi, seconds is not None])
    kept.count(stretches)
    for _, a, b in stretches:
        if not os.path.exists(kept.path(a)):
            kept.shoot(scene, a, b, lambda f: emit({"type": "stage", "stage": "rendering", "progress": BUILD_SHARE + (1 - BUILD_SHARE - ENCODE_SHARE) * (f + 1 - lo) / (hi - lo), "frame": f + 1 - lo}))
    emit({"type": "stage", "stage": "encoding", "progress": 1 - ENCODE_SHARE})
    kept.join(silent, ffmpeg)
    finish(silent, out, props.get("audioPath"), (hi - lo) / fps, lo / fps)
    kept.clear()
    return size


def portrait(props: dict, out: str) -> None:
    if not assets.ready():
        raise RuntimeError("the realistic people have not been downloaded yet")
    from mvm import portrait as studio

    assets.fetch_extras()
    scene, who = studio.build(props["character"])
    setup_render(scene, False, "standard")  # film quality can spend minutes compiling before its first picture
    scene.render.use_motion_blur = False
    stem, ext = os.path.splitext(out)
    for view in studio.SIZES:
        studio.aim(scene, who, view)
        write_still(scene, studio.FRAME, f"{stem}-{view}{ext}")


def main() -> None:
    props_path, out = arg("props"), arg("out")
    seconds = float(arg("seconds")) if arg("seconds") else None
    still = float(arg("still")) if arg("still") else None
    if not props_path or not out:
        raise SystemExit("--props and --out are required")
    with open(props_path) as f:
        props = json.load(f)
    emit({"type": "stage", "stage": "bundling", "progress": 0})
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    if arg("portrait"):
        portrait(props, out)
        emit({"type": "done"})
        return
    drawn = os.environ.get("MVM_STYLE") == "drawn" or not assets.ready()
    if arg("sample"):
        sample(props, float(arg("sample")), drawn)
        emit({"type": "done"})
        return
    width, height, fps = (render_drawn if drawn else render_film)(props, out, seconds, still, float(arg("from") or 0))
    emit({"type": "done", "out": out, "width": width, "height": height, "fps": fps})


try:
    main()
except SystemExit:
    raise
except Exception as e:  # reported on the same channel the backend reads
    import traceback

    traceback.print_exc()
    emit({"type": "error", "message": f"{type(e).__name__}: {e}"})
    sys.exit(1)
