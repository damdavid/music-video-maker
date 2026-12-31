import { type ReactNode, useEffect, useState } from "react";
import { PRESET_PARAMS } from "video/src/presets/params";
import { defaultExpression } from "video/src/scenes/face";
import type { Outfit, PaletteOverride, Scene, SceneCharacter, SceneObject, Section, SectionEdit, Shot, StylePlan, StyleSection } from "../../shared/types";
import { errorMessage, regenerateSection } from "./api";
import { type Board, directionMoved, type EScene } from "./board";
import { useAlive } from "./jobs";
import { LocationPicker } from "./LocationPicker";
import { placeById, placePicture, timesFor } from "./locations";
import { moveStart, removeSection, renameSection, splitSection } from "./sectionsOps";
import { Select } from "./Select";
import { Tabs } from "./Tabs";
import { fmtRange } from "./time";
import { ACCESSORIES, ACTIONS, CAMERA_MOTIONS, CONTACTS, CROWD_ACTIONS, CROWD_ATTENTION, CROWD_COLORS, EXPRESSIONS, GRADES, HATS, HELD, ILLUSTRATIONS, LIGHTINGS, LYRIC_ANIMATIONS, MANNERS, MAX_SHOTS, OUTFITS, PLACEMENTS, PROP_KINDS, SETTINGS, SHOT_ANGLES, SHOT_MOVES, SHOT_SIZES, TIMES, TRANSITIONS, VISUAL_PRESETS, WEATHERS, words } from "./vocab";

type Tab = "place" | "people" | "shots" | "look" | "timing";
type Props = {
  projectId: string;
  index: number;
  sections: Section[];
  sectionsEdited: boolean;
  board: Board;
  plan: StylePlan | null;
  onPlan: (update: (p: StylePlan) => StylePlan) => void;
  flush: () => Promise<void>;
  direction: string;
  onDirection: (index: number, text: string, commit?: boolean) => void;
  onSections: (build: () => SectionEdit[]) => Promise<void>;
  filmed: boolean;
  lyricVideo: boolean;
  hasKey: boolean;
};

/** Everything about the selected section, whichever step is open: what it should show, its place, people, shots, look and timing. */
export function Inspector(props: Props) {
  const { index, sections, board, direction, onDirection, filmed, hasKey } = props;
  const [tab, setTab] = useState<Tab>("place");
  const section = sections[index];
  if (!section) return null;
  const s = board.sceneFor(index);
  const tabs: [Tab, string][] = [["place", "Place"], ["people", "People"], ...(filmed ? [["shots", "Shots"] as [Tab, string]] : []), ["look", "Look"], ["timing", "Timing"]];
  const shown = !filmed && tab === "shots" ? "place" : tab;
  const redo = <button className="btn btn-secondary btn-small" disabled={board.working || !board.board || !hasKey} title={!hasKey ? "Add your Claude API key in the video settings first" : board.board ? "" : "Plan the scenes first"} onClick={() => board.redoScene(index)}>{board.busy === index ? "Planning…" : "Redo this scene"}</button>;
  const needsScene = (body: (s: EScene) => ReactNode) =>
    s ? body(s) : <p className="hint">No scene here, so the abstract visuals show. <button className="btn btn-ghost btn-small" onClick={() => board.setScene(index, { setting: "road" })}>Add a scene</button></p>;
  return (
    <section className="inspector" aria-label={`Section: ${section.label}`}>
      <header className="row tight">
        <h2>{section.label}</h2>
        <span className="time">{fmtRange(section.start, section.end)}</span>
      </header>
      <label className="form-row">
        <span className="field-label">Your direction</span>
        <textarea rows={2} placeholder="What should this part show? e.g. a rainy street at night, the singer walking alone" value={direction} onChange={(e) => onDirection(index, e.target.value)} onBlur={(e) => onDirection(index, e.target.value, true)} />
      </label>
      <div className="row tight">
        {redo}
        {s && directionMoved(direction, s.direction_used) && <span className="hint">The direction has changed since this was planned.</span>}
      </div>
      {s?.description?.trim() && <p className="hint">Plan: {s.description}</p>}
      <Tabs label="Section" value={shown} tabs={tabs} onChange={setTab} />
      {shown === "place" && needsScene((sc) => <PlaceTab {...props} s={sc} />)}
      {shown === "people" && needsScene((sc) => <PeopleTab {...props} s={sc} />)}
      {shown === "shots" && needsScene((sc) => <ShotsTab {...props} s={sc} />)}
      {shown === "look" && <LookTab key={index} {...props} />}
      {shown === "timing" && <TimingTab key={index} {...props} />}
    </section>
  );
}

