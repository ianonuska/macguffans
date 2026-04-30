#!/usr/bin/env python3
"""Apply macguffans review edits to interstellar.json.

Usage:
    cd ~/macguffans
    python apply_review_edits.py

Reads ~/macguffans/edits.json (exported from the extension's settings
overlay), applies keep/cut/rewrite actions to ~/macguffans/interstellar.json,
and writes a timestamped backup before making changes.

- keep: no-op
- cut: removes the annotation from the scene's annotations array
- rewrite: leaves the annotation in place but adds a "_rewrite_note" field.
  Doesn't actually rewrite the text — that's a follow-up step.

Dependency-free. Stdlib only.
"""

import json
import sys
from datetime import datetime
from pathlib import Path


PROJECT_DIR = Path(__file__).parent


def main():
    edits_path = PROJECT_DIR / "edits.json"
    catalog_path = PROJECT_DIR / "interstellar.json"

    if not edits_path.exists():
        print(f"Error: {edits_path} not found.")
        print()
        print("Export edits from the extension first:")
        print("  1. Click the '?' button in the sidebar header")
        print("  2. Click 'export edits' in the settings overlay")
        print("  3. Drop the downloaded edits.json into ~/macguffans/")
        print("  4. Re-run this script")
        sys.exit(1)

    if not catalog_path.exists():
        print(f"Error: {catalog_path} not found.")
        sys.exit(1)

    edits_data = json.loads(edits_path.read_text())
    catalog = json.loads(catalog_path.read_text())

    edits = edits_data.get("edits", [])
    if not edits:
        print("No edits to apply.")
        return

    print(f"Loaded {len(edits)} edits from {edits_path.name}")

    # Backup
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = PROJECT_DIR / f"interstellar.pre_review_{ts}.json"
    backup_path.write_text(json.dumps(catalog, indent=2))
    print(f"Backed up existing catalog to: {backup_path.name}")

    # Group edits by scene_id so we can sort indices descending when cutting
    by_scene: dict[str, list[dict]] = {}
    for e in edits:
        sid = e.get("scene_id")
        if not sid:
            continue
        by_scene.setdefault(sid, []).append(e)

    scenes_by_id = {s["scene_id"]: s for s in catalog.get("scenes", [])}

    kept = 0
    cut = 0
    marked_rewrite = 0
    skipped = 0

    for scene_id, scene_edits in by_scene.items():
        scene = scenes_by_id.get(scene_id)
        if not scene:
            print(f"  warning: scene {scene_id} not found in catalog — skipping {len(scene_edits)} edits")
            skipped += len(scene_edits)
            continue

        anns = scene.setdefault("annotations", [])

        # Apply keeps and rewrites first (they don't change indices)
        keeps_and_rewrites = [e for e in scene_edits if e.get("action") in ("keep", "rewrite")]
        cuts = [e for e in scene_edits if e.get("action") == "cut"]

        for e in keeps_and_rewrites:
            idx = e.get("annotation_index", -1)
            if idx < 0 or idx >= len(anns):
                print(f"  warning: {scene_id}[{idx}] out of range ({len(anns)} annotations)")
                skipped += 1
                continue
            action = e["action"]
            if action == "keep":
                kept += 1
            elif action == "rewrite":
                note = e.get("rewrite_note") or ""
                anns[idx]["_rewrite_note"] = note
                marked_rewrite += 1

        # Apply cuts in descending index order so removing one doesn't shift the others
        cuts.sort(key=lambda e: e.get("annotation_index", -1), reverse=True)
        for e in cuts:
            idx = e.get("annotation_index", -1)
            if idx < 0 or idx >= len(anns):
                print(f"  warning: {scene_id}[{idx}] out of range ({len(anns)} annotations)")
                skipped += 1
                continue
            del anns[idx]
            cut += 1

    # Write updated catalog
    catalog["_last_review"] = datetime.now().isoformat()
    catalog_path.write_text(json.dumps(catalog, indent=2))

    print()
    print(f"Applied {kept + cut + marked_rewrite} edits across {len(by_scene)} scenes:")
    print(f"  kept:               {kept}")
    print(f"  cut:                {cut}")
    print(f"  marked for rewrite: {marked_rewrite}")
    if skipped:
        print(f"  skipped:            {skipped}")
    print()
    print(f"Updated {catalog_path.name}")
    print(f"Backup at {backup_path.name}")


if __name__ == "__main__":
    main()
