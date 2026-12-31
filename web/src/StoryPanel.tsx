import { useRef, useState } from "react";
import type { Character, CustomObject, Lyrics, Section } from "../../shared/types";
import { type Board, MAX_CAST, directionMoved, nextId } from "./board";
import { placeById, placePicture } from "./locations";
import { CastLook, type Pictures } from "./CastPictures";
import { Select } from "./Select";
import { Tabs } from "./Tabs";
import { fmtClock, fmtRange } from "./time";
import { ACCESSORIES, AGES, ANCESTRIES, EXPRESSIONS, EYE_COLORS, FACE, FACIAL_HAIR, GENDERS, HAIRS, HATS, HELD, ILLUSTRATIONS, MAKEUP, OBJECT_SIZES, OUTFITS, OUTFIT_COLORS, SYMBOLS, legacyGender, words } from "./vocab";

type Props = {
  board: Board;
  sections: Section[];
  directions: string[];
  lyrics: Lyrics | null;
  filmed: boolean;
  /** Scenes are switched off in the video settings, so nothing here would be seen. */
  hidden: boolean;
  onShowScenes: () => void;
  hasKey: boolean;
  onAddKey: () => void;
  projectId: string;
  pictures: Pictures;
  selected: number;
  onSelect: (i: number) => void;
  onShow: (seconds: number) => void;
};

const COLOR_KEYS = ["body", "hair", "top", "bottom", "accent"] as const;
const COLOR_NAMES = { body: "Skin", hair: "Hair", top: "Top", bottom: "Bottom", accent: "Accent" };
const NEW_CHARACTER = (id: string): Character => ({
  id,
  name: "New character",
  gender: "male",
  hair: "short",
  outfit: "tee",
  build: 1,
  colors: { body: "#e0b090", hair: "#2a1a14", top: "#4a5a6a", bottom: "#222a44", accent: "#8a5a3a" },
});
const NEW_OBJECT = (id: string): CustomObject => ({ id, name: "", description: "", size: "medium" });
const MAX_OBJECTS = 8;
const svgSrc = (svg: string) => `data:image/svg+xml;utf8,${encodeURIComponent(svg)}`;

/** The story: scenes as cards, who is in them, and what happens on single lyric lines. One scene's details are in the inspector. */
export function StoryPanel(props: Props) {
  const { board, filmed, hidden, onShowScenes, hasKey } = props;
  const [tab, setTab] = useState<"scenes" | "cast" | "objects" | "lines">("scenes");
  const planned = board.scenes.length > 0;
  const tabs = [
    ["scenes", "Scenes"],
    ["cast", `Cast (${board.cast.length})`],
    ...(filmed ? [] : [["objects", `Objects (${board.objects.length})`] as const]),
    ["lines", "Line by line"],
  ] as const;
  const shown = filmed && tab === "objects" ? "scenes" : tab;
  return (
    <>
      <div className="step-head">
        <div>
          <h1>Scenes</h1>
          <p className="hint">{filmed ? "Claude writes a treatment, casts it and plans the shots. Then change anything you like." : "Claude casts the video and plans a scene for every section. Then change anything you like."}</p>
        </div>
        <button
          className={`btn ${planned ? "btn-secondary" : "btn-primary"}`}
          disabled={board.working || !hasKey}
          title={hasKey ? "" : "Add your Claude API key in the video settings first"}
          onClick={() => {
            if (planned && !window.confirm("Plan every scene again? This replaces the scenes and shots you have now, and the cast except for characters marked Keep.")) return;
            void board.generate();
          }}
        >
          {board.busy === "all" ? "Planning…" : planned ? "Plan again" : "Plan the scenes"}
        </button>
      </div>
      {board.busy === "all" && <p className="hint">Asking Claude. This can take a minute or more at higher effort levels.</p>}
      {board.error && <p className="error">{board.error}</p>}
      {hidden && (
        <p className="card notice">
          This video shows abstract visuals only, so scenes won't appear. <button className="btn btn-secondary btn-small" onClick={onShowScenes}>Show scenes</button>
        </p>
      )}
      <Tabs label="Story" value={shown} tabs={tabs} onChange={setTab} />
      {shown === "scenes" && <Scenes {...props} />}
      {shown === "cast" && <Cast projectId={props.projectId} pictures={props.pictures} board={board} filmed={filmed} hasKey={hasKey} onAddKey={props.onAddKey} />}
      {shown === "objects" && <Objects board={board} />}
      {shown === "lines" && <Lines {...props} />}
    </>
  );
}

