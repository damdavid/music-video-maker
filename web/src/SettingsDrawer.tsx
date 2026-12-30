import type { Settings, StyleEffort, VisualMode } from "../../shared/types";
import { ApiKeyField } from "./ApiKeyField";
import { Overlay } from "./Overlay";
import { RealismPack } from "./RealismPack";
import { EFFORTS, QUALITIES, RENDERERS, VISUAL_MODES } from "./vocab";

type SetSettings = (s: Settings) => void;
type Props = { settings: Settings; onSettings: SetSettings; onClose: () => void };

/** Which kind of video this is; the first choice, since most other settings depend on it. */
export function RendererChoice({ settings, onSettings }: { settings: Settings; onSettings: SetSettings }) {
  return (
    <div className="choices" role="radiogroup" aria-label="Kind of video">
      {RENDERERS.map((r) => {
        const on = (settings.renderer ?? "remotion") === r.id;
        return (
          <button key={r.id} role="radio" aria-checked={on} className={`choice${on ? " on" : ""}`} onClick={() => onSettings({ ...settings, renderer: r.id })}>
            <strong>{r.name}</strong>
            <span>{r.about}</span>
          </button>
        );
      })}
    </div>
  );
}

/** Settings for the whole video, whatever step you are on. What belongs to one section is in the inspector instead. */
export function SettingsDrawer({ settings, onSettings, onClose }: Props) {
  const set = (patch: Partial<Settings>) => onSettings({ ...settings, ...patch });
  const renderer = settings.renderer ?? "remotion";
  const check = (key: "lyric_video" | "title_card" | "title_card_end" | "title_cover_pan" | "auto_cuts" | "crowds", fallback: boolean, text: string, hint: string, disabled = false) => (
    <label className="check">
      <input type="checkbox" checked={settings[key] ?? fallback} disabled={disabled} onChange={(e) => set({ [key]: e.target.checked })} />
      <span>{text}<small>{hint}</small></span>
    </label>
  );
  return (
    <Overlay kind="drawer" title="Video settings" onClose={onClose}>
      <h3>Kind of video</h3>
      <RendererChoice settings={settings} onSettings={onSettings} />
      {renderer === "blender" && <RealismPack />}

      <h3>Picture</h3>
      <div className="fields">
        <label>Shape
          <select value={settings.aspect ?? "16:9"} onChange={(e) => set({ aspect: e.target.value as Settings["aspect"] })}>
            <option value="16:9">Wide (16:9)</option>
            <option value="9:16">Tall (9:16)</option>
            <option value="1:1">Square (1:1)</option>
          </select>
        </label>
        <label>Resolution
          <select value={settings.resolution ?? "1080p"} onChange={(e) => set({ resolution: e.target.value as Settings["resolution"] })}>
            <option>720p</option>
            <option>1080p</option>
          </select>
        </label>
        {renderer === "blender" && (
          <label>Quality
            <select value={settings.quality ?? "standard"} onChange={(e) => set({ quality: e.target.value as Settings["quality"] })}>
              {QUALITIES.map((q) => <option key={q.id} value={q.id}>{q.name}: {q.about.toLowerCase()}</option>)}
            </select>
          </label>
        )}
        {renderer !== "blender" && (
          <label title="Averages each frame over a few moments. Renders and the preview take several times longer.">Motion blur
            <select value={settings.motion_blur ?? "off"} onChange={(e) => set({ motion_blur: e.target.value as Settings["motion_blur"] })}>
              <option value="off">Off</option>
              <option value="light">Light (3 samples)</option>
              <option value="strong">Strong (5 samples)</option>
            </select>
          </label>
        )}
      </div>

      {renderer !== "slideshow" && (
        <>
          <h3>Scenes</h3>
          {renderer === "remotion" && (
            <div className="fields">
              <label>Show
                <select value={settings.visual_mode ?? "abstract"} onChange={(e) => set({ visual_mode: e.target.value as VisualMode })}>
                  {VISUAL_MODES.map((m) => <option key={m} value={m}>{{ abstract: "Abstract visuals only", scenes: "Drawn scenes", both: "Scenes over abstract visuals" }[m]}</option>)}
                </select>
              </label>
              <label title="Where section changes get their transition from.">Transitions
                <select value={settings.transitions ?? "music"} onChange={(e) => set({ transitions: e.target.value as Settings["transitions"] })}>
                  <option value="music">From the music</option>
                  <option value="plan">From the style plan</option>
                </select>
              </label>
            </div>
          )}
          {check("auto_cuts", true, "Cut between shots on the beat", "Off keeps one slow shot per scene.", renderer === "remotion" && (settings.visual_mode ?? "abstract") === "abstract")}
          {check("crowds", true, "Background people in energetic sections", "A scene's own number of people always wins.")}
        </>
      )}

      <h3>Lyrics</h3>
      {check("lyric_video", true, "Show the lyrics on screen", "Off makes a video without words.")}
      <div className="fields">
        <label title="How lines fade in and out and hand over to the next one.">Line fade
          <select value={settings.lyric_fade ?? "gentle"} disabled={settings.lyric_video === false} onChange={(e) => set({ lyric_fade: e.target.value as Settings["lyric_fade"] })}>
            <option value="hard">Hard</option>
            <option value="normal">Normal</option>
            <option value="gentle">Gentle</option>
          </select>
        </label>
      </div>

      <h3>Title cards</h3>
      {check("title_card", true, "Title and artist at the start", "Held until the first lyric, up to 8 seconds.")}
      {check("title_card_end", false, "Title and artist at the end", "After the last lyric has cleared. Without lyrics it follows the start setting.")}
      <div className="fields">
        <label title="How the cover picture (in the Song step) sits on the title cards.">Cover picture
          <select value={settings.title_cover_layout ?? "above"} onChange={(e) => set({ title_cover_layout: e.target.value as Settings["title_cover_layout"] })}>
            <option value="above">Square above the text</option>
            <option value="full">Full screen behind the text</option>
          </select>
        </label>
      </div>
      {check("title_cover_pan", false, "Drift slowly up the cover", "For the full-screen cover.", (settings.title_cover_layout ?? "above") !== "full")}

      <h3>Claude</h3>
      <div className="fields">
        <label title="How long Claude thinks about the look and the scenes. Higher is slower and costs more.">Planning effort
          <select value={settings.style_effort ?? "high"} onChange={(e) => set({ style_effort: e.target.value as StyleEffort })}>
            {EFFORTS.map((x) => <option key={x}>{x}</option>)}
          </select>
        </label>
      </div>
      <ApiKeyField />
      <p className="hint">Your key stays in this browser and is sent only with requests to Claude.</p>
    </Overlay>
  );
}
