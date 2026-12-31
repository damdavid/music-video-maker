import { useEffect, useRef, useState } from "react";
import type { ProcessStatus, RenderEstimate, RenderStatus, Settings } from "../../shared/types";
import { RealismPack } from "./RealismPack";
import { errorMessage, measureRender, renderEstimate, renderStatus, startRender, videoUrl } from "./api";
import { pollJob, useAlive } from "./jobs";
import { fmtDuration, fmtDurationRange, fmtTime } from "./time";
import { QUALITIES, RENDERERS } from "./vocab";

const POLL_MS = 1000;
const CLIP_SECONDS = 15;

/** What an estimate rests on, by its `basis`. */
const BASIS: Record<string, string> = {
  render: "Based on earlier renders on this computer.",
  sample: "Based on frames timed on this computer.",
  clip: "Based on a short clip rendered on this computer.",
  other_quality: "Based on how this computer did at another quality.",
  none: "Only a rough guess: nothing has been timed on this computer yet.",
};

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
  const [estimate, setEstimate] = useState<RenderEstimate | null>(null);
  const [measuring, setMeasuring] = useState<ProcessStatus | null>(null);
  const alive = useAlive();
  // Only the newest answer counts, when settings change faster than estimates arrive.
  const asked = useRef(0);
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

  const settled = status === null || status.state === "done" || status.state === "error";
  const picture = [renderer, settings.resolution, settings.aspect, settings.fps].join();

  /** Estimates are a help, so a failed one is left out rather than reported. */
  const refresh = async () => {
    const me = ++asked.current;
    try {
      await flush();
      const e = await renderEstimate(projectId, CLIP_SECONDS);
      if (alive.current && me === asked.current) setEstimate(e);
      return e;
    } catch {
      return null;
    }
  };

  const watchMeasuring = async (first: ProcessStatus) => {
    try {
      setMeasuring(first);
      const last = await pollJob(first, async () => (await renderEstimate(projectId, CLIP_SECONDS)).measuring ?? null, { intervalMs: POLL_MS, alive: () => alive.current, onProgress: setMeasuring });
      if (last?.state === "error") setError(`Timing frames failed: ${last.error}`);
      if (last) await refresh();
    } catch (e) {
      if (alive.current) setError(errorMessage(e));
    } finally {
      if (alive.current) setMeasuring(null);
    }
  };

  const measure = async () => {
    setError("");
    try {
      await flush();
      await watchMeasuring(await measureRender(projectId));
    } catch (e) {
      if (alive.current) setError(errorMessage(e));
    }
  };

  // A finished render teaches the estimate something, so it is asked for again.
  useEffect(() => {
    if (!settled) return;
    refresh().then((e) => {
      const m = e?.measuring;
      if (alive.current && m && (m.state === "queued" || m.state === "running")) watchMeasuring(m);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, picture, settled]);

  const start = (seconds?: number) => follow(async () => {
      await flush();
      return startRender(projectId, seconds);
    });

  const busy = !settled || measuring !== null;
  const forQuality = (q: string) => estimate?.qualities.find((e) => e.quality === q);
  const now = estimate?.qualities.find((e) => e.quality === null) ?? forQuality(settings.quality ?? "standard");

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
                    {forQuality(q.id) && <span>Whole video: {fmtDurationRange(forQuality(q.id)!.video.low, forQuality(q.id)!.video.high)}</span>}
                  </button>
                );
              })}
            </div>
            {settings.quality === "film" && <p className="hint">The first Film render on a computer can sit still for several minutes at a time, when a new kind of scene has its graphics programs prepared. They are kept for next time.</p>}
            <RealismPack />
          </>
        )}
      </section>
      {now && settled && (
        <section className="panel" aria-label="Estimated time">
          <dl className="facts">
            <div><dt>Whole video</dt><dd>{fmtDurationRange(now.video.low, now.video.high)}</dd></div>
            <div><dt>First {CLIP_SECONDS} seconds</dt><dd>{fmtDurationRange(now.clip.low, now.clip.high)}</dd></div>
            <div><dt>This computer</dt><dd>{estimate!.machine}</dd></div>
          </dl>
          <p className="hint">{BASIS[now.basis]} Other heavy apps running at the same time make it slower.</p>
          {measuring
            ? <p><progress value={measuring.progress} max={1} /> {measuring.stage}{renderer === "blender" && settings.quality === "film" ? ". The first time in Film can take several minutes" : ""}</p>
            : <button className="btn btn-ghost btn-small" disabled={busy} title="Renders a few frames of your scenes to see how fast this computer is" onClick={measure}>{now.basis === "none" || now.basis === "other_quality" ? "Time a few frames for a better estimate" : "Time a few frames again"}</button>}
        </section>
      )}
      <div className="btn-row spaced">
        <button className="btn btn-primary" disabled={busy} onClick={() => start()}>Render the video</button>
        <button className="btn btn-secondary" disabled={busy} onClick={() => start(CLIP_SECONDS)}>First {CLIP_SECONDS} seconds</button>
      </div>
      {!settled && status && (
        <p>
          <progress value={status.progress} max={1} /> {Math.round(status.progress * 100)}%, {status.state}
          {status.remaining != null && <><br />About {fmtDuration(status.remaining)} left, {fmtDuration(status.elapsed ?? 0)} so far</>}
        </p>
      )}
      {status?.state === "done" && (
        <p>
          Done{status.width ? ` (${status.width}×${status.height} @ ${status.fps}fps)` : ""}{status.elapsed ? ` in ${fmtDuration(status.elapsed)}` : ""}:{" "}
          <a className="mtf-link" href={videoUrl(projectId, status.clip ?? false)} download>Download {status.clip ? "preview" : "MP4"}</a>
        </p>
      )}
      {status?.state === "error" && <p className="error">Render failed: {status.error}</p>}
      {error && <p className="error">{error}</p>}
    </>
  );
}
