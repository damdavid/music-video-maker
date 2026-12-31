import os
import re
import shutil
import subprocess
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Literal, TypeVar
from urllib.parse import urlparse

import anthropic
from fastapi import Body, Depends, FastAPI, Form, Header, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from pydantic import BaseModel
from starlette.background import BackgroundTask
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from app import estimate, illustrate, jobs, lrc, pictures, pipeline, portrait, projects_store, render
from app import lyrics_repair, sections as section_edits
from app.models import AnalysisData, CastPicture, Character, Lyrics, Meta, Pictures, ProcessStatus, Project, ProjectSummary, RealismStatus, RenderEstimate, RenderStatus, Scene, SceneRedo, SectionEdit, SectionsApplied, Settings, Storyboard, StylePlan, StyleSection
from app.projects_store import write_atomic
from app.storyboard import generate_storyboard, regenerate_scene
from app.style_plan import StyleError, generate_plan, regenerate_section

PROJECTS_DIR = Path(__file__).resolve().parents[2] / "projects"
# Loopback names only, so a DNS-rebinding page can't reach the API under its own hostname.
ALLOWED_HOSTS = sorted({"localhost", "127.0.0.1", "[::1]", urlparse(render.BACKEND_URL).hostname or "127.0.0.1"})
CLIENT_HEADER = "x-mvm-client"
MUTATING = {"POST", "PUT", "PATCH", "DELETE"}

M = TypeVar("M", bound=BaseModel)


def claude_client(x_anthropic_key: str = Header("")) -> anthropic.Anthropic:
    """Each user brings their own API key; an explicit key also stops the SDK from falling back to the machine's credentials."""
    key = x_anthropic_key.strip()
    if not key:
        raise HTTPException(401, "add your Anthropic API key (Add Claude API key, at the top of the window) to use Claude")
    return anthropic.Anthropic(api_key=key)


@contextmanager
def claude_errors(what: str) -> Iterator[None]:
    try:
        yield
    except anthropic.AuthenticationError as e:
        raise HTTPException(401, "Anthropic rejected your API key; check it in Video settings, under Claude") from e
    except (StyleError, anthropic.AnthropicError) as e:
        raise HTTPException(502, f"{what} failed: {e}") from e


