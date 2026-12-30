"""The catalogue of real, photographed places the realistic renderer can film in (shared/locations.json)."""

import json
from pathlib import Path

LOCATIONS: list[dict] = json.loads((Path(__file__).resolve().parents[2] / "shared" / "locations.json").read_text())
BY_ID = {p["id"]: p for p in LOCATIONS}


def listing() -> str:
    """One line per place, grouped by setting, for Claude's instructions."""
    rows = []
    for setting in dict.fromkeys(p["setting"] for p in LOCATIONS):
        rows.append(f"{setting}:")
        rows += [f"  {p['id']} ({p['time']}{'' if p['weather'] == 'clear' else ', ' + p['weather']}): {p['look']}" for p in LOCATIONS if p["setting"] == setting]
    return "\n".join(rows)
