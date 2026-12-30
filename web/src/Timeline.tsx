import type { PlayerRef } from "@remotion/player";
import { type RefObject, useEffect, useRef } from "react";
import type { AnalysisData, Scene } from "../../shared/types";
import { placeById, placePicture } from "./locations";
import { fmtTime } from "./time";

type Props = {
  analysis: AnalysisData;
  scenes: Scene[];
  /** Whether scenes are filmed in photographed places, so their pictures can stand for them. */
  filmed: boolean;
  selected: number;
  onSelect: (i: number) => void;
  player: RefObject<PlayerRef | null>;
  fps: number;
};

/** The whole song along the bottom of the window: sections to select, loudness, and the preview's playhead. */
export function Timeline({ analysis, scenes, filmed, selected, onSelect, player, fps }: Props) {
  const head = useRef<HTMLDivElement>(null);
  const clock = useRef<HTMLSpanElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const { duration, sections, rms } = analysis;

  // Moved directly rather than through state: it changes every frame while playing.
  useEffect(() => {
    const p = player.current;
    if (!p) return;
    const show = (frame: number) => {
      const t = frame / fps;
      if (head.current) head.current.style.left = `${Math.min(t / duration, 1) * 100}%`;
      if (clock.current) clock.current.textContent = `${fmtTime(t)} / ${fmtTime(duration)}`;
    };
    const onFrame = (e: { detail: { frame: number } }) => show(e.detail.frame);
    show(p.getCurrentFrame());
    p.addEventListener("frameupdate", onFrame);
    return () => p.removeEventListener("frameupdate", onFrame);
  }, [player, fps, duration]);

  useEffect(() => {
    const c = canvas.current;
    const ctx = c?.getContext("2d");
    if (!c || !ctx) return;
    ctx.clearRect(0, 0, c.width, c.height);
    ctx.fillStyle = "rgba(184,192,185,0.35)";
    for (let x = 0; x < c.width; x++) {
      const v = rms[Math.floor((x / c.width) * rms.length)] ?? 0;
      ctx.fillRect(x, c.height * (1 - v), 1, c.height * v);
    }
  }, [rms]);

  return (
    <footer className="timeline" aria-label="Song timeline">
      <span ref={clock} className="time" />
      <div
        className="track"
        onClick={(e) => {
          const box = e.currentTarget.getBoundingClientRect();
          player.current?.seekTo(Math.round(((e.clientX - box.left) / box.width) * duration * fps));
        }}
      >
        {sections.map((s, i) => {
          const scene = scenes.find((x) => x.section_ref === i);
          const place = filmed ? placeById(scene?.location) : undefined;
          return (
            <button
              key={i}
              className={`clip${i === selected ? " on" : ""}${scene ? "" : " bare"}`}
              aria-pressed={i === selected}
              title={`${s.label}, ${fmtTime(s.start)} to ${fmtTime(s.end)}`}
              style={{ left: `${(s.start / duration) * 100}%`, width: `${((s.end - s.start) / duration) * 100}%`, backgroundImage: place && `linear-gradient(#0a0c10b0, #0a0c10b0), url(${placePicture(place.id)})` }}
              onClick={() => onSelect(i)}
            >
              {s.label}
            </button>
          );
        })}
        <canvas ref={canvas} width={1200} height={22} />
        <div ref={head} className="playhead" />
      </div>
    </footer>
  );
}
