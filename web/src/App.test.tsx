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
vi.mock("./photo", () => ({ smallPhoto: async () => new Blob(["small"], { type: "image/jpeg" }) }));
vi.mock("./LrcEditor", () => ({ LrcEditor: ({ onText }: { onText: (i: number, text: string) => void }) => <button onClick={() => onText(0, "la lah")}>correct a word</button> }));

import { getApiKey, setApiKey } from "./apiKey";
import { App } from "./App";

const COLORS = { body: "#e0b090", hair: "#2a1a14", top: "#3b6ea8", bottom: "#222a44", accent: "#f1c40f" };
const project = { id: "p1", lyrics_text: "intro\nla la", meta: { title: "Night Drive", artist: "Someone" }, settings: { renderer: "blender", quality: "standard" }, section_descriptions: ["a road", ""], pictures: {} };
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
    const body = typeof init.body === "string" && /^[{[]/.test(init.body) ? JSON.parse(init.body) : init.body;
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
  await act(async () => setApiKey(""));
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

const pickPhoto = async () => {
  const input = document.querySelector<HTMLInputElement>("[aria-label='Photo of a person']")!;
  Object.defineProperty(input, "files", { configurable: true, value: [new File(["big"], "me.jpg", { type: "image/jpeg" })] });
  await act(async () => { input.dispatchEvent(new Event("change", { bubbles: true })); });
  await settle(0);
};

test("someone made from a photo joins the cast under their own id, and their face can be adjusted", async () => {
  await act(async () => setApiKey("sk-ant-test"));
  answers["POST /api/characters/from-photo"] = { id: "person", name: "", hair: "long", colors: COLORS, keep: true, face: { width: 0.4, jaw: 0, nose_width: 0, nose_length: 0, eyes: 0, lips: 0 } };
  await click("Night Drive");
  await click("Cast (2)");
  await pickPhoto();
  const sent = calls.find((c) => c.url === "/api/characters/from-photo")!.body as FormData;
  expect((sent.get("photo") as File).size).toBe(5); // the shrunken copy, not the file that was picked
  const card = [...document.querySelectorAll(".cards .card")][2];
  const jaw = [...card.querySelectorAll("label")].find((l) => l.textContent!.startsWith("Jaw"))!.querySelector("input")!;
  await change(jaw, "0.5");
  await settle(1000);
  const cast = (saved("storyboard").at(-1)!.body as { cast: Record<string, unknown>[] }).cast;
  expect(cast.map((c) => c.id)).toEqual(["hero", "friend", "char_3"]);
  expect(cast[2]).toMatchObject({ hair: "long", keep: true, face: { width: 0.4, jaw: 0.5 } });
});

test("a character's build and looks can be chosen, and put back to natural", async () => {
  await click("Night Drive");
  await click("Cast (2)");
  const card = document.querySelector(".cards .card")!;
  const field = (name: string) => [...card.querySelectorAll("label")].find((l) => l.textContent!.startsWith(name))!;
  await change(field("Weight").querySelector("input")!, "0.4");
  await change(field("Freckles").querySelector("input")!, "0.6");
  await settle(1000);
  const lead = () => (saved("storyboard").at(-1)!.body as { cast: Record<string, unknown>[] }).cast[0];
  expect(lead()).toMatchObject({ weight: 0.4, freckles: 0.6 });
  await act(async () => field("Weight").querySelector("button")!.click());
  await settle(1000);
  expect(lead()).toMatchObject({ weight: null, freckles: 0.6 });
});

const span = (low: number, high: number) => ({ low, likely: (low + high) / 2, high });
const estimated = (basis: string, k = 1) => ({
  machine: "Test chip, 8 cores, 16 GB memory",
  qualities: ["fast", "standard", "film"].map((quality, i) => ({ quality, basis, video: span(3600 * (i + 1) * k, 7200 * (i + 1) * k), clip: span(60, 120) })),
  measuring: null,
});

test("the render step says how long each quality should take, and timing frames sharpens it", async () => {
  const url = "GET /api/projects/p1/render/estimate?clip=30&start=0";
  answers[url] = estimated("none");
  await click("Night Drive");
  await click("Render");
  await settle(1000);
  expect(host.textContent).toContain("2 h to 4 h"); // standard, the chosen one
  expect(host.textContent).toContain("3 h to 6 h"); // film
  expect(host.textContent).toContain("Test chip, 8 cores");
  expect(host.textContent).toContain("Only a rough guess");
  answers["POST /api/projects/p1/render/estimate"] = { state: "running", stage: "timing frames", progress: 0.3 };
  answers[url] = { ...estimated("none"), measuring: { state: "running", stage: "timing frames", progress: 0.5 } };
  await click("Time a few frames");
  expect(host.textContent).toContain("timing frames");
  expect(button("Render the video").disabled).toBe(true);
  answers[url] = { ...estimated("sample", 0.5), measuring: { state: "done", stage: "done", progress: 1 } };
  await settle(3000);
  expect(host.textContent).toContain("1 h to 2 h");
  expect(host.textContent).toContain("Based on frames timed on this computer");
  expect(button("Render the video").disabled).toBe(false);
});

test("a render can be cancelled, and a stalled one says so", async () => {
  answers["GET /api/projects/p1/render"] = { state: "rendering", progress: 0.06, elapsed: 5000, remaining: 5, stalled: true, restarts: 1 };
  await click("Night Drive");
  await click("Render");
  expect(host.textContent).toContain("Stalled");
  expect(host.textContent).not.toContain("5 s left");
  expect(host.textContent).toContain("restarted once");
  answers["POST /api/projects/p1/render/cancel"] = { state: "cancelled", progress: 0.06, elapsed: 5000, kept: 20 };
  answers["GET /api/projects/p1/render"] = answers["POST /api/projects/p1/render/cancel"];
  await click("Cancel");
  expect(host.textContent).toContain("Render cancelled");
  expect(host.textContent).toContain("About 20 s of video is finished and kept");
  expect(button("Render the video").disabled).toBe(false);
});

test("a running render shows the time left, and works without an estimate", async () => {
  answers["GET /api/projects/p1/render"] = { state: "rendering", progress: 0.25, elapsed: 1500, remaining: 4800 };
  await click("Night Drive");
  await click("Render");
  await settle(1000);
  expect(host.textContent).toContain("About 1 h 20 min left, 25 min so far");
  answers["GET /api/projects/p1/render"] = { state: "done", progress: 1, elapsed: 6300 };
  await settle(2000);
  expect(host.textContent).toContain("Done in 1 h 45 min");
});

test("without a key, the photo button says what it needs and offers to add it", async () => {
  await click("Night Drive");
  await click("Cast (");
  expect(button("Create from photo").disabled).toBe(true);
  await click("Add the key");
  await change(document.querySelector<HTMLInputElement>("[role=dialog] input")!, "sk-ant-new");
  await click("Save");
  expect(button("Create from photo").disabled).toBe(false);
  expect(host.textContent).not.toContain("Add the key");
});

test("a corrected word is saved in the timed lyrics and the typed ones, without timing them again", async () => {
  await click("Night Drive");
  await click("Lyrics");
  await click("correct a word");
  await settle(1000);
  expect(saved("lyrics")[0].body).toEqual({ lines: [{ start: 1, end: 2, text: "la lah" }] });
  expect(saved("lyrics-text")[0].body).toBe("intro\nla lah");
  expect(calls.filter((c) => c.url.endsWith("/process") && c.method === "POST")).toHaveLength(0);
});

test("a photo Claude can't use says why and adds nobody", async () => {
  await click("Night Drive");
  await click("Cast (2)");
  const real = globalThis.fetch;
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => (url.endsWith("/from-photo") ? new Response('{"detail":"no person in it"}', { status: 422 }) : real(url, init)));
  await pickPhoto();
  expect(host.textContent).toContain("no person in it");
  expect(host.textContent).toContain("Cast (2)");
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

test("adding the Claude key asks for the key and nothing else", async () => {
  await click("Add Claude API key");
  const dialog = document.querySelector("[role=dialog]")!;
  const input = dialog.querySelector<HTMLInputElement>("input")!;
  expect(dialog.querySelectorAll("input, select")).toHaveLength(1);
  expect(document.activeElement).toBe(input);
  await change(input, " sk-ant-new ");
  await click("Save");
  expect(getApiKey()).toBe("sk-ant-new");
  expect(document.querySelector("[role=dialog]")).toBeNull();
  expect(host.textContent).not.toContain("Add Claude API key");
});

test("a failed save is said out loud", async () => {
  await click("Night Drive");
  const real = globalThis.fetch;
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => (init.method === "PUT" ? new Response('{"detail":"disk full"}', { status: 500 }) : real(url, init)));
  await change(field("Lighting"), "neon");
  await settle(1000);
  expect(host.textContent).toContain("Couldn't save: 500: disk full");
});

test("the people behind can be dressed and directed, and the choices are saved with the scene", async () => {
  await click("Night Drive");
  await change(field("People behind"), "4");
  await act(async () => (field("robe") as unknown as HTMLInputElement).click());
  await act(async () => (field("armor") as unknown as HTMLInputElement).click());
  await change(field("Their colours"), "earthy");
  await change(document.querySelectorAll<HTMLSelectElement>('[role="group"][aria-label="The people behind"] select')[1], "cross_arms");
  await change(field("Attention"), "lead");
  await settle(1000);
  expect((saved("storyboard").at(-1)!.body as typeof board).scenes[0]).toMatchObject({ crowd: 4, crowd_outfits: ["robe", "armor"], crowd_colors: "earthy", crowd_action: "cross_arms", crowd_attention: "lead" });
  await change(field("People behind"), "0");
  expect(host.textContent).not.toContain("The people behind wear");
});

test("a cast member can be given stubble, square glasses and an outfit in its picture's colours", async () => {
  await click("Night Drive");
  await click("Cast");
  await change(field("Facial hair"), "stubble");
  await change(field("Outfit"), "BoM-robe");
  await act(async () => (field("rectangular glasses") as unknown as HTMLInputElement).click());
  await click("Picture colours");
  await settle(1000);
  expect((saved("storyboard").at(-1)!.body as typeof board).cast[0]).toMatchObject({ facial_hair: "stubble", outfit: "BoM-robe", accessories: ["rectangular_glasses"], colors: { top: "#8d8455", accent: "#c98a3c" } });
});

test("each cast member has a sketch that follows the settings, and a real picture that says when it is out of date", async () => {
  await click("Night Drive");
  await click("Cast");
  const sketch = () => document.querySelector(".cast-sketch")!.innerHTML;
  const before = sketch();
  answers["POST /api/projects/p1/cast/picture"] = { character: { ...board.cast[0], facial_hair: "none", accessories: [], svg: null }, made: 5 };
  await click("See this person");
  const picture = () => document.querySelector<HTMLImageElement>(".cast-look a img")!;
  expect(calls.at(-1)!.body).toMatchObject({ id: "hero", name: "Ana" });
  expect(picture().getAttribute("src")).toBe("/api/projects/p1/cast/hero/full.png?v=5");
  expect(host.textContent).toContain("As they look in the film");
  await change(field("Hat"), "cowboy");
  expect(sketch()).not.toBe(before);
  expect(host.textContent).toContain("Changed since this picture was made");
  await change(field("Hat"), "none");
  expect(host.textContent).not.toContain("Changed since");
});

test("a picture that can't be made says why", async () => {
  await click("Night Drive");
  await click("Cast");
  const real = globalThis.fetch;
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => (init.method === "POST" ? new Response('{"detail":"something else is being rendered"}', { status: 409 }) : real(url, init)));
  await click("See this person");
  expect(host.textContent).toContain("something else is being rendered");
  expect(button("See this person").hasAttribute("disabled")).toBe(false);
});

test("a preview can start anywhere, and its length and start are kept while looking elsewhere", async () => {
  await click("Night Drive");
  await click("Render");
  await change(field("Length"), "15"); // of a song of 20 seconds
  await change(field("Start time"), "4");
  await settle(1000);
  expect(calls.at(-1)!.url).toBe("/api/projects/p1/render/estimate?clip=15&start=4");
  expect(host.textContent).toContain("0:04 to 0:19");
  await click("Start at the playhead"); // frame 60 of the stand-in player
  expect(host.textContent).toContain("0:02 to 0:17");
  await click("Scenes");
  await click("Render");
  expect(field("Start time").value).toBe("2");
  answers["POST /api/projects/p1/render?seconds=15&start=2"] = { state: "done", progress: 1, clip: true, start: 2 };
  await click("Render this preview");
  expect(host.textContent).toContain("Download preview from 0:02");
});
