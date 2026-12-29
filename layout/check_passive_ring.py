#!/usr/bin/env python3
"""Check the passive ring and its two negative controls; write a record.

On the committed streams (:mod:`passive_ring` assembles them):

- **regeneration** -- a fresh assembly is byte-identical to each committed ring,
  the bridge cell matches a fresh ``klt draw`` under ``klt diff``, and the
  reference netlists match byte for byte;
- **assembly** -- every instanced cell is byte-identical to its committed
  stream, the corner is placed in all four orientations, each supply pad once,
  and the cell outlines tile the whole square ring without overlap;
- **conductors** -- ``klt components`` over ``TopMetal1``, ``TopVia2`` and
  ``TopMetal2`` shows exactly four connected pieces, one per rail, each holding
  all of that rail's metal, and each supply pad's centre lands on the piece of
  its own rail;
- **rail identity** -- ``klt extract`` shows exactly four nets, one per rail,
  each merged with ``PAD`` and nothing else, and no device;
- **DRC and RAIL.2** -- curated ``klt drc`` is clean and
  ``check_mini_ring.py ring`` passes against the four-port reference.

Control 1 (``VDDIO`` cut twice) must fail the conductor, extraction and
``check_mini_ring.py`` checks on ``VDDIO`` and on no other rail. Control 2
(``VSS`` to ``VDD`` bridge) must fail the conductor and extraction checks on
those two rails; its LVS result is recorded but **not counted**, because
``klt lvs`` returns ``match`` on a shorted device-free layout
(2AMLogic/klayout-tools#11759). The PDK's own decks are a separate step,
``run_native_drc.py check``.

Usage::

    python3 layout/check_passive_ring.py [--ring DIR] [-o RECORD.json] [--klt CMD]

The klt build must be the pinned one. Exit status: 0 the ring passed and both
controls failed as described, 1 otherwise.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

import check_mini_ring
import gds_compose
import passive_ring
import rails
import ring_cells
import run_native_drc
import supply_pads
import toolchain_pin

SCHEMA = "sg13g2-io-ring/passive-ring-record/1"
LAYOUT_DIR = Path(__file__).resolve().parent
SPEC = "spec/io-ring.md"
SOURCES = (
    "rails.py", "ring_cells.py", "supply_pads.py", "gds_compose.py",
    "passive_ring.py", "check_passive_ring.py", "check_mini_ring.py",
)
RAILS = tuple(rails.RAIL_BANDS)
PAD_RAILS = supply_pads.CELLS  # pad cell -> its rail
SHORTED = ("VSS", "VDD")
AREA_TOLERANCE_UM2 = 1e-3

CONDUCTORS = [
    {"name": "TopMetal1", "layer": list(rails.TOPMETAL1)},
    {"name": "TopMetal2", "layer": list(supply_pads.TOPMETAL2)},
]
VIAS = [{"name": "TopVia2", "layer": list(supply_pads.TOPVIA2), "between": ["TopMetal1", "TopMetal2"]}]
LABEL_LAYERS = [
    {"name": "TopMetal1", "layer": list(rails.TOPMETAL1_TEXT), "conductor": "TopMetal1"},
    {"name": "TopMetal2", "layer": list(supply_pads.TOPMETAL2_TEXT), "conductor": "TopMetal2"},
]


def pad_centres() -> dict[str, tuple[float, float]]:
    """Each supply pad's ``PAD`` label position in the ring frame, µm."""
    found = {}
    for side, pad in enumerate(passive_ring.SIDE_PADS):
        x, y = dict(passive_ring.side_offsets(side))[pad] + supply_pads.PAD_CENTRE_UM[0], supply_pads.PAD_CENTRE_UM[1]
        found[pad] = passive_ring.turn_about_die(x, y, side)
    return found


def _area_um2(points: Sequence[Sequence[float]]) -> float:
    return abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(points, [*points[1:], points[0]]))) / 2


