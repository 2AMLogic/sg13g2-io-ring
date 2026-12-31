#!/usr/bin/env python3
"""Check the VDDIO clamp cell, alone and abutted, and write a record.

On the committed streams (:mod:`clamp` generates them):

- **regeneration** -- ``klt diff`` against a fresh run of the generator, the
  references byte for byte, and the fixture against a fresh composition;
- **geometry** -- read back with ``klt inspect``: the CELL.2, CELL.7 to CELL.9,
  CELL.11 and CELL.14 rows;
- **guard rings and taps** -- on the same read-back: every MOS diffusion sits
  inside a closed ring of contacted ties of the opposite type (``pSD`` outside
  ``NWell``, n+ inside), each of them connected in metal to ``VSSIO`` or
  ``VDDIO`` (LU.2), and no point of it is farther than 10 µm from such a tie
  (LU.3);
- **conductors** -- ``klt components`` on all seven metals, ``GatPoly`` and
  their cuts: four separate rails, each with its own name, plus the two
  internal nets. This, not LVS, is what shows rail isolation
  (2AMLogic/klayout-tools#11759);
- **extraction** -- ``klt extract``: six nets, none merged, and the design's
  devices on them at their total sizes;
- **LVS** -- ``subckt-call`` reference, MOS width, length and HV flavour,
  capacitor area and perimeter, resistor width and length compared; the report
  must list each of those as compared, and each planted reference and each
  planted layout fault must return ``mismatch``;
- **curated DRC** -- ``klt drc --deck sg13g2`` is ``clean``; a planted
  geometry fault must not be;
- **abutment** -- the same on a fixture with a corner, fillers and the four
  supply pads. A cut filler and a rail short must fail.

The PDK's own decks are a separate step, ``run_native_drc.py check``.

Usage::

    python3 layout/check_clamp.py [--dir DIR] [-o RECORD.json] [--klt CMD]

The klt build must be the pinned one. Exit status: 0 every healthy layout
passed and every planted fault was caught, 1 otherwise.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import shlex
import sys
import tempfile
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

import check_analog_pads as analog
import check_mini_ring
import clamp
import rails
import ring_cells
import run_native_drc
import supply_pads
import toolchain_pin

SCHEMA = "sg13g2-io-ring/clamp-record/1"
LAYOUT_DIR = Path(__file__).resolve().parent
REPO = LAYOUT_DIR.parent
SOURCES = ("rails.py", "supply_pads.py", "ring_cells.py", "analog_pads.py", "check_analog_pads.py",
           "check_mini_ring.py", "gds_compose.py", "clamp.py", "check_clamp.py",
           "toolchain_pin.py")

COMPARE_PARAMETERS = {"nfet": ["W", "L"], "pfet": ["W", "L"], "cap_cmim": ["A", "P"], "rppd": ["W", "L"]}
#: Report class (the HV flavour is part of its name) -> parameters it must compare.
COMPARED = {"nfet__hv": ["L", "W"], "pfet__hv": ["L", "W"], "cap_cmim": ["A", "P"], "rppd": ["L", "W"]}
RAILS = tuple(rails.RAIL_BANDS)
INTERNAL_PIECES = 2  # GCL and NTRI
LU3_TARGET_UM = 10.0
SAMPLE_NM = 200

CONDUCTORS = (("GatPoly", clamp.GATPOLY), *analog.METALS)
ALLOWED_LAYERS = {
    rails.BOUNDARY, clamp.ACTIV, clamp.GATPOLY, clamp.CONT, clamp.PSD, clamp.SALBLOCK, clamp.NWELL,
    clamp.TGO, clamp.EXTBLOCK, clamp.POLYRES, clamp.MIM, clamp.VMIM,
    *(layer for _, layer in (*analog.METALS, *analog.VIAS)),
}

_nm = analog._nm
_overlap = analog._overlap
_within = analog._within
boxes_by_layer = analog.boxes_by_layer


def judge_geometry(inspected: dict, width_um: float) -> tuple[dict, list[str]]:
    """The CELL rows on the clamp's ``klt inspect --flattened`` report."""
    if inspected.get("truncated") is not False:
        return {}, ["the inspect report is truncated or does not say"]
    by_layer = boxes_by_layer(inspected)
    problems = [f"unexpected layer {layer}" for layer in sorted(set(by_layer) - ALLOWED_LAYERS)]
    if any(v % _nm(rails.GRID_UM) for boxes in by_layer.values() for box in boxes for v in box):
        problems.append("a shape is off the 0.005 um grid")  # CELL.11
    width, height = _nm(width_um), _nm(rails.CELL_HEIGHT_UM)
    if width_um % 5:
        problems.append(f"the width {width_um} um is not a multiple of 5 um")  # CELL.14
    if by_layer.get(rails.BOUNDARY) != {(0, 0, width, height)}:
        problems.append(f"cell outline is not one {width_um} x 250 um box at the origin")  # CELL.2
    if any(not _within(box, (0, 0, width, height)) for boxes in by_layer.values() for box in boxes):
        problems.append("a shape leaves the cell outline")  # CELL.9
    bands = {name: (0, _nm(y0), width, _nm(y1)) for name, (y0, y1) in rails.RAIL_BANDS.items()}
    topmetal1 = by_layer.get(rails.TOPMETAL1, set())
    for name, box in bands.items():
        if box not in topmetal1:
            problems.append(f"the {name} rail is not drawn across the whole cell on its band")  # CELL.8
    # CELL.9: only the four rails reach a side face
    for layer, boxes in by_layer.items():
        if layer == rails.BOUNDARY:
            continue
        for box in boxes:
            rail = layer == rails.TOPMETAL1 and box in bands.values()
            if not rail and (box[0] <= 0 or box[2] >= width):
                problems.append(f"a {layer} shape reaches a side seam: {[v / 1000 for v in box]}")
    # TopMetal1 besides the rails: only the VSSIO riser meets a band, its own
    for box in sorted(topmetal1 - set(bands.values())):
        for name, band in bands.items():
            if not _overlap(box, band, _nm(1.64)):
                continue
            own = (name == "VSSIO" and box[0] == _nm(clamp.VSSIO_RISER[0])
                   and box[2] == _nm(clamp.VSSIO_RISER[1]) and box[3] <= band[3])
            if not own:
                problems.append(f"TopMetal1 {[v / 1000 for v in box]} reaches the {name} rail band")
    area = width_um * rails.CELL_HEIGHT_UM
    return {"cell_um": [width_um, rails.CELL_HEIGHT_UM], "area_mm2": area / 1e6}, problems