type SceneProps = Props & { s: EScene };

function PlaceTab({ index: i, board, filmed, direction, s }: SceneProps) {
  const [picking, setPicking] = useState(false);
  const place = placeById(s.location);
  const set = (patch: Partial<EScene>) => board.setScene(i, patch);
  const props = s.props ?? [];
  return (
    <>
      {filmed && (
        <button className="place-now" style={place && { backgroundImage: `linear-gradient(transparent 40%, #0a0c10e0), url(${placePicture(place.id)})` }} onClick={() => setPicking(true)}>
          <strong>{place ? place.name : "Chosen to match the setting below"}</strong>
          <span>Change place</span>
        </button>
      )}
      <div className="fields">
        <label>Setting <Select value={s.setting} options={SETTINGS} label={(v) => (v === "void" ? "open space" : v)} onChange={(v) => set({ setting: v, location: place?.setting === v ? s.location : null })} /></label>
        <label>Time <Select value={s.time_of_day ?? "night"} options={filmed && place ? [...new Set([...timesFor(place), s.time_of_day ?? "night"])] : TIMES} onChange={(v) => set({ time_of_day: v })} /></label>
        <label>Weather <Select value={s.weather ?? "clear"} options={WEATHERS} onChange={(v) => set({ weather: v })} /></label>
        {filmed && <label>Lighting <Select value={s.lighting ?? "auto"} options={["auto", ...LIGHTINGS] as const} onChange={(v) => set({ lighting: v === "auto" ? null : v })} /></label>}
        <label title="Leave empty to add people in energetic sections; 0 for none">People behind <input type="number" placeholder="auto" min={0} max={8} value={s.crowd ?? ""} onChange={(e) => set({ crowd: e.target.value === "" ? null : Math.min(8, Math.max(0, Math.round(Number(e.target.value)) || 0)) })} /></label>
      </div>
      {filmed && s.crowd !== 0 && <CrowdFields s={s} set={set} />}
      <span className="field-label">In the scene</span>
      <div className="row tight">
        {PROP_KINDS.map((k) => (
          <label key={k} title={props.length >= 4 && !props.includes(k) ? "At most four" : ""}>
            <input type="checkbox" checked={props.includes(k)} disabled={props.length >= 4 && !props.includes(k)} onChange={(e) => set({ props: e.target.checked ? [...props, k] : props.filter((p) => p !== k) })} /> {k}
          </label>
        ))}
      </div>
      {!filmed && <DrawnExtras i={i} board={board} s={s} direction={direction} />}
      <p><button className="btn btn-ghost btn-small" onClick={() => board.removeScene(i)}>Remove this scene</button></p>
      {picking && (
        <LocationPicker
          value={s.location}
          setting={s.setting}
          onClose={() => setPicking(false)}
          onPick={(p) => {
            set(p ? { location: p.id, setting: p.setting, time_of_day: p.time, weather: p.weather } : { location: null });
            setPicking(false);
          }}
        />
      )}
    </>
  );
}

const CROWD_DOES: Record<string, string> = { auto: "follow the music", idle: "stand" };
const CROWD_LOOKS = { auto: "nowhere in particular", lead: "watch the lead", camera: "face the camera", own: "mind their own business" };