def rail_area_um2(rail: str) -> float:
    """All of one rail's ``TopMetal1`` in the healthy ring: four corners, four sides."""
    y0, y1 = rails.RAIL_BANDS[rail]
    return 4 * (_area_um2(ring_cells.corner_hull(rail)) + passive_ring.SIDE_UM * (y1 - y0))


def pad_area_um2(rail: str) -> float:
    """The ``TopMetal2`` of the pad for ``rail``: plate plus strap."""
    x0, y0, x1, y1 = supply_pads.strap_rect(rail)
    return supply_pads.PLATE_UM ** 2 + (x1 - x0) * (y1 - y0)


def judge_assembly(top: str, out: Path) -> tuple[dict, list[str]]:
    """The stream's instances, against the committed cells and the ring's outline."""
    path = passive_ring.layout_path(out, top)
    _, structures = gds_compose.split(path)
    placed = passive_ring.placements(top)
    problems = []
    cells = {}
    for cell in sorted({cell for cell, *_ in placed}):
        source = passive_ring.cell_path(cell, out)
        if structures.get(cell) != gds_compose.split(source)[1][cell]:
            problems.append(f"{cell}: the instanced cell is not the committed one")
        cells[cell] = _sha256(source)
    if set(structures) != {top, *cells}:
        problems.append(f"unexpected cells {sorted(set(structures) - {top, *cells})}")

    corners = sorted(angle for cell, angle, _, _ in placed if cell == ring_cells.CORNER)
    if corners != [0, 90, 180, 270]:
        problems.append(f"corner orientations are {corners}")
    for pad in PAD_RAILS:
        count = sum(cell == pad for cell, *_ in placed)
        if count != 1:
            problems.append(f"{pad}: placed {count} times")

    boxes = []
    for layer, points in gds_compose.outlines(path):
        if layer == rails.BOUNDARY:
            xs, ys = [p[0] for p in points], [p[1] for p in points]
            boxes.append((min(xs), min(ys), max(xs), max(ys)))
    die = passive_ring.DIE_UM * 1000
    inner = die - 2 * rails.CELL_HEIGHT_UM * 1000
    overlaps = sum(
        a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
        for i, a in enumerate(boxes) for b in boxes[i + 1:]
    )
    hole = (rails.CELL_HEIGHT_UM * 1000, die - rails.CELL_HEIGHT_UM * 1000)
    in_hole = sum(b[0] < hole[1] and hole[0] < b[2] and b[1] < hole[1] and hole[0] < b[3] for b in boxes)
    covered = sum((b[2] - b[0]) * (b[3] - b[1]) for b in boxes)
    inside = all(b[0] >= 0 and b[1] >= 0 and b[2] <= die and b[3] <= die for b in boxes)
    if overlaps or in_hole or not inside or covered != die * die - inner * inner:
        problems.append("the cell outlines do not tile the square ring")
    return {
        "die_um": passive_ring.DIE_UM,
        "instances": [list(entry) for entry in placed],
        "cells_sha256": cells,
    }, problems