function Scenes({ board, sections, directions, filmed, selected, onSelect }: Props) {
  return (
    <>
      {(filmed || board.treatment) && (
        <label className="form-row">
          <span className="field-label">Treatment</span>
          <textarea rows={4} value={board.treatment} placeholder="The idea for the whole film: who we follow, what changes, how it looks. Claude writes this with the scenes, and follows your version when it redoes one." onChange={(e) => board.update((cur) => ({ ...cur, treatment: e.target.value }))} />
        </label>
      )}
      <div className="scene-grid">
        {sections.map((section, i) => {
          const s = board.sceneFor(i);
          const place = filmed ? placeById(s?.location) : undefined;
          const stale = s && directionMoved(directions[i], s.direction_used);
          return (
            <button key={i} className={`scene-card${i === selected ? " on" : ""}`} aria-pressed={i === selected} onClick={() => onSelect(i)}>
              <div className="shot" style={place ? { backgroundImage: `url(${placePicture(place.id)})` } : undefined}>
                {!place && <span>{s ? `${s.setting === "void" ? "open space" : s.setting}, ${s.time_of_day ?? "night"}` : "No scene"}</span>}
                <span className="time stamp">{fmtRange(section.start, section.end)}</span>
              </div>
              <strong>{section.label}</strong>
              <p>{s?.description?.trim() || directions[i]?.trim() || (s ? "" : "Abstract visuals")}</p>
              <span className="caption">
                {board.busy === i ? "Planning…" : stale ? "Direction changed" : s ? [(s.characters ?? []).map((c) => board.nameOf(c.character_id)).join(", ") || "nobody", filmed && s.shots?.length ? `${s.shots.length} shots` : ""].filter(Boolean).join(" · ") : ""}
              </span>
            </button>
          );
        })}
      </div>
    </>
  );
}

function Cast({ projectId, pictures, board, filmed, hasKey, onAddKey }: { projectId: string; pictures: Pictures; board: Board; filmed: boolean; hasKey: boolean; onAddKey: () => void }) {
  const { cast, working } = board;
  const photo = useRef<HTMLInputElement>(null);
  return (
    <>
      {cast.length === 0 && <p className="hint">Nobody yet. Plan the scenes, or add someone yourself.</p>}
      <div className="cards">
        {cast.map((c, idx) => {
          const worn: (typeof ACCESSORIES)[number][] = c.accessories ?? [];
          const set = (patch: Partial<Character>) => board.setCharacter(idx, patch);
          return (
            <article key={idx} className="card">
              <div className="row tight">
                <input className="grow title-input" aria-label="Name" value={c.name ?? ""} placeholder="Name" onChange={(e) => set({ name: e.target.value })} />
                <button className="btn btn-ghost btn-small" onClick={() => board.removeCharacter(c.id)}>Remove</button>
              </div>
              {!filmed && c.svg && board.board?.illustration === "freeform" ? <img className="cast-sketch" src={svgSrc(c.svg)} alt={`Drawing of ${c.name || "this character"}`} /> : <CastLook projectId={projectId} character={c} pictures={filmed ? pictures : null} />}
              {c.description && <p className="hint">{c.description}</p>}
              <label className="hint" title="Plan again writes a new cast, but leaves this character as they are"><input type="checkbox" checked={c.keep ?? false} onChange={(e) => set({ keep: e.target.checked })} /> Keep when planning again</label>
              <div className="fields">
                <label>Gender <Select value={c.gender ?? legacyGender(c.hair, c.outfit)} options={GENDERS} onChange={(v) => set({ gender: v })} /></label>
                {filmed && <label>Age <Select value={c.age ?? "young"} options={AGES} onChange={(v) => set({ age: v })} /></label>}
                <label>Hair <Select value={c.hair ?? "short"} options={HAIRS} onChange={(v) => set({ hair: v })} /></label>
                {filmed && <label>Facial hair <Select value={c.facial_hair ?? "none"} options={FACIAL_HAIR} label={words} onChange={(v) => set({ facial_hair: v })} /></label>}
                <label>Outfit <Select value={c.outfit ?? "tee"} options={OUTFITS} onChange={(v) => set({ outfit: v })} /></label>
                <label>Hat <Select value={c.hat ?? "none"} options={["none", ...HATS] as const} label={words} onChange={(v) => set({ hat: v === "none" ? null : v })} /></label>
                <label title="Shorter to taller">Height <input type="range" min={0.85} max={1.15} step={0.01} value={c.build ?? 1} onChange={(e) => set({ build: Number(e.target.value) })} /></label>
              </div>
              <div className="row tight">
                {COLOR_KEYS.map((k) => (
                  <label key={k} className="swatch"><input type="color" value={c.colors[k]} onChange={(e) => set({ colors: { ...c.colors, [k]: e.target.value } })} />{COLOR_NAMES[k]}</label>
                ))}
                {OUTFIT_COLORS[c.outfit ?? "tee"] && <button type="button" className="btn btn-ghost btn-small" title="Colour the clothes as in the picture this outfit was made from" onClick={() => set({ colors: { ...c.colors, ...OUTFIT_COLORS[c.outfit ?? "tee"] } })}>Picture colours</button>}
              </div>
              <div className="row tight">
                {ACCESSORIES.map((a) => {
                  const on = worn.includes(a);
                  return (
                    <label key={a} title={on || worn.length < 2 ? "" : "At most two accessories"}>
                      <input type="checkbox" checked={on} disabled={!on && worn.length >= 2} onChange={(e) => set({ accessories: (e.target.checked ? [...worn, a] : worn.filter((x) => x !== a)) as Character["accessories"] })} /> {words(a)}
                    </label>
                  );
                })}
              </div>
              {filmed && <Looks character={c} set={set} />}
              {filmed && <Face character={c} onChange={(face) => set({ face })} />}
              {!filmed && (
                <div className="row tight">
                  <span className="hint">{c.svg ? "Has its own drawing" : "Built-in figure"}</span>
                  <button className="btn btn-ghost btn-small" disabled={working || !board.board} onClick={() => board.drawArt({ characters: [c.id] })}>{c.svg ? "Redraw" : "Draw"}</button>
                </div>
              )}
            </article>
          );
        })}
      </div>
      {cast.length < MAX_CAST && (
        <>
          <div className="row tight">
            <button className="btn btn-secondary btn-small" onClick={() => board.update((cur) => ({ ...cur, cast: [...(cur.cast ?? []), NEW_CHARACTER(nextId("char", cur.cast ?? []))] }))}>Add a character</button>
            <button className="btn btn-secondary btn-small" disabled={working || !hasKey} onClick={() => photo.current?.click()}>{board.busy === "photo" ? "Looking at the photo…" : "Create from photo…"}</button>
            <input
              ref={photo}
              type="file"
              aria-label="Photo of a person"
              accept="image/jpeg,image/png,image/webp"
              hidden
              onChange={(e) => {
                const f = e.target.files?.[0];
                // Cleared so choosing the same photo again still counts as a change.
                e.target.value = "";
                if (f) void board.addFromPhoto(f);
              }}
            />
          </div>
          {!hasKey && (
            <p className="card notice">
              Create from photo needs your Claude API key, and this browser doesn't have one saved. <button className="btn btn-secondary btn-small" onClick={onAddKey}>Add the key</button>
            </p>
          )}
          <p className="hint">From a photo, Claude picks the closest hair, colours, clothes{filmed ? ", build and face shape" : ""}: a resemblance, not an exact likeness. The photo is sent to Claude with your key and isn't saved in the project. Use photos of people who are fine with that.</p>
        </>
      )}
    </>
  );
}

