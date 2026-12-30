import { describe, expect, it } from "vitest";
import { cardPhase, panStyle } from "./TitleCard";

describe("cardPhase", () => {
  it("fades in, holds and fades out over the opening window, and then is gone", () => {
    expect(cardPhase(0, 100, 6, 0)?.opacity).toBe(0);
    expect(cardPhase(3, 100, 6, 0)?.opacity).toBe(1);
    expect(cardPhase(5.9, 100, 6, 0)!.opacity).toBeLessThan(0.2);
    expect(cardPhase(6, 100, 6, 0)).toBeNull();
  });

  it("shows a closing card only when it has a window", () => {
    expect(cardPhase(98, 100, 4, 0)).toBeNull();
    expect(cardPhase(98, 100, 4, 4)?.window).toBe(4);
    expect(cardPhase(98, 100, 4, 2.5)?.window).toBe(2.5);
    expect(cardPhase(96, 100, 4, 2.5)).toBeNull();
  });

  it("shows no opening card when it has no window", () => {
    expect(cardPhase(0.5, 100, 0, 4)).toBeNull();
  });

  it("uses a faster fade on a short window so it still holds at full opacity", () => {
    expect(cardPhase(1.0, 100, 2, 0)?.opacity).toBe(1);
  });
});

describe("panStyle", () => {
  it("fills the frame as it is when not panning", () => {
    expect(panStyle(null)).toMatchObject({ inset: 0, width: "100%", height: "100%" });
  });

  it("starts with the picture's bottom at the frame's bottom and ends with its top at the frame's top", () => {
    const start = panStyle(0);
    // 115% tall and 15% above the top: it ends exactly at the frame's bottom edge, and the picture shows its own bottom.
    expect(parseFloat(String(start.top)) + parseFloat(String(start.height))).toBeCloseTo(100, 9);
    expect(start.objectPosition).toBe("50% 100%");
    const end = panStyle(1);
    expect(parseFloat(String(end.top))).toBeCloseTo(0, 9);
    expect(end.objectPosition).toBe("50% 0%");
  });

  it("moves steadily, never leaving the frame uncovered", () => {
    let last = Number.NEGATIVE_INFINITY;
    for (let p = 0; p <= 1.0001; p += 0.1) {
      const s = panStyle(Math.min(p, 1));
      const top = parseFloat(String(s.top));
      expect(top).toBeGreaterThan(last);
      expect(top).toBeLessThanOrEqual(0);
      expect(top + parseFloat(String(s.height))).toBeGreaterThanOrEqual(100 - 1e-9);
      last = top;
    }
  });
});
