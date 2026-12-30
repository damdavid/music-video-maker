import { useState } from "react";
import type { Scene } from "../../shared/types";
import { PLACES, type Place, placePicture } from "./locations";
import { Overlay } from "./Overlay";
import { SETTINGS, TIMES, words } from "./vocab";

type Props = { value: string | null | undefined; setting: Scene["setting"]; onPick: (p: Place | null) => void; onClose: () => void };

/** The photographed places a scene can be filmed in. */
export function LocationPicker({ value, setting, onPick, onClose }: Props) {
  const [kind, setKind] = useState<string>(value ? setting : "all");
  const [time, setTime] = useState("any");
  const [text, setText] = useState("");
  const needle = text.trim().toLowerCase();
  const shown = PLACES.filter((p) => (kind === "all" || p.setting === kind) && (time === "any" || p.time === time) && (!needle || `${p.name} ${p.look}`.toLowerCase().includes(needle)));
  return (
    <Overlay title="Choose a place" onClose={onClose}>
      <div className="row tight">
        <select aria-label="Kind of place" value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="all">All places</option>
          {SETTINGS.map((s) => <option key={s} value={s}>{s === "void" ? "stage, studio, ruins" : s}</option>)}
        </select>
        <select aria-label="Time of day" value={time} onChange={(e) => setTime(e.target.value)}>
          <option value="any">Any time</option>
          {TIMES.map((t) => <option key={t}>{t}</option>)}
        </select>
        <input className="grow" type="search" aria-label="Search places" placeholder="Search: river, neon, ruins…" value={text} onChange={(e) => setText(e.target.value)} />
        <button className="btn btn-ghost btn-small" onClick={() => onPick(null)}>Choose for me</button>
      </div>
      <div className="places">
        {shown.map((p) => (
          <button key={p.id} className={`place${p.id === value ? " on" : ""}`} aria-pressed={p.id === value} title={p.look} onClick={() => onPick(p)}>
            <img loading="lazy" src={placePicture(p.id)} alt="" />
            <strong>{p.name}</strong>
            <span>{words(p.time)}{p.weather !== "clear" ? `, ${p.weather}` : ""}</span>
          </button>
        ))}
        {shown.length === 0 && <p className="hint">No place matches.</p>}
      </div>
    </Overlay>
  );
}