def judge_components(report: dict) -> tuple[dict, list[str]]:
    """Exactly four connected pieces, one whole rail each, each pad on its own.

    A problem that concerns one rail starts with that rail's name.
    """
    found = report.get("components", [])
    problems = []
    if report.get("component_count") != len(RAILS) or len(found) != len(RAILS):
        problems.append(f"{report.get('component_count')} connected pieces of metal, expected 4")
    by_id = {c["id"]: c for c in found}
    probes = {p["name"]: p for p in report.get("probes", [])}
    for pad, rail in PAD_RAILS.items():
        named = [c for c in found if rail in c["labels"]]
        if len(named) != 1:
            problems.append(f"{rail}: {len(named)} pieces carry this label")
        elif sorted(named[0]["labels"]) != sorted(["PAD", rail]):
            problems.append(f"{rail}: its piece carries {named[0]['labels']}")
        else:
            area = {m["name"]: m["area_um2"] for m in named[0]["conductors"]}
            for metal, want in (("TopMetal1", rail_area_um2(rail)), ("TopMetal2", pad_area_um2(rail))):
                if abs(area.get(metal, 0) - want) > AREA_TOLERANCE_UM2:
                    problems.append(f"{rail}: {metal} area is {area.get(metal, 0)} um2, expected {want}")
        probe = probes.get(pad, {})
        landed = by_id.get(probe.get("component_id"), {}).get("labels", [])
        if not probe.get("found") or [name for name in landed if name in RAILS] != [rail]:
            problems.append(f"{rail}: the {pad} pad lands on a piece carrying {landed}")
    return {
        "count": report.get("component_count"),
        "components": [
            {"labels": c["labels"], "bbox_um": c["bbox_um"],
             "area_um2": {m["name"]: m["area_um2"] for m in c["conductors"]}}
            for c in found
        ],
        "pad_probes": {name: by_id.get(p.get("component_id"), {}).get("labels") for name, p in probes.items()},
    }, problems


def judge_nets(extracted: dict) -> tuple[dict, list[str]]:
    """Exactly four nets, each one rail merged with ``PAD``; no device."""
    nets = [net["name"] for net in extracted.get("nets", [])]
    labels = [set(name.split("|")) for name in nets]
    problems = []
    if extracted.get("status") != "extracted":
        problems.append(f"extract status is {extracted.get('status')!r}")
    if len(nets) != len(RAILS):
        problems.append(f"{len(nets)} nets, expected 4")
    for rail in RAILS:
        named = [found for found in labels if rail in found]
        if len(named) != 1:
            problems.append(f"{rail}: {len(named)} nets carry this name")
        elif named[0] != {"PAD", rail}:
            problems.append(f"{rail}: its net is {sorted(named[0])}, expected PAD and {rail} only")
    others = [name for name, found in zip(nets, labels) if not found & set(RAILS)]
    if others:
        problems.append(f"nets with no rail name: {others}")
    if extracted.get("device_count") != 0:
        problems.append(f"device count is {extracted.get('device_count')!r}, expected 0")
    return {
        "nets": nets,
        "split_net_labels": extracted.get("split_net_labels", []),
        "device_count": extracted.get("device_count"),
    }, problems


def _rails_named(problems: Sequence[str]) -> set[str]:
    return {rail for rail in RAILS for text in problems if text.startswith(f"{rail}:")}


def healthy_problems(entry: dict) -> list[str]:
    problems = [*entry["assembly_problems"], *entry["component_problems"], *entry["extract_problems"]]
    if entry["drc"]["status"] != "clean" or entry["drc"]["violation_count"] != 0:
        problems.append(f"curated DRC status is {entry['drc']['status']}")
    for step in ("drc", "lvs"):
        result = entry["rail2"][step]
        if not result["ok"]:
            problems.append(f"check_mini_ring {step}: {'; '.join(result['problems'])}")
    return problems


def judge_control(top: str, entry: dict) -> list[str]:
    """Why a negative control did not fail the way its planted fault must."""
    wanted = {"VDDIO"} if top == passive_ring.NC_CUT else set(SHORTED)
    problems = list(entry["assembly_problems"])
    for check in ("component_problems", "extract_problems"):
        if _rails_named(entry[check]) != wanted:
            problems.append(f"{check} names {sorted(_rails_named(entry[check]))}, expected {sorted(wanted)}")
    if entry["drc"]["status"] != "clean":
        problems.append("the control is not DRC clean, so it differs by more than the planted fault")
    pieces, nets = entry["components"]["count"], len(entry["extract"]["nets"])
    expected = 5 if top == passive_ring.NC_CUT else 3
    if (pieces, nets) != (expected, expected):
        problems.append(f"{pieces} pieces and {nets} nets, expected {expected} of each")
    if top == passive_ring.NC_CUT:
        lvs = entry["rail2"]["lvs"]
        blamed = {rail for rail in RAILS for text in lvs["problems"] if f"rail {rail} is fragmented" in text}
        if lvs["ok"] or blamed != wanted:
            problems.append(f"check_mini_ring.py did not fail on VDDIO alone (blamed {sorted(blamed)})")
    # The short's LVS result is deliberately not judged (klayout-tools#11759).
    return problems


