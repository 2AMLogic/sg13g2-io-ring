#!/usr/bin/env python3
"""Check the four supply pad cells and write an evidence record.

On the committed streams (:mod:`supply_pads` generates them):

- **regeneration** -- ``klt diff`` against a fresh run of the generator;
- **geometry** -- read back with ``klt inspect``: cell size and grid, opening,
  plate, rails, pad keep-out, and the strap width and via count the
  electromigration (EM) arithmetic uses;
- **rail identity** -- ``klt extract`` shows exactly four nets, with ``PAD``
  merged with the intended rail only. ``klt lvs`` is not used: on a
  device-free layout it returns ``match`` even with two rails shorted
  (2AMLogic/klayout-tools#11759);
- **identity between cells** -- everything but the strap, the via array and
  the cell name is the same in all four;
- **curated DRC** -- ``klt drc --deck sg13g2`` is ``clean``. The PDK's own
  decks are a separate step, ``run_native_drc.py check``.

Three deliberately broken variants (a wrong rail, a short through a second via
array, a ``VDD``-``VSS`` bridge) must each fail the rail identity check.

Usage::

    python3 layout/check_supply_pads.py [--cells DIR] [-o RECORD.json] [--klt CMD]

The klt build must be the pinned one. Exit status: 0 every cell passed and
every negative variant failed, 1 otherwise.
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

import rails
import run_native_drc
import supply_pads
import toolchain_pin

SCHEMA = "sg13g2-io-ring/supply-pad-record/1"
LAYOUT_DIR = Path(__file__).resolve().parent
SOURCES = ("rails.py", "supply_pads.py", "check_supply_pads.py")

#: Electromigration limits (spec CELL.7 and DR-0001, ``[PS]`` §2.15).
EM_TOPMETAL2_MA_PER_UM = 16.0
EM_TOPMETAL1_MA_PER_UM = 15.0
EM_TOPVIA2_MA = 10.0
KEEPOUT_UM = 11.2  # CELL.6
#: Every layer a supply pad may draw. None is a device layer or ``Activ``.
ALLOWED_LAYERS = {
    rails.BOUNDARY,
    rails.TOPMETAL1,
    supply_pads.PASSIV,
    supply_pads.DFPAD,
    supply_pads.TOPVIA2,
    supply_pads.TOPMETAL2,
}
ACTIV = (1, 0)


def _nm(um: float) -> int:
    return round(um * 1000)


def _key(record: dict) -> tuple[int, int]:
    return record["layer"], record["datatype"]


def _box(shape: dict) -> tuple[int, int, int, int]:
    box = shape["bbox_um"]
    return tuple(_nm(box[side]) for side in ("left", "bottom", "right", "top"))


def _rect(rect_um: Sequence[float]) -> tuple[int, int, int, int]:
    return tuple(_nm(value) for value in rect_um)


def rail_capacity_ma(rail: str) -> float:
    y0, y1 = rails.RAIL_BANDS[rail]
    return (y1 - y0) * EM_TOPMETAL1_MA_PER_UM


def judge_geometry(rail: str, inspected: dict) -> tuple[dict, list[str]]:
    """Measure one cell's ``klt inspect --flattened`` report against the spec.

    Every shape these cells draw is a rectangle, so a bounding box is the
    shape; the regeneration diff is what holds the stream to that.
    """
    problems: list[str] = []
    if inspected.get("truncated") is not False:
        return {}, ["the inspect report is truncated or does not say"]
    by_layer: dict[tuple[int, int], list] = {}
    for shape in inspected["shapes"]:
        by_layer.setdefault(_key(shape), []).append(_box(shape))
    for layer in sorted(set(by_layer) - ALLOWED_LAYERS):
        problems.append(f"unexpected layer {layer}")
    if any(value % _nm(rails.GRID_UM) for boxes in by_layer.values() for box in boxes for value in box):
        problems.append("a shape is off the 0.005 um grid")

    width, height = _nm(supply_pads.CELL_WIDTH_UM), _nm(rails.CELL_HEIGHT_UM)
    if by_layer.get(rails.BOUNDARY) != [(0, 0, width, height)]:
        problems.append("cell outline is not one 80 x 250 um box at the origin")
    if any(
        box[0] < 0 or box[1] < 0 or box[2] > width or box[3] > height
        for boxes in by_layer.values()
        for box in boxes
    ):
        problems.append("a shape leaves the cell outline")

    expected_rails = sorted(_rect(shape["rect_um"]) for shape in rails.rail_rects(supply_pads.CELL_WIDTH_UM))
    if sorted(by_layer.get(rails.TOPMETAL1, [])) != expected_rails:
        problems.append("TopMetal1 is not exactly the four CELL.8 rails")

    cx, cy = supply_pads.PAD_CENTRE_UM

    def centred(side: float) -> tuple[int, int, int, int]:
        return _rect([cx - side / 2, cy - side / 2, cx + side / 2, cy + side / 2])

    opening = centred(supply_pads.OPENING_UM)
    plate = centred(supply_pads.PLATE_UM)
    if by_layer.get(supply_pads.PASSIV) != [opening]:
        problems.append("Passiv is not one 60 x 60 um opening at the pad centre")
    if by_layer.get(supply_pads.DFPAD) != [plate]:
        problems.append("dfpad does not coincide with the 66 x 66 um plate")
    metal2 = by_layer.get(supply_pads.TOPMETAL2, [])
    straps = [box for box in metal2 if box != plate]
    if len(metal2) != 2 or len(straps) != 1:
        problems.append("TopMetal2 is not exactly the 66 x 66 um plate and one strap")
        return {}, problems
    strap = straps[0]

    # Pad keep-out (CELL.6): measured as the count of Activ shapes within
    # reach of the opening, and of TopVia2 cuts overlapping it.
    reach = _nm(KEEPOUT_UM)

    def overlaps(box: tuple, grow: int) -> bool:
        return (
            box[0] < opening[2] + grow and box[2] > opening[0] - grow
            and box[1] < opening[3] + grow and box[3] > opening[1] - grow
        )

    vias = by_layer.get(supply_pads.TOPVIA2, [])
    activ_near = sum(overlaps(box, reach) for box in by_layer.get(ACTIV, []))
    vias_under = sum(overlaps(box, 0) for box in vias)
    if activ_near:
        problems.append(f"{activ_near} Activ shape(s) within {KEEPOUT_UM} um of the opening")
    if vias_under:
        problems.append(f"{vias_under} TopVia2 cut(s) under the opening")

    # The path: plate -> strap -> TopVia2 -> destination rail.
    y0, y1 = (_nm(value) for value in rails.RAIL_BANDS[rail])
    if not (strap[1] == plate[3] and plate[0] <= strap[0] and strap[2] <= plate[2]):
        problems.append("the strap does not leave the plate's core edge")
    if strap[3] < y1:
        problems.append(f"the strap does not cross the whole {rail} band")
    strap_width = strap[2] - strap[0]
    if strap_width > _nm(supply_pads.STRAP_WIDTH_UM):
        problems.append("the strap is wider than the 30 um slit-free limit")
    enclosure = _nm(0.5)
    landed = [
        box for box in vias
        if box[0] >= strap[0] + enclosure and box[2] <= strap[2] - enclosure
        and box[1] >= y0 + enclosure and box[3] <= y1 - enclosure
    ]
    if len(landed) != len(vias):
        problems.append(f"{len(vias) - len(landed)} TopVia2 cut(s) outside the strap-over-{rail} overlap")
    if any(box[2] - box[0] != _nm(supply_pads.VIA_UM) or box[3] - box[1] != _nm(supply_pads.VIA_UM) for box in vias):
        problems.append("a TopVia2 cut is not 0.9 x 0.9 um")

    need = rail_capacity_ma(rail)
    stages = [
        ("TopMetal2 pad plate", (plate[2] - plate[0]) / 1000, "um", EM_TOPMETAL2_MA_PER_UM),
        ("TopMetal2 strap", strap_width / 1000, "um", EM_TOPMETAL2_MA_PER_UM),
        ("TopVia2 array", len(landed), "cuts", EM_TOPVIA2_MA),
        ("TopMetal1 rail", (y1 - y0) / 1000, "um", EM_TOPMETAL1_MA_PER_UM),
    ]
    em = []
    for name, amount, unit, limit in stages:
        capacity = amount * limit
        em.append({"stage": name, "drawn": amount, "unit": unit, "limit_ma_per_unit": limit,
                   "capacity_ma": capacity, "required_ma": need})
        if capacity < need:
            problems.append(f"{name}: {capacity} mA is below the {rail} rail's {need} mA")
    measured = {
        "cell_um": [supply_pads.CELL_WIDTH_UM, rails.CELL_HEIGHT_UM],
        "activ_shapes_within_keepout": activ_near,
        "topvia2_cuts_under_opening": vias_under,
        "device_layers_drawn": sorted(f"{a}/{b}" for a, b in set(by_layer) - ALLOWED_LAYERS),
        "topvia2_cuts": len(vias),
        "strap_bbox_um": [value / 1000 for value in strap],
        "em": em,
    }
    return measured, problems


def judge_nets(rail: str, extracted: dict) -> tuple[dict, list[str]]:
    """Rail identity and isolation from a ``klt extract`` report."""
    nets = [net["name"] for net in extracted.get("nets", [])]
    merged = extracted.get("merged_net_labels", [])
    found = sorted(sorted(name.split("|")) for name in nets)
    wanted = sorted(sorted(["PAD", name]) if name == rail else [name] for name in rails.RAIL_BANDS)
    problems = []
    if extracted.get("status") != "extracted":
        problems.append(f"extract status is {extracted.get('status')!r}")
    if found != wanted:
        problems.append(f"nets are {nets}; expected PAD on {rail} and three other separate rails")
    if [sorted(entry["labels"]) for entry in merged] != [sorted(["PAD", rail])]:
        problems.append(f"merged labels are {[entry['net'] for entry in merged]}; expected only PAD with {rail}")
    if extracted.get("device_count") != 0:
        problems.append(f"device count is {extracted.get('device_count')!r}, expected 0")
    return {"nets": nets, "merged_net_labels": merged, "device_count": extracted.get("device_count")}, problems


def common_part(inspected: dict) -> list:
    """Every shape and label that is not the strap or a via of the path."""
    cx, cy = supply_pads.PAD_CENTRE_UM
    plate_top = _nm(cy + supply_pads.PLATE_UM / 2)
    shapes = [
        (_key(shape), _box(shape))
        for shape in inspected["shapes"]
        if _key(shape) != supply_pads.TOPVIA2
        and not (_key(shape) == supply_pads.TOPMETAL2 and _box(shape)[1] >= plate_top)
    ]
    labels = [(_key(label), label["text"], _nm(label["x_um"]), _nm(label["y_um"])) for label in inspected["labels"]]
    return [sorted(shapes), sorted(labels)]


def judge_diff(report: dict) -> list[str]:
    """A flattened ``klt diff`` between two pads may differ on the path layers only."""
    allowed = {supply_pads.TOPVIA2, supply_pads.TOPMETAL2}
    differing = {_key(layer) for layer in report["layers"] if not layer["equivalent"]}
    problems = []
    if differing - allowed:
        problems.append(f"cells differ outside the path layers: {sorted(differing - allowed)}")
    if report["labels"]["equal"] is not True:
        problems.append("cells differ in their labels")
    return problems


def negative_variants() -> dict[str, tuple[str, dict]]:
    """Broken layouts, each named for its fault: intended rail and draw request."""
    bridge = {"layer": list(rails.TOPMETAL1), "rect_um": [60, 228, 63, 237]}
    return {
        "wrong-rail (VDD cell strapped to VSS)": ("VDD", supply_pads.draw_params("VSS")),
        "short-via (VDD strap also tied to VDDIO)": (
            "VDD", supply_pads.draw_params("VDD", [supply_pads.via_array("VDDIO")])),
        "short-bridge (TopMetal1 from VSS to VDD)": ("VDD", supply_pads.draw_params("VDD", [bridge])),
    }


def _klt_json(klt: Sequence[str], arguments: Sequence[str], ok: tuple[int, ...] = (0,)) -> dict:
    done = subprocess.run([*klt, *arguments, "--format", "json"], capture_output=True, text=True, check=False)
    if done.returncode not in ok:
        raise RuntimeError(f"klt {arguments[0]} exited {done.returncode}: {done.stderr.strip()[-800:]}")
    return json.loads(done.stdout)


def _extract(klt: Sequence[str], path: Path) -> dict:
    return _klt_json(klt, ["extract", str(path), "--deck", "sg13g2", "--no-netlist"])


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(klt: Sequence[str], cells_dir: Path) -> dict:
    pin = toolchain_pin.load_pin()
    toolchain_pin.ensure_capabilities(klt, pin=pin)
    version = run_native_drc.klt_build(klt, pin)
    pdk = run_native_drc.load_pin()
    record = {
        "schema": SCHEMA,
        "generated_utc": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
        "klt": {"version": version["version"], "git_commit": version["git_commit"]},
        "pdk": {"release": pdk.pdk_release, "commit": pdk.pdk_commit},
        "source_sha256": {name: _sha256(LAYOUT_DIR / name) for name in SOURCES},
        "cells": {},
        "comparison": {},
        "negative_variants": {},
    }
    inspected = {}
    with tempfile.TemporaryDirectory() as scratch_dir:
        scratch = Path(scratch_dir)
        fresh = supply_pads.generate(klt, scratch / "fresh")
        for cell, rail in supply_pads.CELLS.items():
            path = (cells_dir / f"{cell}.gds").resolve()
            regen = _klt_json(klt, ["diff", str(path), str(fresh[cell])], ok=(0, 3))
            inspected[cell] = _klt_json(klt, ["inspect", str(path), "--flattened"])
            geometry, problems = judge_geometry(rail, inspected[cell])
            nets, net_problems = judge_nets(rail, _extract(klt, path))
            drc = _klt_json(klt, ["drc", str(path), "--deck", "sg13g2"], ok=(0, 3, 4))
            problems += net_problems
            if inspected[cell]["cell"] != cell:
                problems.append(f"top cell is {inspected[cell]['cell']}")
            if regen["status"] != "identical" and regen.get("equivalent") is not True:
                problems.append("committed stream differs from the generator's output")
            if drc["status"] != "clean":
                problems.append(f"curated DRC status is {drc['status']}")
            record["cells"][cell] = {
                "rail": rail,
                "devices": "none: no pad-protection diodes (spec §1; ESD.1 does not apply)",
                "layout_sha256": _sha256(path),
                "regenerates": regen.get("equivalent"),
                "geometry": geometry,
                "extract": nets,
                "curated_drc": {
                    "status": drc["status"],
                    "violation_count": drc["violation_count"],
                    "deck_content_hash": drc["provenance"]["deck"]["content_hash"],
                    "rules_checked": drc["coverage"]["rules_checked"],
                },
                "problems": problems,
            }

        reference = "io_pad_vddio"
        for cell in supply_pads.CELLS:
            if cell == reference:
                continue
            report = _klt_json(
                klt, ["diff", "--flattened", str((cells_dir / f"{cell}.gds").resolve()),
                      str((cells_dir / f"{reference}.gds").resolve())], ok=(0, 3))
            problems = judge_diff(report)
            if common_part(inspected[cell]) != common_part(inspected[reference]):
                problems.append("shapes or labels outside the strap and vias differ")
            record["comparison"][f"{cell} vs {reference}"] = {
                "differing_layers": [
                    {"layer": f"{a['layer']}/{a['datatype']}", "xor_area_um2": a["xor_area_um2"]}
                    for a in report["layers"] if not a["equivalent"]
                ],
                "labels_equal": report["labels"]["equal"],
                "problems": problems,
            }

        for index, (name, (rail, params)) in enumerate(negative_variants().items()):
            path = scratch / f"negative{index}.gds"
            supply_pads.draw(klt, "negative", params, path)
            nets, problems = judge_nets(rail, _extract(klt, path))
            record["negative_variants"][name] = {
                "intended_rail": rail,
                "layout_sha256": _sha256(path),
                "extract": nets,
                "check_failed": bool(problems),
                "problems": problems,
            }

    record["verdict"] = "pass" if passed(record) else "fail"
    return record


def passed(record: dict) -> bool:
    return (
        all(not entry["problems"] for entry in record["cells"].values())
        and all(not entry["problems"] for entry in record["comparison"].values())
        and all(entry["check_failed"] for entry in record["negative_variants"].values())
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the four supply pad cells.")
    parser.add_argument("--cells", type=Path, default=supply_pads.DEFAULT_OUT, help="directory of the streams")
    parser.add_argument("-o", "--output", type=Path, help="write the record here; never overwrites")
    parser.add_argument("--klt", default="klt", help="command that runs klt (default: klt)")
    args = parser.parse_args(argv)
    try:
        record = check(shlex.split(args.klt), args.cells)
        if args.output:
            with open(args.output, "x") as handle:
                handle.write(json.dumps(record, indent=1) + "\n")
    except (toolchain_pin.PinError, run_native_drc.NativeDrcError, RuntimeError, OSError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    for group in ("cells", "comparison"):
        for name, entry in record[group].items():
            print(f"{name}: {'; '.join(entry['problems']) or 'PASS'}")
    for name, entry in record["negative_variants"].items():
        state = "failed as required" if entry["check_failed"] else "NOT DETECTED"
        print(f"negative {name}: {state}: {'; '.join(entry['problems'])}")
    print(f"verdict: {record['verdict']}")
    return 0 if record["verdict"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
