// Renders the MusicVideo composition to MP4 and reports progress as JSON lines on stdout.
// Usage: node render.mjs --props props.json --out video.mp4 [--seconds N [--from T]] [--sample SECONDS]
// --sample makes no video: it times two short stretches of frames, for backend/app/estimate.py.
import { bundle } from "@remotion/bundler";
import { renderMedia, selectComposition } from "@remotion/renderer";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const emit = (obj) => process.stdout.write(JSON.stringify(obj) + "\n");

function arg(name) {
  const i = process.argv.indexOf(`--${name}`);
  return i >= 0 ? process.argv[i + 1] : undefined;
}

// Bundling is a fixed-cost prefix, so it takes the first slice of the progress bar.
const BUNDLE_SHARE = 0.1;
const SAMPLE_FRAMES = 150;
const WARM_UP = 30; // opening the browser and loading the song are not frame time

async function sample(composition, serveUrl, inputProps, out) {
  const spots = composition.durationInFrames > 4 * SAMPLE_FRAMES ? [0.3, 0.7] : [0];
  for (const [n, spot] of spots.entries()) {
    const from = Math.round(composition.durationInFrames * spot);
    const to = Math.min(composition.durationInFrames, from + SAMPLE_FRAMES) - 1;
    let first = null, last = null;
    await renderMedia({
      composition, serveUrl, codec: "h264", outputLocation: out, inputProps, frameRange: [from, to],
      onProgress: ({ renderedFrames }) => {
        const at = { frame: renderedFrames, ms: performance.now() };
        if (!first && renderedFrames >= Math.min(WARM_UP, (to - from) / 2)) first = at;
        if (first && renderedFrames > (last ?? first).frame) last = at;
      },
    });
    if (last) emit({ type: "sample", section: n, quality: null, frames: Array.from({ length: last.frame - first.frame }, (_, i) => from + i), seconds: [(last.ms - first.ms) / 1000] });
    emit({ type: "stage", stage: "rendering", progress: BUNDLE_SHARE + (1 - BUNDLE_SHARE) * ((n + 1) / spots.length) });
  }
}

async function main() {
  const propsPath = arg("props");
  const out = arg("out");
  const seconds = arg("seconds") ? Number(arg("seconds")) : null;
  const from = Number(arg("from") ?? 0);
  if (!propsPath || !out) throw new Error("--props and --out are required");
  if (seconds !== null && !(seconds > 0)) throw new Error(`--seconds must be a positive number, got ${arg("seconds")}`);
  if (!(from >= 0)) throw new Error(`--from must be zero or more, got ${arg("from")}`);

  const inputProps = JSON.parse(fs.readFileSync(propsPath, "utf8"));
  fs.mkdirSync(path.dirname(out), { recursive: true });

  emit({ type: "stage", stage: "bundling", progress: 0 });
  const serveUrl = await bundle({
    entryPoint: path.join(here, "src/index.ts"),
    onProgress: (p) => emit({ type: "stage", stage: "bundling", progress: (p / 100) * BUNDLE_SHARE }),
  });

  try {
    const composition = await selectComposition({ serveUrl, id: "MusicVideo", inputProps });
    if (arg("sample")) {
      await sample(composition, serveUrl, inputProps, out);
      return emit({ type: "done" });
    }
    const last = composition.durationInFrames - 1;
    const first = seconds ? Math.min(last, Math.round(from * composition.fps)) : 0;

    emit({ type: "stage", stage: "rendering", progress: BUNDLE_SHARE });
    await renderMedia({
      composition,
      serveUrl,
      codec: "h264",
      outputLocation: out,
      inputProps,
      frameRange: seconds ? [first, Math.min(last, first + Math.max(1, Math.round(seconds * composition.fps)) - 1)] : null,
      onProgress: ({ progress, stitchStage, renderedFrames }) =>
        emit({ type: "stage", stage: stitchStage === "muxing" ? "encoding" : "rendering", progress: BUNDLE_SHARE + progress * (1 - BUNDLE_SHARE), ...(renderedFrames > 0 ? { frame: renderedFrames } : {}) }),
    });

    emit({ type: "done", out, width: composition.width, height: composition.height, fps: composition.fps });
  } finally {
    // Each bundle is a fresh temp folder of its own; left behind, every render would leave another one.
    fs.rmSync(serveUrl, { recursive: true, force: true });
  }
}

main().catch((err) => {
  emit({ type: "error", message: String(err?.message ?? err) });
  process.exit(1);
});