/** Body and looks in a film. What is left on "natural" varies from person to person by itself. */
function Looks({ character: c, set }: { character: Character; set: (patch: Partial<Character>) => void }) {
  const slider = (k: "weight" | "muscle" | "freckles", name: string, low: string, high: string, min: number, rest: number) => {
    const v = c[k];
    return (
      <label title={`${low} to ${high}`}>
        {name} <input type="range" min={min} max={1} step={0.05} value={v ?? rest} aria-valuetext={v == null ? "natural variation" : `${v}, from ${low} to ${high}`} onChange={(e) => set({ [k]: Number(e.target.value) })} />
        {v == null ? <span className="hint">natural</span> : <button type="button" className="btn btn-ghost btn-small" aria-label={`${name}: back to natural`} onClick={() => set({ [k]: null })}>Reset</button>}
      </label>
    );
  };
  return (
    <details>
      <summary>Body and looks</summary>
      <div className="fields">
        {slider("weight", "Weight", "slim", "heavy", -1, 0)}
        {slider("muscle", "Muscle", "soft", "muscular", 0, 0.25)}
        <label title="Shapes the face and picks the skin; left alone, it goes by the skin colour">Ancestry <Select value={c.ancestry ?? "from skin colour"} options={["from skin colour", ...ANCESTRIES] as const} label={words} onChange={(v) => set({ ancestry: v === "from skin colour" ? null : v })} /></label>
        <label>Eyes <Select value={c.eye_color ?? "natural"} options={["natural", ...EYE_COLORS] as const} label={words} onChange={(v) => set({ eye_color: v === "natural" ? null : v })} /></label>
        <label>Makeup <Select value={c.makeup ?? "none"} options={MAKEUP} onChange={(v) => set({ makeup: v })} /></label>
        {slider("freckles", "Freckles", "none", "many", 0, 0)}
      </div>
    </details>
  );
}

