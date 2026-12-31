"""The realism pack: people, motion, places and materials the 3D renderer is built from, downloaded once into blender/assets.

- People: MakeHuman base mesh, shape targets, clothes, hair and skins (CC0).
- Motion: CMU Graphics Lab Motion Capture Database, BVH conversion by B. Hahne (free for any use).
- Places, textures and models: Poly Haven (CC0); each place is fetched the first time a storyboard uses it.
"""

import concurrent.futures
import hashlib
import json
import os
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from . import clips, faces

ROOT = Path(os.environ.get("MUSIC_VIDEO_MAKER_ASSETS") or Path(__file__).resolve().parents[1] / "assets")
MPFB = ROOT / "body"
PEOPLE = ROOT / "people"
MOTION = ROOT / "motion"
PLACES = ROOT / "places"
TEXTURES = ROOT / "textures"
MODELS = ROOT / "models"
# Bump when the core pack's contents change; a pack with another version is completed again.
VERSION = "1"
READY = ROOT / "core.json"

MPFB_URL = "https://raw.githubusercontent.com/makehumancommunity/mpfb2/33c2ef9af463d4e3c245026dfb5e27902584102c/src/mpfb/data/"
CMU_URL = "https://raw.githubusercontent.com/una-dinosauria/cmu-mocap/09a07f54f3bbb58797325f009282d0b2048a2871/data/"
PEOPLE_ZIP = "https://files.makehumancommunity.org/asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip"
PEOPLE_MD5 = "e7fb9e4760aae50c910045c74e7fce66"
HAVEN = "https://api.polyhaven.com/files/"
AGENT = {"User-Agent": "music-video-maker/1.0"}  # generic on purpose: nothing about the user goes out

AGES = ("young", "middle", "old")
_macro = [f"macrodetails/{race}-{g}-{age}" for race in ("caucasian", "african", "asian") for g in ("male", "female") for age in ("young", "old")]
_macro += [f"macrodetails/universal-{g}-{age}-{m}muscle-{w}weight" for g in ("male", "female") for age in ("young", "old") for m, w in (("average", "average"), ("max", "average"), ("average", "min"), ("average", "max"))]
FACE_SHAPES = (
    "chin/chin-width", "chin/chin-prominent", "chin/chin-height", "nose/nose-scale-horiz", "nose/nose-scale-vert", "nose/nose-hump", "nose/nose-point-width",
    "mouth/mouth-scale-horiz", "mouth/mouth-lowerlip-volume", "mouth/mouth-upperlip-volume", "head/head-fat", "forehead/forehead-temple",
)
_face = [f"{s}-{d}" for s in FACE_SHAPES for d in ("decr", "incr")]
UNITS = (
    "eye-left-closure", "eye-right-closure", "eye-left-opened-up", "eye-right-opened-up", "eye-left-slit", "eye-right-slit",
    "eyebrows-left-down", "eyebrows-right-down", "eyebrows-left-inner-up", "eyebrows-right-inner-up", "eyebrows-left-up", "eyebrows-right-up",
    "mouth-open", "mouth-corner-puller", "mouth-depression", "mouth-elevation", "mouth-pursing", "mouth-retraction", "mouth-compression", "mouth-part-later",
    # Added after the first packs were installed (see EXTRA).
    "mouth-protusion", "mouth-eversion", "mouth-parling", "mouth-upward-retraction", "mouth-depression-retraction",
    "nose-left-elevation", "nose-right-elevation", "nose-left-dilatation", "nose-right-dilatation", "eyebrows-left-extern-up", "eyebrows-right-extern-up", "neck-platysma",
)
# Shapes the skin and the face are painted by, and creases.
REGIONS = ("mouth/mouth-laugh-lines-in", "cheek/l-cheek-volume-incr", "cheek/r-cheek-volume-incr")
TARGETS = list(dict.fromkeys([*_macro, *_face, *faces.TARGETS, *REGIONS, *(f"expression/units/caucasian/{u}" for u in UNITS)]))
# Parts of the people pack that are used (the rest of the zip is not unpacked).
KEEP = ("clothes/", "hair/", "skins/young", "skins/middleage", "skins/old", "eyes/", "eyebrows/eyebrow00", "eyebrows/eyebrow01", "eyelashes/eyelashes01", "eyelashes/eyelashes02", "teeth/teeth_base")


class FetchError(RuntimeError):
    pass


def ready() -> bool:
    try:
        return json.loads(READY.read_text()).get("version") == VERSION
    except (OSError, ValueError):
        return False