/** Who the people behind are: what they wear, do and look at. Only the realistic renderer dresses and directs them. */
function CrowdFields({ s, set }: { s: EScene; set: (patch: Partial<EScene>) => void }) {
  const worn: Outfit[] = s.crowd_outfits ?? [];
  return (
    <div role="group" aria-label="The people behind">
      <span className="field-label">The people behind wear</span>
      <div className="row tight">
        {OUTFITS.map((o) => (
          <label key={o}>
            <input type="checkbox" checked={worn.includes(o)} onChange={(e) => set({ crowd_outfits: (e.target.checked ? [...worn, o] : worn.filter((w) => w !== o)) as Scene["crowd_outfits"] })} /> {o}
          </label>
        ))}
      </div>
      <p className="hint">{worn.length === 0 ? "Nothing ticked: everyday clothes." : worn.length === 1 ? "Everyone wears this. Tick more for a mix." : "A mix of these."}{s.crowd == null && " With the number left on auto, people only appear in energetic sections."}</p>
      <div className="fields">
        <label>Their colours <Select value={s.crowd_colors ?? "auto"} options={["auto", ...CROWD_COLORS] as const} onChange={(v) => set({ crowd_colors: v === "auto" ? null : v })} /></label>
        <label>They <Select value={s.crowd_action ?? "auto"} options={["auto", ...CROWD_ACTIONS] as const} label={(v) => CROWD_DOES[v] ?? words(v)} onChange={(v) => set({ crowd_action: v === "auto" ? null : v })} /></label>
        <label>Attention <Select value={s.crowd_attention ?? "auto"} options={["auto", ...CROWD_ATTENTION] as const} label={(v) => CROWD_LOOKS[v]} onChange={(v) => set({ crowd_attention: v === "auto" ? null : v })} /></label>
      </div>
    </div>
  );
}

/** Backdrop art and custom objects, which only the drawn renderer has. */
function DrawnExtras({ i, board, s, direction }: { i: number; board: Board; s: EScene; direction: string }) {
  const placed = s.objects ?? [];
  const setObjects = (objects: SceneObject[]) => board.setScene(i, { objects });
  return (
    <>
      {placed.map((so, oi) => (
        <div key={oi} className="row tight">
          <Select aria-label="Object" value={so.object_id} options={board.objects.map((o) => o.id)} label={(id) => board.objects.find((o) => o.id === id)?.name?.trim() || id} onChange={(v) => setObjects(placed.map((x, j) => (j === oi ? { ...x, object_id: v } : x)))} />
          <Select aria-label="Object placement" value={so.placement ?? "right"} options={PLACEMENTS} onChange={(v) => setObjects(placed.map((x, j) => (j === oi ? { ...x, placement: v } : x)))} />
          <button className="btn btn-ghost btn-small" onClick={() => setObjects(placed.filter((_, j) => j !== oi))}>Remove</button>
        </div>
      ))}
      {placed.length < 3 && board.objects.length > 0 && <button className="btn btn-ghost btn-small" onClick={() => setObjects([...placed, { object_id: board.objects[0].id, placement: "right" }])}>Add an object</button>}
      <label className="form-row" style={{ marginTop: 12 }}>
        <span className="field-label">Must show in the backdrop</span>
        <input key={`${i}-${(s.include ?? []).join("|")}`} placeholder="comma separated, e.g. river, stone bridge" defaultValue={(s.include ?? []).join(", ")} onBlur={(e) => board.setScene(i, { include: e.target.value.split(",").map((t) => t.trim()).filter(Boolean).slice(0, 6) as Scene["include"] })} />
      </label>
      <div className="row tight">
        <label>Backdrop <Select value={s.illustration ?? "default"} options={["default", ...ILLUSTRATIONS] as const} label={(v) => ({ default: "as in the video", library: "built-in", freeform: "drawn by Claude" })[v]} onChange={(v) => board.setScene(i, { illustration: v === "default" ? undefined : v })} /></label>
        <button className="btn btn-ghost btn-small" disabled={board.working || !board.board} onClick={() => board.drawArt({ scenes: [i] })}>{board.drawing ? "Drawing…" : s.background_svg ? "Redraw backdrop" : "Draw backdrop"}</button>
      </div>
      {s.background_svg && directionMoved(direction, s.art_direction) && <p className="hint">The direction has changed since the backdrop was drawn.</p>}
    </>
  );
}

