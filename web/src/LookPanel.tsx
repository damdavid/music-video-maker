import type { StyleGlobal, StylePlan } from "../../shared/types";
import { FontPicker } from "./FontPicker";
import { Select } from "./Select";
import { TagsInput } from "./TagsInput";
import { LOOKS, TYPOGRAPHY, VISUAL_PRESETS, words } from "./vocab";

type Props = {
  plan: StylePlan | null;
  busy: boolean;
  error: string;
  hasKey: boolean;
  filmed: boolean;
  onGenerate: () => void;
  onChange: (update: (p: StylePlan) => StylePlan) => void;
};

/** The look of the whole video. What differs per section is in the inspector's Look tab. */
export function LookPanel({ plan, busy, error, hasKey, filmed, onGenerate, onChange }: Props) {
  const g = plan?.global;
  const set = (patch: Partial<StyleGlobal>) => onChange((p) => ({ ...p, global: { ...p.global, ...patch } }));
  return (
    <>
      <div className="step-head">
        <div>
          <h1>Look</h1>
          <p className="hint">Colors, lettering and energy for the whole video. Select a section to change it on its own.</p>
        </div>
        <button
          className={`btn ${plan ? "btn-secondary" : "btn-primary"}`}
          disabled={busy || !hasKey}
          title={hasKey ? "" : "Add your Claude API key in the video settings first"}
          onClick={() => {
            if (plan && !window.confirm("Make a new style plan? This replaces the colors and section looks you have now.")) return;
            onGenerate();
          }}
        >
          {busy ? "Designing…" : plan ? "Design again" : "Design the look"}
        </button>
      </div>
      {busy && <p className="hint">Asking Claude. This can take up to a minute at higher effort levels.</p>}
      {error && <p className="error">Style plan failed: {error}</p>}
      {!plan && !busy && <p className="hint">Nothing here yet. Claude designs a look from the song's details, its energy and your directions.</p>}
      {plan && g && (
        <>
          {plan.rationale && <p className="quote">{plan.rationale}</p>}
          <section className="panel">
            <h3>Colors</h3>
            <div className="row tight">
              {g.palette.map((c, i) => <input key={i} type="color" className="big" aria-label={`Palette color ${i + 1}`} value={c} onChange={(e) => set({ palette: g.palette.map((p, j) => (j === i ? e.target.value : p)) })} />)}
            </div>
            {filmed && <p className="hint">The film takes its color from its places and grades. The last color here marks the words being sung.</p>}
            <div className="fields">
              {!filmed && <>
                <label>Finish <Select value={g.look ?? "clean"} options={LOOKS} label={(v) => (v === "riso" ? "riso print" : v)} onChange={(v) => set({ look: v })} /></label>
                <label>Abstract background <Select value={g.background_preset} options={VISUAL_PRESETS} label={words} onChange={(v) => set({ background_preset: v })} /></label>
              </>}
              <label>Grain <input type="range" min={0} max={1} step={0.05} value={g.grain ?? 0} onChange={(e) => set({ grain: Number(e.target.value) })} /></label>
              <label>Vignette <input type="range" min={0} max={1} step={0.05} value={g.vignette ?? 0} onChange={(e) => set({ vignette: Number(e.target.value) })} /></label>
            </div>
            {filmed && <p className="hint">Film grain and darker corners, as from a real camera. The player doesn't show them: use <em>Film this moment</em>.</p>}
          </section>
          {!filmed && (
            <section className="panel">
              <h3>Lettering</h3>
              <div className="fields">
                {/* Not a <label>: clicks on the picker's panel would be forwarded to its toggle and close it. */}
                <div className="field">Font <FontPicker value={g.font_family} onChange={(family) => set({ font_family: family })} /></div>
                <label>Style <Select value={g.typography_style} options={TYPOGRAPHY} onChange={(v) => set({ typography_style: v })} /></label>
              </div>
              <label className="form-row">
                <span className="field-label">Words to emphasize (comma separated)</span>
                <TagsInput value={plan.emphasis_words ?? []} onChange={(list) => onChange((p) => ({ ...p, emphasis_words: list }))} />
              </label>
            </section>
          )}
        </>
      )}
    </>
  );
}