class RequireClientHeader:
    """Mutations must carry X-MVM-Client: web; a custom header forces a CORS preflight, so other sites can't post forms here."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] in MUTATING and Headers(scope=scope).get(CLIENT_HEADER) != "web":
            await JSONResponse({"detail": "missing X-MVM-Client: web header"}, status_code=403)(scope, receive, send)
            return
        await self.app(scope, receive, send)


app = FastAPI(title="music-video-maker")
app.add_middleware(RequireClientHeader)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)


def _dir(project_id: str) -> Path:
    # Ids are server-generated hex; reject anything else so a request can't name an arbitrary path.
    if not project_id.isalnum():
        raise HTTPException(404)
    d = projects_store.resolve(PROJECTS_DIR, project_id)
    if not d.is_dir():
        raise HTTPException(404)
    return d


def _load(project_id: str) -> Project:
    return Project.model_validate_json((_dir(project_id) / "project.json").read_text())


def _save(project: Project) -> None:
    write_atomic(_dir(project.id) / "project.json", project.model_dump_json(indent=2))


_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


@contextmanager
def _editing(project_id: str) -> Iterator[Project]:
    """Loads, yields and saves project.json; edits to different fields arrive concurrently and must not drop each other."""
    with _locks_guard:
        lock = _locks.setdefault(project_id, threading.Lock())
    with lock:
        project = _load(project_id)
        yield project
        _save(project)


def _read(project_id: str, name: str, model: type[M]) -> M | None:
    path = _dir(project_id) / name
    return model.model_validate_json(path.read_text()) if path.exists() else None


def _write(project_id: str, name: str, data: BaseModel, by_alias: bool = False) -> None:
    write_atomic(_dir(project_id) / name, data.model_dump_json(by_alias=by_alias))


def _folder(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute() or not p.is_dir():
        raise HTTPException(422, f"not a folder: {path}")
    return p.resolve()


def _create_in(parent: Path, project: Project, name: str) -> Path:
    d = projects_store.project_folder(parent, name, project.id)
    if d.exists():
        raise HTTPException(409, f"{d} already exists")
    return d


@app.post("/projects")
async def create_project(audio: UploadFile, lyrics_text: str = Form(""), location: str = Form("")) -> Project:
    project = Project(id=projects_store.new_id(), lyrics_text=lyrics_text)
    if location.strip():
        d = _create_in(_folder(location), project, Path(audio.filename or "").stem)
    else:
        d = PROJECTS_DIR / project.id
    d.mkdir(parents=True)
    projects_store.register(PROJECTS_DIR, project.id, d)
    write_atomic(d / "audio.mp3", await audio.read())
    _save(project)
    return project


@app.get("/projects")
def list_projects() -> list[ProjectSummary]:
    """Newest first. Folders without a readable project.json are skipped; registered folders that went missing are flagged."""
    out = []
    for project_id in projects_store.known_ids(PROJECTS_DIR):
        d = projects_store.resolve(PROJECTS_DIR, project_id)
        meta_file = d / "project.json"
        if not d.is_dir():
            out.append(ProjectSummary(id=project_id, title=d.name, artist="", modified=0, has_analysis=False, has_lyrics=False, has_plan=False, has_video=False, path=str(d), missing=True))
            continue
        try:
            project = Project.model_validate_json(meta_file.read_text())
        except (OSError, ValueError):
            continue
        out.append(
            ProjectSummary(
                id=project_id,
                title=project.meta.title,
                artist=project.meta.artist,
                modified=max(f.stat().st_mtime for f in d.iterdir() if f.is_file() and not f.name.startswith(".")),
                has_analysis=(d / "analysis.json").exists(),
                has_lyrics=(d / "lyrics.json").exists(),
                has_plan=(d / "style_plan.json").exists(),
                has_video=(d / "out" / "video.mp4").exists(),
                path=str(d),
            )
        )
    return sorted(out, key=lambda p: p.modified, reverse=True)


class OpenRequest(BaseModel):
    path: str


class SaveAsRequest(BaseModel):
    location: str
    name: str = ""


class MkdirRequest(BaseModel):
    path: str


@app.post("/projects/open")
def open_project(req: OpenRequest) -> Project:
    """Registers an existing project folder from anywhere on disk. A folder whose id is already in use elsewhere gets a new id."""
    d = _folder(req.path)
    try:
        project = Project.model_validate_json((d / "project.json").read_text())
    except (OSError, ValueError) as e:
        raise HTTPException(422, f"{d} is not a project folder (no readable project.json)") from e
    taken = projects_store.resolve(PROJECTS_DIR, project.id)
    if not project.id.isalnum() or (taken.exists() and taken.resolve() != d):
        project.id = projects_store.new_id()
        write_atomic(d / "project.json", project.model_dump_json(indent=2))
    projects_store.register(PROJECTS_DIR, project.id, d)
    return project


@app.post("/projects/{project_id}/save-as")
def save_project_as(project_id: str, req: SaveAsRequest) -> Project:
    """Copies the project (without renders) into a new folder under a new id and returns the copy."""
    src = _dir(project_id)
    project = _load(project_id)
    copy = project.model_copy(update={"id": projects_store.new_id()})
    dest = _create_in(_folder(req.location), copy, req.name or project.meta.title or "project")
    projects_store.copy_project(src, dest, copy.id)
    projects_store.register(PROJECTS_DIR, copy.id, dest)
    return copy


@app.delete("/projects/{project_id}/recent", status_code=204)
def forget_project(project_id: str) -> None:
    """Drops the project from the list without touching its files."""
    projects_store.unregister(PROJECTS_DIR, project_id)


@app.get("/projects/{project_id}/export")
def export_project(project_id: str) -> FileResponse:
    d = _dir(project_id)
    project = _load(project_id)
    tmp = Path(tempfile.mkdtemp()) / "project.mvm"
    projects_store.write_bundle(d, tmp)
    name = projects_store.slug(project.meta.title or project_id)
    return FileResponse(tmp, media_type="application/zip", filename=f"{name}.mvm", background=BackgroundTask(shutil.rmtree, tmp.parent, True))


@app.post("/projects/import")
async def import_project(bundle: UploadFile, location: str = Form("")) -> Project:
    parent = _folder(location) if location.strip() else PROJECTS_DIR
    tmp_dir = Path(tempfile.mkdtemp())
    try:
        upload = tmp_dir / "in.mvm"
        upload.write_bytes(await bundle.read())
        project_id = projects_store.new_id()
        dest = projects_store.project_folder(parent, Path(bundle.filename or "").stem, project_id) if location.strip() else PROJECTS_DIR / project_id
        try:
            projects_store.read_bundle(upload, dest, project_id)
        except projects_store.BundleError as e:
            raise HTTPException(422, str(e)) from e
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    projects_store.register(PROJECTS_DIR, project_id, dest)
    return _load(project_id)


@app.get("/fs/list")
def list_folder(path: str = "") -> dict:
    """Directories only, for the in-app folder browser. Dotfolders are hidden."""
    home = Path.home()
    d = _folder(path) if path else home
    try:
        children = sorted(d.iterdir(), key=lambda c: c.name.lower())
    except PermissionError as e:
        raise HTTPException(403, f"no permission to read {d}") from e
    except OSError as e:
        raise HTTPException(422, f"can't read {d}: {e.strerror or e}") from e
    dirs = []
    for child in children:
        try:
            if child.is_dir() and not child.name.startswith("."):
                dirs.append({"name": child.name, "is_project": (child / "project.json").is_file()})
        except OSError:
            continue
    return {"path": str(d), "parent": str(d.parent) if d.parent != d else None, "home": str(home), "is_project": (d / "project.json").is_file(), "dirs": dirs}


@app.post("/fs/mkdir")
def make_folder(req: MkdirRequest) -> dict:
    p = Path(req.path).expanduser()
    if not p.is_absolute() or not p.parent.is_dir():
        raise HTTPException(422, f"parent folder doesn't exist: {req.path}")
    try:
        p.mkdir()
    except FileExistsError as e:
        raise HTTPException(409, f"{p} already exists") from e
    except PermissionError as e:
        raise HTTPException(403, f"no permission to create {p}") from e
    except OSError as e:
        raise HTTPException(422, f"can't create {p}: {e.strerror or e}") from e
    return {"path": str(p)}


@app.get("/projects/{project_id}")
def get_project(project_id: str) -> Project:
    return _load(project_id)


@app.put("/projects/{project_id}/lyrics-text")
def update_lyrics_text(project_id: str, body: str = Body(media_type="text/plain")) -> Project:
    with _editing(project_id) as project:
        project.lyrics_text = body
    return project


@app.put("/projects/{project_id}/meta")
def update_meta(project_id: str, meta: Meta) -> Project:
    with _editing(project_id) as project:
        project.meta = meta
    return project


@app.put("/projects/{project_id}/settings")
def update_settings(project_id: str, settings: Settings) -> Project:
    with _editing(project_id) as project:
        project.settings = settings
    return project


@app.put("/projects/{project_id}/section-descriptions")
def update_section_descriptions(project_id: str, descriptions: list[str]) -> Project:
    with _editing(project_id) as project:
        project.section_descriptions = descriptions
    return project


async def _read_pictures(files: list[UploadFile]) -> list[tuple[bytes, str]]:
    """(bytes, extension) for each upload, all checked before any is kept."""
    out = []
    for f in files:
        data = await f.read(pictures.MAX_BYTES + 1)
        if len(data) > pictures.MAX_BYTES:
            raise HTTPException(413, f"{f.filename or 'picture'} is over {pictures.MAX_BYTES // 2**20} MB")
        ext = pictures.sniff(data)
        if ext is None:
            raise HTTPException(415, f"{f.filename or 'picture'} is not a PNG, JPEG, WebP or GIF image")
        out.append((data, ext))
    return out


def _keep_pictures(project_id: str, kind: str, found: list[tuple[bytes, str]]) -> list[str]:
    folder = _dir(project_id) / pictures.FOLDER
    folder.mkdir(exist_ok=True)
    names = [pictures.new_name(kind, ext) for _, ext in found]
    for name, (data, _) in zip(names, found):
        write_atomic(folder / name, data)
    return names


def _drop_pictures(project_id: str, names: list[str | None]) -> None:
    for name in names:
        if name and pictures.NAME.match(name):
            (_dir(project_id) / pictures.FOLDER / name).unlink(missing_ok=True)


@app.put("/projects/{project_id}/pictures/cover")
async def set_cover(project_id: str, picture: UploadFile) -> Pictures:
    """The cover shown above the title and artist; replaces any earlier one."""
    _dir(project_id)
    (name,) = _keep_pictures(project_id, "cover", await _read_pictures([picture]))
    with _editing(project_id) as project:
        old, project.pictures.cover = project.pictures.cover, name
    _drop_pictures(project_id, [old])
    return project.pictures


@app.delete("/projects/{project_id}/pictures/cover")
def clear_cover(project_id: str) -> Pictures:
    with _editing(project_id) as project:
        old, project.pictures.cover = project.pictures.cover, None
    _drop_pictures(project_id, [old])
    return project.pictures


@app.post("/projects/{project_id}/pictures/slides")
async def add_slides(project_id: str, files: list[UploadFile]) -> Pictures:
    """Adds slides to the end of the slideshow."""
    if len(_load(project_id).pictures.slides) + len(files) > pictures.MAX_SLIDES:
        raise HTTPException(422, f"a slideshow holds at most {pictures.MAX_SLIDES} pictures")
    names = _keep_pictures(project_id, "slide", await _read_pictures(files))
    with _editing(project_id) as project:
        project.pictures.slides += names
    return project.pictures


@app.put("/projects/{project_id}/pictures/slides/order")
def reorder_slides(project_id: str, order: list[str]) -> Pictures:
    with _editing(project_id) as project:
        if sorted(order) != sorted(project.pictures.slides):
            raise HTTPException(422, "the order must list exactly the slides the project has")
        project.pictures.slides = order
    return project.pictures


@app.delete("/projects/{project_id}/pictures/slides/{name}")
def remove_slide(project_id: str, name: str) -> Pictures:
    with _editing(project_id) as project:
        if name not in project.pictures.slides:
            raise HTTPException(404)
        project.pictures.slides.remove(name)
    _drop_pictures(project_id, [name])
    return project.pictures


@app.get("/projects/{project_id}/pictures/{name}")
def get_picture(project_id: str, name: str) -> FileResponse:
    """Only files the project lists are served, so the name can't reach anything else."""
    have = _load(project_id).pictures
    path = _dir(project_id) / pictures.FOLDER / name
    if name not in (have.cover, *have.slides) or not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, media_type=pictures.media_type(name))