function PeopleTab({ index: i, board, filmed, s }: SceneProps) {
  const people = s.characters ?? [];
  const free = board.cast.find((c) => !people.some((p) => p.character_id === c.id));
  return (
    <>
      {people.length === 0 && <p className="hint">Nobody is in this scene.</p>}
      {people.map((sc, ci) => {
        const set = (patch: Partial<SceneCharacter>) => board.setPerson(i, ci, patch);
        const others = people.filter((_, j) => j !== ci).map((x) => x.character_id);
        const extra = sc.wear?.accessories;
        return (
          <article key={ci} className="card">
            <div className="row tight">
              <span className="grow"><Select aria-label="Character" value={sc.character_id} options={board.cast.map((c) => c.id)} label={board.nameOf} onChange={(v) => set({ character_id: v })} /></span>
              <button className="btn btn-ghost btn-small" onClick={() => board.setScene(i, (cur) => ({ characters: (cur.characters ?? []).filter((_, j) => j !== ci) }))}>Remove</button>
            </div>
            <div className="fields">
              <label>Does <Select value={sc.action ?? "idle"} options={ACTIONS} label={(v) => (v === "idle" ? "stand" : words(v))} onChange={(v) => set({ action: v })} /></label>
              {filmed && <label>Manner <Select value={sc.manner ?? "natural"} options={["natural", ...MANNERS] as const} onChange={(v) => set({ manner: v === "natural" ? null : v })} /></label>}
              <label>Expression <Select value={sc.expression ?? "auto"} options={["auto", ...EXPRESSIONS] as const} label={(v) => (v === "auto" ? `auto (${defaultExpression(sc.action ?? "idle")})` : v)} onChange={(v) => set({ expression: v === "auto" ? null : v })} /></label>
              <label>Holds <Select value={sc.holding ?? "nothing"} options={["nothing", ...HELD] as const} onChange={(v) => set({ holding: v === "nothing" ? null : v })} /></label>
              <label>Stands <Select value={sc.placement ?? "center"} options={PLACEMENTS} onChange={(v) => set({ placement: v })} /></label>
              <label>Faces <Select value={sc.facing ?? "right"} options={["left", "right"] as const} onChange={(v) => set({ facing: v })} /></label>
              <label>Looks at <Select value={sc.looks_at ?? "nobody"} options={["nobody", "camera", ...others]} label={(v) => (v === "nobody" ? "nobody" : v === "camera" ? "the camera" : board.nameOf(v))} onChange={(v) => set({ looks_at: v === "nobody" ? null : v })} /></label>
              {others.length > 0 && <label>Touches <Select value={sc.contact?.kind ?? "none"} options={["none", ...CONTACTS] as const} label={words} onChange={(v) => board.setContact(i, ci, v === "none" ? null : { partner: sc.contact?.partner ?? others[0], kind: v })} /></label>}
              {sc.contact && others.length > 1 && <label>With <Select value={sc.contact.partner} options={others} label={board.nameOf} onChange={(v) => board.setContact(i, ci, { partner: v, kind: sc.contact!.kind })} /></label>}
            </div>
            <details open={sc.wear != null}>
              <summary>Clothes in this scene</summary>
              <div className="fields">
                <label>Outfit <Select value={sc.wear?.outfit ?? "usual"} options={["usual", ...OUTFITS] as const} onChange={(v) => board.setWear(i, ci, { outfit: v === "usual" ? null : v })} /></label>
                <label>Hat <Select value={sc.wear?.hat ?? "usual"} options={["usual", "none", ...HATS] as const} label={words} onChange={(v) => board.setWear(i, ci, { hat: v === "usual" ? null : v })} /></label>
                <label>Accessory <Select value={extra == null ? "usual" : (extra[0] ?? "none")} options={["usual", "none", ...ACCESSORIES] as const} label={words} onChange={(v) => board.setWear(i, ci, { accessories: v === "usual" ? null : v === "none" ? [] : extra?.[1] && extra[1] !== v ? [v, extra[1]] : [v] })} /></label>
                {extra?.[0] && <label>And <Select value={extra[1] ?? "none"} options={["none", ...ACCESSORIES.filter((a) => a !== extra[0])] as const} label={words} onChange={(v) => board.setWear(i, ci, { accessories: v === "none" ? [extra[0]!] : [extra[0]!, v] })} /></label>}
              </div>
            </details>
          </article>
        );
      })}
      {people.length < 3 && free && <button className="btn btn-secondary btn-small" onClick={() => board.setScene(i, { characters: [...people, { character_id: free.id, action: "idle", placement: people.length ? "left" : "center", facing: "right" }] })}>Add Cast</button>}
      {board.cast.length === 0 && <p className="hint">Add someone under Scenes, Cast first.</p>}
    </>
  );
}

