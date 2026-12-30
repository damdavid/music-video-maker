import type { Meta, Settings } from "../../shared/types";
import { TagsInput } from "./TagsInput";

type Props = { meta: Meta; settings: Settings; onMeta: (m: Meta) => void; onSettings: (s: Settings) => void };

export function DetailsForm({ meta, settings, onMeta, onSettings }: Props) {
  const set = <K extends keyof Meta>(k: K, v: Meta[K]) => onMeta({ ...meta, [k]: v });
  return (
    <fieldset className="panel">
      <legend>Song details</legend>
      <div className="row" style={{ alignItems: "flex-start" }}>
        <label className="form-row grow">
          <span className="field-label">Title</span>
          <input value={meta.title} onChange={(e) => set("title", e.target.value)} />
        </label>
        <label className="form-row grow">
          <span className="field-label">Artist</span>
          <input value={meta.artist} onChange={(e) => set("artist", e.target.value)} />
        </label>
      </div>
      <label className="form-row">
        <span className="field-label">What is the song about? (meaning)</span>
        <textarea rows={3} value={meta.meaning} onChange={(e) => set("meaning", e.target.value)} />
      </label>
      <label className="form-row">
        <span className="field-label">Genre</span>
        <input value={meta.genre} onChange={(e) => set("genre", e.target.value)} />
      </label>
      <label className="form-row">
        <span className="field-label">Mood tags (comma separated)</span>
        <TagsInput value={meta.mood_tags ?? []} onChange={(tags) => set("mood_tags", tags)} />
      </label>
      <label className="form-row">
        <span className="field-label">Overall energy</span>
        <select value={meta.energy} onChange={(e) => set("energy", e.target.value as Meta["energy"])}>
          <option>low</option>
          <option>medium</option>
          <option>high</option>
        </select>
      </label>
      <label className="form-row">
        <span className="field-label">Influences / era</span>
        <input value={meta.influences} onChange={(e) => set("influences", e.target.value)} />
      </label>
      <div className="row">
        <label>
          Aspect{" "}
          <select value={settings.aspect ?? "16:9"} onChange={(e) => onSettings({ ...settings, aspect: e.target.value as Settings["aspect"] })}>
            <option>16:9</option>
            <option>9:16</option>
            <option>1:1</option>
          </select>
        </label>
        <label>
          Resolution{" "}
          <select value={settings.resolution ?? "1080p"} onChange={(e) => onSettings({ ...settings, resolution: e.target.value as Settings["resolution"] })}>
            <option>720p</option>
            <option>1080p</option>
          </select>
        </label>
        <label title="Remotion: the flat 2D look, with the live preview below. Blender: realistic 3D, rendered only when you export, and much slower. Slideshow: your own pictures (added under Pictures) behind the lyrics.">
          Renderer{" "}
          <select value={settings.renderer ?? "remotion"} onChange={(e) => onSettings({ ...settings, renderer: e.target.value as Settings["renderer"] })}>
            <option value="remotion">Remotion (2D, live preview)</option>
            <option value="blender">Blender (realistic 3D)</option>
            <option value="slideshow">Slideshow (your pictures)</option>
          </select>
        </label>
        <label title="How lyric lines fade in and out and hand over to the next one. Gentle fades more slowly and lifts the old line away.">
          Lyric fade{" "}
          <select value={settings.lyric_fade ?? "gentle"} onChange={(e) => onSettings({ ...settings, lyric_fade: e.target.value as Settings["lyric_fade"] })}>
            <option value="hard">Hard</option>
            <option value="normal">Normal</option>
            <option value="gentle">Gentle</option>
          </select>
        </label>
        <label title="Where section changes get their transition: chosen from how the music changes there, or the style plan's own choice per section.">
          Transitions{" "}
          <select value={settings.transitions ?? "music"} onChange={(e) => onSettings({ ...settings, transitions: e.target.value as Settings["transitions"] })}>
            <option value="music">From the music</option>
            <option value="plan">From the style plan</option>
          </select>
        </label>
        <label title="Smoother motion, by averaging each frame over a few moments (Remotion only). Renders and the preview take several times longer.">
          Motion blur{" "}
          <select value={settings.motion_blur ?? "off"} onChange={(e) => onSettings({ ...settings, motion_blur: e.target.value as Settings["motion_blur"] })}>
            <option value="off">Off</option>
            <option value="light">Light (3 samples)</option>
            <option value="strong">Strong (5 samples)</option>
          </select>
        </label>
        <label title="Adds background figures that react to the beat in energetic sections. A scene's own crowd number always wins.">
          <input type="checkbox" checked={settings.crowds ?? true} onChange={(e) => onSettings({ ...settings, crowds: e.target.checked })} /> Background crowds in intense scenes
        </label>
        <label title="The song title and artist at the start: held through the intro until the first lyric appears (up to 8 seconds).">
          <input type="checkbox" checked={settings.title_card ?? true} onChange={(e) => onSettings({ ...settings, title_card: e.target.checked })} /> Show title and artist at the start
        </label>
        <label title="Also show the title and artist as the video ends: after the last lyric has cleared (skipped if the lyrics run to the end). Without lyrics the closing card is always shown while the start option is on.">
          <input type="checkbox" checked={settings.title_card_end ?? false} onChange={(e) => onSettings({ ...settings, title_card_end: e.target.checked })} /> Show title and artist at the end too
        </label>
        <label title="How the cover picture (under Pictures) sits on the title cards: a square above the title and artist, or filling the frame with the text over it.">
          Cover layout{" "}
          <select value={settings.title_cover_layout ?? "above"} onChange={(e) => onSettings({ ...settings, title_cover_layout: e.target.value as Settings["title_cover_layout"] })}>
            <option value="above">Square above the text</option>
            <option value="full">Full screen behind the text</option>
          </select>
        </label>
        <label title="With the full-screen cover layout: the picture drifts slowly from its bottom to its top while the card shows.">
          <input type="checkbox" checked={settings.title_cover_pan ?? false} disabled={(settings.title_cover_layout ?? "above") !== "full"} onChange={(e) => onSettings({ ...settings, title_cover_pan: e.target.checked })} /> Pan the full-screen cover upward
        </label>
        <label>
          <input type="checkbox" checked={settings.lyric_video} onChange={(e) => onSettings({ ...settings, lyric_video: e.target.checked })} /> Lyric video (show lyrics on screen)
        </label>
      </div>
    </fieldset>
  );
}
