import { type Dispatch, type ReactNode, type SetStateAction, useEffect, useRef, useState } from "react";
import type { Character, CustomObject, ProcessStatus, Scene, SceneCharacter, SceneObject, Shot, Storyboard } from "../../shared/types";
import { characterFromPhoto, errorMessage, generateStoryboard, getStoryboard, illustrationStatus, regenerateScene, startIllustration } from "./api";
import { pollJob, useAlive } from "./jobs";
import { smallPhoto } from "./photo";
import type { PROP_KINDS } from "./vocab";

export type PropKind = (typeof PROP_KINDS)[number];
// The generated types use fixed-length tuples for the capped lists; the editor works with plain arrays and the backend
// enforces the limits (cast <= 6, characters <= 3, props <= 4, objects <= 8, scene objects <= 3, shots <= 8) on save.
export type EScene = Omit<Scene, "characters" | "props" | "objects" | "shots"> & { characters?: SceneCharacter[]; props?: PropKind[]; objects?: SceneObject[]; shots?: Shot[] };
export type EBoard = Omit<Storyboard, "cast" | "scenes" | "objects"> & { cast?: Character[]; objects?: CustomObject[]; scenes?: EScene[] };
type Cue = NonNullable<Storyboard["cues"]>[number];
type Mood = NonNullable<Storyboard["moods"]>[number];

const asBoard = (b: EBoard) => b as unknown as Storyboard;
const asEBoard = (b: Storyboard | null) => (b ?? { illustration: "library", cast: [], scenes: [] }) as unknown as EBoard;
/** A scene for a section the song no longer has can't be saved (the server rejects it), and would block every save. */
export const savable = (b: Storyboard, sections: number) => asBoard({ ...asEBoard(b), scenes: (asEBoard(b).scenes ?? []).filter((s) => s.section_ref < sections) });

const POLL_MS = 1500;
export const MAX_CAST = 6;
const near = (a: number, b: number) => Math.abs(a - b) < 0.02;

// Drawing only fills in art, so take just that from the server and keep any edits made while it ran.
const mergeArt = (cur: EBoard, fresh: EBoard): EBoard => ({
  ...cur,
  cast: cur.cast?.map((c) => ({ ...c, svg: fresh.cast?.find((f) => f.id === c.id)?.svg ?? c.svg })),
  objects: cur.objects?.map((o) => ({ ...o, svg: fresh.objects?.find((f) => f.id === o.id)?.svg ?? o.svg })),
  scenes: cur.scenes?.map((sc) => ({ ...sc, background_svg: fresh.scenes?.find((f) => f.section_ref === sc.section_ref)?.background_svg ?? sc.background_svg })),
});

export type BoardOptions = {
  projectId: string | null;
  board: Storyboard | null;
  // Takes updaters so async results merge into the latest board instead of the one rendered when they started.
  onChange: Dispatch<SetStateAction<Storyboard | null>>;
  /** Saves pending edits, so Claude works from what's on screen. */
  flush: () => Promise<void>;
  /** Told while the server is drawing into the storyboard file, when nothing else may write it. */
  onDrawing: (drawing: boolean) => void;
};

