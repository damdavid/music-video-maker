import { type ReactNode, useState } from "react";
import type { Meta, Settings } from "../../shared/types";
import { DetailsForm } from "./DetailsForm";
import { FolderBrowser } from "./FolderBrowser";
import { RealismPack } from "./RealismPack";
import { RendererChoice } from "./SettingsDrawer";

type Props = {
  projects: ReactNode;
  file: File | null;
  onFile: (f: File | null) => void;
  lyrics: string;
  onLyrics: (text: string) => void;
  meta: Meta;
  onMeta: (m: Meta) => void;
  settings: Settings;
  onSettings: (s: Settings) => void;
  location: string;
  onLocation: (path: string) => void;
  onCreate: () => void;
  status: string;
};

/** Shown while no project is open: start a new video, or go back to an earlier one. */
export function Home({ projects, file, onFile, lyrics, onLyrics, meta, onMeta, settings, onSettings, location, onLocation, onCreate, status }: Props) {
  const [browsing, setBrowsing] = useState(false);
  return (
    <main className="home">
      <div>
        <div className="step-head">
          <div>
            <h1>New video</h1>
            <p className="hint">Only the audio is needed to begin. Everything else can be changed later.</p>
          </div>
        </div>
        <section className="panel">
          <h3>Song</h3>
          <label className="form-row">
            <span className="field-label">Audio (mp3)</span>
            <input type="file" accept="audio/mpeg,.mp3" onChange={(e) => onFile(e.target.files?.[0] ?? null)} />
          </label>
          <label className="form-row">
            <span className="field-label">Lyrics</span>
            <textarea rows={6} value={lyrics} placeholder={"[Verse 1]\nPaste the lyrics here…"} onChange={(e) => onLyrics(e.target.value)} />
            <span className="hint">A tag on its own line, like [Chorus] or [scene 2], starts a new section. Tags never show in the video.</span>
          </label>
        </section>
        <section className="panel">
          <h3>Kind of video</h3>
          <RendererChoice settings={settings} onSettings={onSettings} />
          {settings.renderer === "blender" && <RealismPack />}
        </section>
        <DetailsForm meta={meta} onMeta={onMeta} />
        <div className="row spaced">
          <button className="btn btn-primary" disabled={!file} onClick={onCreate}>Create and analyze</button>
          <span className="hint grow ellipsis" title={location}>Saved in {location || "the app's projects folder"}</span>
          <button className="btn btn-ghost btn-small" onClick={() => setBrowsing(true)}>Change folder</button>
        </div>
        {status && <p className="hint" role="status">{status}</p>}
      </div>
      <div>{projects}</div>
      {browsing && (
        <FolderBrowser
          title="Choose where the project is saved"
          mode="pickDir"
          confirmLabel="Use this folder"
          start={location}
          onCancel={() => setBrowsing(false)}
          onPick={(path) => {
            onLocation(path);
            setBrowsing(false);
          }}
        />
      )}
    </main>
  );
}
