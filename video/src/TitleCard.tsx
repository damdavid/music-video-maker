import type { CSSProperties } from "react";
import { AbsoluteFill, Img, useVideoConfig } from "remotion";
import type { Meta } from "../../shared/types";
import { background, brightestAccent, foreground, hexToHsl } from "./color";
import { easeInOutSine } from "./easing";
import { canWrite } from "./strokeFont";
import { StrokeWriting } from "./StrokeWriting";
import { clamp, fadeEnvelope, TITLE_CARD_S as CARD_S } from "./timing";

type Props = {
  meta: Meta;
  t: number;
  duration: number;
  palette: string[];
  fontFamily: string;
  /** Cover art shown above the title and artist, on the opening and closing cards alike. */
  cover?: string | null;
  /** "above": a square over the text; "full": the picture fills the frame with the text over it. */
  coverLayout?: "above" | "full";
  /** With a full-screen cover: drift from the bottom of the picture to the top over the card. */
  coverPan?: boolean;
  /** Write the title with a pen instead of setting it in type. */
  handwritten?: boolean;
  /** Seconds the opening card holds (default 4, 0 for none); a lyric video holds it through the intro. */
  openFor?: number;
  /** Seconds the closing card holds, ending with the video (default 4, 0 for none). */
  closeFor?: number;
};

/** Extra picture height, as a fraction of the frame, that a panning cover gets so even a wide picture has somewhere to travel. */
export const PAN_EXTRA = 0.15;

/**
 * A full-screen cover, or one panning from its bottom (progress 0) to its top (1). The picture is a little taller than the frame
 * and slides down over it while its own overflow (a tall picture) scrolls, so it always starts bottom-aligned and ends top-aligned.
 */
export function panStyle(progress: number | null): CSSProperties {
  if (progress === null) return { position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "cover" };
  return { position: "absolute", left: 0, width: "100%", height: `${(1 + PAN_EXTRA) * 100}%`, top: `${-PAN_EXTRA * (1 - progress) * 100}%`, objectFit: "cover", objectPosition: `50% ${(1 - progress) * 100}%` };
}

/** The card's fade at time t and how far into its own window it is, or null when it is not showing. */
export function cardPhase(t: number, duration: number, openFor: number, closeFor: number): { opacity: number; local: number; window: number } | null {
  if (t < openFor) return { opacity: fadeEnvelope(t, 0, openFor, Math.min(0.9, openFor / 3)), local: t, window: openFor };
  if (closeFor > 0 && t > duration - closeFor) return { opacity: fadeEnvelope(t, duration - closeFor, duration, Math.min(0.9, closeFor / 3)), local: t - (duration - closeFor), window: closeFor };
  return null;
}

export const TitleCard = ({ meta, t, duration, palette, fontFamily, cover = null, coverLayout = "above", coverPan = false, handwritten = false, openFor = CARD_S, closeFor = CARD_S }: Props) => {
  const { width, height } = useVideoConfig();
  const phase = cardPhase(t, duration, openFor, closeFor);
  if (!phase || (!meta.title && !meta.artist && !cover)) return null;
  const { opacity, window } = phase;
  // The pen is paced for a 4 s card; a shorter one writes faster so it finishes before the fade.
  const pace = Math.min(1, window / CARD_S);
  const unit = Math.min(width, height);
  const full = !!cover && coverLayout === "full";
  const halo = !full && hexToHsl(background(palette)).l > 55 ? "242,237,227" : "0,0,0";
  const ink = full ? "#f6f1e7" : foreground(palette);
  const local = phase.local;
  const write = (text: string, size: number, from: number, over: number, weight: number) =>
    handwritten && canWrite(text) ? (
      <div style={{ display: "flex", justifyContent: "center", opacity: weight }}>
        <StrokeWriting text={text} progress={easeInOutSine(clamp((local - from * pace) / (over * pace)))} size={size * 1.4} color={ink} ink2={{ color: brightestAccent(palette), dx: size * 0.03, dy: size * 0.02 }} />
      </div>
    ) : null;
  return (
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", opacity, fontFamily, color: ink, textAlign: "center", textShadow: `0 2px 30px rgba(${halo},0.7)` }}>
      {full && (
        <>
          <Img src={cover} style={panStyle(coverPan ? clamp(phase.local / phase.window) : null)} />
          <AbsoluteFill style={{ background: "radial-gradient(ellipse at center, rgba(0,0,0,0.25), rgba(0,0,0,0.6))" }} />
        </>
      )}
      {cover && !full && <Img src={cover} style={{ width: unit * 0.34, height: unit * 0.34, objectFit: "cover", marginBottom: unit * 0.04, borderRadius: unit * 0.01, boxShadow: "0 8px 40px rgba(0,0,0,0.45)" }} />}
      {/* Positioned, so the text paints over a full-frame picture instead of under it. */}
      <div style={{ position: "relative" }}>
        {write(meta.title ?? "", unit * 0.085, 0.2, 1.7, 1) ?? <div style={{ fontSize: unit * 0.085, fontWeight: 700 }}>{meta.title}</div>}
        <div style={{ marginTop: unit * 0.02 }}>
          {write(meta.artist ?? "", unit * 0.04, 1.6, 1, 0.85) ?? <div style={{ fontSize: unit * 0.04, opacity: 0.8 }}>{meta.artist}</div>}
        </div>
      </div>
    </AbsoluteFill>
  );
};
