import { describe, expect, it } from "vitest";
import { SLIDE_FADE_S, slideCuts, slideLayers, slideTransform } from "./pictures";

const downbeats = Array.from({ length: 30 }, (_, i) => i * 2); // a bar every 2 s

describe("slideCuts", () => {
  it("cuts on downbeats, at least 5 s apart", () => {
    const cuts = slideCuts(downbeats, 60, 3);
    expect(cuts.slice(0, 4)).toEqual([0, 6, 12, 18]);
    cuts.slice(1).forEach((c, i) => expect(c - cuts[i]).toBeGreaterThanOrEqual(5));
    cuts.forEach((c) => expect(c === 0 || downbeats.includes(c)).toBe(true));
  });

  it("leaves the last slide room to show, instead of cutting just before the end", () => {
    const cuts = slideCuts(downbeats, 60, 3);
    expect(60 - cuts[cuts.length - 1]).toBeGreaterThanOrEqual(5);
  });

  it("never cuts a single picture", () => {
    expect(slideCuts(downbeats, 60, 1)).toEqual([0]);
    expect(slideCuts(downbeats, 60, 0)).toEqual([0]);
  });

  it("falls back to a steady pace when no downbeats were found", () => {
    expect(slideCuts([], 30, 2)).toEqual([0, 6, 12, 18, 24]);
  });
});

describe("slideLayers", () => {
  const cuts = [0, 6, 12];

  it("shows the first slide at full strength from the start", () => {
    expect(slideLayers(cuts, 2, 20, 0)).toEqual([{ cut: 0, picture: 0, opacity: 1, progress: 0, dir: 1 }]);
  });

  it("fades the next slide in over the last one, then leaves it alone", () => {
    const mid = slideLayers(cuts, 2, 20, 6 + SLIDE_FADE_S / 2);
    expect(mid.map((l) => l.picture)).toEqual([0, 1]);
    expect(mid[0].opacity).toBe(1);
    expect(mid[1].opacity).toBeCloseTo(0.5, 9);
    expect(slideLayers(cuts, 2, 20, 6 + SLIDE_FADE_S + 0.1).map((l) => l.picture)).toEqual([1]);
  });

  it("cycles back to the first picture when there are more cuts than pictures", () => {
    expect(slideLayers(cuts, 2, 20, 15).map((l) => l.picture)).toEqual([0]);
  });

  it("holds a slide's pose while it fades out, and runs the last slide to the end", () => {
    expect(slideLayers(cuts, 3, 20, 6.2)[0].progress).toBe(1);
    expect(slideLayers(cuts, 3, 20, 20)[0].progress).toBe(1);
    expect(slideLayers(cuts, 3, 20, 16)[0].progress).toBeCloseTo(0.5, 9);
  });

  it("has nothing to show without pictures", () => {
    expect(slideLayers(cuts, 0, 20, 5)).toEqual([]);
  });
});

describe("slideTransform", () => {
  it("always zooms past the frame, even with the drift at its widest, so no edge shows", () => {
    for (const progress of [0, 0.5, 1]) {
      for (const dir of [1, -1] as const) {
        const m = /translateX\((-?[\d.]+)%\) scale\(([\d.]+)\)/.exec(slideTransform({ progress, dir }))!;
        const margin = ((Number(m[2]) - 1) / 2) * 100;
        expect(Math.abs(Number(m[1]))).toBeLessThan(margin);
      }
    }
  });
});