/** Everything the editor can do to the storyboard. Mount it once per project. */
export function useBoard({ projectId, board, onChange, flush, onDrawing }: BoardOptions) {
  const [busy, setBusy] = useState<"all" | "photo" | number | null>(null);
  const [art, setArt] = useState<ProcessStatus | null>(null);
  const [drawing, setDrawing] = useState(false);
  const [error, setError] = useState("");
  const alive = useAlive();
  const b = asEBoard(board);

  const update = (f: (cur: EBoard) => EBoard) => {
    if (alive.current) onChange((prev) => asBoard(f(asEBoard(prev))));
  };
  const run = async (which: "all" | "photo" | number, work: (id: string) => Promise<void>) => {
    if (!projectId) return;
    setBusy(which);
    setError("");
    try {
      await flush();
      await work(projectId);
    } catch (e) {
      if (alive.current) setError(errorMessage(e));
    } finally {
      if (alive.current) setBusy(null);
    }
  };

  const setScene = (i: number, patch: Partial<EScene> | ((s: EScene) => Partial<EScene>)) =>
    update((cur) => {
      const all = cur.scenes ?? [];
      const was: EScene = all.find((s) => s.section_ref === i) ?? { section_ref: i, setting: "road" };
      const next: EScene = { ...was, ...(typeof patch === "function" ? patch(was) : patch) };
      return { ...cur, scenes: [...all.filter((s) => s.section_ref !== i), next].sort((x, y) => x.section_ref - y.section_ref) };
    });
  const setPerson = (i: number, ci: number, patch: Partial<SceneCharacter>) =>
    setScene(i, (s) => ({ characters: (s.characters ?? []).map((x, j) => (j === ci ? { ...x, ...patch } : x)) }));

  const follow = async (id: string, first: ProcessStatus) => {
    const st = await pollJob(first, () => illustrationStatus(id), { intervalMs: POLL_MS, alive: () => alive.current, onProgress: setArt });
    if (!st) return;
    setArt(st);
    if (st.state === "error") throw new Error(st.error ?? "drawing failed");
    const fresh = await getStoryboard(id);
    if (fresh) update((cur) => mergeArt(cur, asEBoard(fresh)));
  };
  const drawWith = async (begin: (id: string) => Promise<ProcessStatus | null>) => {
    if (!projectId) return;
    setError("");
    try {
      const first = await begin(projectId);
      if (!first || !alive.current) return;
      setDrawing(true);
      onDrawing(true);
      await follow(projectId, first);
    } catch (e) {
      if (alive.current) setError(errorMessage(e));
    } finally {
      if (alive.current) {
        setDrawing(false);
        onDrawing(false);
      }
    }
  };
  // Pick up drawing that is still going (e.g. after a page reload), or edits here would be saved over its art.
  const began = useRef(false);
  useEffect(() => {
    if (began.current) return;
    began.current = true;
    void drawWith(async (id) => {
      const s = await illustrationStatus(id);
      return s && (s.state === "queued" || s.state === "running") ? s : null;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return {
    board,
    cast: b.cast ?? [],
    objects: b.objects ?? [],
    scenes: b.scenes ?? [],
    illustration: b.illustration ?? "library",
    treatment: b.treatment ?? "",
    moods: b.moods ?? [],
    cues: b.cues ?? [],
    busy,
    drawing,
    art,
    error,
    working: busy !== null || drawing,
    sceneFor: (i: number): EScene | undefined => b.scenes?.find((s) => s.section_ref === i),
    nameOf: (id: string) => b.cast?.find((c) => c.id === id)?.name?.trim() || id,
    update,
    setScene,
    setPerson,
    removeScene: (i: number) => update((cur) => ({ ...cur, scenes: (cur.scenes ?? []).filter((s) => s.section_ref !== i) })),
    // A pair touching is set on one of its two characters; a character can be in only one pair, so choosing a partner clears theirs.
    setContact: (i: number, ci: number, contact: SceneCharacter["contact"]) =>
      setScene(i, (s) => ({ characters: (s.characters ?? []).map((x, j) => (j === ci ? { ...x, contact } : contact && x.character_id === contact.partner ? { ...x, contact: null } : x)) })),
    // What a character wears in one scene instead of their usual look; a scene's wear with nothing set is dropped.
    setWear: (i: number, ci: number, patch: NonNullable<SceneCharacter["wear"]>) =>
      setScene(i, (s) => ({
        characters: (s.characters ?? []).map((x, j) => {
          if (j !== ci) return x;
          const wear = { ...(x.wear ?? {}), ...patch };
          return { ...x, wear: wear.outfit == null && wear.hat == null && wear.accessories == null ? null : wear };
        }),
      })),
    setCharacter: (idx: number, patch: Partial<Character>) => update((cur) => ({ ...cur, cast: (cur.cast ?? []).map((c, j) => (j === idx ? { ...c, ...patch } : c)) })),
    removeCharacter: (id: string) =>
      update((cur) => ({
        ...cur,
        cast: (cur.cast ?? []).filter((c) => c.id !== id),
        // What pointed at them goes too: the server refuses a scene that names someone who isn't in it.
        scenes: (cur.scenes ?? []).map((sc) => ({
          ...sc,
          characters: (sc.characters ?? []).filter((x) => x.character_id !== id).map((x) => ({ ...x, looks_at: x.looks_at === id ? null : x.looks_at, contact: x.contact?.partner === id ? null : x.contact })),
          shots: (sc.shots ?? []).map((sh) => (sh.subject === id ? { ...sh, subject: null } : sh)),
        })),
      })),
    setObject: (idx: number, patch: Partial<CustomObject>) => update((cur) => ({ ...cur, objects: (cur.objects ?? []).map((o, j) => (j === idx ? { ...o, ...patch } : o)) })),
    removeObject: (id: string) =>
      update((cur) => ({
        ...cur,
        objects: (cur.objects ?? []).filter((o) => o.id !== id),
        scenes: (cur.scenes ?? []).map((sc) => ({ ...sc, objects: (sc.objects ?? []).filter((so) => so.object_id !== id) })),
      })),
    // Lyric cues and moods are keyed by the line's start time; a cue with nothing left in it is dropped.
    cueAt: (at: number) => (b.cues ?? []).find((c) => near(c.at, at)),
    setCue: (at: number, patch: Partial<Cue>) =>
      update((cur) => {
        const next = { at, symbol: null, holding: null, ...(cur.cues ?? []).find((c) => near(c.at, at)), ...patch };
        const rest = (cur.cues ?? []).filter((c) => !near(c.at, at));
        return { ...cur, cues: [...rest, ...(next.symbol || next.holding ? [next] : [])].sort((x, y) => x.at - y.at) };
      }),
    moodAt: (at: number) => (b.moods ?? []).find((m) => near(m.at, at))?.expression ?? "",
    setMood: (at: number, expression: Mood["expression"] | "") =>
      update((cur) => ({ ...cur, moods: [...(cur.moods ?? []).filter((m) => !near(m.at, at)), ...(expression ? [{ at, expression }] : [])].sort((x, y) => x.at - y.at) })),
    generate: () =>
      run("all", async (id) => {
        const made = await generateStoryboard(id);
        if (alive.current) onChange(made);
      }),
    // Adds someone who resembles the person in a photo, to be adjusted like anyone else.
    addFromPhoto: (file: File) =>
      run("photo", async () => {
        const made = await characterFromPhoto(await smallPhoto(file));
        update((cur) => {
          const cast = cur.cast ?? [];
          return cast.length < MAX_CAST ? { ...cur, cast: [...cast, { ...made, id: nextId("char", cast) }] } : cur;
        });
      }),
    // Redoes one scene from its direction. Objects Claude defines for it join the board (their art is drawn with Draw art).
    redoScene: (i: number) =>
      run(i, async (id) => {
        const redo = await regenerateScene(id, i);
        const made = redo.new_objects ?? [];
        update((cur) => ({
          ...cur,
          scenes: [...(cur.scenes ?? []).filter((s) => s.section_ref !== i), redo.scene as unknown as EScene].sort((x, y) => x.section_ref - y.section_ref),
          objects: [...(cur.objects ?? []), ...made.filter((o) => !(cur.objects ?? []).some((x) => x.id === o.id))],
        }));
      }),
    // Saves first so the chosen modes are what gets drawn, then follows the background job and takes over the finished art.
    drawArt: (target?: { scenes?: number[]; characters?: string[]; objects?: string[] }) =>
      drawWith(async (id) => {
        await flush();
        return startIllustration(id, target);
      }),
  };
}
export type Board = ReturnType<typeof useBoard>;

/** Whether a section's direction differs from the one a scene (or its backdrop) was made from; no direction either way is not stale. */
export const directionMoved = (current: string | undefined, used: string | undefined) => (current ?? "").trim() !== (used ?? "").trim();

// Counting from length + 1 alone would reuse a live id after a removal.
export const nextId = (prefix: string, taken: { id: string }[]) => {
  let n = taken.length + 1;
  while (taken.some((x) => x.id === `${prefix}_${n}`)) n++;
  return `${prefix}_${n}`;
};

/** Gives its children the storyboard operations; mount one per project (with a key), so nothing carries over. */
export function WithBoard({ children, ...options }: BoardOptions & { children: (board: Board) => ReactNode }) {
  return children(useBoard(options));
}
