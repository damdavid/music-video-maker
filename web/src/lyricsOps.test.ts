import { expect, test } from "vitest";
import { correctTyped, setLineText } from "./lyricsOps";

const line = (text: string) => ({ start: 1, end: 1 + text.split(" ").length, text, words: text.split(" ").map((w, i) => ({ start: 1 + i, end: 2 + i, text: w, low_confidence: false })) });
const times = (l: ReturnType<typeof setLineText>) => l.words!.map((w) => [w.text, w.start, w.end]);

test("a corrected word keeps its time, and so do the rest", () => {
  const fixed = setLineText(line("Abinidi stood alone"), "  Abinadi stood  alone ");
  expect(fixed.text).toBe("Abinadi stood alone");
  expect(times(fixed)).toEqual([["Abinadi", 1, 2], ["stood", 2, 3], ["alone", 3, 4]]);
});

test("splitting, joining, adding and removing words only touches the words around them", () => {
  expect(times(setLineText(line("I can not go"), "I cannot go"))).toEqual([["I", 1, 2], ["cannot", 2, 4], ["go", 4, 5]]);
  expect(times(setLineText(line("we goon now"), "we go on now"))).toEqual([["we", 1, 2], ["go", 2, 2.5], ["on", 2.5, 3], ["now", 3, 4]]);
  expect(times(setLineText(line("hold on"), "hold on tight"))).toEqual([["hold", 1, 2], ["on", 2, 2.5], ["tight", 2.5, 3]]);
  expect(times(setLineText(line("hold on"), "oh hold on"))).toEqual([["oh", 1, 1.5], ["hold", 1.5, 2], ["on", 2, 3]]);
  expect(times(setLineText(line("oh hold on"), "hold on"))).toEqual([["hold", 2, 3], ["on", 3, 4]]);
});

test("an empty correction changes nothing, and a line without word times just gets its text", () => {
  const l = line("hold on");
  expect(setLineText(l, "  ")).toBe(l);
  expect(setLineText({ start: 1, end: 2, text: "hld on" }, "hold on")).toEqual({ start: 1, end: 2, text: "hold on" });
});

test("the typed lyrics get the same correction, in the same repeat, with their tags kept", () => {
  const typed = "[A]\nI leen on Him\n\n[B] I  leen on Him\nother";
  const lyrics = { lines: [line("I leen on Him"), line("I leen on Him"), line("other")] };
  expect(correctTyped(typed, lyrics, 1, "I lean on Him")).toBe("[A]\nI leen on Him\n\n[B] I lean on Him\nother");
  expect(correctTyped("something else", lyrics, 0, "I lean on Him")).toBe("something else");
});