def _get(url: str, dest: Path, md5: str | None = None, progress=None) -> Path:
    """Downloads to a temporary name first, so an interrupted download never looks finished."""
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=".part-")
    digest = hashlib.md5()
    try:
        with os.fdopen(fd, "wb") as out, urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=60) as r:
            total, done = int(r.headers.get("Content-Length") or 0), 0
            while chunk := r.read(1 << 18):
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if progress and total:
                    progress(done / total)
        if md5 and digest.hexdigest() != md5:
            raise FetchError(f"{dest.name} arrived damaged; try again")
        os.replace(tmp, dest)
    except OSError as e:
        raise FetchError(f"Couldn't download {dest.name}: {e}") from e
    finally:
        Path(tmp).unlink(missing_ok=True)
    return dest


def _all(jobs, progress=None) -> None:
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        futures = [pool.submit(_get, *j) for j in jobs]
        for n, f in enumerate(concurrent.futures.as_completed(futures)):
            f.result()
            if progress:
                progress((n + 1) / len(futures))


def _target_jobs(names) -> list[tuple[str, Path]]:
    return [(f"{MPFB_URL}targets/{t}.target.gz", MPFB / "targets" / f"{t}.target.gz") for t in names]


def fetch_extras() -> None:
    """The small files added since a pack was installed; nothing to do when they are there. Without a connection the people are
    built without them (see human._target), which is better than no video."""
    missing = [j for j in _target_jobs(TARGETS) if not j[1].exists()]
    if missing:
        try:
            _all(missing)
        except FetchError as e:
            print(f"Rendering without some facial detail: {e}", file=sys.stderr)


def fetch_core(progress=lambda stage, p: None) -> None:
    """People and motion. Safe to run again: what is already there is kept."""
    if ready():
        return
    jobs = [(MPFB_URL + "3dobjs/base.obj", MPFB / "base.obj"), (MPFB_URL + "rigs/standard/rig.cmu_mb.json", MPFB / "rig.json"), (MPFB_URL + "rigs/standard/weights.cmu_mb.json", MPFB / "weights.json")]
    jobs += _target_jobs(TARGETS)
    _all(jobs, lambda p: progress("Downloading anatomy", 0.1 * p))
    from . import mocap  # numpy only when there is motion to read

    takes = sorted({c[0] for c in clips.CLIPS.values()})
    raw = ROOT / "tmp"
    _all([(f"{CMU_URL}{int(t.split('_')[0]):03d}/{t}.bvh", raw / f"{t}.bvh") for t in takes], lambda p: progress("Downloading motion capture", 0.1 + 0.15 * p))
    MOTION.mkdir(parents=True, exist_ok=True)
    parsed = {t: mocap.parse_bvh((raw / f"{t}.bvh").read_text()) for t in takes}
    for name, (take, a, b, _) in clips.CLIPS.items():
        mocap.save(MOTION / f"{name}.npz", parsed[take].cut(int(a * mocap.FPS), int(b * mocap.FPS) + 1))
    packed = _get(PEOPLE_ZIP, raw / "people.zip", PEOPLE_MD5, lambda p: progress("Downloading people, clothes and hair", 0.25 + 0.7 * p))
    progress("Unpacking", 0.96)
    with zipfile.ZipFile(packed) as z:
        z.extractall(PEOPLE, [m for m in z.namelist() if m.startswith(KEEP) and not m.endswith((".thumb", "/"))])
    shutil.rmtree(raw)
    READY.write_text(json.dumps({"version": VERSION}))
    progress("Ready", 1.0)


def _haven(asset: str) -> dict:
    try:
        with urllib.request.urlopen(urllib.request.Request(HAVEN + asset, headers=AGENT), timeout=30) as r:
            return json.load(r)
    except (OSError, ValueError) as e:
        raise FetchError(f"Couldn't look up {asset}: {e}") from e


def place(asset: str, fetch: bool = True) -> Path:
    """The 360-degree photograph of a place."""
    dest = PLACES / f"{asset}.hdr"
    if not dest.exists() and fetch:
        f = _haven(asset)["hdri"]["4k"]["hdr"]
        _get(f["url"], dest, f["md5"])
    return dest


def texture(asset: str) -> dict[str, Path]:
    """Colour, normal and roughness photographs of a surface, about two metres across."""
    out = {k: TEXTURES / asset / f"{k}.jpg" for k in ("color", "normal", "rough")}
    if not all(p.exists() for p in out.values()):
        files = _haven(asset)
        _all([(files[key]["2k"]["jpg"]["url"], out[k], files[key]["2k"]["jpg"]["md5"]) for k, key in (("color", "Diffuse"), ("normal", "nor_gl"), ("rough", "Rough"))])
    return out


def model(asset: str) -> Path:
    """A scanned or modelled object as glTF."""
    dest = MODELS / asset / f"{asset}.gltf"
    if not dest.exists():
        f = _haven(asset)["gltf"]["1k"]["gltf"]
        # The parts first and the file that names them last, so a half-fetched model is never used.
        _all([(part["url"], dest.parent / name, part["md5"]) for name, part in f["include"].items() if ".." not in name and not name.startswith("/")])
        _get(f["url"], dest, f["md5"])
    return dest
