#!/usr/bin/env python3
"""Do the newest layout records still pin the sources in this tree?

For each combined checker record family in :data:`FAMILIES`, take the newest
record and compare every ``source_sha256`` entry with the file it names under
``layout/``. Older records are append-only evidence and are not read, and nor
are the native DRC records.

Two PRs can each be green and still combine into a stale tree (one changes a
source, the other adds a record taken before that change), so this runs twice:
in the layout tests, and as a ``merge.treeChecks`` entry in
``.loom/config.json``, where ``merge-pr.sh`` runs it on the tree of the current
base merged with the PR head. It needs only the standard library: no klt, no
PDK, no regeneration.

Usage::

    python3 layout/check_record_freshness.py [--root TREE]

Exit status: 0 every newest record matches, 1 otherwise.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

#: (directory under layout/, record kind): records/<UTC stamp>-<kind>.json
FAMILIES = (
    ("analog_pads", "analog-pads"),
    ("analog_pads", "capacitance"),
    ("clamp", "clamp"),
    ("passive_ring", "passive-ring"),
    ("ring_cells", "ring-cells"),
    ("supply_pads", "supply-pads"),
)


def newest_record(layout: Path, directory: str, kind: str) -> Path | None:
    name = re.compile(rf"\d{{8}}T\d{{6}}Z-{re.escape(kind)}\.json")
    found = sorted(p for p in (layout / directory / "records").glob("*.json") if name.fullmatch(p.name))
    return found[-1] if found else None


def record_problems(root: Path, record: Path) -> list[str]:
    """Why ``record`` does not describe the sources under ``root``."""
    label = record.relative_to(root).as_posix()
    try:
        sources = json.loads(record.read_text())["source_sha256"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return [f"{label}: cannot read source_sha256 ({type(exc).__name__}: {exc})"]
    if not isinstance(sources, dict) or not sources:
        return [f"{label}: source_sha256 names no source"]
    problems = []
    for name, recorded in sorted(sources.items()):
        source = root / "layout" / name
        if not source.is_file():
            problems.append(f"{label}: layout/{name}: recorded source is missing")
            continue
        current = hashlib.sha256(source.read_bytes()).hexdigest()
        if current != recorded:
            problems.append(
                f"{label}: layout/{name}: recorded sha256 {str(recorded)[:12]}, current {current[:12]}"
            )
    return problems


def problems(root: Path) -> list[str]:
    found = []
    for directory, kind in FAMILIES:
        record = newest_record(root / "layout", directory, kind)
        if record is None:
            found.append(f"layout/{directory}/records: no {kind} record")
        else:
            found += record_problems(root, record)
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the source digests of the newest layout records.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1],
                        help="repository tree to check (default: the one holding this script)")
    args = parser.parse_args(argv)
    found = problems(args.root.resolve())
    for text in found:
        print(f"STALE: {text}")
    if found:
        print("Regenerate each named record with its checker (layout/README.md); never edit an old one.")
        return 1
    print(f"all {len(FAMILIES)} newest layout records match their sources")
    return 0


if __name__ == "__main__":
    sys.exit(main())