@app.get("/projects/{project_id}/audio")
def get_audio(project_id: str) -> FileResponse:
    return FileResponse(_dir(project_id) / "audio.mp3", media_type="audio/mpeg")


@app.get("/projects/{project_id}/analysis")
def get_analysis(project_id: str) -> AnalysisData:
    analysis = _read(project_id, "analysis.json", AnalysisData)
    if analysis is None:
        raise HTTPException(404, "not analyzed yet")
    return analysis


@app.put("/projects/{project_id}/sections", response_model_by_alias=True)
def put_sections(project_id: str, edits: list[SectionEdit]) -> SectionsApplied:
    """Replaces the song's sections. The style plan, storyboard and section descriptions are re-indexed to match."""
    analysis = _analysis_or_409(project_id)
    # Both jobs write files keyed by section index.
    for kind in ("process", "illustrate"):
        job = jobs.JOBS.get((project_id, kind))
        if job and job.active:
            raise HTTPException(409, "wait for the running job to finish before editing sections")
    try:
        sections = section_edits.validate(edits, analysis.duration, len(analysis.sections))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e

    plan, board, descriptions = _remap_to_sections(project_id, edits)
    _write(project_id, "analysis.json", analysis.model_copy(update={"sections": sections, "sections_edited": True}))
    return SectionsApplied(sections=sections, section_descriptions=descriptions, plan=plan, storyboard=board)


