"""Downloads the realism pack and reports progress as JSON lines on stdout. Run: python blender/fetch_assets.py"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mvm import assets  # noqa: E402


def emit(stage: str, progress: float) -> None:
    print(json.dumps({"stage": stage, "progress": round(progress, 4)}), flush=True)


try:
    assets.fetch_core(emit)
except Exception as e:
    print(json.dumps({"error": str(e) or type(e).__name__}), flush=True)
    sys.exit(1)
