import type { PlayerRef } from "@remotion/player";
import { useCallback, useMemo, useRef, useState } from "react";
import { videoSize } from "video/src/size";
import type { AnalysisData, Lyrics, Meta, Pictures, ProcessStatus, Scene, SectionEdit, Settings, Storyboard, StylePlan } from "../../shared/types";
import {
  type Clip,
  audioUrl,
  createProject,
  createStylePlan,
  errorMessage,
  exportUrl,
  getAnalysis,
  getLyrics,
  getProject,
  getStoryboard,
  getStylePlan,
  listProjects,
  pictureUrl,
  processStatus,
  saveDetails,
  saveLyrics,
  saveProjectAs,
  saveSectionDescriptions,
  saveSections,
  saveStoryboard,
  saveStylePlan,
  setLyricsText,
  startProcess,
} from "./api";
import { ApiKeyField } from "./ApiKeyField";
import { useApiKey } from "./apiKey";
import { savable, WithBoard } from "./board";
import { DebugView } from "./DebugView";
import { DetailsForm } from "./DetailsForm";
import { ExportPanel, FIRST_PREVIEW } from "./ExportPanel";
import { FolderBrowser } from "./FolderBrowser";
import { Home } from "./Home";
import { Inspector } from "./Inspector";
import { pollJob } from "./jobs";
import { LookPanel } from "./LookPanel";
import { LrcEditor } from "./LrcEditor";
import { Overlay } from "./Overlay";
import { PicturesPanel } from "./PicturesPanel";
import { usePictures } from "./CastPictures";
import { PreviewPanel } from "./PreviewPanel";
import { ProjectList } from "./ProjectList";
import { SettingsDrawer } from "./SettingsDrawer";
import { StoryPanel } from "./StoryPanel";
import { Tabs } from "./Tabs";
import { Timeline } from "./Timeline";
import { correctTyped, setLineText, updateLine } from "./lyricsOps";
import { useAutosave } from "./useAutosave";

const FPS = 30;

const EMPTY_META: Meta = { title: "", artist: "", meaning: "", genre: "", mood_tags: [], energy: "medium", influences: "" };
const DEFAULT_SETTINGS: Settings = { lyric_video: true, aspect: "16:9", resolution: "1080p", fps: FPS };
// What a new video starts as; projects made before a setting existed keep its old default.
const NEW_SETTINGS: Settings = { ...DEFAULT_SETTINGS, renderer: "blender", visual_mode: "scenes", quality: "standard" };
const NO_PICTURES: Pictures = { cover: null, slides: [] };
const POLL_MS = 1000;

const STEPS = [
  ["song", "Song", "What it is"],
  ["lyrics", "Lyrics", "Words and timing"],
  ["look", "Look", "Colors and lettering"],
  ["scenes", "Scenes", "Story, cast, shots"],
  ["render", "Render", "Make the video"],
] as const;
type Step = (typeof STEPS)[number][0];