def _remap_to_sections(project_id: str, edits: list[SectionEdit]):
    """Re-indexes the style plan, storyboard and section descriptions to a new list of sections (each starts from the old one it names)."""
    plan = _optional_plan(project_id)
    if plan:
        plan = section_edits.remap_plan(plan, edits)
        _write(project_id, "style_plan.json", plan, by_alias=True)
    with illustrate.board_lock:
        board = _optional_storyboard(project_id)
        if board:
            board = section_edits.remap_storyboard(board, edits)
            _write(project_id, "storyboard.json", board)
    with _editing(project_id) as project:
        project.section_descriptions = section_edits.remap_descriptions(project.section_descriptions, edits)
        descriptions = project.section_descriptions
    return plan, board, descriptions


@app.get("/projects/{project_id}/lyrics")
def get_lyrics(project_id: str) -> Lyrics:
    lyrics = _optional_lyrics(project_id)
    if lyrics is None:
        raise HTTPException(404, "not aligned yet")
    return lyrics


def _song_length(project_id: str) -> float | None:
    analysis = _read(project_id, "analysis.json", AnalysisData)
    return analysis.duration if analysis else None


@app.put("/projects/{project_id}/lyrics")
def put_lyrics(project_id: str, lyrics: Lyrics) -> Lyrics:
    lyrics = lyrics_repair.repair(lyrics, _song_length(project_id))
    _write(project_id, "lyrics.json", lyrics)
    return lyrics