def _klt_json(klt: Sequence[str], arguments: Sequence[str], ok: tuple[int, ...] = (0,)) -> dict:
    done = subprocess.run([*klt, *arguments, "--format", "json"], capture_output=True, text=True, check=False)
    if done.returncode not in ok:
        raise RuntimeError(f"klt {arguments[0]} exited {done.returncode}: {done.stderr.strip()[-800:]}")
    return json.loads(done.stdout)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def examine(klt: Sequence[str], top: str, out: Path) -> dict:
    """Every measurement on one committed ring."""
    path = passive_ring.layout_path(out, top).resolve()
    reference = passive_ring.reference_path(out, top).resolve()
    assembly, assembly_problems = judge_assembly(top, out)
    probes = [
        arg for pad, (x, y) in pad_centres().items()
        for arg in ("--probe", f"name={pad},layer=TopMetal2,x={x},y={y}")
    ]
    components, component_problems = judge_components(_klt_json(
        klt, ["components", str(path), "--conductors", json.dumps(CONDUCTORS), "--vias", json.dumps(VIAS),
              "--label-layers", json.dumps(LABEL_LAYERS), *probes]))
    nets, extract_problems = judge_nets(
        _klt_json(klt, ["extract", str(path), "--deck", "sg13g2", "--no-netlist"]))
    drc = _klt_json(klt, ["drc", str(path), "--deck", "sg13g2"], ok=(0, 3, 4))
    verdict = check_mini_ring.verify("ring", path, reference, top, klt)
    return {
        "top": top,
        "layout_sha256": _sha256(path),
        "reference_sha256": _sha256(reference),
        "assembly": assembly,
        "assembly_problems": assembly_problems,
        "components": components,
        "component_problems": component_problems,
        "extract": nets,
        "extract_problems": extract_problems,
        "drc": {
            "status": drc["status"],
            "violation_count": drc["violation_count"],
            "rules_checked": drc["coverage"]["rules_checked"],
            "deck_content_hash": drc["provenance"]["deck"]["content_hash"],
        },
        "rail2": {
            "entry": "check_mini_ring.py ring",
            **{
                step.name: {"ok": step.ok, "status": step.status, "problems": list(step.problems)}
                for step in verdict.steps
            },
        },
    }


