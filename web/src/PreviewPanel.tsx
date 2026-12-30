import { Player, type PlayerRef } from "@remotion/player";
import { type ComponentProps, type RefObject, useEffect, useState } from "react";
import { MusicVideo } from "video/src/MusicVideo";
import { errorMessage, renderStill } from "./api";
import { useAlive } from "./jobs";
import { Tabs } from "./Tabs";
import { fmtTime } from "./time";

type Props = {
  projectId: string;
  player: RefObject<PlayerRef | null>;
  inputProps: ComponentProps<typeof MusicVideo>;
  duration: number;
  fps: number;
  width: number;
  height: number;
  /** The realistic renderer has no live preview, so single finished frames are made on request. */
  filmed: boolean;
  /** Saves pending edits, so a frame shows what's on screen. */
  flush: () => Promise<void>;
};

export function PreviewPanel({ projectId, player, inputProps, duration, fps, width, height, filmed, flush }: Props) {
  const [view, setView] = useState<"live" | "frame">("live");
  const [frame, setFrame] = useState<{ url: string; at: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const alive = useAlive();
  useEffect(() => () => { if (frame) URL.revokeObjectURL(frame.url); }, [frame]);

  const film = async () => {
    const at = (player.current?.getCurrentFrame() ?? 0) / fps;
    player.current?.pause();
    setView("frame");
    setBusy(true);
    setError("");
    try {
      await flush();
      const blob = await renderStill(projectId, at);
      if (alive.current) setFrame({ url: URL.createObjectURL(blob), at });
    } catch (e) {
      if (alive.current) setError(errorMessage(e));
    } finally {
      if (alive.current) setBusy(false);
    }
  };

  // A tall picture is limited by height, a wide one by the panel.
  const box = { width: `min(100%, calc(var(--preview-h) * ${width / height}))`, aspectRatio: `${width} / ${height}` };
  const showFrame = filmed && view === "frame";
  return (
    <section className="preview" aria-label="Preview">
      {filmed && (
        <div className="row tight preview-bar">
          <Tabs label="Preview" value={view} onChange={setView} tabs={[["live", "Timing sketch"], ["frame", "Real frame"]]} />
          <button className="btn btn-secondary btn-small" disabled={busy} onClick={film}>{busy ? "Filming…" : "Film this moment"}</button>
        </div>
      )}
      <div className="screen" style={{ ...box, display: showFrame ? "none" : undefined }}>
        <Player ref={player} component={MusicVideo} inputProps={inputProps} durationInFrames={Math.max(1, Math.ceil(duration * fps))} compositionWidth={width} compositionHeight={height} fps={fps} controls style={{ width: "100%", height: "100%" }} />
      </div>
      {showFrame && (
        <div className="screen" style={box}>
          {frame ? <img src={frame.url} alt={`The finished video at ${fmtTime(frame.at)}`} style={{ opacity: busy ? 0.4 : 1 }} /> : !busy && <p className="hint">Move the playhead to a moment, then press Film this moment.</p>}
          {busy && <p className="hint over">Filming this moment. The first frame in a new place also downloads it.</p>}
          {frame && !busy && <span className="time stamp">{fmtTime(frame.at)}</span>}
        </div>
      )}
      {filmed && view === "live" && <p className="hint">A drawn sketch, to check timing and lyrics. The video itself is filmed.</p>}
      {error && <p className="error">{error}</p>}
    </section>
  );
}
