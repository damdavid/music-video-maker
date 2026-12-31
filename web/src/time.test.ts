import { expect, test } from "vitest";
import { fmtDuration, fmtDurationRange } from "./time";

test("durations read as people say them", () => {
  const cases: [number, string][] = [[0, "5 s"], [42, "40 s"], [54, "55 s"], [58, "1 min"], [150, "3 min"], [1190, "20 min"], [3590, "1 h"], [4800, "1 h 20 min"], [7199, "2 h"], [9500, "2 h 40 min"], [35990, "10 h"], [90000, "25 h"]];
  for (const [s, text] of cases) expect(fmtDuration(s)).toBe(text);
  expect(fmtDurationRange(3600, 7200)).toBe("1 h to 2 h");
  expect(fmtDurationRange(3600, 3620)).toBe("about 1 h");
});