def check(klt: Sequence[str], out: Path) -> dict:
    pin = toolchain_pin.load_pin()
    toolchain_pin.ensure_capabilities(klt, pin=pin)
    version = run_native_drc.klt_build(klt, pin)
    pdk = run_native_drc.load_pin()
    revision = subprocess.run(
        ["git", "log", "-1", "--format=%H", "--", SPEC],
        cwd=LAYOUT_DIR.parent, capture_output=True, text=True, check=True,
    ).stdout.strip()
    record = {
        "schema": SCHEMA,
        "generated_utc": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
        "status": "exploratory: the passive part of TB.8 and NC.1 only; ratifies nothing, not signoff",
        "spec": {"path": SPEC, "commit": revision, "sha256": _sha256(LAYOUT_DIR.parent / SPEC)},
        "klt": {"version": version["version"], "git_commit": version["git_commit"]},
        "pdk": {"release": pdk.pdk_release, "commit": pdk.pdk_commit},
        "source_sha256": {name: _sha256(LAYOUT_DIR / name) for name in SOURCES},
        "regeneration": {},
        "negative_controls": {},
    }
    with tempfile.TemporaryDirectory() as scratch:
        fresh = passive_ring.generate(klt, Path(scratch))
        bridge = passive_ring.cell_path(passive_ring.BRIDGE_CELL, out).resolve()
        report = _klt_json(klt, ["diff", str(bridge), str(fresh[passive_ring.BRIDGE_CELL])], ok=(0, 3))
        same = report["status"] == "identical" or report.get("equivalent") is True
        record["regeneration"][passive_ring.BRIDGE_CELL] = [] if same else ["differs from a fresh klt draw"]
        for top in passive_ring.LAYOUTS:
            # composed around the committed bridge cell, so the bytes must match
            again = Path(scratch) / f"{top}.again.gds"
            passive_ring.compose(top, out, again)
            problems = []
            if again.read_bytes() != passive_ring.layout_path(out, top).read_bytes():
                problems.append("committed stream differs from the generator's output")
            if passive_ring.reference_path(out, top).read_text() != ring_cells.reference_netlist(top):
                problems.append("committed reference differs from the generator's")
            record["regeneration"][top] = problems
        for name in passive_ring.DIAGNOSTICS:
            again = Path(scratch) / f"{name}.again.gds"
            passive_ring.compose_diagnostic(name, again)
            same = again.read_bytes() == passive_ring.diagnostic_path(out, name).read_bytes()
            record["regeneration"][name] = [] if same else ["committed stream differs from the generator's output"]

    entry = examine(klt, passive_ring.RING, out)
    entry["problems"] = healthy_problems(entry)
    record["ring"] = entry
    faults = {
        passive_ring.NC_CUT: f"VDDIO cut twice: {ring_cells.NC_CELL} for {passive_ring.CUT_CELL} "
                             "on the bottom and top sides",
        passive_ring.NC_SHORT: f"{passive_ring.BRIDGE_CELL}: TopMetal1 from VSS to VDD on the bottom side",
    }
    for top, fault in faults.items():
        control = examine(klt, top, out)
        control["planted_fault"] = fault
        control["problems"] = judge_control(top, control)
        record["negative_controls"][top] = control
    record["verdict"] = "pass" if passed(record) else "fail"
    return record


def passed(record: dict) -> bool:
    return (
        not any(record["regeneration"].values())
        and not record["ring"]["problems"]
        and set(record["negative_controls"]) == {passive_ring.NC_CUT, passive_ring.NC_SHORT}
        and not any(entry["problems"] for entry in record["negative_controls"].values())
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the passive ring and its negative controls.")
    parser.add_argument("--ring", type=Path, default=passive_ring.DEFAULT_OUT, help="directory of the streams")
    parser.add_argument("-o", "--output", type=Path, help="write the record here; never overwrites")
    parser.add_argument("--klt", default="klt", help="command that runs klt (default: klt)")
    args = parser.parse_args(argv)
    try:
        record = check(shlex.split(args.klt), args.ring)
        if args.output:
            with open(args.output, "x") as handle:
                handle.write(json.dumps(record, indent=1) + "\n")
    except (
        toolchain_pin.PinError, run_native_drc.NativeDrcError, check_mini_ring.CheckError,
        RuntimeError, OSError, subprocess.CalledProcessError,
    ) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    for name, problems in record["regeneration"].items():
        if problems:
            print(f"regeneration {name}: {'; '.join(problems)}")
    print(f"{passive_ring.RING}: {'; '.join(record['ring']['problems']) or 'PASS'}")
    for name, entry in record["negative_controls"].items():
        print(f"negative control {name}: {'; '.join(entry['problems']) or 'failed as required'}")
        for text in (*entry["component_problems"], *entry["extract_problems"], *entry["rail2"]["lvs"]["problems"]):
            print(f"  observed: {text}")
    print(f"verdict: {record['verdict']}")
    return 0 if record["verdict"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
