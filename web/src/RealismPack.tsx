import { useCallback, useEffect, useRef, useState } from "react";
import type { RealismStatus } from "../../shared/types";
import { downloadRealism, errorMessage, realismStatus } from "./api";

const POLL_MS = 1000;

/** Whether the realistic renderer can be used, with its one-time download. Shows nothing once everything is there. */
export function RealismPack() {
  const [status, setStatus] = useState<RealismStatus | null>(null);
  const [error, setError] = useState("");
  const timer = useRef<number | undefined>(undefined);

  const check = useCallback(async (ask: () => Promise<RealismStatus>) => {
    window.clearTimeout(timer.current);
    try {
      const s = await ask();
      setStatus(s);
      setError("");
      if (s.downloading) timer.current = window.setTimeout(() => check(realismStatus), POLL_MS);
    } catch (e) {
      setError(errorMessage(e));
    }
  }, []);
  useEffect(() => {
    void check(realismStatus);
    return () => window.clearTimeout(timer.current);
  }, [check]);

  if (error) return <p className="error">{error}</p>;
  if (!status || (status.ready && status.blender)) return null;
  return (
    <div className="card notice">
      {!status.blender && <p>Blender isn't installed. The realistic film needs it: get it from <a href="https://www.blender.org/download/" target="_blank" rel="noreferrer">blender.org</a>, then reopen this page.</p>}
      {!status.ready && (
        <>
          <p>The realistic film needs its people and recorded movement, a one-time download of about 280 MB. Each place is downloaded the first time it's filmed (about 25 MB). Without it, scenes are filmed with simple drawn figures.</p>
          {status.downloading ? (
            <p><progress value={status.progress ?? 0} max={1} /> {Math.round((status.progress ?? 0) * 100)}%, {status.stage}</p>
          ) : (
            <button className="btn btn-primary btn-small" onClick={() => check(downloadRealism)}>Download</button>
          )}
          {status.error && !status.downloading && <p className="error">Download failed: {status.error}</p>}
        </>
      )}
    </div>
  );
}
