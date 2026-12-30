import { useEffect, useRef, useState } from "react";
import type { ProjectSummary } from "../../shared/types";
import { errorMessage, forgetProject, importBundle, listProjects, openFolder } from "./api";
import { FolderBrowser } from "./FolderBrowser";

type Props = { currentId: string | null; reloadToken: number; onOpen: (id: string) => void; onNew: () => void; onChanged: () => void };

export function ProjectList({ currentId, reloadToken, onOpen, onNew, onChanged }: Props) {
  const [projects, setProjects] = useState<ProjectSummary[] | null>(null);
  const [error, setError] = useState("");
  const [picking, setPicking] = useState<"open" | "import" | null>(null);
  const [bundle, setBundle] = useState<File | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    listProjects().then(setProjects, (e) => setError(errorMessage(e)));
  }, [reloadToken]);

  const attempt = async (work: () => Promise<void>) => {
    setError("");
    try {
      await work();
    } catch (e) {
      setError(errorMessage(e));
    }
  };

  return (
    <section className="projects">
      {!currentId && <h2>Your projects</h2>}
      <div className="row tight spaced">
        {currentId && <button className="btn btn-primary btn-small" onClick={onNew}>New video</button>}
        <button className="btn btn-secondary btn-small" onClick={() => setPicking("open")}>Open folder…</button>
        <button className="btn btn-secondary btn-small" onClick={() => fileInput.current?.click()}>Import .mvm…</button>
        <input
          ref={fileInput}
          type="file"
          accept=".mvm"
          hidden
          onChange={(e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (f) {
              setBundle(f);
              setPicking("import");
            }
          }}
        />
      </div>
      {error && <p className="error">{error}</p>}
      {projects === null && !error && <p className="hint">Loading…</p>}
      {projects?.length === 0 && <p className="hint">No projects yet.</p>}
      {projects?.map((p) => (
        <div key={p.id} className={`project-row${p.id === currentId ? " current" : ""}${p.missing ? " missing" : ""}`}>
          <button className="project-open" disabled={p.id === currentId || p.missing} onClick={() => onOpen(p.id)}>
            <strong>{p.title || "(untitled)"}</strong>
            {p.artist && <span className="muted">{p.artist}</span>}
            <span className="path" title={p.path}>{p.missing ? "Folder not found: " : ""}{p.path}</span>
            {!p.missing && <span className="caption">{p.id === currentId ? "Open now" : new Date(p.modified * 1000).toLocaleDateString()} · {p.has_video ? "video rendered" : p.has_plan ? "planned" : p.has_analysis ? "analyzed" : "not analyzed"}</span>}
          </button>
          <button className="iconbtn" aria-label={`Remove ${p.title || "project"} from this list`} title="Remove from this list (files stay on disk)" onClick={() => attempt(async () => { await forgetProject(p.id); onChanged(); })}>✕</button>
        </div>
      ))}

      {picking === "open" && (
        <FolderBrowser
          title="Open a project folder"
          mode="pickProject"
          confirmLabel="Open this folder"
          onCancel={() => setPicking(null)}
          onPick={(path) => {
            setPicking(null);
            attempt(async () => onOpen((await openFolder(path)).id));
          }}
        />
      )}
      {picking === "import" && bundle && (
        <FolderBrowser
          title={`Import ${bundle.name} into…`}
          mode="pickDir"
          confirmLabel="Import here"
          onCancel={() => setPicking(null)}
          onPick={(path) => {
            setPicking(null);
            attempt(async () => {
              const imported = await importBundle(bundle, path);
              onChanged();
              onOpen(imported.id);
            });
          }}
        />
      )}
    </section>
  );
}