# --- guard rings and taps --------------------------------------------------


class _Union:
    def __init__(self) -> None:
        self.parent: dict = {}

    def find(self, item):
        parent = self.parent
        while parent.setdefault(item, item) != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    def join(self, a, b) -> None:
        self.parent[self.find(a)] = self.find(b)


class _Grid:
    """Boxes of one layer, found by location."""

    CELL = 5000

    def __init__(self, boxes) -> None:
        self.cells: dict = defaultdict(list)
        for box in boxes:
            for key in self._keys(box):
                self.cells[key].append(box)

    def _keys(self, box):
        for i in range(box[0] // self.CELL, box[2] // self.CELL + 1):
            for j in range(box[1] // self.CELL, box[3] // self.CELL + 1):
                yield i, j

    def near(self, box):
        seen = set()
        for key in self._keys(box):
            for other in self.cells.get(key, ()):
                if other not in seen:
                    seen.add(other)
                    yield other


def metal_nets(by_layer: dict) -> tuple[_Union, dict]:
    """Union of touching metal boxes, joined across layers by their cuts."""
    metals = [layer for _, layer in analog.METALS]
    grids = {layer: _Grid(by_layer.get(layer, ())) for layer in metals}
    union = _Union()
    for layer in metals:
        for box in by_layer.get(layer, ()):
            union.find((layer, box))
            for other in grids[layer].near(box):
                if _overlap(box, other, 1):
                    union.join((layer, box), (layer, other))
    for index, (_, cut_layer) in enumerate(analog.VIAS):
        low, high = metals[index], metals[index + 1]
        for cut in by_layer.get(cut_layer, ()):
            joined = [(layer, box) for layer in (low, high) for box in grids[layer].near(cut) if _within(cut, box)]
            if len({layer for layer, _ in joined}) == 2:
                for other in joined[1:]:
                    union.join(joined[0], other)
    return union, grids


def _closed(island: tuple, ties: list[tuple]) -> bool:
    """Whether ``ties`` wall ``island`` in: a flood from it cannot leave their bounding box."""
    near = [*ties, island]
    xs = sorted({v for b in near for v in (b[0], b[2])})
    ys = sorted({v for b in near for v in (b[1], b[3])})
    xs = [xs[0] - 1000, *xs, xs[-1] + 1000]
    ys = [ys[0] - 1000, *ys, ys[-1] + 1000]
    wall = set()
    for b in ties:
        for i in range(xs.index(b[0]), xs.index(b[2])):
            for j in range(ys.index(b[1]), ys.index(b[3])):
                wall.add((i, j))
    start = (xs.index(island[0]), ys.index(island[1]))
    todo, seen = [start], {start}
    while todo:
        i, j = todo.pop()
        if i in (0, len(xs) - 2) or j in (0, len(ys) - 2):
            return False
        for cell in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
            if cell not in wall and cell not in seen:
                seen.add(cell)
                todo.append(cell)
    return True


def _farthest_um(island: tuple, ties: list[tuple]) -> float | None:
    """The greatest distance from a point of ``island`` to its nearest tie, sampled."""
    if not ties:
        return None
    reach = _nm(2 * LU3_TARGET_UM)
    near = [t for t in ties if _overlap(t, island, reach)] or ties
    worst = 0.0
    for x in sorted({*range(island[0], island[2], SAMPLE_NM), island[2]}):
        for y in sorted({*range(island[1], island[3], SAMPLE_NM), island[3]}):
            nearest = min(math.hypot(max(t[0] - x, 0, x - t[2]), max(t[1] - y, 0, y - t[3])) for t in near)
            worst = max(worst, nearest)
    return round(worst / 1000, 3)


def guard_rings(inspected: dict) -> list[dict]:
    """LU.2 and LU.3 for each MOS diffusion (``Activ`` with a gate across it).

    A tie counts only if it is contacted ``Activ`` without a gate, of the
    opposite type in the same kind of region, and its contacts' ``Metal1``
    connects to the required rail.
    """
    by_layer = boxes_by_layer(inspected)
    activ = sorted(by_layer.get(clamp.ACTIV, set()))
    psd, wells = by_layer.get(clamp.PSD, set()), sorted(by_layer.get(clamp.NWELL, set()))
    gates = _Grid(by_layer.get(clamp.GATPOLY, ()))
    cuts = _Grid(by_layer.get(clamp.CONT, ()))
    union, grids = metal_nets(by_layer)
    rail_net = {}
    for name in ("VSSIO", "VDDIO"):
        y0, y1 = rails.RAIL_BANDS[name]
        whole = [b for b in by_layer.get(rails.TOPMETAL1, ()) if b[1] == _nm(y0) and b[3] == _nm(y1) and b[0] == 0]
        rail_net[name] = union.find((rails.TOPMETAL1, whole[0])) if whole else None

    devices = [a for a in activ if any(_overlap(a, g) for g in gates.near(a))]

    def implanted(box: tuple) -> bool:
        return any(_within(box, p) for p in psd)

    def well_of(box: tuple) -> tuple | None:
        return next((w for w in wells if _within(box, w)), None)

    def reaches(box: tuple, rail: str) -> bool:
        for cut in cuts.near(box):
            if _within(cut, box):
                for metal in grids[clamp.M1].near(cut):
                    if _within(cut, metal) and union.find((clamp.M1, metal)) == rail_net[rail]:
                        return True
        return False

    ties = {}
    rows = []
    for island in devices:
        well = well_of(island)
        p_plus = implanted(island)
        rail = "VDDIO" if well else "VSSIO"
        key = (well, rail)
        if key not in ties:
            ties[key] = [a for a in activ if a not in devices and implanted(a) == (well is None)
                         and well_of(a) == well and reaches(a, rail)]
        rows.append({
            "activ_um": [v / 1000 for v in island],
            "type": "p+ in NWell" if p_plus else "n+ in substrate",
            "ring_to": rail,
            "ring_closed": p_plus == (well is not None) and _closed(island, ties[key]),
            "max_distance_um": _farthest_um(island, ties[key]),
        })
    return rows


def judge_guard_rings(rows: list[dict], islands: int) -> list[str]:
    problems = []
    if len(rows) != islands:
        problems.append(f"{len(rows)} MOS diffusions found, expected {islands}")
    for row in rows:
        if not row["ring_closed"]:
            problems.append(f"diffusion {row['activ_um']}: no closed ring to {row['ring_to']} (LU.2)")
        distance = row["max_distance_um"]
        if distance is None or distance > LU3_TARGET_UM:
            problems.append(f"diffusion {row['activ_um']}: tie distance {distance} um exceeds "
                            f"{LU3_TARGET_UM} um (LU.3)")
    return problems


def mos_islands(design: dict) -> int:
    """The diffusions the floorplan draws: the NMOS groups and the two drivers."""
    devices = clamp.placed_devices(design)
    return len(clamp.split_groups(clamp.finger(devices["clamp"])[2])) + 2


# --- nets, devices, LVS ----------------------------------------------------


def judge_components(report: dict, fixture: bool) -> tuple[dict, list[str]]:
    """Four rail pieces, each with its own name, and the two internal nets."""
    found = report.get("components", [])
    labels = [sorted(set(c["labels"])) for c in found]
    wanted = sorted(sorted([name, "PAD"] if fixture else [name]) for name in RAILS)
    problems = []
    named = sorted(entry for entry in labels if entry)
    if named != wanted:
        problems.append(f"labelled pieces are {named}, expected {wanted}")
    if report.get("component_count") != len(RAILS) + INTERNAL_PIECES or len(found) != report.get("component_count"):
        problems.append(f"{report.get('component_count')} connected pieces, expected "
                        f"{len(RAILS) + INTERNAL_PIECES}")
    return {"count": report.get("component_count"), "labels": labels}, problems


def expected_devices(design: dict) -> dict:
    """``(class, nets) -> size`` of every design device, in the extraction's classes."""
    wanted = {}
    for device in design["devices"]:
        nodes, p = device["nodes"], device["params"]
        if device["model"] == "rppd":
            wanted[("rppd", tuple(nodes))] = (_nm(p["w"]), _nm(round(clamp.rppd_length(p), 3)))
        elif device["model"] == "cap_cmim":
            key = ("cap_cmim", tuple(sorted(nodes)))
            wanted.setdefault(key, []).append((round(p["w"] * p["l"] * 1e6), _nm(2 * (p["w"] + p["l"]))))
            wanted[key].sort()
        else:
            drain, gate, source, bulk = nodes
            kind = "pfet" if device["model"] == "sg13_hv_pmos" else "nfet"
            wanted[(kind, (tuple(sorted((drain, source))), gate, bulk))] = (_nm(p["w"]), _nm(p["l"]))
    return wanted


def extracted_devices(extracted: dict) -> dict:
    """The same keys from ``klt extract``, with fingers summed and each MIM plate compared.

    The two internal nets have no label: each is named from the capacitor that
    ties it to a rail.
    """
    names = {}
    for device in extracted.get("devices", []):
        if device["class"] == "cap_cmim":
            nets = set(device["nets"].values())
            for rail, internal in (("VSSIO", "NTRI"), ("VDDIO", "GCL")):
                if rail in nets and len(nets) == 2:
                    names[(nets - {rail}).pop()] = internal
    found: dict = {}
    for device in extracted.get("devices", []):
        nets = {pin: names.get(net, net) for pin, net in device["nets"].items()}
        params = device["params"]
        if device["class"] == "rppd":
            key = ("rppd", (nets["a"], nets["b"], nets["w"]))
            size = (_nm(params["w_um"]), _nm(round(params["l_um"], 3)))
            previous = found.get(key)
            found[key] = size if previous is None else (previous, size)
            continue
        if device["class"] == "cap_cmim":
            key = ("cap_cmim", tuple(sorted(nets.values())))
            found.setdefault(key, []).append((round(params["area_um2"] * 1e6), _nm(params["perimeter_um"])))
            found[key].sort()
            continue
        key = (device["class"], (tuple(sorted((nets["d"], nets["s"]))), nets["g"], nets["b"]))
        total, length = found.get(key, (0, _nm(params["l_um"])))
        if length != _nm(params["l_um"]):
            length = -1
        found[key] = (total + _nm(params["w_um"]), length)
    return found


def judge_nets(design: dict, extracted: dict, fixture: bool) -> tuple[dict, list[str]]:
    nets = [net["name"] for net in extracted.get("nets", [])]
    merged = extracted.get("merged_net_labels", [])
    problems = []
    if extracted.get("status") != "extracted":
        problems.append(f"extract status is {extracted.get('status')!r}")
    # in the fixture every rail also carries its supply pad's PAD label
    named = sorted(n for n in nets if "$" not in n)
    wanted_names = sorted(f"PAD|{r}" if fixture else r for r in RAILS)
    if named != wanted_names or len(nets) != len(RAILS) + INTERNAL_PIECES:
        problems.append(f"nets are {sorted(nets)}, expected {wanted_names} and {INTERNAL_PIECES} unnamed")
    wanted_merged = wanted_names if fixture else []
    if sorted(entry["net"] for entry in merged) != wanted_merged:
        problems.append(f"merged labels: {[entry['net'] for entry in merged]}")
    plain = copy.deepcopy(extracted)
    for device in plain.get("devices", []):
        device["nets"] = {pin: net.removeprefix("PAD|") for pin, net in device["nets"].items()}
    found, wanted = extracted_devices(plain), expected_devices(design)
    if found != wanted:
        problems.append(f"devices differ from the design: found {sorted(found.items())}, "
                        f"expected {sorted(wanted.items())}")
    plates = [{"nets": nodes, "area_um2": area / 1e6, "perimeter_um": perimeter / 1000}
              for (kind, nodes), sizes in found.items() if kind == "cap_cmim" for area, perimeter in sizes]
    return {"nets": nets, "device_counts": extracted.get("device_counts"), "mim_plates": plates}, problems


def lvs_request(layout: Path, netlist: Path) -> dict:
    request = json.loads(check_mini_ring.lvs_request(layout.resolve(), netlist.resolve()))
    request["reference"]["form"] = "subckt-call"
    request["options"].update(combine_devices=True, compare_mos_flavour=True,
                              compare_parameters=COMPARE_PARAMETERS)
    return request


def compared_problems(report: dict) -> list[str]:
    """Why the report does not show each size being compared."""
    coverage = {row["class"]: row for row in report.get("device_parameter_coverage", [])}
    problems = []
    for name, wanted in COMPARED.items():
        row = coverage.get(name)
        if row is None or sorted(row["compared"]) != wanted:
            problems.append(f"{name}: compares {row and row['compared']}, expected {wanted}")
        elif not row["layout_devices"] or not row["reference_devices"]:
            problems.append(f"{name}: no device on one side")
    return problems


def lvs(klt: Sequence[str], layout: Path, netlist: Path) -> dict:
    command = check_mini_ring.lvs_command(klt)
    returncode, stdout, stderr = check_mini_ring.run_step(command, json.dumps(lvs_request(layout, netlist)))
    step = check_mini_ring.judge_lvs(returncode, stdout, stderr, command)
    report = json.loads(stdout) if stdout.strip() else {}
    return {
        "ok": step.ok,
        "status": step.status,
        "problems": list(step.problems),
        "errors": sorted({m["category"] for m in report.get("mismatches", []) if m.get("severity") == "error"}),
        "compared": {row["class"]: row["compared"] for row in report.get("device_parameter_coverage", [])},
        "compared_problems": compared_problems(report),
    }


def mismatched_references(design: dict) -> dict[str, str]:
    """The reference with one device fault each, named for it."""

    def changed(device: dict, **params: float) -> str:
        edited = copy.deepcopy(design)
        target = next(d for d in edited["devices"] if d["name"] == device["name"])
        target["params"].update(params)
        return clamp.reference_netlist(edited)

    healthy = clamp.reference_netlist(design)
    flavour = healthy.replace("sg13_hv_pmos", "sg13_lv_pmos")
    devices = clamp.placed_devices(design)
    timer = devices["timer_caps"][-1]
    one_plate = "\n".join(line for line in healthy.splitlines() if not line.startswith(f"X{timer['name']} ")) + "\n"
    clamp_params = devices["clamp"]["params"]
    return {
        "one clamp finger fewer": changed(devices["clamp"], w=clamp_params["w"] * (1 - 1 / clamp_params["ng"])),
        "clamp gate length": changed(devices["clamp"], l=clamp_params["l"] + 0.05),
        "driver PMOS width": changed(devices["pdrv"], w=devices["pdrv"]["params"]["w"] / 2),
        "driver NMOS width": changed(devices["ndrv"], w=devices["ndrv"]["params"]["w"] * 2),
        "driver PMOS in the LV flavour": flavour,
        "one resistor leg removed": changed(devices["resistor"], b=devices["resistor"]["params"]["b"] - 1),
        "feed-forward capacitor size": changed(devices["cff_cap"], w=devices["cff_cap"]["params"]["w"] - 1),
        "timer capacitor size": changed(timer, w=timer["params"]["w"] - 2),
        "one timer capacitor plate removed": one_plate,
    }


# --- planted layout faults -------------------------------------------------


def resized(design: dict, place: str, **params: float) -> dict:
    edited = copy.deepcopy(design)
    name = clamp.placed_devices(edited)[place]["name"]
    next(d for d in edited["devices"] if d["name"] == name)["params"].update(params)
    return edited


def device_variants(design: dict) -> dict[str, dict]:
    """Layouts drawn with one wrong device, each LVS'd against the healthy reference."""
    devices = clamp.placed_devices(design)
    p = {place: devices[place]["params"] for place in ("clamp", "resistor", "cff_cap")}
    fingers = p["clamp"]["ng"] - 2
    return {
        "one resistor leg removed": resized(design, "resistor", b=p["resistor"]["b"] - 1),
        "feed-forward capacitor 1 um small": resized(design, "cff_cap", w=p["cff_cap"]["w"] - 1,
                                                     l=p["cff_cap"]["l"] - 1),
        "two clamp fingers removed": resized(design, "clamp", ng=fingers,
                                             w=p["clamp"]["w"] * fingers / p["clamp"]["ng"]),
    }


#: A 0.1 um Metal2 sliver in an empty corner: M2.a needs 0.2 um.
GEOMETRY_FAULT = [{"layer": list(clamp.M2), "rect_um": [2.0, 100.0, 2.1, 105.0]}]
#: A TopMetal1 bridge from VSS to VDD.
RAIL_SHORT = [{"layer": list(rails.TOPMETAL1), "rect_um": [60, 228, 63, 237]}]


# --- klt -------------------------------------------------------------------


def components(klt: Sequence[str], path: Path) -> dict:
    conductors = [{"name": n, "layer": list(layer)} for n, layer in CONDUCTORS]
    vias = [{"name": "Cont", "layer": list(clamp.CONT), "between": ["GatPoly", "Metal1"]}]
    vias += [{"name": via, "layer": list(layer), "between": [analog.METALS[i][0], analog.METALS[i + 1][0]]}
             for i, (via, layer) in enumerate(analog.VIAS)]
    texts = [{"name": n, "layer": [layer[0], 25], "conductor": n} for n, layer in analog.METALS]
    return analog._klt_json(klt, ["components", str(path), "--conductors", json.dumps(conductors),
                                  "--vias", json.dumps(vias), "--label-layers", json.dumps(texts)])


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def examine(klt: Sequence[str], design: dict, path: Path, reference: Path, fixture: bool) -> dict:
    """The measurements common to the cell and its fixture."""
    nets, extract_problems = judge_nets(design, analog.extract(klt, path), fixture)
    pieces, component_problems = judge_components(components(klt, path), fixture)
    drc_report = analog.drc(klt, path)
    lvs_report = lvs(klt, path, reference)
    problems = [*extract_problems, *component_problems, *lvs_report["compared_problems"]]
    if drc_report["status"] != "clean" or drc_report["violation_count"] != 0:
        problems.append(f"curated DRC status is {drc_report['status']}")
    if not lvs_report["ok"] or lvs_report["status"] != "match":
        problems.append(f"lvs: {'; '.join(lvs_report['problems'])}")
    return {"layout_sha256": _sha256(path), "reference_sha256": _sha256(reference), "extract": nets,
            "components": pieces, "curated_drc": drc_report, "lvs": lvs_report, "problems": problems}


def check(klt: Sequence[str], out: Path) -> dict:
    pin = toolchain_pin.load_pin()
    toolchain_pin.ensure_capabilities(klt, pin=pin)
    version = run_native_drc.klt_build(klt, pin)
    pdk = run_native_drc.load_pin()
    design = clamp.read_design()
    width = clamp.cell_width(design)
    record = {
        "schema": SCHEMA,
        "exploratory": "exploratory: the sizes and the rows measured are proposed; this record claims no spec row",
        "generated_utc": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
        "klt": {"version": version["version"], "git_commit": version["git_commit"]},
        "pdk": {"release": pdk.pdk_release, "commit": pdk.pdk_commit},
        "spec_sha256": _sha256(REPO / "spec" / "io-ring.md"),
        "design_sha256": _sha256(clamp.DESIGN),
        "source_sha256": {name: _sha256(LAYOUT_DIR / name) for name in SOURCES},
    }
    path = clamp.layout_path(out, clamp.CELL).resolve()
    fix = clamp.layout_path(out, clamp.FIXTURE).resolve()
    with tempfile.TemporaryDirectory() as scratch_dir:
        scratch = Path(scratch_dir)
        clamp.generate(klt, scratch / "fresh")
        inspected = analog.inspect(klt, path)
        geometry, problems = judge_geometry(inspected, width)
        if inspected["cell"] != clamp.CELL:
            problems.append(f"top cell is {inspected['cell']}")
        fresh = clamp.layout_path(scratch / "fresh", clamp.CELL)
        regen = analog._klt_json(klt, ["diff", str(path), str(fresh)], ok=(0, 3))
        if regen["status"] != "identical" and regen.get("equivalent") is not True:
            problems.append("committed stream differs from the generator's output")
        for name in (clamp.CELL, clamp.FIXTURE):
            if clamp.reference_path(out, name).read_bytes() != clamp.reference_path(scratch / "fresh", name).read_bytes():
                problems.append(f"committed reference of {name} differs from the generator's output")
        rings = guard_rings(inspected)
        problems += judge_guard_rings(rings, mos_islands(design))
        reference = clamp.reference_path(out, clamp.CELL).resolve()
        cell = examine(klt, design, path, reference, fixture=False)
        cell["problems"] = problems + cell["problems"]
        cell.update(geometry=geometry, guard_rings=rings)
        record["cell"] = cell

        planted = {}
        for index, (name, text) in enumerate(mismatched_references(design).items()):
            bad = scratch / f"bad{index}.spice"
            bad.write_text(text)
            report = lvs(klt, path, bad)
            planted[name] = {"status": report["status"], "errors": report["errors"],
                             "caught": report["status"] == "mismatch"}
        record["planted_mismatches"] = planted

        again = scratch / f"{clamp.FIXTURE}.gds"
        clamp.compose_fixture(path, again)
        fix_reference = clamp.reference_path(out, clamp.FIXTURE).resolve()
        fixture = examine(klt, design, fix, fix_reference, fixture=True)
        if again.read_bytes() != fix.read_bytes():
            fixture["problems"].append("committed fixture differs from a fresh composition")
        fixture["cells"] = [name for name, _, _ in clamp.fixture_cells(path)]
        record["abutment"] = fixture

        negative = {}
        for index, (name, edited) in enumerate(device_variants(design).items()):
            stream = scratch / f"device{index}.gds"
            supply_pads.draw(klt, clamp.CELL, clamp.draw_params(edited), stream)
            report = lvs(klt, stream, reference)
            negative[name] = {"layout_sha256": _sha256(stream), "lvs_status": report["status"],
                              "caught": report["status"] == "mismatch"}

        stream = scratch / "geometry.gds"
        supply_pads.draw(klt, clamp.CELL, clamp.draw_params(design, GEOMETRY_FAULT), stream)
        report = analog.drc(klt, stream)
        negative["0.1 um Metal2 sliver"] = {"layout_sha256": _sha256(stream), "drc_status": report["status"],
                                            "caught": report["violation_count"] > 0}

        gapped = scratch / "gapped.gds"
        ring_cells.draw(klt, f"{analog.FILLER}_nc_vddio_gap", analog.gapped_filler_params(), gapped)
        broken = scratch / "gap.gds"
        clamp.compose_fixture(path, broken, filler=gapped)
        _, gap_problems = judge_components(components(klt, broken), fixture=True)
        gap_nets = [net["name"] for net in analog.extract(klt, broken)["nets"]]
        negative["VDDIO cut in one abutted filler"] = {
            "layout_sha256": _sha256(broken), "extract_nets": gap_nets,
            "caught": bool(gap_problems) and sum("VDDIO" in n for n in gap_nets) == 2}

        short = scratch / "short.gds"
        supply_pads.draw(klt, clamp.CELL, clamp.draw_params(design, RAIL_SHORT), short)
        top = scratch / "short_fix.gds"
        clamp.compose_fixture(short, top)
        _, short_problems = judge_components(components(klt, top), fixture=True)
        merged = [e["net"] for e in analog.extract(klt, top).get("merged_net_labels", [])]
        negative["VDD shorted to VSS"] = {
            "layout_sha256": _sha256(top), "merged_nets": merged,
            "caught": bool(short_problems) and any("VDD|" in n and "VSS" in n for n in merged)}
        record["negative_layouts"] = negative
    record["verdict"] = "pass" if passed(record) else "fail"
    return record


def passed(record: dict) -> bool:
    return bool(
        not record["cell"]["problems"]
        and not record["abutment"]["problems"]
        and record["planted_mismatches"] and all(p["caught"] for p in record["planted_mismatches"].values())
        and record["negative_layouts"] and all(n["caught"] for n in record["negative_layouts"].values())
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the VDDIO clamp cell.")
    parser.add_argument("--dir", type=Path, default=clamp.DEFAULT_OUT, help="directory of the streams")
    parser.add_argument("-o", "--output", type=Path, help="write the record here; never overwrites")
    parser.add_argument("--klt", default="klt", help="command that runs klt (default: klt)")
    args = parser.parse_args(argv)
    try:
        record = check(shlex.split(args.klt), args.dir)
        if args.output:
            with open(args.output, "x") as handle:
                handle.write(json.dumps(record, indent=1) + "\n")
    except (toolchain_pin.PinError, check_mini_ring.CheckError, run_native_drc.NativeDrcError,
            RuntimeError, ValueError, OSError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print(f"{clamp.CELL}: {'; '.join(record['cell']['problems']) or 'PASS'}")
    print(f"{clamp.FIXTURE}: {'; '.join(record['abutment']['problems']) or 'PASS'}")
    for group in ("planted_mismatches", "negative_layouts"):
        for name, result in record[group].items():
            print(f"  {name}: {'caught' if result['caught'] else 'NOT DETECTED'}")
    print(f"verdict: {record['verdict']}")
    return 0 if record["verdict"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