@app.get("/projects/{project_id}/lyrics.lrc")
def export_lrc(project_id: str, enhanced: bool = False) -> PlainTextResponse:
    return PlainTextResponse(lrc.serialize(get_lyrics(project_id), enhanced=enhanced))


@app.post("/projects/{project_id}/lyrics/import-lrc")
def import_lrc(project_id: str, body: str = Body(media_type="text/plain")) -> Lyrics:
    _dir(project_id)
    return put_lyrics(project_id, lrc.parse(body))


def _optional_lyrics(project_id: str) -> Lyrics | None:
    """The saved lyrics, with any impossible time repaired, so a corrupt file can't make lines vanish from a video."""
    lyrics = _read(project_id, "lyrics.json", Lyrics)
    return lyrics_repair.repair(lyrics, _song_length(project_id)) if lyrics else None


def _optional_plan(project_id: str) -> StylePlan | None:
    return _read(project_id, "style_plan.json", StylePlan)


def _optional_storyboard(project_id: str) -> Storyboard | None:
    return _read(project_id, "storyboard.json", Storyboard)


def _load_plan(project_id: str) -> StylePlan:
    plan = _optional_plan(project_id)
    if plan is None:
        raise HTTPException(404, "no style plan yet")
    return plan


def _analysis_or_409(project_id: str) -> AnalysisData:
    try:
        return get_analysis(project_id)
    except HTTPException:
        raise HTTPException(409, "run analysis first") from None


@app.post("/projects/{project_id}/style-plan")
def create_style_plan(project_id: str, client: anthropic.Anthropic = Depends(claude_client)) -> StylePlan:
    project = _load(project_id)
    analysis = _analysis_or_409(project_id)
    with claude_errors("style plan generation"):
        plan = generate_plan(project, analysis, _optional_lyrics(project_id), client)
    _write(project_id, "style_plan.json", plan, by_alias=True)
    return plan


@app.get("/projects/{project_id}/style-plan", response_model_by_alias=True)
def get_style_plan(project_id: str) -> StylePlan:
    return _load_plan(project_id)


@app.put("/projects/{project_id}/style-plan", response_model_by_alias=True)
def put_style_plan(project_id: str, plan: StylePlan) -> StylePlan:
    _dir(project_id)
    _write(project_id, "style_plan.json", plan, by_alias=True)
    return plan


@app.post("/projects/{project_id}/style-plan/sections/{index}/regenerate")
def regenerate_style_section(project_id: str, index: int, client: anthropic.Anthropic = Depends(claude_client)) -> StyleSection:
    project = _load(project_id)
    analysis = _analysis_or_409(project_id)
    plan = _load_plan(project_id)
    if not 0 <= index < min(len(plan.sections), len(analysis.sections)):
        raise HTTPException(404, "no such section")
    with claude_errors("section regeneration"):
        section = regenerate_section(project, analysis, _optional_lyrics(project_id), plan, index, client)
    plan.sections[index] = section
    _write(project_id, "style_plan.json", plan, by_alias=True)
    return section


@app.get("/projects/{project_id}/storyboard")
def get_storyboard(project_id: str) -> Storyboard:
    board = _optional_storyboard(project_id)
    if board is None:
        raise HTTPException(404, "no storyboard yet")
    return board


@app.put("/projects/{project_id}/storyboard")
def put_storyboard(project_id: str, board: Storyboard) -> Storyboard:
    _dir(project_id)
    try:
        n_sections = len(get_analysis(project_id).sections)
    except HTTPException:
        n_sections = None  # not analyzed yet; section refs are checked once there are sections
    problems = board.validate_refs(n_sections if n_sections is not None else 10**6)
    if problems:
        raise HTTPException(422, "; ".join(problems))
    with illustrate.board_lock:
        _write(project_id, "storyboard.json", board)
    return board


@app.post("/projects/{project_id}/storyboard/generate")
def create_storyboard(project_id: str, client: anthropic.Anthropic = Depends(claude_client)) -> Storyboard:
    project = _load(project_id)
    analysis = _analysis_or_409(project_id)
    with claude_errors("storyboard generation"):
        existing = _optional_storyboard(project_id)
        board = generate_storyboard(
            project,
            analysis,
            _optional_lyrics(project_id),
            _optional_plan(project_id),
            client,
            illustration=existing.illustration if existing else "library",
            objects=existing.objects if existing else [],
            kept=[c for c in existing.cast if c.keep] if existing else [],
        )
    with illustrate.board_lock:
        _write(project_id, "storyboard.json", board)
    return board


