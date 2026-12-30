import type { Line, Lyrics } from "../../shared/types";

const round = (t: number) => Math.round(Math.max(t, 0) * 1000) / 1000;
const MIN_LINE_S = 0.05;

/** A line's bounds are the extent of its words: the video shows a line from its start to its end, so a word outside them would never be seen. */
export function withBounds(line: Line): Line {
  const words = line.words ?? [];
  if (!words.length) return line;
  return { ...line, start: Math.min(...words.map((w) => w.start)), end: Math.max(...words.map((w) => w.end)) };
}

/**
 * Moves/rescales a line to [start, end], scaling its word times proportionally. The scale comes from the words' own
 * extent, not the line's stored span, so a line whose span had gone stale can't multiply its words by a huge factor.
 */
export function setLineTimes(line: Line, start: number, end: number): Line {
  const s = round(start);
  const e = round(Math.max(end, s + MIN_LINE_S));
  const words = line.words ?? [];
  if (!words.length) return { ...line, start: s, end: e };
  const first = Math.min(...words.map((w) => w.start));
  const extent = Math.max(...words.map((w) => w.end)) - first;
  const n = words.length;
  const moved = words.map((w, i) =>
    // Words with no extent between them (all collapsed) are spread evenly instead.
    extent > 1e-3
      ? { ...w, start: round(s + ((w.start - first) * (e - s)) / extent), end: round(s + ((w.end - first) * (e - s)) / extent) }
      : { ...w, start: round(s + (i * (e - s)) / n), end: round(s + ((i + 1) * (e - s)) / n) },
  );
  return withBounds({ ...line, words: moved });
}

/** Moves one word's start (its end stays unless it would be before the start), and the line's bounds follow. */
export function setWordStart(line: Line, index: number, start: number): Line {
  const s = round(start);
  return withBounds({ ...line, words: line.words?.map((w, i) => (i === index ? { ...w, start: s, end: Math.max(w.end, s + 0.02) } : w)) });
}

export function updateLine(lyrics: Lyrics, i: number, line: Line): Lyrics {
  return { lines: lyrics.lines.map((l, j) => (j === i ? line : l)) };
}

/** Cuts a line off at t, leaving the times of the words before it alone (rescaling them would squash the whole line). */
export function trimLineTo(line: Line, t: number): Line {
  if (!line.words?.length) return { ...line, end: Math.min(line.end, Math.max(t, line.start)) };
  const cut = Math.max(t, line.start);
  return withBounds({ ...line, words: line.words.map((w) => ({ ...w, start: Math.min(w.start, cut), end: Math.min(w.end, cut) })) });
}

/** Tap-to-sync: line i starts at t, keeping its duration and trimming the previous line to t. */
export function tapLine(lyrics: Lyrics, i: number, t: number): Lyrics {
  const line = lyrics.lines[i];
  const moved = setLineTimes(line, t, t + (line.end - line.start));
  const lines = lyrics.lines.map((l, j) => (j === i ? moved : l));
  const prev = lines[i - 1];
  if (prev && prev.end > moved.start) lines[i - 1] = trimLineTo(prev, moved.start);
  return { lines };
}

export function nudge(line: Line, deltaStart: number, deltaEnd: number): Line {
  return setLineTimes(line, line.start + deltaStart, line.end + deltaEnd);
}

const squash = (text: string) => text.trim().split(/\s+/).join(" ");

/**
 * Corrects a line's words without timing it again. Words that stay keep their times; if the number of words changes, the
 * new ones share the time of those they replace (or, when words are only added, of the word beside them).
 */
export function setLineText(line: Line, text: string): Line {
  const next = squash(text);
  const old = line.words ?? [];
  if (!next || next === squash(line.text)) return line;
  const words = next.split(" ");
  if (!old.length) return { ...line, text: next };
  if (words.length === old.length) return { ...line, text: next, words: old.map((w, i) => ({ ...w, text: words[i] })) };
  const shorter = Math.min(words.length, old.length);
  let head = 0;
  while (head < shorter && words[head] === old[head].text) head++;
  let tail = 0;
  while (tail < shorter - head && words[words.length - 1 - tail] === old[old.length - 1 - tail].text) tail++;
  if (head + tail === old.length) {
    if (head) head--;
    else tail--;
  }
  const gone = old.slice(head, old.length - tail);
  const fresh = words.slice(head, words.length - tail);
  const from = gone[0]?.start ?? 0;
  const each = gone.length ? (gone[gone.length - 1].end - from) / fresh.length : 0;
  const made = fresh.map((w, i) => ({ start: round(from + i * each), end: round(from + (i + 1) * each), text: w, low_confidence: gone.some((g) => g.low_confidence) }));
  return withBounds({ ...line, text: next, words: [...old.slice(0, head), ...made, ...old.slice(old.length - tail)] });
}

/** The same correction in the typed lyrics, so timing them again later doesn't bring the mistake back. Tags and blank lines stay. */
export function correctTyped(typed: string, lyrics: Lyrics, i: number, text: string): string {
  const was = squash(lyrics.lines[i].text);
  // A repeated line (a chorus) is matched by which repeat it is.
  let skip = lyrics.lines.slice(0, i).filter((l) => squash(l.text) === was).length;
  return typed
    .split("\n")
    .map((raw) => {
      const tags = raw.match(/^(\s*\[[^\]]*\])*\s*/)![0];
      return squash(raw.slice(tags.length)) === was && skip-- === 0 ? tags + squash(text) : raw;
    })
    .join("\n");
}