function ShotsTab({ index: i, board, s }: SceneProps) {
  const shots = s.shots ?? [];
  const setShots = (next: Shot[]) => board.setScene(i, { shots: next });
  const patch = (k: number, p: Partial<Shot>) => setShots(shots.map((x, j) => (j === k ? { ...x, ...p } : x)));
  const move = (k: number, by: number) => {
    const next = [...shots];
    [next[k], next[k + by]] = [next[k + by], next[k]];
    setShots(next);
  };
  const people = (s.characters ?? []).map((c) => c.character_id);
  return (
    <>
      <p className="hint">{shots.length ? "Played in order, cut on the downbeats, and repeated if the section is longer." : "No shot list, so shots are chosen from the action."}</p>
      {shots.map((sh, k) => (
        <article key={k} className="card shot-row">
          <span className="time">{k + 1}</span>
          <div className="fields">
            <label>Size <Select value={sh.size ?? "medium"} options={SHOT_SIZES} label={words} onChange={(v) => patch(k, { size: v })} /></label>
            <label>Angle <Select value={sh.angle ?? "eye"} options={SHOT_ANGLES} label={(v) => (v === "eye" ? "eye level" : words(v))} onChange={(v) => patch(k, { angle: v })} /></label>
            <label>Camera <Select value={sh.move ?? "push_in"} options={SHOT_MOVES} label={(v) => (v === "static" ? "still" : words(v))} onChange={(v) => patch(k, { move: v })} /></label>
            {people.length > 1 && <label>Of <Select value={sh.subject ?? "all"} options={["all", ...people]} label={(v) => (v === "all" ? "everyone" : board.nameOf(v))} onChange={(v) => patch(k, { subject: v === "all" ? null : v })} /></label>}
            <label title="Compared with the scene's other shots">Length <input type="range" min={0.5} max={3} step={0.25} value={sh.hold ?? 1} onChange={(e) => patch(k, { hold: Number(e.target.value) })} /></label>
          </div>
          <div className="stack">
            <button className="iconbtn" aria-label={`Move shot ${k + 1} earlier`} disabled={k === 0} onClick={() => move(k, -1)}>↑</button>
            <button className="iconbtn" aria-label={`Move shot ${k + 1} later`} disabled={k === shots.length - 1} onClick={() => move(k, 1)}>↓</button>
            <button className="iconbtn" aria-label={`Remove shot ${k + 1}`} onClick={() => setShots(shots.filter((_, j) => j !== k))}>✕</button>
          </div>
        </article>
      ))}
      {shots.length < MAX_SHOTS && <button className="btn btn-secondary btn-small" onClick={() => setShots([...shots, { size: shots.length ? "medium" : "wide", angle: "eye", move: "push_in", hold: 1 }])}>Add a shot</button>}
    </>
  );
}

// The generated type is a union of fixed-length tuples; the backend enforces 2-8 colors.
const asOverride = (colors: string[]) => colors as PaletteOverride;