export function App() {
  const [file, setFile] = useState<File | null>(null);
  const [lyrics, setLyrics] = useState("");
  const [status, setStatus] = useState("");
  const [projectId, setProjectId] = useState<string | null>(null);
  const [analysis, setAnalysis] = useState<AnalysisData | null>(null);
  const [lyricsData, setLyricsData] = useState<Lyrics | null>(null);
  const [meta, setMeta] = useState<Meta>(EMPTY_META);
  const [settings, setSettings] = useState<Settings>(NEW_SETTINGS);
  const [plan, setPlan] = useState<StylePlan | null>(null);
  const [storyboard, setStoryboard] = useState<Storyboard | null>(null);
  const [sectionDescriptions, setSectionDescriptions] = useState<string[]>([]);
  const [pictures, setPictures] = useState<Pictures>(NO_PICTURES);
  const [projectPath, setProjectPath] = useState("");
  const [location, setLocation] = useState("");

  const [step, setStep] = useState<Step>("song");
  const [lyricsTab, setLyricsTab] = useState<"timing" | "text">("timing");
  const [selected, setSelected] = useState(0);
  const [panel, setPanel] = useState<"projects" | "settings" | "key" | "saveAs" | null>(null);

  const [progress, setProgress] = useState<ProcessStatus | null>(null);
  const [reloadToken, setReloadToken] = useState(0);
  const [planBusy, setPlanBusy] = useState(false);
  const [planError, setPlanError] = useState("");
  const [drawing, setDrawing] = useState(false);
  const hasKey = useApiKey() !== "";

  // Bumped whenever the open project changes, synchronously (before any re-render), so async work started for
  // one project can tell it must drop its results.
  const generation = useRef(0);
  // The latest open/new request wins over slower ones still loading.
  const switching = useRef(0);

  const busy = progress !== null && (progress.state === "queued" || progress.state === "running");
  const sections = analysis?.sections ?? [];

  // Analysis rewrites everything that follows the sections, and drawing rewrites the storyboard: nothing here may save over them meanwhile.
  const details = useAutosave(projectId, { meta, settings, lyrics }, async (id, v) => {
    await setLyricsText(id, v.lyrics);
    await saveDetails(id, v.meta, v.settings);
  });
  const timing = useAutosave(projectId, lyricsData, saveLyrics, busy);
  const look = useAutosave(projectId, plan, saveStylePlan, busy);
  const castPictures = usePictures(projectId);
  const [preview, setPreview] = useState<{ project: string | null; clip: Clip }>({ project: null, clip: FIRST_PREVIEW });
  const story = useAutosave(projectId, storyboard, (id, b) => saveStoryboard(id, savable(b, sections.length)), busy || drawing);
  const saves = [details, timing, look, story];
  const saveError = saves.find((s) => s.state === "error")?.error;
  const saving = saves.some((s) => s.state === "saving");
  const saved = saves.some((s) => s.state === "saved");

  /** Writes every pending edit, so the server works from what's on screen. */
  const flushAll = async () => {
    await saveDirections();
    await details.flush();
    if (busy) return;
    await timing.flush();
    await look.flush();
    if (!drawing) await story.flush();
  };

  const correctLine = (i: number, text: string) => {
    if (!lyricsData) return;
    setLyrics(correctTyped(lyrics, lyricsData, i, text));
    setLyricsData(updateLine(lyricsData, i, setLineText(lyricsData.lines[i], text)));
  };

  function clearProjectState() {
    generation.current++;
    setAnalysis(null);
    setLyricsData(null);
    setPlan(null);
    setStoryboard(null);
    setSectionDescriptions([]);
    setPictures(NO_PICTURES);
    setProjectPath("");
    setProgress(null);
    setPlanBusy(false);
    setPlanError("");
    setDrawing(false);
    setSelected(0);
    setStep("song");
  }

  function reset() {
    clearProjectState();
    setFile(null);
    setLyrics("");
    setStatus("");
    setProjectId(null);
    setMeta(EMPTY_META);
    setSettings(NEW_SETTINGS);
  }

  /** Saves pending edits before leaving the project. False if a newer switch superseded this one or the user stays. */
  async function leaveProject(token: number) {
    try {
      await flushAll();
    } catch (e) {
      if (!window.confirm(`Couldn't save your latest edits (${errorMessage(e)}). Switch anyway?`)) return false;
    }
    return token === switching.current;
  }

  async function newProject() {
    if (await leaveProject(++switching.current)) {
      setPanel(null);
      reset();
    }
  }

  // Saves pending edits first so the bundle matches what's on screen.
  async function exportBundle(id: string) {
    try {
      await flushAll();
      const a = document.createElement("a");
      a.href = exportUrl(id);
      a.download = "";
      a.click();
    } catch (e) {
      setStatus(`Export failed: ${errorMessage(e)}`);
    }
  }

  // Where the project lives on disk, for the header.
  function showPath(id: string) {
    const gen = generation.current;
    listProjects().then((all) => gen === generation.current && setProjectPath(all.find((p) => p.id === id)?.path ?? ""), () => {});
  }

  async function openProject(id: string) {
    const token = ++switching.current;
    if (!(await leaveProject(token))) return;
    try {
      setStatus("Opening…");
      const [project, a, l, sp, sb] = await Promise.all([getProject(id), getAnalysis(id), getLyrics(id), getStylePlan(id), getStoryboard(id)]);
      if (token !== switching.current) return;
      reset();
      setProjectId(id);
      setLyrics(project.lyrics_text ?? "");
      setMeta({ ...EMPTY_META, ...project.meta });
      setSettings({ ...DEFAULT_SETTINGS, ...project.settings });
      setAnalysis(a);
      setLyricsData(l);
      setPlan(sp);
      setStoryboard(sb);
      setSectionDescriptions(project.section_descriptions ?? []);
      setPictures({ ...NO_PICTURES, ...project.pictures });
      setStep(sb ? "scenes" : sp ? "look" : "song");
      setPanel(null);
      showPath(id);
    } catch (e) {
      if (token === switching.current) setStatus(errorMessage(e));
    }
  }

  // Runs analysis (+ vocal separation and alignment when there are lyrics) as a background job and waits for it.
  async function process(id: string) {
    const gen = generation.current;
    const current = () => gen === generation.current;
    await details.flush(true, id);
    if (!current()) return;
    let s: ProcessStatus | null;
    try {
      s = await pollJob(await startProcess(id), () => processStatus(id), { intervalMs: POLL_MS, alive: current, onProgress: setProgress });
    } catch (e) {
      if (current()) setProgress(null);
      throw e;
    }
    if (!s) return;
    if (s.state === "error") {
      setProgress(s);
      throw new Error(s.error ?? "processing failed");
    }
    // The sections may have moved, and the plan, storyboard and directions with them.
    const [a, l, sp, sb, project] = await Promise.all([getAnalysis(id), getLyrics(id), getStylePlan(id), getStoryboard(id), getProject(id)]);
    if (!current()) return;
    setAnalysis(a);
    setLyricsData(l);
    setPlan(sp);
    setStoryboard(sb);
    setSectionDescriptions(project.section_descriptions ?? []);
    setSelected(0);
    setProgress(s);
    setReloadToken((n) => n + 1);
  }

  async function run(existing: boolean) {
    let gen = generation.current;
    try {
      let id = projectId;
      if (existing) await flushAll();
      else {
        if (!file) return;
        await leaveProject(switching.current);
        setStatus("Uploading…");
        id = (await createProject(file, lyrics, location)).id;
        if (gen !== generation.current) {
          setReloadToken((n) => n + 1);
          return;
        }
        // Keeps the song details and lyrics on screen for the new project, but none of the old one's results.
        clearProjectState();
        gen = generation.current;
        setFile(null);
        setProjectId(id);
        showPath(id);
      }
      setStatus("");
      await process(id!);
    } catch (e) {
      if (gen === generation.current) setStatus(errorMessage(e));
    }
  }

  // A section's direction shows at once and is saved shortly after typing stops (or on leaving the box).
  const pending = useRef<{ id: string; texts: string[]; timer: number } | null>(null);
  async function saveDirections() {
    const p = pending.current;
    if (!p) return;
    pending.current = null;
    window.clearTimeout(p.timer);
    try {
      await saveSectionDescriptions(p.id, p.texts);
    } catch (e) {
      pending.current ??= p;
      throw e;
    }
  }
  const saveDirectionsNow = () => void saveDirections().catch((e) => setStatus(`Couldn't save the directions: ${errorMessage(e)}`));
  function setDirection(index: number, text: string, commit = false) {
    if (!projectId) return;
    if (text !== (sectionDescriptions[index] ?? "")) {
      const texts = sections.map((_, k) => (k === index ? text : (sectionDescriptions[k] ?? "")));
      setSectionDescriptions(texts);
      window.clearTimeout(pending.current?.timer);
      pending.current = { id: projectId, texts, timer: window.setTimeout(saveDirectionsNow, 700) };
    }
    if (commit) saveDirectionsNow();
  }

  async function makePlan() {
    if (!projectId) return;
    const gen = generation.current;
    setPlanError("");
    setPlanBusy(true);
    try {
      await flushAll();
      const p = await createStylePlan(projectId);
      if (gen === generation.current) setPlan(p);
    } catch (e) {
      if (gen === generation.current) setPlanError(errorMessage(e));
    } finally {
      if (gen === generation.current) setPlanBusy(false);
    }
  }

  // Everything is written first, so the re-indexing on the server starts from what's on screen.
  async function editSections(build: () => SectionEdit[]) {
    if (!projectId) return;
    const gen = generation.current;
    const edits = build();
    await flushAll();
    const applied = await saveSections(projectId, edits);
    if (gen !== generation.current) return;
    setAnalysis((a) => a && { ...a, sections: applied.sections, sections_edited: true });
    setSectionDescriptions(applied.section_descriptions);
    if (applied.plan) setPlan(applied.plan);
    if (applied.storyboard) setStoryboard(applied.storyboard);
    setSelected((i) => Math.min(i, applied.sections.length - 1));
  }

  const audioSrc = projectId ? audioUrl(projectId) : "";
  const fps = settings.fps ?? FPS;
  const { width, height } = videoSize(settings);
  const filmed = settings.renderer === "blender";
  const pictureProps = useMemo(
    () => ({
      cover: projectId && pictures.cover ? { src: pictureUrl(projectId, pictures.cover) } : null,
      slides: projectId ? (pictures.slides ?? []).map((n) => ({ src: pictureUrl(projectId, n) })) : [],
    }),
    [projectId, pictures],
  );
  const inputProps = useMemo(
    () =>
      analysis && {
        analysis,
        lyrics: settings.lyric_video === false ? null : lyricsData,
        plan,
        storyboard,
        meta,
        // The film always shows its scenes, so its sketch does too.
        settings: filmed ? { ...settings, visual_mode: "scenes" as const } : settings,
        audioSrc,
        pictures: pictureProps,
      },
    [analysis, lyricsData, plan, storyboard, meta, settings, filmed, audioSrc, pictureProps],
  );
  const updatePlan = useCallback((f: (p: StylePlan) => StylePlan) => setPlan((p) => p && f(p)), []);

  // The player has its own playhead, so an edit only shows if the player is looking at that moment.
  const playerRef = useRef<PlayerRef>(null);
  const showAt = useCallback((seconds: number) => playerRef.current?.seekTo(Math.max(0, Math.round(seconds * fps))), [fps]);
  const selectSection = (i: number) => {
    setSelected(i);
    // A little way in, past the transition.
    const s = sections[i];
    if (s) showAt(s.start + Math.min(1, (s.end - s.start) / 2));
  };

  const projectList = <ProjectList currentId={projectId} reloadToken={reloadToken} onOpen={openProject} onNew={newProject} onChanged={() => setReloadToken((n) => n + 1)} />;
  const done: Record<Step, boolean> = { song: analysis !== null, lyrics: (lyricsData?.lines.length ?? 0) > 0, look: plan !== null, scenes: (storyboard?.scenes?.length ?? 0) > 0, render: false };
  const analyzing = busy && progress && (
    <div className="card notice" role="status">
      <progress value={progress.progress} max={1} /> {Math.round(progress.progress * 100)}%, {progress.stage}
    </div>
  );
  const analyze = () => {
    if (analysis?.sections_edited && !window.confirm("Analyzing again replaces the sections you edited. Continue?")) return;
    void run(true);
  };

  return (
    <div className={projectId ? "shell" : "shell start"}>
      <header className="topbar">
        <img src="/mark.svg" alt="" />
        <div className="brand">
          <span className="wordmark">Music Video Maker</span>
          <span className="mtf-label-acid mtf-caption subtitle">Built by Mitch The Fat</span>
        </div>
        {projectId && (
          <button className="project-now" title={projectPath || undefined} onClick={() => setPanel("projects")}>
            <strong>{meta.title || "(untitled)"}</strong>
            <span>{meta.artist || "Projects"} ▾</span>
          </button>
        )}
        <span className="save-state" role="status">
          {projectId && (saveError ? <span className="error" title={saveError}>Couldn't save: {saveError}</span> : saving ? "Saving…" : saved ? "All changes saved" : "")}
        </span>
        {!hasKey && <button className="btn btn-ghost btn-small" onClick={() => setPanel("key")}>Add Claude API key</button>}
        <button className="btn btn-secondary btn-small" onClick={() => setPanel("settings")}>Video settings</button>
      </header>

      {!projectId && (
        <Home projects={projectList} file={file} onFile={setFile} lyrics={lyrics} onLyrics={setLyrics} meta={meta} onMeta={setMeta} settings={settings} onSettings={setSettings} location={location} onLocation={setLocation} onCreate={() => run(false)} status={status} />
      )}

      {projectId && (
        <WithBoard key={projectId} projectId={projectId} board={storyboard} onChange={setStoryboard} flush={flushAll} onDrawing={setDrawing}>
          {(board) => (<>
          <nav className="rail" aria-label="Steps">
            {STEPS.map(([id, name, about], n) => (
              <button key={id} className={step === id ? "on" : undefined} aria-current={step === id ? "step" : undefined} disabled={!analysis && id !== "song" && id !== "lyrics"} onClick={() => setStep(id)}>
                <span className="num">{done[id] ? "✓" : n + 1}</span>
                <strong>{name}</strong>
                <small>{about}</small>
              </button>
            ))}
          </nav>

          <main className="work">
            {status && <p className="card notice" role="status">{status}</p>}
            {analyzing}
            {step === "song" && (
              <>
                <div className="step-head">
                  <div>
                    <h1>Song</h1>
                    <p className="hint">The more Claude knows about the song, the better the scenes fit it.</p>
                  </div>
                  {!analysis && <button className="btn btn-primary" disabled={busy} onClick={analyze}>Analyze</button>}
                </div>
                <DetailsForm meta={meta} onMeta={setMeta} />
                <PicturesPanel projectId={projectId} pictures={pictures} slideshow={settings.renderer === "slideshow"} onChange={setPictures} />
                {analysis && (
                  <details className="panel">
                    <summary>What was heard in the audio</summary>
                    <DebugView analysis={analysis} />
                    <button className="btn btn-secondary btn-small" disabled={busy} onClick={analyze}>Analyze again</button>
                  </details>
                )}
                <details className="panel">
                  <summary>Copy, export or change the audio</summary>
                  <div className="row tight spaced">
                    <button className="btn btn-secondary btn-small" onClick={() => setPanel("saveAs")}>Save a copy…</button>
                    <button className="btn btn-secondary btn-small" onClick={() => exportBundle(projectId)}>Export .mvm</button>
                  </div>
                  <label className="form-row">
                    <span className="field-label">Use these details with another mp3, as a new project</span>
                    <input type="file" accept="audio/mpeg,.mp3" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
                  </label>
                  <button className="btn btn-secondary btn-small" disabled={!file || busy} onClick={() => run(false)}>Create new project</button>
                  {projectPath && <p className="hint">This project is in <code>{projectPath}</code></p>}
                </details>
              </>
            )}
            {step === "lyrics" && (
              <>
                <div className="step-head">
                  <div>
                    <h1>Lyrics</h1>
                    <p className="hint">The words, and when each one is sung.</p>
                  </div>
                </div>
                <Tabs label="Lyrics" value={lyricsData && analysis ? lyricsTab : "text"} onChange={setLyricsTab} tabs={lyricsData && analysis ? [["timing", "Timing"], ["text", "Words and sections"]] : [["text", "Words and sections"]]} />
                {lyricsData && analysis && lyricsTab === "timing" ? (
                  <LrcEditor projectId={projectId} audioSrc={audioSrc} analysis={analysis} lyrics={lyricsData} onChange={setLyricsData} onText={correctLine} onShow={showAt} />
                ) : (
                  <section className="panel">
                    <label className="form-row">
                      <span className="field-label">Lyrics</span>
                      <textarea rows={18} value={lyrics} onChange={(e) => setLyrics(e.target.value)} />
                    </label>
                    <p className="hint">A tag on its own line, like [Chorus] or [scene 2], starts a new section at the next line. Tags never show in the video. Changes here take effect when you time the lyrics again; to fix a misspelling without that, select the line under Timing. Scenes and looks move with their sections.</p>
                    <button className="btn btn-secondary btn-small" disabled={busy} onClick={analyze}>{analysis ? "Time the lyrics again" : "Analyze and time the lyrics"}</button>
                  </section>
                )}
              </>
            )}
            {step === "look" && <LookPanel plan={plan} busy={planBusy} error={planError} hasKey={hasKey} filmed={filmed} onGenerate={makePlan} onChange={updatePlan} />}
            {step === "scenes" && (
              <StoryPanel
                projectId={projectId}
                pictures={castPictures}
                board={board}
                sections={sections}
                directions={sectionDescriptions}
                lyrics={lyricsData}
                filmed={filmed}
                hidden={(settings.renderer ?? "remotion") === "remotion" && (settings.visual_mode ?? "abstract") === "abstract"}
                onShowScenes={() => setSettings({ ...settings, visual_mode: "scenes" })}
                hasKey={hasKey}
                onAddKey={() => setPanel("key")}
                selected={selected}
                onSelect={selectSection}
                onShow={showAt}
              />
            )}
            {step === "render" && analysis && <ExportPanel key={projectId} projectId={projectId} sections={sections} fps={fps} player={playerRef} preview={preview.project === projectId ? preview.clip : FIRST_PREVIEW} onPreview={(clip) => setPreview({ project: projectId, clip })} settings={settings} onSettings={setSettings} width={width} height={height} duration={analysis.duration} flush={flushAll} onOpenSettings={() => setPanel("settings")} />}
          </main>

          {analysis && inputProps && (
            <>
              <aside className="side">
                <PreviewPanel projectId={projectId} player={playerRef} inputProps={inputProps} duration={analysis.duration} fps={fps} width={width} height={height} filmed={filmed} flush={flushAll} />
                <Inspector projectId={projectId} index={selected} sections={sections} sectionsEdited={analysis.sections_edited ?? false} board={board} plan={plan} onPlan={updatePlan} flush={flushAll} direction={sectionDescriptions[selected] ?? ""} onDirection={setDirection} onSections={editSections} filmed={filmed} lyricVideo={settings.lyric_video ?? true} hasKey={hasKey} />
              </aside>
              <Timeline analysis={analysis} scenes={(storyboard?.scenes ?? []) as Scene[]} filmed={filmed} selected={selected} onSelect={selectSection} player={playerRef} fps={fps} />
            </>
          )}
          </>)}
        </WithBoard>
      )}

      {panel === "settings" && <SettingsDrawer settings={settings} onSettings={setSettings} onClose={() => setPanel(null)} />}
      {panel === "key" && (
        <Overlay kind="small" title="Claude API key" onClose={() => setPanel(null)}>
          <ApiKeyField autoFocus onSaved={() => setPanel(null)} />
          <p className="hint">Paste a key from the Claude Console; it starts with sk-ant-. It stays in this browser and is sent only with requests to Claude. To change or remove it later, open Video settings and scroll to Claude.</p>
        </Overlay>
      )}
      {panel === "projects" && <Overlay title="Projects" onClose={() => setPanel(null)}>{projectList}</Overlay>}
      {panel === "saveAs" && projectId && (
        <FolderBrowser
          title="Save a copy of this project in…"
          mode="pickDir"
          confirmLabel="Save here"
          onCancel={() => setPanel(null)}
          onPick={async (path) => {
            setPanel(null);
            try {
              await flushAll();
              const copy = await saveProjectAs(projectId, path, meta.title ?? "");
              setReloadToken((n) => n + 1);
              await openProject(copy.id);
            } catch (e) {
              setStatus(errorMessage(e));
            }
          }}
        />
      )}
    </div>
  );
}
