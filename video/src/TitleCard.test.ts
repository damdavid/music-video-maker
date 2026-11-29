import { describe, expect, it } from "vitest";
import { cardPhase } from "./TitleCard";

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