function LookTab({ index: i, projectId, plan, onPlan, flush, filmed, lyricVideo, hasKey }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const alive = useAlive();
  const at = plan?.sections.findIndex((x) => x.section_ref === i) ?? -1;
  const s = plan?.sections[at];
  if (!plan || !s) return <p className="hint">No style plan yet. Make one in the Look step.</p>;
  const set = (patch: Partial<StyleSection>) => onPlan((p) => ({ ...p, sections: p.sections.map((x, j) => (j === at ? { ...x, ...patch } : x)) }));
  const redo = async () => {
    setBusy(true);
    setError("");
    try {
      // Edits go first so the regenerated section is judged against the current plan.
      await flush();
      const made = await regenerateSection(projectId, at);
      set(made);
    } catch (e) {
      if (alive.current) setError(errorMessage(e));
    } finally {
      if (alive.current) setBusy(false);
    }
  };
  return (
    <>
      <div className="fields">
        <label>Color grade <Select value={s.grade ?? "none"} options={GRADES} onChange={(v) => set({ grade: v })} /></label>
        <label title="How hard this section hits: cutting, movement and light">Intensity <input type="range" min={0} max={1} step={0.05} value={s.intensity} onChange={(e) => set({ intensity: Number(e.target.value) })} /></label>
        {!filmed && (
          <>
            <label>Warmth <input type="range" min={-1} max={1} step={0.1} value={s.palette_shift ?? 0} onChange={(e) => set({ palette_shift: Number(e.target.value) })} /></label>
            <label>Camera <Select value={s.camera_motion ?? "none"} options={CAMERA_MOTIONS} label={words} onChange={(v) => set({ camera_motion: v })} /></label>
            <label title="Used where Transitions is set to the style plan">Transition in <Select value={s.transition_in ?? "crossfade"} options={TRANSITIONS} label={words} onChange={(v) => set({ transition_in: v })} /></label>
            {lyricVideo && <label>Lyrics <Select value={s.lyric_animation ?? "pop"} options={LYRIC_ANIMATIONS} label={words} onChange={(v) => set({ lyric_animation: v })} /></label>}
            <label>Abstract visual <Select value={s.visual_preset} options={VISUAL_PRESETS} label={words} onChange={(v) => set({ visual_preset: v, preset_params: {} })} /></label>
          </>
        )}
      </div>
      {!filmed && (
        <details>
          <summary>Fine-tune the abstract visual</summary>
          <div className="fields">
            {PRESET_PARAMS[s.visual_preset].map((spec) => {
              const v = Number(s.preset_params?.[spec.key] ?? spec.default);
              return <label key={spec.key}>{spec.label} ({v}) <input type="range" min={spec.min} max={spec.max} step={spec.step} value={v} onChange={(e) => set({ preset_params: { ...s.preset_params, [spec.key]: Number(e.target.value) } })} /></label>;
            })}
          </div>
          <label className="check">
            <input type="checkbox" checked={!!s.palette_override} onChange={(e) => set({ palette_override: e.target.checked ? asOverride(plan.global.palette.length >= 2 ? plan.global.palette.slice(0, 8) : ["#000000", "#ffffff"]) : undefined })} />
            <span>Own colors for this section</span>
          </label>
          <div className="row tight">
            {s.palette_override?.map((c, ci) => <input key={ci} type="color" aria-label={`Section color ${ci + 1}`} value={c} onChange={(e) => set({ palette_override: asOverride(s.palette_override!.map((x, j) => (j === ci ? e.target.value : x))) })} />)}
          </div>
        </details>
      )}
      <p><button className="btn btn-secondary btn-small" disabled={busy || !hasKey} title={hasKey ? "" : "Add your Claude API key in the video settings first"} onClick={redo}>{busy ? "Asking Claude…" : "Redo this section's look"}</button></p>
      {error && <p className="error">{error}</p>}
    </>
  );
}

/** A seconds field that only commits on blur or Enter, so typing "12." doesn't try to save a half-typed time. */
function TimeField({ value, onCommit, disabled }: { value: number; onCommit: (t: number) => void; disabled: boolean }) {
  const [draft, setDraft] = useState(value.toFixed(2));
  useEffect(() => setDraft(value.toFixed(2)), [value]);
  const commit = () => {
    const t = Number(draft);
    if (draft.trim() === "" || !Number.isFinite(t) || Math.abs(t - value) < 0.005) return setDraft(value.toFixed(2));
    onCommit(t);
  };
  return <input type="number" step={0.01} min={0} disabled={disabled} value={draft} onChange={(e) => setDraft(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()} />;
}

function TimingTab({ index: i, sections, sectionsEdited, onSections }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const alive = useAlive();
  const s = sections[i];
  const apply = async (build: () => SectionEdit[]) => {
    setBusy(true);
    setError("");
    try {
      await onSections(build);
    } catch (e) {
      if (alive.current) setError(errorMessage(e));
    } finally {
      if (alive.current) setBusy(false);
    }
  };
  return (
    <>
      <div className="fields">
        <label>Name <input key={s.label} defaultValue={s.label} disabled={busy} onBlur={(e) => e.target.value.trim() !== s.label && apply(() => renameSection(sections, i, e.target.value))} /></label>
        <label>Starts at (seconds) {i === 0 ? <input value="0.00" disabled /> : <TimeField value={s.start} disabled={busy} onCommit={(t) => apply(() => moveStart(sections, i, t))} />}</label>
      </div>
      <p className="hint">Ends at {s.end.toFixed(2)} s, where the next section starts.</p>
      <div className="row tight">
        <button className="btn btn-secondary btn-small" disabled={busy} onClick={() => apply(() => splitSection(sections, i))}>Split in two</button>
        <button className="btn btn-ghost btn-small" disabled={busy || sections.length < 2} onClick={() => apply(() => removeSection(sections, i))}>Merge into {i > 0 ? "the one before" : "the next"}</button>
      </div>
      <p className="hint">Scenes, looks and directions move along.{sectionsEdited && " Analyzing the song again replaces the sections you edited."}</p>
      {error && <p className="error">{error}</p>}
    </>
  );
}
