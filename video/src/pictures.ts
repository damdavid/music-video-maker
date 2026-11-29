import { clamp, lastStartedIndex } from "./timing";

/** A picture to draw: its URL for the browser, and its file path for Blender (unused here). */
export type PictureRef = { src: string; path?: string };
export type PictureProps = { cover: PictureRef | null; slides: PictureRef[] };

/** A slide holds at least this long before the next cut, so a quick bar of music doesn't flip through pictures. */
const MIN_SLIDE_S = 5;
/** How long the next slide takes to fade in over the last one. */
export const SLIDE_FADE_S = 0.8;
/** Ken Burns: the picture is always a little larger than the frame so its drift never shows an edge. */
const ZOOM_FROM = 1.06;
const ZOOM_TO = 1.14;
const DRIFT = 0.02;

/** When each slide starts: on downbeats, at least MIN_SLIDE_S apart (every MIN_SLIDE_S + 1 s if there are none). A single picture never cuts. */
export function slideCuts(downbeats: number[], duration: number, count: number): number[] {
  const cuts = [0];
  if (count < 2) return cuts;
  const ok = (t: number, last: number) => t - last >= MIN_SLIDE_S && duration - t >= MIN_SLIDE_S;
  if (downbeats.length === 0) {
    for (let t = MIN_SLIDE_S + 1; duration - t >= MIN_SLIDE_S; t += MIN_SLIDE_S + 1) cuts.push(t);
    return cuts;
  }
  for (const d of downbeats) if (ok(d, cuts[cuts.length - 1])) cuts.push(d);
  return cuts;
}

export type SlideLayer = {
  /** Which cut this slide began at; a stable identity, so a slide isn't reloaded when the one over it finishes fading in. */
  cut: number;
  /** Which picture, cycling through the slides in order. */
  picture: number;
  opacity: number;
  /** 0..1 through the slide's own time; holds at 1 once the slide has ended (the one fading out keeps its pose). */
  progress: number;
  /** Alternates, so neighbouring slides drift in opposite directions. */
  dir: 1 | -1;
};

/** The slides on screen at t, bottom first: the last one while the new one fades in over it. */
export function slideLayers(cuts: number[], count: number, duration: number, t: number): SlideLayer[] {
  if (count < 1) return [];
  const k = Math.max(0, lastStartedIndex(cuts, t));
  const layer = (i: number, opacity: number): SlideLayer => {
    const end = cuts[i + 1] ?? duration;
    return { cut: i, picture: i % count, opacity, progress: clamp((t - cuts[i]) / Math.max(end - cuts[i], 1e-3)), dir: i % 2 ? -1 : 1 };
  };
  const fadeIn = k === 0 ? 1 : clamp((t - cuts[k]) / SLIDE_FADE_S);
  return fadeIn < 1 ? [layer(k - 1, 1), layer(k, fadeIn)] : [layer(k, 1)];
}

/** The CSS transform for a slide at its progress: a slow push in with a sideways drift. */
export function slideTransform({ progress, dir }: Pick<SlideLayer, "progress" | "dir">): string {
  const zoom = ZOOM_FROM + (ZOOM_TO - ZOOM_FROM) * progress;
  return `translateX(${(dir * DRIFT * (progress - 0.5) * 100).toFixed(3)}%) scale(${zoom.toFixed(4)})`;
}
