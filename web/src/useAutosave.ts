import { useCallback, useEffect, useRef, useState } from "react";
import { errorMessage } from "./api";

const DEBOUNCE_MS = 800;

export type SaveState = "idle" | "saving" | "saved" | "error";

/**
 * Saves a value a moment after it changes. What a project had when it was opened is the baseline, so opening one never
 * rewrites it. Saves run one at a time and always write the newest value; null means there is nothing to save yet.
 * While `paused` (the server is rewriting the same file) nothing is saved on its own; edits made meanwhile go out afterwards.
 */
export function useAutosave<T>(projectId: string | null, value: T | null, save: (id: string, value: T) => Promise<unknown>, paused = false) {
  const [state, setState] = useState<SaveState>("idle");
  const [error, setError] = useState("");
  const snap = JSON.stringify(value);
  const latest = useRef({ projectId, value, snap, save });
  latest.current = { projectId, value, snap, save };
  const baseline = useRef<{ id: string | null; snap: string }>({ id: null, snap: "" });
  const queue = useRef<Promise<void>>(Promise.resolve());

  /**
   * Rejects if the save fails. `force` saves even if nothing changed since open, for a project whose details were never
   * written (just created). `target` names that project before it's the current one (its id isn't rendered yet).
   */
  const flush = useCallback((force = false, target?: string): Promise<void> => {
    const run = queue.current.then(async () => {
      const { value: v, snap: s, projectId: open, save: write } = latest.current;
      const id = target ?? open;
      if (!id || v === null) return;
      if (!force && baseline.current.id === id && baseline.current.snap === s) return;
      setState("saving");
      try {
        await write(id, v);
        // Another project may have been opened meanwhile; its baseline is what it was opened with.
        if (latest.current.projectId !== id) return;
        baseline.current = { id, snap: s };
        setError("");
        setState("saved");
      } catch (e) {
        if (latest.current.projectId === id) {
          setError(errorMessage(e));
          setState("error");
        }
        throw e;
      }
    });
    // A failed save must not stop later ones from running; callers that need the result still see the rejection.
    queue.current = run.catch(() => {});
    return run;
  }, []);

  useEffect(() => {
    if (!projectId) {
      baseline.current = { id: null, snap: "" };
      setState("idle");
      return;
    }
    if (baseline.current.id !== projectId) {
      baseline.current = { id: projectId, snap };
      setState("idle");
      return;
    }
    if (paused || snap === baseline.current.snap) return;
    const timer = window.setTimeout(() => flush().catch(() => {}), DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [projectId, snap, paused, flush]);

  // Warn rather than silently drop edits that haven't reached the server.
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      const dirty = projectId !== null && value !== null && (state === "saving" || state === "error" || snap !== baseline.current.snap);
      if (dirty) e.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [projectId, state, snap, value]);

  return { state, error, flush };
}
