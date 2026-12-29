#!/usr/bin/env python3
"""Check the filler cells, the corner cell and their fixtures; write a record.

On the committed streams (:mod:`ring_cells` generates them):

- **regeneration** -- ``klt diff`` against a fresh run of the generator, and the
  reference netlists byte for byte;
- **geometry** -- the ``TopMetal1`` vertices of each placed cell must be the
  expected pieces and no others, each with a full-band edge on every end face
  and seam face it reaches; ``klt inspect`` must show cell outlines meeting
  edge to edge, only the outline and rail layers, and the 5 nm grid;
- **conductors** -- ``klt components`` on ``TopMetal1`` must report exactly four
  connected pieces of metal, labelled or not, each carrying one rail's name and
  having that rail's whole area and extent;
- **rail identity** -- ``klt extract`` shows exactly the four named nets, none
  merged and none repeated, and no device;
- **DRC and LVS** -- ``check_mini_ring.py`` (its ``cell`` entry on the cells,
  ``ring`` on the fixtures). Its LVS ``match`` on a device-free layout does not
  show that rails are isolated (2AMLogic/klayout-tools#11759): the two checks
  above are what show it.

The negative control, one filler with a gap in ``VDDIO``, must fail the
geometry, conductor, extraction and LVS checks, on ``VDDIO`` and on nothing else. The
PDK's own decks are a separate step, ``run_native_drc.py check``.

Usage::

    python3 layout/check_ring_cells.py [--cells DIR] [-o RECORD.json] [--klt CMD]

The klt build must be the pinned one. Exit status: 0 every healthy layout
passed and the control failed as described, 1 otherwise.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

import check_mini_ring
import gds_compose
import rails
import ring_cells
import run_native_drc
import toolchain_pin

SCHEMA = "sg13g2-io-ring/ring-cell-record/1"
LAYOUT_DIR = Path(__file__).resolve().parent
SPEC = "spec/io-ring.md"
SOURCES = ("rails.py", "ring_cells.py", "gds_compose.py", "check_ring_cells.py", "check_mini_ring.py")
HEALTHY = (*ring_cells.FILLERS, ring_cells.CORNER, *ring_cells.FIXTURES)


def _nm(um: float) -> int:
    return round(um * 1000)


def _canonical(points: Sequence[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
    """A polygon in nm, independent of its start vertex and direction."""
    ring = tuple(points)
    return min(
        r[i:] + r[:i] for r in (ring, ring[::-1]) for i in range(len(r))
    )


def _ring_nm(hull: Sequence[Sequence[float]]) -> list[tuple[int, int]]:
    return [(_nm(x), _nm(y)) for x, y in hull]


def _width_um(name: str) -> int:
    """The filler width of a filler cell or of a fixture."""
    if name == ring_cells.NC_TOP:
        return ring_cells.FILLERS[ring_cells.NC_FILLER]
    return ring_cells.FILLERS[ring_cells.FIXTURES.get(name, name)]


def is_fixture(name: str) -> bool:
    return name in ring_cells.FIXTURES or name == ring_cells.NC_TOP


def _rect(x0: float, y0: float, x1: float, y1: float) -> list[list[float]]:
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def expected_pieces(name: str) -> dict[str, list[list[list[float]]]]:
    """Each rail's healthy polygons in ``name``, one per placed cell, in µm."""
    pieces = {}
    for rail, (y0, y1) in rails.RAIL_BANDS.items():
        if name in ring_cells.FILLERS:
            pieces[rail] = [_rect(0, y0, _width_um(name), y1)]
            continue
        corner = ring_cells.CORNER_UM
        pieces[rail] = [ring_cells.corner_hull(rail)]
        if is_fixture(name):
            end = corner + _width_um(name)
            # one filler straight on from the x face, one up from the y face
            pieces[rail] += [_rect(corner, y0, end, y1), _rect(y0, corner, y1, end)]
    return pieces


def rail_faces(name: str) -> dict[str, tuple[str, int, int]]:
    """Faces rails must reach: label -> (normal axis, µm, pieces touching it)."""
    if name in ring_cells.FILLERS:
        return {"x_min": ("x", 0, 1), "x_max": ("x", _width_um(name), 1)}
    corner = ring_cells.CORNER_UM
    if not is_fixture(name):
        return {"x_face": ("x", corner, 1), "y_face": ("y", corner, 1)}
    end = corner + _width_um(name)
    return {
        "x_seam": ("x", corner, 2), "y_seam": ("y", corner, 2),
        "x_end": ("x", end, 1), "y_end": ("y", end, 1),
    }


