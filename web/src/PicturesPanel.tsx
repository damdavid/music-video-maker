import { useState } from "react";
import type { Pictures } from "../../shared/types";
import { addSlides, clearCover, errorMessage, pictureUrl, removeSlide, reorderSlides, setCover } from "./api";

const ACCEPT = "image/png,image/jpeg,image/webp,image/gif";

type Props = { projectId: string; pictures: Pictures; slideshow: boolean; onChange: (p: Pictures) => void };

/** The pictures a project carries: one cover for the title cards, and the slides the Slideshow renderer cycles through. */
export function PicturesPanel({ projectId, pictures, slideshow, onChange }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const slides = pictures.slides ?? [];

  const act = async (f: () => Promise<Pictures>) => {
    setBusy(true);
    setError("");
    try {
      onChange(await f());
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const move = (i: number, by: number) => {
    const order = [...slides];
    [order[i], order[i + by]] = [order[i + by], order[i]];
    void act(() => reorderSlides(projectId, order));
  };

  return (
    <fieldset className="panel">
      <legend>Pictures</legend>
      <div className="form-row">
        <span className="field-label">Cover picture</span>
        <div className="row tight">
          {pictures.cover && <img className="pic-thumb" src={pictureUrl(projectId, pictures.cover)} alt="Cover" />}
          <input
            key={pictures.cover ?? "none"}
            type="file"
            accept={ACCEPT}
            disabled={busy}
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) void act(() => setCover(projectId, f));
            }}
          />
          {pictures.cover && <button className="btn btn-ghost btn-compact" disabled={busy} onClick={() => act(() => clearCover(projectId))}>Remove</button>}
        </div>
        <span className="hint">Shown above the title and artist on the opening and closing cards, in both Remotion and Blender. It's cropped to a square.</span>
      </div>
      <div className="form-row">
        <span className="field-label">Slideshow pictures{slideshow ? "" : " (used when the renderer is Slideshow)"}</span>
        <input
          key={slides.length}
          type="file"
          accept={ACCEPT}
          multiple
          disabled={busy}
          onChange={(e) => {
            const files = Array.from(e.target.files ?? []);
            if (files.length) void act(() => addSlides(projectId, files));
          }}
        />
        {slides.length > 0 && (
          <ol className="pic-list">
            {slides.map((name, i) => (
              <li key={name}>
                <img className="pic-thumb" src={pictureUrl(projectId, name)} alt={`Slide ${i + 1}`} />
                <button className="btn btn-ghost btn-compact" disabled={busy || i === 0} aria-label={`Move slide ${i + 1} earlier`} onClick={() => move(i, -1)}>↑</button>
                <button className="btn btn-ghost btn-compact" disabled={busy || i === slides.length - 1} aria-label={`Move slide ${i + 1} later`} onClick={() => move(i, 1)}>↓</button>
                <button className="btn btn-ghost btn-compact" disabled={busy} onClick={() => act(() => removeSlide(projectId, name))}>Remove</button>
              </li>
            ))}
          </ol>
        )}
        <span className="hint">The slideshow fills the frame with these in order, cutting on the downbeats and repeating if the song outlasts them. Lyrics are drawn over it.</span>
        {slideshow && slides.length === 0 && <span className="error">Add at least one picture before exporting a slideshow.</span>}
      </div>
      {error && <p className="error">{error}</p>}
    </fieldset>
  );
}
