import { useEffect, useState } from "react";
import type { CastPicture, Character } from "../../shared/types";
import { poseFor } from "video/src/scenes/actions";
import { Figure } from "video/src/scenes/Figure";
import { resolveCharacter } from "video/src/scenes/normalize";
import { castPictures, castPictureUrl, errorMessage, pictureCast } from "./api";
import { useAlive } from "./jobs";

const STANDING = poseFor("idle", { t: 0, beat: 0, beatLen: 0.5, energy: 0, seed: 1, variant: 0 });

/** The drawn figure in this character's clothes; it follows every change at once. */
export function Sketch({ character }: { character: Character }) {
  const c = resolveCharacter(character);
  return (
    <svg className="cast-sketch" viewBox="0 0 110 230" role="img" aria-label={`Sketch of ${character.name || "this character"}`}>
      <Figure pose={STANDING} colors={c.colors} hair={c.hair} outfit={c.outfit} hat={c.hat ?? undefined} accessories={c.accessories} gender={c.gender} gaze="camera" face={{ mood: "neutral", t: 1 }} facing="right" x={55} y={222} size={172 * c.build} shadow="#000000" />
    </svg>
  );
}

/** Everything a film shows of a character, written the same way whether a setting was left alone or set to what it already was. */
export function lookOf(c: Character): string {
  const r = resolveCharacter(c);
  return JSON.stringify([
    r.gender, c.age ?? "young", r.hair, r.outfit, r.hat, [...r.accessories].sort(), r.build,
    ["body", "hair", "top", "bottom", "accent"].map((k) => c.colors[k as keyof Character["colors"]].toLowerCase()),
    c.face ? Object.entries(c.face).filter(([, v]) => v).sort(([a], [b]) => a.localeCompare(b)) : null,
    c.weight ?? null, c.muscle ?? null, c.ancestry ?? null, c.eye_color ?? null, c.freckles ?? null, c.facial_hair ?? "none", c.makeup ?? "none",
  ]);
}

export type Pictures = ReturnType<typeof usePictures>;

/** The real pictures of a project's cast. Lives above the steps, so a picture being made isn't lost by looking elsewhere. */
export function usePictures(projectId: string | null) {
  const [made, setMade] = useState<{ project: string; all: CastPicture[] } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<{ project: string; id: string; text: string } | null>(null);
  const alive = useAlive();
  useEffect(() => {
    if (!projectId) return;
    let current = true;
    // Without the list (an older or restarting server) the pictures can still be made anew.
    castPictures(projectId).then((all) => current && setMade({ project: projectId, all }), () => {});
    return () => { current = false; };
  }, [projectId]);

  return {
    busy,
    /** The picture of this character; none if it shows someone else who had the same id before the cast was planned again. */
    of: (c: Character) => {
      const p = made?.project === projectId ? made?.all.find((x) => x.character.id === c.id) : undefined;
      return p && (p.character.name === (c.name ?? "") || lookOf(p.character) === lookOf(c)) ? p : undefined;
    },
    errorOf: (id: string) => (error?.project === projectId && error?.id === id ? error.text : ""),
    make: async (c: Character) => {
      if (!projectId || busy) return;
      setBusy(c.id);
      setError(null);
      try {
        const p = await pictureCast(projectId, { ...c, svg: null });
        if (alive.current) setMade((cur) => ({ project: projectId, all: [...(cur?.project === projectId ? cur.all.filter((x) => x.character.id !== c.id) : []), p] }));
      } catch (e) {
        if (alive.current) setError({ project: projectId, id: c.id, text: errorMessage(e) });
      } finally {
        if (alive.current) setBusy(null);
      }
    },
  };
}

/** What a character looks like: a sketch that keeps up with the settings and, for a film, real pictures on request. */
export function CastLook({ projectId, character: c, pictures }: { projectId: string; character: Character; pictures: Pictures | null }) {
  const picture = pictures?.of(c);
  const making = pictures?.busy === c.id;
  const old = picture && lookOf(picture.character) !== lookOf(c);
  const error = pictures?.errorOf(c.id);
  return (
    <div className="cast-look">
      <div className="views">
        <Sketch character={c} />
        {picture && (["full", "face"] as const).map((view) => (
          <a key={view} className={view} href={castPictureUrl(projectId, picture, view)} target="_blank" rel="noreferrer" title="Open full size">
            <img className={old || making ? "old" : ""} src={castPictureUrl(projectId, picture, view)} alt={`${c.name || "This character"} in the film, ${view === "full" ? "full length" : "close up"}`} />
          </a>
        ))}
      </div>
      {pictures && (
        <div className="row tight">
          <button className="btn btn-secondary btn-small" disabled={pictures.busy !== null} onClick={() => pictures.make(c)}>{making ? "Filming…" : picture ? "See this person again" : "See this person"}</button>
          <span className="hint">{making ? "This takes a few seconds." : old ? "Changed since this picture was made." : picture ? "As they look in the film." : "The sketch leaves out facial hair, face shape and build."}</span>
        </div>
      )}
      {error && <p className="error">{error}</p>}
    </div>
  );
}