@app.post("/characters/from-photo")
def character_from_photo(photo: UploadFile, client: anthropic.Anthropic = Depends(claude_client)) -> Character:
    """A cast member who resembles the person in a photo. The photo goes to Claude and is not kept; the editor adds the character."""
    data = photo.file.read(portrait.MAX_BYTES + 1)
    if len(data) > portrait.MAX_BYTES:
        raise HTTPException(413, f"the photo is over {portrait.MAX_BYTES // 2**20} MB")
    ext = pictures.sniff(data)
    if ext is None:
        raise HTTPException(415, "the photo is not a PNG, JPEG, WebP or GIF image")
    with claude_errors("reading the photo"):
        try:
            return portrait.character_from_photo(data, pictures.MEDIA_TYPES[ext], client)
        except portrait.NoPerson as e:
            raise HTTPException(422, str(e)) from e


@app.post("/projects/{project_id}/storyboard/scenes/{index}/regenerate")
def regenerate_storyboard_scene(project_id: str, index: int, client: anthropic.Anthropic = Depends(claude_client)) -> SceneRedo:
    project = _load(project_id)
    analysis = _analysis_or_409(project_id)
    board = _optional_storyboard(project_id)
    if board is None:
        raise HTTPException(409, "generate a storyboard first")
    if not 0 <= index < len(analysis.sections):
        raise HTTPException(404, "no such section")
    with claude_errors("scene regeneration"):
        redo = regenerate_scene(project, analysis, _optional_lyrics(project_id), _optional_plan(project_id), board, index, client)
    with illustrate.board_lock:
        board = _optional_storyboard(project_id) or board  # pick up edits (or new art) made while Claude was thinking
        board.scenes = [s for s in board.scenes if s.section_ref != index] + [redo.scene]
        board.scenes.sort(key=lambda s: s.section_ref)
        have = {o.id for o in board.objects}
        board.objects = board.objects + [o for o in redo.new_objects if o.id not in have]
        _write(project_id, "storyboard.json", board)
    return redo


def _render_props(project: Project, analysis: AnalysisData) -> dict:
    folder = _dir(project.id)
    props = render.build_props(project, analysis, _optional_lyrics(project.id), _optional_plan(project.id), _optional_storyboard(project.id))
    props["pictures"] = render.picture_props(project, folder)
    s = project.settings
    props["settings"]["fps"] = estimate.frame_rate(_render_kind(project), s.quality, s.fps)
    props["audioPath"] = str(folder / "audio.mp3")  # Blender reads the file; Remotion's browser fetches audioSrc
    return props


@app.get("/realism")
def realism_status() -> RealismStatus:
    """Whether the realistic renderer's people, motion and places have been downloaded, and how a download is going."""
    return render.realism_status()


@app.post("/realism/download", status_code=202)
def download_realism() -> RealismStatus:
    if not render.realism_status().ready:
        try:
            jobs.start(render.PACK_KEY[0], render.download_realism, render.PACK_KEY[1])
        except jobs.Busy as e:
            raise HTTPException(409, str(e)) from e
    return render.realism_status()


@app.post("/projects/{project_id}/render/still")
def render_still(project_id: str, t: float = Query(ge=0)) -> Response:
    """The finished frame at `t` seconds, as the realistic renderer draws it (it has no live preview)."""
    project = _load(project_id)
    analysis = _analysis_or_409(project_id)
    try:
        png = render.still(_dir(project_id) / "out", _render_props(project, analysis), min(t, max(analysis.duration - 0.1, 0)))
    except render.RenderBusy as e:
        raise HTTPException(409, str(e)) from e
    except (RuntimeError, subprocess.TimeoutExpired) as e:
        raise HTTPException(500, str(e)) from e
    return Response(png, media_type="image/png")


@app.get("/projects/{project_id}/cast/pictures")
def cast_pictures(project_id: str) -> list[CastPicture]:
    return render.cast_pictures(_dir(project_id) / "out" / "cast")


@app.post("/projects/{project_id}/cast/picture")
def picture_cast(project_id: str, character: Character) -> CastPicture:
    """Films one cast member alone, as they are in the request: the editor's changes needn't be saved first."""
    try:
        return render.picture_cast(_dir(project_id) / "out" / "cast", character)
    except render.RenderBusy as e:
        raise HTTPException(409, str(e)) from e
    except (RuntimeError, subprocess.TimeoutExpired) as e:
        raise HTTPException(500, str(e)) from e


