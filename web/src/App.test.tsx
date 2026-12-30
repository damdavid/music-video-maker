// @vitest-environment happy-dom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

vi.mock("@remotion/player", async () => {
  const { forwardRef, useImperativeHandle } = await import("react");
  return {
    Player: forwardRef((_: object, ref) => {
      useImperativeHandle(ref, () => ({ seekTo: vi.fn(), pause: vi.fn(), getCurrentFrame: () => 60, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
      return <div data-testid="player" />;
    }),
  };
});
vi.mock("video/src/MusicVideo", () => ({ MusicVideo: () => null }));
vi.mock("./LrcEditor", () => ({ LrcEditor: () => <div>timing editor</div> }));

import { App } from "./App";

const COLORS = { body: "#e0b090", hair: "#2a1a14", top: "#3b6ea8", bottom: "#222a44", accent: "#f1c40f" };
const project = { id: "p1", lyrics_text: "la", meta: { title: "Night Drive", artist: "Someone" }, settings: { renderer: "blender", quality: "standard" }, section_descriptions: ["a road", ""], pictures: {} };
const analysis = { duration: 20, bpm: 120, key: "C", beats: [], downbeats: [0, 2], rms: [0.1, 0.5], low: [0], mid: [0], high: [0], sections: [{ start: 0, end: 10, label: "Verse" }, { start: 10, end: 20, label: "Chorus" }] };
const board = {
  illustration: "library",
  treatment: "One long walk.",
  cast: [{ id: "hero", name: "Ana", colors: COLORS }, { id: "friend", name: "Bo", colors: COLORS }],
  scenes: [{ section_ref: 0, setting: "road", location: "rural_asphalt_road", time_of_day: "day", description: "Ana walks", characters: [{ character_id: "hero", action: "walk", looks_at: "friend" }, { character_id: "friend", action: "idle" }], shots: [{ size: "wide", angle: "eye", move: "track", subject: "friend", hold: 1 }] }],
};
const lyrics = { lines: [{ start: 1, end: 2, text: "la la" }] };

let calls: { method: string; url: string; body: unknown }[];
let answers: Record<string, unknown>;
let root: Root;
let host: HTMLElement;

beforeEach(async () => {
  vi.useFakeTimers();
  (globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;
  HTMLCanvasElement.prototype.getContext = (() => new Proxy({}, { get: () => () => {}, set: () => true })) as never;
  calls = [];
  answers = {
    "GET /api/projects": [{ id: "p1", title: "Night Drive", artist: "Someone", path: "/tmp/p1", modified: 1, has_analysis: true }],
    "GET /api/projects/p1": project,
    "GET /api/projects/p1/analysis": analysis,
    "GET /api/projects/p1/lyrics": lyrics,
    "GET /api/projects/p1/storyboard": board,
    "GET /api/realism": { ready: false, blender: true, downloading: false, stage: "", progress: 0 },
  };
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? "GET";
    const body = typeof init.body === "string" && init.body.startsWith("{") || String(init.body).startsWith("[") ? JSON.parse(init.body as string) : init.body;
    calls.push({ method, url, body });
    const key = `${method} ${url}`;
    if (method === "PUT" && !(key in answers)) return new Response(JSON.stringify(body ?? {}));
    return key in answers ? new Response(JSON.stringify(answers[key])) : new Response("{}", { status: 404 });
  });
  host = document.body.appendChild(document.createElement("div"));
  root = createRoot(host);
  await act(async () => root.render(<App />));
  await settle(0);
});
afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const settle = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
const button = (text: string) => {
  const all = [...document.querySelectorAll("button")];
  const found = all.find((b) => b.textContent!.trim() === text) ?? all.find((b) => b.textContent!.includes(text));
  if (!found) throw new Error(`no button "${text}" among: ${all.map((b) => b.textContent).join(" | ")}`);
  return found;
};
const click = async (text: string) => {
  await act(async () => button(text).click());
  await settle(0);
};
const field = (label: string) => {
  const found = [...document.querySelectorAll("label")].find((l) => l.textContent!.trim().startsWith(label));
  const input = found?.querySelector("select, input, textarea");
  if (!input) throw new Error(`no field "${label}"`);
  return input as HTMLSelectElement;
};
const change = async (el: HTMLSelectElement | HTMLInputElement | HTMLTextAreaElement, value: string) => {
  await act(async () => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value")!.set!.call(el, value);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
};
const saved = (path: string) => calls.filter((c) => c.method === "PUT" && c.url === `/api/projects/p1/${path}`);

test("starts on a new video, realistic by default, with the earlier projects beside it", () => {
  expect(host.textContent).toContain("New video");
  expect(host.textContent).toContain("Night Drive");
  expect(button("Realistic film").getAttribute("aria-checked")).toBe("true");
  expect(host.textContent).toContain("about 280 MB");
});

test("opening a project shows its story and saves nothing by itself", async () => {
  await click("Night Drive");
  expect(host.textContent).toContain("Ana walks");
  expect(host.textContent).toContain("Country road in spring");
  await settle(5000);
  expect(calls.filter((c) => c.method !== "GET")).toEqual([]);
});

test("a scene change saves on its own, once typing stops", async () => {
  await click("Night Drive");
  await change(field("Lighting"), "golden");
  expect(saved("storyboard")).toHaveLength(0);
  await settle(1000);
  expect(saved("storyboard")).toHaveLength(1);
  expect((saved("storyboard")[0].body as typeof board).scenes[0]).toMatchObject({ lighting: "golden", location: "rural_asphalt_road" });
  expect(host.textContent).toContain("All changes saved");
});

test("selecting a section anywhere changes what the inspector edits", async () => {
  await click("Night Drive");
  const clip = [...document.querySelectorAll<HTMLButtonElement>(".clip")][1];
  await act(async () => clip.click());
  expect(document.querySelector(".inspector h2")!.textContent).toBe("Chorus");
  await click("Add a scene");
  await settle(1000);
  expect((saved("storyboard")[0].body as typeof board).scenes.map((s) => s.section_ref)).toEqual([0, 1]);
});

test("picking a place sets what the place decides", async () => {
  await click("Night Drive");
  await click("Change place");
  expect(document.querySelectorAll(".place").length).toBeGreaterThan(3);
  await change(document.querySelector<HTMLSelectElement>("[aria-label='Kind of place']")!, "shore");
  await act(async () => document.querySelector<HTMLButtonElement>(".place")!.click());
  expect(document.querySelector(".place")).toBeNull();
  await settle(1000);
  expect((saved("storyboard")[0].body as typeof board).scenes[0].setting).toBe("shore");
});

test("removing someone removes everything that pointed at them", async () => {
  await click("Night Drive");
  await click("Cast (2)");
  await act(async () => [...document.querySelectorAll<HTMLButtonElement>(".cards .card button")].filter((b) => b.textContent === "Remove")[1].click());
  await settle(1000);
  const scene = (saved("storyboard")[0].body as typeof board).scenes[0];
  expect(scene.characters).toHaveLength(1);
  expect(scene.characters[0].looks_at).toBeNull();
  expect(scene.shots[0].subject).toBeNull();
});

test("shots can be added and reordered", async () => {
  await click("Night Drive");
  await click("Shots");
  await click("Add a shot");
  await act(async () => document.querySelector<HTMLButtonElement>("[aria-label='Move shot 2 earlier']")!.click());
  await settle(1000);
  expect((saved("storyboard").at(-1)!.body as typeof board).scenes[0].shots.map((s) => s.size)).toEqual(["medium", "wide"]);
});

test("a direction is kept while typing and saved after a pause", async () => {
  await click("Night Drive");
  await change(field("Your direction"), "a road at dawn");
  await settle(800);
  expect(saved("section-descriptions")[0].body).toEqual(["a road at dawn", ""]);
  expect(host.textContent).toContain("The direction has changed");
});

test("video settings are reachable from every step, and only show what the kind of video uses", async () => {
  await click("Night Drive");
  for (const step of ["Song", "Lyrics", "Look", "Render"]) {
    await act(async () => [...document.querySelectorAll<HTMLButtonElement>(".rail button")].find((b) => b.textContent!.includes(step))!.click());
    expect(document.querySelector("h1")!.textContent).toBe(step);
  }
  await click("Video settings");
  const drawer = document.querySelector(".drawer")!;
  expect(drawer.textContent).toContain("Quality");
  expect(drawer.textContent).not.toContain("Motion blur");
  await click("Drawn animation");
  expect(drawer.textContent).toContain("Motion blur");
  await settle(1000);
  expect(saved("settings")[0].body).toMatchObject({ renderer: "remotion" });
  await act(async () => window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" })));
  expect(document.querySelector(".drawer")).toBeNull();
});

test("nothing is saved over the storyboard while the server draws into it", async () => {
  answers["GET /api/projects/p1/storyboard/illustrate"] = { state: "running", stage: "drawing", progress: 0.2 };
  await click("Night Drive");
  await change(field("Lighting"), "moody");
  await settle(3000);
  expect(saved("storyboard")).toHaveLength(0);
  answers["GET /api/projects/p1/storyboard/illustrate"] = { state: "done", stage: "done", progress: 1 };
  await settle(4000);
  await settle(1000);
  expect((saved("storyboard").at(-1)!.body as typeof board).scenes[0]).toMatchObject({ lighting: "moody" });
});

test("a failed save is said out loud", async () => {
  await click("Night Drive");
  const real = globalThis.fetch;
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => (init.method === "PUT" ? new Response('{"detail":"disk full"}', { status: 500 }) : real(url, init)));
  await change(field("Lighting"), "neon");
  await settle(1000);
  expect(host.textContent).toContain("Couldn't save: 500: disk full");
});