def expected_boundaries(name: str) -> list[tuple[int, int, int, int]]:
    """Cell outlines in nm: one per placed cell, meeting edge to edge."""
    height, corner = rails.CELL_HEIGHT_UM, ring_cells.CORNER_UM
    if name in ring_cells.FILLERS:
        boxes = [(0, 0, _width_um(name), height)]
    elif not is_fixture(name):
        boxes = [(0, 0, corner, corner)]
    else:
        end = corner + _width_um(name)
        boxes = [(0, 0, corner, corner), (corner, 0, end, height), (0, corner, height, end)]
    return sorted(tuple(_nm(v) for v in box) for box in boxes)


def face_edges(piece: Sequence[tuple[int, int]], axis: str, at_um: float) -> list[list[float]]:
    """The edges of one polygon (nm) lying on a face, each [low, high] in µm."""
    index = 0 if axis == "x" else 1
    return [
        sorted((p[1 - index] / 1000, q[1 - index] / 1000))
        for p, q in zip(piece, [*piece[1:], piece[0]])
        if p[index] == q[index] == _nm(at_um)
    ]


def diagonal_width_um(piece: Sequence[tuple[int, int]]) -> float | None:
    """Perpendicular distance between a polygon's (nm) two 45-degree edges."""
    sums = [
        p[0] + p[1]
        for p, q in zip(piece, [*piece[1:], piece[0]])
        if p[0] - q[0] == q[1] - p[1] != 0
    ]
    return round(abs(sums[0] - sums[1]) / math.sqrt(2) / 1000, 4) if len(sums) == 2 else None


def judge_geometry(name: str, outlines: list, inspected: dict) -> tuple[dict, list[str]]:
    """Rail polygons and cell placement against what ``name`` should hold.

    ``outlines`` is :func:`gds_compose.outlines` of the stream.
    """
    if inspected.get("truncated") is not False:
        return {}, ["the inspect report is truncated or does not say"]
    problems: list[str] = []
    boundaries = []
    for shape in inspected["shapes"]:
        layer = (shape["layer"], shape["datatype"])
        box = tuple(_nm(shape["bbox_um"][side]) for side in ("left", "bottom", "right", "top"))
        if layer not in (rails.BOUNDARY, rails.TOPMETAL1):
            problems.append(f"unexpected layer {layer}")
        if layer == rails.BOUNDARY:
            boundaries.append(box)
    if sorted(boundaries) != expected_boundaries(name):
        problems.append("cell outlines are not the expected footprints placed edge to edge")
    if any(v % _nm(rails.GRID_UM) for _, points in outlines for point in points for v in point):
        problems.append("a vertex is off the 0.005 um grid")

    metal = {_canonical(points): points for layer, points in outlines if layer == rails.TOPMETAL1}
    wanted = expected_pieces(name)
    drawn = sum(layer == rails.TOPMETAL1 for layer, _ in outlines)
    expected_count = sum(len(pieces) for pieces in wanted.values())
    if drawn != expected_count:
        problems.append(f"{drawn} TopMetal1 polygons, expected {expected_count}")
    measured = {}
    for rail, hulls in wanted.items():
        keys = [_canonical(_ring_nm(hull)) for hull in hulls]
        if any(key not in metal for key in keys):
            problems.append(f"{rail}: a TopMetal1 polygon is missing or is not the expected shape")
            continue
        pieces = [metal[key] for key in keys]
        band = list(rails.RAIL_BANDS[rail])
        contacts = {}
        for label, (axis, at, count) in rail_faces(name).items():
            edges = [edge for piece in pieces for edge in face_edges(piece, axis, at)]
            contacts[label] = edges
            if edges != [band] * count:
                problems.append(f"{rail}: {label} has {edges}, expected {count} x {band}")
        measured[rail] = {"face_contacts_um": contacts}
        widths = [w for w in map(diagonal_width_um, pieces) if w is not None]
        if widths:
            measured[rail]["diagonal_width_um"] = widths[0]
    return {"polygons": drawn, "rails": measured}, problems


def _area_um2(hull: Sequence[Sequence[float]]) -> float:
    return abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(hull, [*hull[1:], hull[0]]))) / 2