@app.get("/projects/{project_id}/cast/{character_id}/{view}.png")
def cast_picture(project_id: str, character_id: str, view: Literal["full", "face"]) -> FileResponse:
    path = _dir(project_id) / "out" / "cast" / f"{character_id}-{view}.png"
    if not re.fullmatch(r"[a-z0-9_]+", character_id) or not path.is_file():
        raise HTTPException(404, "no picture yet")
    return FileResponse(path, media_type="image/png")


@app.post("/projects/{project_id}/render", status_code=202)
def start_render(project_id: str, seconds: float | None = Query(None, gt=0, le=3600), start: float = Query(0, ge=0)) -> RenderStatus:
    """Renders the MP4 in the background; `seconds` renders only that many seconds of it, from `start`."""
    project = _load(project_id)
    analysis = _analysis_or_409(project_id)
    if project.settings.renderer == "slideshow" and not project.pictures.slides:
        raise HTTPException(422, "add at least one slide picture to render a slideshow")
    begin = _clip_start(analysis, seconds, start)
    props = _render_props(project, analysis)
    kind = _render_kind(project)
    quality = estimate.quality_of(kind, project.settings.quality)
    spans = estimate.work(kind, quality, project, analysis, _optional_storyboard(project_id), seconds, begin)
    ratio, basis = estimate.speed(PROJECTS_DIR, kind, quality, seconds is not None)
    root, predicted = PROJECTS_DIR, estimate.START_S[kind] + estimate.seconds(spans)
    try:
        job = render.start(
            project_id, _dir(project_id) / "out", props, seconds, estimate.Countdown(spans, ratio, basis),
            lambda took: estimate.record(root, kind, quality, "render" if seconds is None else "clip", predicted, took),
            begin,
        )
    except render.RenderBusy as e:
        raise HTTPException(409, str(e)) from e
    return job.status()


@app.get("/projects/{project_id}/render")
def render_status(project_id: str) -> RenderStatus:
    _dir(project_id)
    job = render.latest(project_id)
    if job is None:
        raise HTTPException(404, "no render started")
    return job.status()


@app.post("/projects/{project_id}/render/cancel")
def cancel_render(project_id: str) -> RenderStatus:
    """Stops the render. What a film has finished is kept, for the same render to carry on from."""
    _dir(project_id)
    job = render.cancel(project_id)
    if job is None:
        raise HTTPException(404, "no render started")
    return job.status()


def _render_kind(project: Project) -> str:
    return estimate.kind_of(project.settings.renderer, render.realism_status().ready and os.environ.get("MVM_STYLE") != "drawn")


def _clip_start(analysis: AnalysisData, seconds: float | None, start: float) -> float:
    """Early enough for the clip to have its full length; one that is longer than the song starts with it."""
    return min(start, max(0.0, analysis.duration - seconds)) if seconds else 0.0


@app.get("/projects/{project_id}/render/estimate")
def render_estimate(project_id: str, clip: float = Query(30, gt=0, le=3600), start: float = Query(0, ge=0)) -> RenderEstimate:
    """How long the whole video, and `clip` seconds of it from `start`, should take on this computer at each quality."""
    project = _load(project_id)
    analysis = _analysis_or_409(project_id)
    out = estimate.estimate(PROJECTS_DIR, _render_kind(project), project, analysis, _optional_storyboard(project_id), clip, _clip_start(analysis, clip, start))
    job = jobs.JOBS.get((project_id, "estimate"))
    out.measuring = job.status() if job else None
    return out


@app.post("/projects/{project_id}/render/estimate", status_code=202)
def measure_render(project_id: str) -> ProcessStatus:
    """Times a few frames of this project in the background, so its estimate rests on this computer's real speed."""
    project = _load(project_id)
    analysis = _analysis_or_409(project_id)
    if project.settings.renderer == "slideshow" and not project.pictures.slides:
        raise HTTPException(422, "add at least one slide picture to render a slideshow")
    props, kind, board = _render_props(project, analysis), _render_kind(project), _optional_storyboard(project_id)
    root, out_dir = PROJECTS_DIR, _dir(project_id) / "out"

    def run(job: jobs.ProcessJob) -> None:
        counted: dict[str | None, list[float]] = {}
        for s in render.measure(job, out_dir, props):
            quality = estimate.quality_of(kind, s.get("quality"))
            spans = estimate.work(kind, quality, project, analysis, board)
            sums = counted.setdefault(quality, [0.0, 0.0])
            # The frames are numbered at the chosen quality's rate, which may not be this one's.
            rate = estimate.frame_rate(kind, quality, project.settings.fps) / props["settings"]["fps"]
            sums[0] += sum(estimate.cost_at(spans, int(f * rate)) for f in s["frames"])
            sums[1] += sum(s["seconds"])
        for quality, (predicted, took) in counted.items():
            estimate.record(root, kind, quality, "sample", predicted, took)

    try:
        return jobs.start(project_id, run, "estimate").status()
    except jobs.Busy as e:
        raise HTTPException(409, str(e)) from e