/** The face in a film. Left alone, everyone's differs a little by itself; setting any of it fixes the whole shape. */
function Face({ character, onChange }: { character: Character; onChange: (face: Character["face"]) => void }) {
  const { face } = character;
  return (
    <details>
      <summary>Face shape{face ? "" : " (natural variation)"}</summary>
      <div className="fields">
        {FACE.map(([k, name, low, high]) => (
          <label key={k} title={`${low} to ${high}`}>{name} <input type="range" min={-1} max={1} step={0.05} value={face?.[k] ?? 0} aria-valuetext={`${face?.[k] ?? 0}, from ${low} to ${high}`} onChange={(e) => onChange({ ...face, [k]: Number(e.target.value) })} /></label>
        ))}
      </div>
      {face && <button className="btn btn-ghost btn-small" onClick={() => onChange(null)}>Back to natural variation</button>}
    </details>
  );
}

/** Things only the drawn renderer has: custom props, and art drawn by Claude. */
function Objects({ board }: { board: Board }) {
  const { objects, working } = board;
  return (
    <>
      <div className="card">
        <div className="row">
          <label>Drawing style <Select value={board.illustration} options={ILLUSTRATIONS} label={(v) => (v === "library" ? "Built-in figures and scenery" : "Drawn by Claude")} onChange={(v) => board.update((cur) => ({ ...cur, illustration: v }))} /></label>
          <button className="btn btn-secondary btn-small" disabled={working || !board.board} title={board.board ? "" : "Plan the scenes first"} onClick={() => board.drawArt()}>{board.drawing ? "Drawing…" : "Draw missing art"}</button>
        </div>
        {board.drawing && board.art && <p><progress value={board.art.progress} max={1} /> {Math.round(board.art.progress * 100)}%, {board.art.stage}</p>}
      </div>
      <p className="hint">Your own props. Claude places them in scenes and draws them.</p>
      <div className="cards">
        {objects.map((o, idx) => (
          <article key={idx} className="card row" style={{ alignItems: "flex-start" }}>
            <div className="thumb">{o.svg ? <img src={svgSrc(o.svg)} alt={o.name || o.id} width={44} height={44} /> : <span className="hint">none</span>}</div>
            <div className="grow stack">
              <input value={o.name ?? ""} aria-label="Object name" placeholder="Name, e.g. old guitar" onChange={(e) => board.setObject(idx, { name: e.target.value })} />
              <textarea rows={2} aria-label="Object description" value={o.description ?? ""} placeholder="What it looks like" onChange={(e) => board.setObject(idx, { description: e.target.value })} />
              <div className="row tight">
                <label>Size <Select value={o.size ?? "medium"} options={OBJECT_SIZES} onChange={(v) => board.setObject(idx, { size: v })} /></label>
                <button className="btn btn-ghost btn-small" disabled={working} onClick={() => board.drawArt({ objects: [o.id] })}>{o.svg ? "Redraw" : "Draw"}</button>
                <button className="btn btn-ghost btn-small" onClick={() => board.removeObject(o.id)}>Remove</button>
              </div>
            </div>
          </article>
        ))}
      </div>
      {objects.length < MAX_OBJECTS && <button className="btn btn-secondary btn-small" onClick={() => board.update((cur) => ({ ...cur, objects: [...(cur.objects ?? []), NEW_OBJECT(nextId("object", cur.objects ?? []))] }))}>Add an object</button>}
    </>
  );
}

function Lines({ board, lyrics, onShow }: Props) {
  if (!lyrics?.lines.length || !board.cast.length) return <p className="hint">This needs timed lyrics and at least one character.</p>;
  return (
    <>
      <p className="hint">What the lead does on single lines. An expression or item stays until the next one, for at most 8 seconds; a symbol shows beside them for a moment.</p>
      <table className="plan-table">
        <thead><tr><th>Line</th><th>Expression</th><th>Holds</th><th>Symbol</th></tr></thead>
        <tbody>
          {lyrics.lines.map((line, k) => {
            const at = Math.round(line.start * 100) / 100;
            const cue = board.cueAt(at);
            return (
              <tr key={k}>
                <td><button className="linkish" onClick={() => onShow(line.start + 0.3)}><span className="time">{fmtClock(line.start)}</span> {line.text}</button></td>
                <td><Select aria-label={`Expression for line ${k + 1}`} value={board.moodAt(at)} options={["", ...EXPRESSIONS] as const} label={(v) => v || "as in scene"} onChange={(v) => board.setMood(at, v)} /></td>
                <td><Select aria-label={`Item for line ${k + 1}`} value={cue?.holding ?? ""} options={["", ...HELD] as const} label={(v) => v || "nothing new"} onChange={(v) => board.setCue(at, { holding: v || null })} /></td>
                <td><Select aria-label={`Symbol for line ${k + 1}`} value={cue?.symbol ?? ""} options={["", ...SYMBOLS] as const} label={(v) => v || "none"} onChange={(v) => board.setCue(at, { symbol: v || null })} /></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </>
  );
}