def judge_components(name: str, report: dict) -> tuple[dict, list[str]]:
    """Exactly four connected pieces of rail metal, each one whole rail."""
    found = report.get("components", [])
    problems = []
    if report.get("component_count") != len(rails.RAIL_BANDS) or len(found) != len(rails.RAIL_BANDS):
        problems.append(f"{report.get('component_count')} connected pieces of TopMetal1, expected 4")
    for rail, hulls in expected_pieces(name).items():
        named = [c for c in found if rail in c["labels"]]
        if len(named) != 1 or named[0]["labels"] != [rail]:
            problems.append(f"{rail}: labels of its pieces are {[c['labels'] for c in named]}")
            continue
        points = [point for hull in hulls for point in hull]
        box = [min(x for x, _ in points), min(y for _, y in points),
               max(x for x, _ in points), max(y for _, y in points)]
        got = [named[0]["bbox_um"][side] for side in ("left", "bottom", "right", "top")]
        if [_nm(v) for v in got] != [_nm(v) for v in box]:
            problems.append(f"{rail}: extent is {got}, expected {box}")
        area = sum(metal["area_um2"] for metal in named[0]["conductors"])
        if abs(area - sum(map(_area_um2, hulls))) > 1e-3:
            problems.append(f"{rail}: area is {area} um2")
    summary = [{"labels": c["labels"], "bbox_um": c["bbox_um"],
                "area_um2": sum(m["area_um2"] for m in c["conductors"])} for c in found]
    return {"count": report.get("component_count"), "components": summary}, problems


def judge_nets(extracted: dict) -> tuple[dict, list[str]]:
    """Exactly the four named nets, none merged, none repeated, no device."""
    nets = [net["name"] for net in extracted.get("nets", [])]
    merged = extracted.get("merged_net_labels", [])
    problems = []
    if extracted.get("status") != "extracted":
        problems.append(f"extract status is {extracted.get('status')!r}")
    for rail in rails.RAIL_BANDS:
        if nets.count(rail) != 1:
            problems.append(f"{rail}: {nets.count(rail)} nets of that name")
    others = [net for net in nets if net not in rails.RAIL_BANDS]
    if others:
        problems.append(f"unexpected nets {others}")
    if merged:
        problems.append(f"merged labels: {[entry['net'] for entry in merged]}")
    if extracted.get("device_count") != 0:
        problems.append(f"device count is {extracted.get('device_count')!r}, expected 0")
    return {"nets": nets, "merged_net_labels": merged, "device_count": extracted.get("device_count")}, problems


def judge_control(entry: dict) -> list[str]:
    """Why the negative control did not fail the way the planted split must."""
    rail = ring_cells.NC_RAIL
    others = [name for name in rails.RAIL_BANDS if name != rail]
    problems = []
    for check in ("geometry_problems", "component_problems", "extract_problems"):
        if not any(text.startswith(f"{rail}:") for text in entry[check]):
            problems.append(f"{check} does not report {rail}")
        if any(text.startswith(f"{name}:") for text in entry[check] for name in others):
            problems.append(f"{check} reports a rail that was not touched")
    if entry["extract"]["nets"].count(rail) != 2:
        problems.append(f"{rail} did not extract as two labelled pieces")
    if entry["drc"]["status"] != "clean":
        problems.append("the control is not DRC clean, so it differs by more than the split")
    lvs = entry["connectivity_check"]["lvs"]
    if lvs["ok"] or not any(f"rail {rail} is fragmented" in text for text in lvs["problems"]):
        problems.append(f"check_mini_ring.py did not fail on the {rail} split")
    if any(f"rail {name} " in text for text in lvs["problems"] for name in others):
        problems.append("check_mini_ring.py blames a rail that was not touched")
    return problems


def _klt_json(klt: Sequence[str], arguments: Sequence[str], ok: tuple[int, ...] = (0,)) -> dict:
    done = subprocess.run([*klt, *arguments, "--format", "json"], capture_output=True, text=True, check=False)
    if done.returncode not in ok:
        raise RuntimeError(f"klt {arguments[0]} exited {done.returncode}: {done.stderr.strip()[-800:]}")
    return json.loads(done.stdout)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def examine(klt: Sequence[str], name: str, out: Path) -> dict:
    """Every per-layout measurement on one committed stream."""
    path = ring_cells.layout_path(out, name).resolve()
    reference = ring_cells.reference_path(out, name).resolve()
    geometry, geometry_problems = judge_geometry(
        name,
        gds_compose.outlines(path),
        _klt_json(klt, ["inspect", str(path), "--flattened", "--shapes"]),
    )
    layer = [{"name": "TopMetal1", "layer": list(rails.TOPMETAL1)}]
    text = [{"name": "TopMetal1", "layer": list(rails.TOPMETAL1_TEXT), "conductor": "TopMetal1"}]
    components, component_problems = judge_components(name, _klt_json(
        klt, ["components", str(path), "--conductors", json.dumps(layer),
              "--label-layers", json.dumps(text)]))
    extracted = _klt_json(klt, ["extract", str(path), "--deck", "sg13g2", "--no-netlist"])
    nets, extract_problems = judge_nets(extracted)
    drc = _klt_json(klt, ["drc", str(path), "--deck", "sg13g2"], ok=(0, 3, 4))
    target = "ring" if is_fixture(name) else "cell"
    verdict = check_mini_ring.verify(target, path, reference, name, klt)
    return {
        "top": name,
        "layout_sha256": _sha256(path),
        "reference_sha256": _sha256(reference),
        "geometry": geometry,
        "geometry_problems": geometry_problems,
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
        "connectivity_check": {
            "entry": f"check_mini_ring.py {target}",
            **{
                step.name: {"ok": step.ok, "status": step.status, "problems": list(step.problems)}
                for step in verdict.steps
            },
        },
    }