@app.get("/projects/{project_id}/render/video")
def render_video(project_id: str, clip: bool = False) -> FileResponse:
    path = _dir(project_id) / "out" / ("preview.mp4" if clip else "video.mp4")
    if not path.exists():
        raise HTTPException(404, "not rendered yet")
    title = _load(project_id).meta.title.strip() or project_id
    safe = "".join(c for c in title if c.isalnum() or c in " -_").strip() or project_id
    return FileResponse(path, media_type="video/mp4", filename=f"{safe}{' (preview)' if clip else ''}.mp4")


def _prune_to_sections(project_id: str) -> None:
    """After a re-analysis the section count can drop; scenes, plan entries and descriptions beyond it would be unsaveable."""
    n = len(get_analysis(project_id).sections)
    plan, board = _optional_plan(project_id), _optional_storyboard(project_id)
    with _editing(project_id) as project:
        new_plan, new_board, project.section_descriptions = section_edits.prune_to(n, plan, board, project.section_descriptions)
    if plan and new_plan != plan:
        _write(project_id, "style_plan.json", new_plan, by_alias=True)
    if board and new_board != board:
        with illustrate.board_lock:
            _write(project_id, "storyboard.json", new_board)


@app.post("/projects/{project_id}/process", status_code=202)
def start_process(project_id: str) -> ProcessStatus:
    """Analyzes the audio and, if there are lyrics and lyric video is on, separates vocals and aligns them."""
    project = _load(project_id)
    d = _dir(project_id)

    def work(job: jobs.ProcessJob) -> None:
        edits = pipeline.run(d, project, job)
        if edits:  # the lyrics' metatags set the sections, so the plan, scenes and notes follow them
            _remap_to_sections(project_id, edits)
        else:
            _prune_to_sections(project_id)

    try:
        job = jobs.start(project_id, work)
    except jobs.Busy as e:
        raise HTTPException(409, str(e)) from e
    return job.status()


@app.get("/projects/{project_id}/process")
def process_status(project_id: str) -> ProcessStatus:
    _dir(project_id)
    job = jobs.JOBS.get((project_id, "process"))
    if job is None:
        raise HTTPException(404, "no processing started")
    return job.status()


@app.post("/projects/{project_id}/storyboard/illustrate", status_code=202)
def start_illustration(
    project_id: str,
    scene: list[int] = Query(default=[]),
    character: list[str] = Query(default=[]),
    obj: list[str] = Query(default=[], alias="object"),
    client: anthropic.Anthropic = Depends(claude_client),
) -> ProcessStatus:
    """Draws free-form art. With no parameters, draws whatever is missing for free-form scenes; `scene` / `character` / `object`
    redraw those specific assets."""
    project = _load(project_id)
    d = _dir(project_id)
    board = _optional_storyboard(project_id)
    if board is None:
        raise HTTPException(409, "generate a storyboard first")
    scenes, characters, objects = set(scene) or None, set(character) or None, set(obj) or None
    if not illustrate.plan_tasks(board, scenes, characters, objects):
        raise HTTPException(422, "nothing to draw: no free-form scenes or custom objects need art (or the chosen assets don't exist)")
    plan = _optional_plan(project_id)
    try:
        job = jobs.start(project_id, lambda j: illustrate.run(d, project, plan, scenes, characters, objects, j, client), kind="illustrate")
    except jobs.Busy as e:
        raise HTTPException(409, str(e)) from e
    return job.status()


@app.get("/projects/{project_id}/storyboard/illustrate")
def illustration_status(project_id: str) -> ProcessStatus:
    _dir(project_id)
    job = jobs.JOBS.get((project_id, "illustrate"))
    if job is None:
        raise HTTPException(404, "no drawing started")
    return job.status()
