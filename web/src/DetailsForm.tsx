import type { Meta } from "../../shared/types";
import { TagsInput } from "./TagsInput";

type Props = { meta: Meta; onMeta: (m: Meta) => void };

/** What the song is and what it's about: everything Claude knows of it besides the audio and lyrics. */
export function DetailsForm({ meta, onMeta }: Props) {
  const set = <K extends keyof Meta>(k: K, v: Meta[K]) => onMeta({ ...meta, [k]: v });
  return (
    <section className="panel">
      <h3>About the song</h3>
      <div className="fields">
        <label>Title <input value={meta.title} onChange={(e) => set("title", e.target.value)} /></label>
        <label>Artist <input value={meta.artist} onChange={(e) => set("artist", e.target.value)} /></label>
      </div>
      <label className="form-row">
        <span className="field-label">What is it about?</span>
        <textarea rows={3} value={meta.meaning} placeholder="The story or feeling, in your own words. The scenes are planned from this." onChange={(e) => set("meaning", e.target.value)} />
      </label>
      <div className="fields">
        <label>Genre <input value={meta.genre} onChange={(e) => set("genre", e.target.value)} /></label>
        <label>Moods (comma separated) <TagsInput value={meta.mood_tags ?? []} onChange={(tags) => set("mood_tags", tags)} /></label>
        <label>Overall energy
          <select value={meta.energy} onChange={(e) => set("energy", e.target.value as Meta["energy"])}>
            <option>low</option>
            <option>medium</option>
            <option>high</option>
          </select>
        </label>
        <label>Influences or era <input value={meta.influences} onChange={(e) => set("influences", e.target.value)} /></label>
      </div>
    </section>
  );
}