def healthy_problems(entry: dict) -> list[str]:
    problems = [*entry["geometry_problems"], *entry["component_problems"], *entry["extract_problems"]]
    if entry["drc"]["status"] != "clean" or entry["drc"]["violation_count"] != 0:
        problems.append(f"curated DRC status is {entry['drc']['status']}")
    for step in ("drc", "lvs"):
        result = entry["connectivity_check"][step]
        if not result["ok"]:
            problems.append(f"check_mini_ring {step}: {'; '.join(result['problems'])}")
    return problems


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
        "status": "exploratory: the CELL rows are proposed; not signoff",
        "spec": {"path": SPEC, "commit": revision, "sha256": _sha256(LAYOUT_DIR.parent / SPEC)},
        "klt": {"version": version["version"], "git_commit": version["git_commit"]},
        "pdk": {"release": pdk.pdk_release, "commit": pdk.pdk_commit},
        "source_sha256": {name: _sha256(LAYOUT_DIR / name) for name in SOURCES},
        "cells_sha256": {},
        "regeneration": {},
        "layouts": {},
    }
    with tempfile.TemporaryDirectory() as scratch:
        fresh = ring_cells.generate(klt, Path(scratch))
        for name, again in fresh.items():
            path = ring_cells.layout_path(out, name).resolve()
            report = _klt_json(klt, ["diff", str(path), str(again)], ok=(0, 3))
            same = report["status"] == "identical" or report.get("equivalent") is True
            if not is_fixture(name):
                record["cells_sha256"][name] = _sha256(path)
            problems = [] if same else ["committed stream differs from the generator's output"]
            if name != ring_cells.NC_CELL:
                reference = ring_cells.reference_path(out, name)
                if reference.read_text() != ring_cells.reference_netlist(name):
                    problems.append("committed reference differs from the generator's")
            record["regeneration"][name] = problems

        for name in HEALTHY:
            entry = examine(klt, name, out)
            entry["problems"] = healthy_problems(entry)
            record["layouts"][name] = entry

    control = examine(klt, ring_cells.NC_TOP, out)
    control["planted_fault"] = (
        f"{ring_cells.NC_RAIL} cut from x = {ring_cells.NC_GAP_UM[0]} to {ring_cells.NC_GAP_UM[1]} um "
        f"in {ring_cells.NC_CELL}, both pieces labelled; reference intact"
    )
    control["problems"] = judge_control(control)
    record["negative_control"] = control
    record["verdict"] = "pass" if passed(record) else "fail"
    return record


def passed(record: dict) -> bool:
    return (
        not any(record["regeneration"].values())
        and set(record["layouts"]) == set(HEALTHY)
        and not any(entry["problems"] for entry in record["layouts"].values())
        and not record["negative_control"]["problems"]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the filler and corner cells and their fixtures.")
    parser.add_argument("--cells", type=Path, default=ring_cells.DEFAULT_OUT, help="directory of the streams")
    parser.add_argument("-o", "--output", type=Path, help="write the record here; never overwrites")
    parser.add_argument("--klt", default="klt", help="command that runs klt (default: klt)")
    args = parser.parse_args(argv)
    try:
        record = check(shlex.split(args.klt), args.cells)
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
    for name, entry in record["layouts"].items():
        print(f"{name}: {'; '.join(entry['problems']) or 'PASS'}")
    control = record["negative_control"]
    print(f"negative control: {'; '.join(control['problems']) or 'failed as required'}")
    for text in (*control["geometry_problems"], *control["component_problems"], *control["extract_problems"],
                 *control["connectivity_check"]["lvs"]["problems"]):
        print(f"  observed: {text}")
    print(f"verdict: {record['verdict']}")
    return 0 if record["verdict"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
