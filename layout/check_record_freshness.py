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


def family_records(layout: Path, directory: str, kind: str) -> list[Path]:
    """Every file that counts as a ``kind`` record, by suffix, oldest name first."""
    return sorted((layout / directory / "records").glob(f"*-{kind}.json"))


def newest_record(layout: Path, directory: str, kind: str) -> Path | None:
    """The one selection rule, shared by this check and the layout tests."""
    found = family_records(layout, directory, kind)
    return found[-1] if found else None


def misnamed_records(root: Path, directory: str, kind: str) -> list[str]:
    """Names outside ``<UTC stamp>-<kind>.json``, which would not sort by age."""
    name = re.compile(rf"\d{{8}}T\d{{6}}Z-{re.escape(kind)}\.json")
    return [
        f"{p.relative_to(root).as_posix()}: not named <UTC stamp>-{kind}.json"
        for p in family_records(root / "layout", directory, kind)
        if not name.fullmatch(p.name)
    ]


def source_path(root: Path, name: str) -> Path | None:
    """``name`` resolved, if it is a regular file inside ``root``'s layout/."""
    layout = root.resolve() / "layout"  # a symlinked layout/ contains nothing
    source = (layout / name).resolve()
    return source if layout in source.parents and source.is_file() else None


def record_problems(root: Path, record: Path) -> list[str]:
    """Why ``record`` does not describe the sources under ``root``."""
    label = record.relative_to(root).as_posix()
    if source_path(root, record.relative_to(root / "layout").as_posix()) is None:
        return [f"{label}: record is not a file inside layout/"]
    try:
        sources = json.loads(record.read_text())["source_sha256"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return [f"{label}: cannot read source_sha256 ({type(exc).__name__}: {exc})"]
    if not isinstance(sources, dict) or not sources:
        return [f"{label}: source_sha256 names no source"]
    problems = []
    for name, recorded in sorted(sources.items()):
        source = source_path(root, name)
        if source is None:
            problems.append(f"{label}: layout/{name}: recorded source is not a file inside layout/")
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
        found += misnamed_records(root, directory, kind)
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
