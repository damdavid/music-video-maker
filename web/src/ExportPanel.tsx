import { useEffect, useRef, useState } from "react";
import type { RenderStatus, Settings } from "../../shared/types";
import { RealismPack } from "./RealismPack";
import { errorMessage, renderStatus, startRender, videoUrl } from "./api";
import { pollJob } from "./jobs";
import { fmtTime } from "./time";
import { QUALITIES, RENDERERS } from "./vocab";

const POLL_MS = 1000;
const CLIP_SECONDS = 15;

type Props = {
  projectId: string;
  settings: Settings;
  onSettings: (s: Settings) => void;
  width: number;
  height: number;
  duration: number;
  /** Saves pending edits, so what's rendered is what's on screen. */
  flush: () => Promise<void>;
  onOpenSettings: () => void;
};

export function ExportPanel({ projectId, settings, onSettings, width, height, duration, flush, onOpenSettings }: Props) {
  const renderer = settings.renderer ?? "remotion";
  const [status, setStatus] = useState<RenderStatus | null>(null);
  const [error, setError] = useState("");
  // Each follow() bumps this, so a newer poll (or unmount) retires the older one.
  const run = useRef(0);

  const follow = async (begin: () => Promise<RenderStatus | null>) => {
    const me = ++run.current;
    const alive = () => run.current === me;
    setError("");
    try {
      const first = await begin();
      if (!alive()) return;
      setStatus(first);
      if (!first) return;
      const last = await pollJob(first, () => renderStatus(projectId), { intervalMs: POLL_MS, alive, onProgress: setStatus });
      if (last) setStatus(last);
    } catch (e) {
      if (alive()) setError(errorMessage(e));
    }
  };

  // Pick up a render that's already running (e.g. after a page reload) and stop polling on unmount.
  useEffect(() => {
    follow(() => renderStatus(projectId));
    return () => {
      run.current++;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);

  const start = (seconds?: number) => follow(async () => {
      await flush();
      return startRender(projectId, seconds);
    });

  const busy = status !== null && status.state !== "done" && status.state !== "error";

  return (
    <>
      <div className="step-head">
        <div>
          <h1>Render</h1>
          <p className="hint">Makes the finished MP4. Try the first {CLIP_SECONDS} seconds before the whole song.</p>
        </div>
      </div>
      <section className="panel">
        <dl className="facts">
          <div><dt>Kind</dt><dd>{RENDERERS.find((r) => r.id === renderer)?.name}</dd></div>
          <div><dt>Picture</dt><dd>{width}×{height}</dd></div>
          <div><dt>Length</dt><dd>{fmtTime(duration)}</dd></div>
          <div><dt>Lyrics</dt><dd>{settings.lyric_video === false ? "off" : "on"}</dd></div>
        </dl>
        <button className="btn btn-ghost btn-small" onClick={onOpenSettings}>Change video settings</button>
        {renderer === "blender" && (
          <>
            <h3>Quality</h3>
            <div className="choices" role="radiogroup" aria-label="Quality">
              {QUALITIES.map((q) => {
                const on = (settings.quality ?? "standard") === q.id;
                return (
                  <button key={q.id} role="radio" aria-checked={on} className={`choice${on ? " on" : ""}`} onClick={() => onSettings({ ...settings, quality: q.id })}>
                    <strong>{q.name}</strong>
                    <span>{q.about}</span>
                  </button>
                );
              })}
            </div>
            {settings.quality === "film" && <p className="hint">The first Film render on a computer sits still for several minutes while the graphics programs are prepared. That happens once.</p>}
            <RealismPack />
          </>
        )}
      </section>
      <div className="btn-row spaced">
        <button className="btn btn-primary" disabled={busy} onClick={() => start()}>Render the video</button>
        <button className="btn btn-secondary" disabled={busy} onClick={() => start(CLIP_SECONDS)}>First {CLIP_SECONDS} seconds</button>
      </div>
      {busy && status && (
        <p>
          <progress value={status.progress} max={1} /> {Math.round(status.progress * 100)}%, {status.state}
        </p>
      )}
      {status?.state === "done" && (
        <p>
          Done{status.width ? ` (${status.width}×${status.height} @ ${status.fps}fps)` : ""}:{" "}
          <a className="mtf-link" href={videoUrl(projectId, status.clip ?? false)} download>Download {status.clip ? "preview" : "MP4"}</a>
        </p>
      )}
      {status?.state === "error" && <p className="error">Render failed: {status.error}</p>}
      {error && <p className="error">{error}</p>}
    </>
  );
}
