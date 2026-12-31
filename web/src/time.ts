export const fmtTime = (seconds: number): string => {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};

/** m:ss.cc for places where hundredths matter, such as lyric timing: 65.24 reads 1:05.24. */
export const fmtClock = (seconds: number): string => {
  // Whole hundredths first, so 59.996 carries into the next minute instead of printing 0:59.100.
  const cs = Math.max(0, Math.round(seconds * 100));
  return `${Math.floor(cs / 6000)}:${String(Math.floor((cs % 6000) / 100)).padStart(2, "0")}.${String(cs % 100).padStart(2, "0")}`;
};

export const fmtRange = (start: number, end: number): string => `${fmtTime(start)}–${fmtTime(end)}`;

/** How long something takes, for people: "40 s", "12 min", "2 h 40 min". Long ones are rounded, since they are never exact. */
export const fmtDuration = (seconds: number): string => {
  if (seconds < 55) return `${Math.max(5, Math.round(seconds / 5) * 5)} s`;
  const m = seconds < 1200 ? Math.max(1, Math.round(seconds / 60)) : seconds < 7200 ? Math.round(seconds / 300) * 5 : Math.round(seconds / 600) * 10;
  if (m < 60) return `${m} min`;
  if (m >= 600) return `${Math.round(m / 60)} h`;
  return `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}`;
};

export const fmtDurationRange = (low: number, high: number): string => {
  const [a, b] = [fmtDuration(low), fmtDuration(high)];
  return a === b ? `about ${a}` : `${a} to ${b}`;
};
