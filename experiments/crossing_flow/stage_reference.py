"""Verify one archived Allenganj view and stage a blank P1 review queue."""

import argparse
import csv
import hashlib
import json
import shutil
from pathlib import Path

GATES = Path(__file__).with_name("allenganj")
REFERENCE = GATES / "reference"
VIEWS = ("BOX1", "BOX2", "Box4")


def template(view):
    if view not in VIEWS:
        raise ValueError("Unknown view")
    path = REFERENCE / f"{view}.csv"
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    expected = {f"segments/day/{view}/ch101/seg_{i:06d}.ts" for i in range(2, 9)}
    if {r["segment_path"] for r in rows if r["segment_path"]} != expected:
        raise ValueError("Unexpected segment list")
    for row in rows:
        if (row["view"] != view or any(row[k] for k in ("reviewer", "entry_count", "exit_count", "notes"))
                or row["review_state"] != ("pending" if row["segment_path"] else "excluded")):
            raise ValueError("Expected a blank review queue")
    hashes = json.loads((REFERENCE / "sources.json").read_text())
    return path, {name: hashes[name] for name in sorted(expected)}


def stage(capture, view, output):
    path, hashes = template(view)
    for name, expected in hashes.items():
        sha = hashlib.sha256()
        with (capture / name).open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                sha.update(chunk)
        if sha.hexdigest() != expected:
            raise ValueError(f"Source differs from frozen P0 recording: {name}")
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    shutil.copyfile(path, output / path.name)
    shutil.copyfile(GATES / f"{view}.json", output / f"{view}.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, required=True, help="Directory containing segments/day")
    parser.add_argument("--view", choices=VIEWS, required=True)
    parser.add_argument("--output", type=Path, required=True, help="New private directory")
    args = parser.parse_args()
    stage(args.capture, args.view, args.output)
    print(f"{args.view}: seven source hashes matched. Blank review queue staged. Counts pending.")
