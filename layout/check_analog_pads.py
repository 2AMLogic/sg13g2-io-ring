#!/usr/bin/env python3
"""Check the two analog pad cells, alone and between fillers, and write a record.

On the committed streams (:mod:`analog_pads` generates them):

- **regeneration** -- ``klt diff`` against a fresh run of the generator, and the
  reference netlists byte for byte;
- **geometry** -- read back with ``klt inspect``: the CELL.1 to CELL.13 rows a
  pad cell can break (size, grid, rails, seam ends, pad stack, pad keep-out,
  ``A`` on ``Metal2`` at the core edge);
- **conductors** -- ``klt components`` on all seven metals and their vias: six
  connected pieces, one per pin, each carrying one name. This, not LVS, is what
  shows isolation;
- **extraction** -- ``klt extract``: the six named nets, none merged, and the
  design's devices on their nets at their sizes;
- **LVS** -- against the plain-element reference with ``compare_parameters`` on
  diode area and perimeter and resistor width and length, without which ``klt
  lvs`` matches a wrong size. Each planted reference must return ``mismatch``;
- **curated DRC** -- ``klt drc --deck sg13g2`` is ``clean``;
- **abutment** -- the same on the cell with ``io_fill_05`` on both sides, plus
  ``check_mini_ring.py ring``. Broken variants must fail.

It also reports the drawn current path per stage and the diode-to-tie distance
(LU.3). The PDK's own decks are a separate step, ``run_native_drc.py check``.

Usage::

    python3 layout/check_analog_pads.py [--dir DIR] [-o RECORD.json] [--klt CMD]

The klt build must be the pinned one. Exit status: 0 every healthy layout
passed and every planted fault was caught, 1 otherwise.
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
from collections import Counter
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

import analog_pads
import check_mini_ring
import gds_compose
import rails
import ring_cells
import run_native_drc
import supply_pads
import toolchain_pin

SCHEMA = "sg13g2-io-ring/analog-pad-record/2"
LAYOUT_DIR = Path(__file__).resolve().parent
REPO = LAYOUT_DIR.parent
SOURCES = ("rails.py", "supply_pads.py", "analog_pads.py", "check_analog_pads.py",
           "check_mini_ring.py", "gds_compose.py")

FILLER = "io_fill_05"
FILLER_UM = ring_cells.FILLERS[FILLER]
FIXTURE_PREFIX = "fix_"

COMPARE_PARAMETERS = {"dantenna": ["A", "P"], "dpantenna": ["A", "P"], "rppd": ["W", "L"]}
NETS = ("PAD", "A", "VDD", "VSS", "VDDIO", "VSSIO")
KEEPOUT_UM = 11.2  # CELL.6
LU3_TARGET_UM = 10.0
PULSE_A = 1.3  # ESD.4, the pulse TB.2 forces; not a DC current

#: DC electromigration limits, process specification 2.15: mA/um or mA per cut.
EM_METAL = {"Metal1": 1.0, "Metal2": 2.0, "Metal3": 2.0, "Metal4": 2.0, "Metal5": 2.0,
            "TopMetal1": 15.0, "TopMetal2": 16.0, "rppd": 1.2}
EM_CUT = {"Cont": 0.3, "Via1": 0.4, "Via2": 0.4, "Via3": 0.4, "Via4": 0.4, "TopVia1": 1.4, "TopVia2": 10.0}

METALS = (
    ("Metal1", (8, 0)), ("Metal2", (10, 0)), ("Metal3", (30, 0)), ("Metal4", (50, 0)),
    ("Metal5", (67, 0)), ("TopMetal1", (126, 0)), ("TopMetal2", (134, 0)),
)
VIAS = (("Via1", (19, 0)), ("Via2", (29, 0)), ("Via3", (49, 0)), ("Via4", (66, 0)),
        ("TopVia1", (125, 0)), ("TopVia2", (133, 0)))
ACTIV, PSD, NWELL = analog_pads.ACTIV, analog_pads.PSD, analog_pads.NWELL
DEVICE_LAYERS = (ACTIV, analog_pads.GATPOLY, analog_pads.POLYRES)
CONDUCTORS = (*METALS, *VIAS, ("Cont", analog_pads.CONT), ("Activ", ACTIV),
              ("GatPoly", analog_pads.GATPOLY), ("PolyRes", analog_pads.POLYRES), ("NWell", NWELL))
ALLOWED_LAYERS = {
    rails.BOUNDARY, supply_pads.PASSIV, supply_pads.DFPAD, ACTIV, analog_pads.GATPOLY,
    analog_pads.CONT, (14, 0), analog_pads.SALBLOCK, NWELL, analog_pads.EXTBLOCK,
    analog_pads.POLYRES, analog_pads.RECOG_DIODE,
    *(layer for _, layer in (*METALS, *VIAS)),
}


def _nm(um: float) -> int:
    return round(um * 1000)


def boxes_by_layer(inspected: dict) -> dict[tuple[int, int], set]:
    """``klt inspect`` shapes as distinct boxes in nm per layer.

    Every shape these cells draw is a rectangle, so a bounding box is the shape;
    the regeneration diff is what holds the stream to that. Coincident cuts of
    one via lattice are one box.
    """
    found: dict[tuple[int, int], set] = {}
    for shape in inspected["shapes"]:
        box = shape["bbox_um"]
        found.setdefault((shape["layer"], shape["datatype"]), set()).add(
            tuple(_nm(box[side]) for side in ("left", "bottom", "right", "top")))
    return found


def _rect(rect_um: Sequence[float]) -> tuple[int, ...]:
    return tuple(_nm(v) for v in rect_um)


def _overlap(a: tuple, b: tuple, grow: int = 0) -> bool:
    return a[0] < b[2] + grow and a[2] > b[0] - grow and a[1] < b[3] + grow and a[3] > b[1] - grow


def _within(inner: tuple, outer: tuple) -> bool:
    return outer[0] <= inner[0] and outer[1] <= inner[1] and inner[2] <= outer[2] and inner[3] <= outer[3]


def _vertical_section_um(boxes: set, x: int, y0: int, y1: int) -> float:
    """Total metal intersecting a vertical line, counting overlapping boxes once (inputs in nm)."""
    spans = sorted((max(b[1], y0), min(b[3], y1)) for b in boxes
                   if b[0] <= x < b[2] and b[1] < y1 and b[3] > y0)
    total, end = 0, y0
    for low, high in spans:
        total += max(0, high - max(low, end))
        end = max(end, high)
    return total / 1000


def judge_geometry(inspected: dict) -> tuple[dict, list[str]]:
    """The CELL rows on one analog pad cell's ``klt inspect --flattened`` report."""
    if inspected.get("truncated") is not False:
        return {}, ["the inspect report is truncated or does not say"]
    by_layer = boxes_by_layer(inspected)
    problems: list[str] = []
    for layer in sorted(set(by_layer) - ALLOWED_LAYERS):
        problems.append(f"unexpected layer {layer}")
    if any(v % _nm(rails.GRID_UM) for boxes in by_layer.values() for box in boxes for v in box):
        problems.append("a shape is off the 0.005 um grid")  # CELL.11
    width, height = _nm(supply_pads.CELL_WIDTH_UM), _nm(rails.CELL_HEIGHT_UM)
    if by_layer.get(rails.BOUNDARY) != {(0, 0, width, height)}:
        problems.append("cell outline is not one 80 x 250 um box at the origin")  # CELL.1, CELL.2
    outline = (0, 0, width, height)
    if any(not _within(box, outline) for boxes in by_layer.values() for box in boxes):
        problems.append("a shape leaves the cell outline")  # CELL.9

    # CELL.7 to CELL.9: the four rail rectangles, and nothing else in a band but
    # the VSSIO return running into its own rail.
    topmetal1 = by_layer.get(rails.TOPMETAL1, set())
    bands = {name: (0, _nm(y0), width, _nm(y1)) for name, (y0, y1) in rails.RAIL_BANDS.items()}
    for name, box in bands.items():
        if box not in topmetal1:
            problems.append(f"the {name} rail is not drawn across the whole cell on its band")
    seam_violations = {}
    for side, face in (("left", 0), ("right", width)):
        violations = {}
        for name, layer in CONDUCTORS:
            count = sum(1 for box in by_layer.get(layer, ())
                        if box[0] <= face <= box[2]
                        and not (layer == rails.TOPMETAL1 and any(_within(box, band) for band in bands.values())))
            if count:
                violations[name] = count
                problems.append(f"{count} {name} shape(s) reach the {side} seam outside the four permitted rails")
        seam_violations[side] = violations
    spacing = _nm(1.64)  # TM1.b
    for box in sorted(topmetal1 - set(bands.values())):
        for name, band in bands.items():
            if not _overlap(box, band, spacing):
                continue
            own = (name == "VSSIO" and box[0] >= _nm(analog_pads.LEFT_X[0])
                   and box[2] <= _nm(analog_pads.LEFT_X[1]) and box[3] <= band[3])
            if not own:
                problems.append(f"TopMetal1 {[v / 1000 for v in box]} reaches the {name} rail band")

    # CELL.4, CELL.5: the pad stack of the supply pads.
    cx, cy = supply_pads.PAD_CENTRE_UM

    def centred(side: float) -> tuple[int, ...]:
        return _rect([cx - side / 2, cy - side / 2, cx + side / 2, cy + side / 2])

    opening, plate = centred(supply_pads.OPENING_UM), centred(supply_pads.PLATE_UM)
    if by_layer.get(supply_pads.PASSIV) != {opening}:
        problems.append("Passiv is not one 60 x 60 um opening at the pad centre")
    if by_layer.get(supply_pads.DFPAD) != {plate}:
        problems.append("dfpad does not coincide with the 66 x 66 um plate")
    if plate not in by_layer.get(supply_pads.TOPMETAL2, set()):
        problems.append("the 66 x 66 um TopMetal2 plate is missing")

    # CELL.6
    activ_near = sum(_overlap(box, opening, _nm(KEEPOUT_UM)) for box in by_layer.get(ACTIV, set()))
    vias_under = sum(_overlap(box, opening) for box in by_layer.get(supply_pads.TOPVIA2, set()))
    devices_under = sum(_overlap(box, opening) for layer in DEVICE_LAYERS for box in by_layer.get(layer, set()))
    if activ_near:
        problems.append(f"{activ_near} Activ shape(s) within {KEEPOUT_UM} um of the opening")
    if vias_under:
        problems.append(f"{vias_under} TopVia2 cut(s) under the opening")
    if devices_under:
        problems.append(f"{devices_under} device shape(s) under the opening")

    # CELL.13: A on Metal2 through y = 245 to 250.
    a_route = [box for box in by_layer.get(analog_pads.METAL2, set())
               if box[1] <= _nm(245) and box[3] == height and box[0] <= _nm(cx) <= box[2]]
    if not a_route:
        problems.append("no Metal2 route for A spans y = 245 to 250")
    measured = {
        "cell_um": [supply_pads.CELL_WIDTH_UM, rails.CELL_HEIGHT_UM],
        "side_seam_violations": seam_violations,
        "activ_shapes_within_keepout": activ_near,
        "topvia2_cuts_under_opening": vias_under,
        "device_shapes_under_opening": devices_under,
        "lowest_activ_um": min((b[1] for b in by_layer.get(ACTIV, set())), default=0) / 1000,
        "a_metal2_um": [[v / 1000 for v in box] for box in a_route],
    }
    return measured, problems


def lu3(inspected: dict) -> list[dict]:
    """For each diode finger, the farthest any of its points is from a tie (LU.3).

    A finger is the ``Activ`` under a ``Recog.diode`` marker. A tie is other
    ``Activ`` of the opposite implant in the same kind of region: ``pSD`` outside
    ``NWell`` for an n+ finger, no ``pSD`` inside ``NWell`` for a p+ finger.
    """
    by_layer = boxes_by_layer(inspected)
    psd, wells = by_layer.get(PSD, set()), by_layer.get(NWELL, set())
    markers = by_layer.get(analog_pads.RECOG_DIODE, set())
    activ = sorted(by_layer.get(ACTIV, set()))
    fingers = [a for a in activ if any(_within(a, m) and a[0] - m[0] == _nm(0.02) for m in markers)]

    def implanted(box: tuple) -> bool:
        return any(_within(box, p) for p in psd)

    def well_of(box: tuple) -> tuple | None:
        return next((w for w in sorted(wells) if _within(box, w)), None)

    rows = []
    for finger in fingers:
        p_plus, well = implanted(finger), well_of(finger)
        ties = [a for a in activ if a not in fingers and implanted(a) != p_plus
                and (well_of(a) == well if well else well_of(a) is None)]
        worst = 0.0
        xs = sorted({*range(finger[0], finger[2], 50), finger[2]})
        ys = sorted({*range(finger[1], finger[3], 50), finger[3]})
        for x in xs:
            for y in ys:
                nearest = min((math.hypot(max(t[0] - x, 0, x - t[2]), max(t[1] - y, 0, y - t[3]))
                               for t in ties), default=math.inf)
                worst = max(worst, nearest)
        rows.append({
            "finger_um": [v / 1000 for v in finger],
            "type": "p+ in NWell" if p_plus else "n+ in substrate",
            "max_distance_um": round(worst / 1000, 3) if math.isfinite(worst) else None,
        })
    return rows


def judge_lu3(rows: list[dict], fingers: int) -> list[str]:
    problems = []
    if len(rows) != fingers:
        problems.append(f"{len(rows)} diode fingers found, expected {fingers}")
    for row in rows:
        distance = row["max_distance_um"]
        if distance is None or distance > LU3_TARGET_UM:
            problems.append(f"finger {row['finger_um']}: tie distance {distance} um exceeds {LU3_TARGET_UM} um")
    return problems


def current_path(design: dict, inspected: dict) -> list[dict]:
    """Drawn width or cut count per stage of each path, times the DC limit.

    Regions come from the floorplan; widths and counts from the stream.
    """
    devices = analog_pads.placed_devices(design)
    by_layer = boxes_by_layer(inspected)
    layer_of = dict((*METALS, *VIAS), Cont=analog_pads.CONT)

    def cuts(name: str, regions: Sequence[Sequence[float]]) -> int:
        wanted = [_rect(r) for r in regions]
        return sum(any(_within(box, r) for r in wanted) for box in by_layer.get(layer_of[name], set()))

    def width(name: str, region: Sequence[float]) -> float:
        """The x extent of the drawn shape covering this vertical route."""
        wanted = _rect(region)
        covering = [b for b in by_layer.get(layer_of[name], set()) if _within(wanted, b)]
        return max((b[2] - b[0] for b in covering), default=0) / 1000

    rows: list[dict] = []

    def stage(path: str, name: str, *materials: tuple[str, float]) -> None:
        parts = []
        for layer, amount in materials:
            unit, limit = ("cuts", EM_CUT[layer]) if layer in EM_CUT else ("um", EM_METAL[layer])
            parts.append({"layer": layer, "drawn": round(amount, 3), "unit": unit,
                          "dc_limit_ma_per_unit": limit, "dc_capacity_ma": round(amount * limit, 3)})
        section = parts[0] if len(parts) == 1 else {
            "parallel": parts, "dc_capacity_ma": round(sum(p["dc_capacity_ma"] for p in parts), 3)}
        rows.append({"path": path, "stage": name, **section})

    def return_stages(path: str, kind: str, bus: list[float], metals: tuple[str, ...]) -> None:
        plate = analog_pads.RETURN_PLATES[kind]
        left = kind == "dantenna"
        edge = _nm(plate[2] if left else plate[0])
        x = edge + (1 if left else -1)  # immediately on the bus side, excluding the wider plate
        _, low, _, high = _rect(bus)
        widths = [(m, _vertical_section_um(by_layer.get(layer_of[m], set()), x, low, high)) for m in metals]
        stage(path, "bus cross-section at plate edge", *widths)

        # The plate starts on M4. Beyond the edge, lower-layer current must
        # rise through each remaining interface. At each interface take a
        # section across the higher metals at the edge AND through the cuts
        # in the 2 um bus end. Include straddling cuts and the full bus height
        # (even where it overhangs the plate) for an upper bound.
        end = _rect([max(bus[0], plate[0]), bus[1], min(bus[2], plate[2]), bus[3]])
        for i, (upper, _) in enumerate(widths[1:], start=1):
            via = {"Metal3": "Via2", "Metal4": "Via3"}[upper]
            count = sum(_overlap(box, end) for box in by_layer.get(layer_of[via], set()))
            stage(path, f"bus transfer through {via} or higher metal at edge", (via, count), *widths[i:])

        for via in ("Via4", "TopVia1"):
            stage(path, "side plate", (via, cuts(via, [plate])))
        rail = analog_pads.PRIMARY[kind].upper()
        rail_y0, rail_y1 = rails.RAIL_BANDS[rail]
        riser = [plate[0], plate[1], plate[2], rail_y1]
        if left:
            stage(path, "return plate into the rail", ("TopMetal1", width("TopMetal1", riser)))
        else:
            stage(path, "plate to strap", ("TopVia2", cuts("TopVia2", [plate])))
            stage(path, "return strap", ("TopMetal2", width("TopMetal2", riser)))
            landing = [plate[0], rail_y0, plate[2], rail_y1]
            stage(path, "strap to rail", ("TopVia2", cuts("TopVia2", [landing])))
        stage(path, "rail", ("TopMetal1", rail_y1 - rail_y0))

    half = supply_pads.STRAP_WIDTH_UM / 2
    strap = [analog_pads.CENTRE_X - half, 80.5, analog_pads.CENTRE_X + half, analog_pads.STRAP_TOP]
    for kind, y0 in (("dantenna", analog_pads.LOWER_Y), ("dpantenna", analog_pads.UPPER_Y)):
        rail = analog_pads.PRIMARY[kind].upper()
        path = f"PAD to {rail} (primary {kind})"
        block = analog_pads.block_geometry(devices[f"primary_{kind}"], y0)
        fingers = block["fingers"]
        lands = [[f[0], (f[1] + f[3]) / 2 - 1.25, f[2], (f[1] + f[3]) / 2 + 1.25] for f in fingers]
        ring = [*block["bars"], *block["sides"]]
        stage(path, "pad strap", ("TopMetal2", width("TopMetal2", strap)))
        stage(path, "strap to finger lands", ("TopVia2", cuts("TopVia2", lands)))
        stage(path, "finger land", ("TopVia1", cuts("TopVia1", lands)))
        for via in ("Via4", "Via3", "Via2", "Via1", "Cont"):
            stage(path, "finger stack", (via, cuts(via, fingers)))
        stage(path, "ring", ("Cont", cuts("Cont", ring)))
        stage(path, "ring", ("Via1", cuts("Via1", ring)))
        side = block["sides"][0 if kind == "dantenna" else 1]
        bars = block["bus_bars"]
        bus = analog_pads.return_bus(kind, side, bars[0][1], bars[-1][3])
        return_stages(path, kind, bus, ("Metal2", "Metal3", "Metal4"))

    path = "PAD to A (series rppd, secondary stage)"
    land = [38.5, 133.0, 41.5, 136.0]
    stage(path, "strap to resistor land", ("TopVia2", cuts("TopVia2", [land])))
    head = [39.5, analog_pads.RES_Y0 - analog_pads.RES_HEAD, 40.5, analog_pads.RES_Y0]
    stage(path, "resistor head", ("Cont", cuts("Cont", [head])))
    stage(path, "resistor body", ("rppd", devices["resistor"]["w"]))
    route = [analog_pads.CENTRE_X - 1, 245, analog_pads.CENTRE_X + 1, 250]
    stage(path, "A to the core edge", ("Metal2", width("Metal2", route)))
    secondary = analog_pads.secondary_geometry(devices)
    for kind, boxes in secondary.items():
        rail = analog_pads.PRIMARY[kind].upper()
        path = f"A to {rail} (secondary {kind})"
        stage(path, "finger", ("Cont", cuts("Cont", [boxes["finger"]])))
        stage(path, "finger", ("Via1", cuts("Via1", [boxes["finger"]])))
        x0, y0, x1, y1 = boxes["ring"]
        outer = [x0, y0 + 0.34, x0 + 0.34, y1 - 0.34] if kind == "dantenna" else [x1 - 0.34, y0 + 0.34, x1, y1 - 0.34]
        for via in ("Via1", "Via2"):
            stage(path, "ring", (via, cuts(via, [outer])))
        bus = analog_pads.return_bus(kind, outer, outer[1], outer[3])
        return_stages(path, kind, bus, ("Metal3", "Metal4"))
    return rows


# --- nets, devices, LVS ----------------------------------------------------


def expected_devices(design: dict) -> Counter:
    """``(class, nets, size)`` of every design device, as ``klt extract`` keys them."""
    wanted: Counter = Counter()
    for device in design["devices"]:
        w, l, nodes = device["w"], device["l"], tuple(device["nodes"])
        size = (_nm(w), _nm(l)) if device["model"] == "rppd" else (round(w * l * 1e6), _nm(2 * (w + l)))
        wanted[(device["model"], nodes, size)] += 1
    return wanted


def extracted_devices(extracted: dict) -> Counter:
    found: Counter = Counter()
    for device in extracted.get("devices", []):
        nets, params = device["nets"], device["params"]
        if device["class"] == "rppd":
            key = ((nets["a"], nets["b"], nets["w"]), (_nm(params["w_um"]), _nm(params["l_um"])))
        else:
            key = ((nets["a"], nets["c"]), (round(params["area_um2"] * 1e6), _nm(params["perimeter_um"])))
        found[(device["class"], *key)] += 1
    return found


def judge_nets(design: dict, extracted: dict) -> tuple[dict, list[str]]:
    nets = [net["name"] for net in extracted.get("nets", [])]
    merged = extracted.get("merged_net_labels", [])
    problems = []
    if extracted.get("status") != "extracted":
        problems.append(f"extract status is {extracted.get('status')!r}")
    if sorted(nets) != sorted(NETS):
        problems.append(f"nets are {sorted(nets)}, expected {sorted(NETS)}")
    if merged:
        problems.append(f"merged labels: {[entry['net'] for entry in merged]}")
    found, wanted = extracted_devices(extracted), expected_devices(design)
    if found != wanted:
        problems.append(f"devices differ from the design: missing {sorted(wanted - found)}, "
                        f"extra {sorted(found - wanted)}")
    return {"nets": nets, "merged_net_labels": merged, "device_count": extracted.get("device_count")}, problems


def judge_components(report: dict) -> tuple[dict, list[str]]:
    """Six connected pieces of metal, each carrying exactly one pin's name."""
    found = report.get("components", [])
    labels = [sorted(set(c["labels"])) for c in found]
    problems = []
    if report.get("component_count") != len(NETS) or sorted(labels) != sorted([[n] for n in NETS]):
        problems.append(f"{report.get('component_count')} connected pieces of metal, labelled {sorted(labels)}; "
                        f"expected one each of {sorted(NETS)}")
    return {"count": report.get("component_count"), "labels": labels}, problems


def mismatched_references(text: str) -> dict[str, str]:
    """The reference with one fault each, named for it."""
    lines = text.splitlines()

    def edit(prefix: str, old: str, new: str) -> str:
        index = next(i for i, line in enumerate(lines) if line.startswith(prefix))
        if old not in lines[index]:
            raise ValueError(f"cannot plant a fault: {old!r} is not on {lines[index]!r}")
        changed = [*lines]
        changed[index] = changed[index].replace(old, new, 1)
        return "\n".join(changed) + "\n"

    return {
        "primary diode area": edit("DDPU", "A=35.0028P", "A=17.5014P"),
        "resistor length": edit("RRS", "L=2U", "L=3U"),
        "secondary diode moved to PAD": edit("DDSU", " A VDDIO", " PAD VDDIO"),
        "one primary diode finger removed": "\n".join(
            line for i, line in enumerate(lines)
            if i != next(j for j, text in enumerate(lines) if text.startswith("DDPL"))) + "\n",
    }


# --- klt -------------------------------------------------------------------


def _klt_json(klt: Sequence[str], arguments: Sequence[str], ok: tuple[int, ...] = (0,)) -> dict:
    done = subprocess.run([*klt, *arguments, "--format", "json"], capture_output=True, text=True, check=False)
    if done.returncode not in ok:
        raise RuntimeError(f"klt {arguments[0]} exited {done.returncode}: {done.stderr.strip()[-800:]}")
    return json.loads(done.stdout)


def lvs(klt: Sequence[str], layout: Path, netlist: Path) -> dict:
    """LVS with sizes compared; the verdict is ``check_mini_ring``'s."""
    request = json.loads(check_mini_ring.lvs_request(layout.resolve(), netlist.resolve()))
    request["options"]["compare_parameters"] = COMPARE_PARAMETERS
    command = check_mini_ring.lvs_command(klt)
    returncode, stdout, stderr = check_mini_ring.run_step(command, json.dumps(request))
    step = check_mini_ring.judge_lvs(returncode, stdout, stderr, command)
    report = json.loads(stdout) if stdout.strip() else {}
    return {
        "ok": step.ok,
        "status": step.status,
        "problems": list(step.problems),
        "errors": sorted({m["category"] for m in report.get("mismatches", []) if m.get("severity") == "error"}),
    }


def components(klt: Sequence[str], path: Path) -> dict:
    conductors = [{"name": n, "layer": list(layer)} for n, layer in METALS]
    vias = [{"name": via, "layer": list(layer), "between": [METALS[i][0], METALS[i + 1][0]]}
            for i, (via, layer) in enumerate(VIAS)]
    texts = [{"name": n, "layer": [layer[0], 25], "conductor": n} for n, layer in METALS]
    return _klt_json(klt, ["components", str(path), "--conductors", json.dumps(conductors),
                           "--vias", json.dumps(vias), "--label-layers", json.dumps(texts)])


def inspect(klt: Sequence[str], path: Path) -> dict:
    return _klt_json(klt, ["inspect", str(path), "--flattened", "--shapes", "--max-items", "0"])


def extract(klt: Sequence[str], path: Path) -> dict:
    return _klt_json(klt, ["extract", str(path), "--deck", "sg13g2", "--no-netlist"])


def drc(klt: Sequence[str], path: Path) -> dict:
    report = _klt_json(klt, ["drc", str(path), "--deck", "sg13g2"], ok=(0, 3, 4))
    return {"status": report["status"], "violation_count": report["violation_count"],
            "rules_checked": report["coverage"]["rules_checked"],
            "deck_content_hash": report["provenance"]["deck"]["content_hash"]}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fixture_name(cell: str) -> str:
    return f"{FIXTURE_PREFIX}{cell}"


def fixture_path(out: Path, cell: str) -> Path:
    return out / "fixtures" / f"{fixture_name(cell)}.gds"


def compose_fixture(cell_stream: Path, top: str, target: Path, left: Path, right: Path, extra: Path | None = None) -> None:
    """``cell_stream`` with a filler on both sides, abutted, none turned or mirrored."""
    x = FILLER_UM * 1000
    placements = [(left, 0, 0, 0), (cell_stream, 0, x, 0),
                  (right, 0, x + supply_pads.CELL_WIDTH_UM * 1000, 0)]
    if extra is not None:
        placements.append((extra, 0, x, 0))
    gds_compose.compose(top, placements, target)


def fixture_reference(text: str, cell: str) -> str:
    return text.replace(f".subckt {cell} ", f".subckt {fixture_name(cell)} ")


def generate_fixtures(out: Path) -> None:
    filler = ring_cells.layout_path(ring_cells.DEFAULT_OUT, FILLER)
    (out / "fixtures").mkdir(parents=True, exist_ok=True)
    for cell in analog_pads.CELLS:
        compose_fixture(out / "cells" / f"{cell}.gds", fixture_name(cell), fixture_path(out, cell), filler, filler)
        reference = (out / "reference" / f"{cell}.spice").read_text()
        (out / "reference" / f"{fixture_name(cell)}.spice").write_text(fixture_reference(reference, cell))


# --- the run ---------------------------------------------------------------


def examine(klt: Sequence[str], design: dict, path: Path, reference: Path) -> dict:
    """The measurements common to a cell and its fixture."""
    nets, extract_problems = judge_nets(design, extract(klt, path))
    pieces, component_problems = judge_components(components(klt, path))
    drc_report = drc(klt, path)
    lvs_report = lvs(klt, path, reference)
    problems = [*extract_problems, *component_problems]
    if drc_report["status"] != "clean" or drc_report["violation_count"] != 0:
        problems.append(f"curated DRC status is {drc_report['status']}")
    if not lvs_report["ok"] or lvs_report["status"] != "match":
        problems.append(f"lvs: {'; '.join(lvs_report['problems'])}")
    return {"layout_sha256": _sha256(path), "reference_sha256": _sha256(reference), "extract": nets,
            "components": pieces, "curated_drc": drc_report, "lvs": lvs_report, "problems": problems}


def gapped_filler_params() -> dict:
    """``io_fill_05`` with 2 um cut out of ``VDDIO``, both pieces labelled."""
    params = ring_cells.filler_params(FILLER_UM)
    y0, y1 = rails.RAIL_BANDS["VDDIO"]
    whole = [0, y0, FILLER_UM, y1]
    shapes = [s for s in params["shapes"] if s.get("rect_um") != whole]
    if len(shapes) != len(params["shapes"]) - 1:
        raise ValueError("the filler's VDDIO rail is not the expected rectangle")
    shapes += [{"layer": list(rails.TOPMETAL1), "rect_um": [x0, y0, x1, y1]} for x0, x1 in ((0, 1.5), (3.5, FILLER_UM))]
    labels = [l for l in params["labels"] if l["text"] != "VDDIO"]
    labels += [{"layer": list(rails.TOPMETAL1_TEXT), "text": "VDDIO", "at_um": [x, (y0 + y1) / 2]} for x in (0.5, 4.5)]
    return {**params, "shapes": shapes, "labels": labels}


def variants(cell: str) -> dict[str, tuple[str, list[dict]]]:
    """Planted layout faults in the cell: the pair each must merge, and the shape."""
    return {
        "PAD shorted to VDDIO": ("PAD|VDDIO", [{"layer": list(supply_pads.TOPMETAL2), "rect_um": [55, 120, 61, 124]}]),
        "VDD shorted to VSS": ("VDD|VSS", [{"layer": list(rails.TOPMETAL1), "rect_um": [60, 228, 63, 237]}]),
    }


def check(klt: Sequence[str], out: Path) -> dict:
    pin = toolchain_pin.load_pin()
    toolchain_pin.ensure_capabilities(klt, pin=pin)
    version = run_native_drc.klt_build(klt, pin)
    pdk = run_native_drc.load_pin()
    record = {
        "schema": SCHEMA,
        "exploratory": "exploratory: the rows measured are proposed; this record claims no spec row",
        "generated_utc": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
        "klt": {"version": version["version"], "git_commit": version["git_commit"]},
        "pdk": {"release": pdk.pdk_release, "commit": pdk.pdk_commit},
        "spec_sha256": _sha256(REPO / "spec" / "io-ring.md"),
        "source_sha256": {name: _sha256(LAYOUT_DIR / name) for name in SOURCES},
        "em_reference": f"Process specification 2.15 DC limits. Each stage bounds the route current from above. "
                        f"Parallel terms sum the metal widths and via capacities crossing the same section, "
                        f"assuming ideal sharing. TB.2 applies a {PULSE_A} A pulse.",
        "cells": {},
    }
    filler = ring_cells.layout_path(ring_cells.DEFAULT_OUT, FILLER).resolve()
    with tempfile.TemporaryDirectory() as scratch_dir:
        scratch = Path(scratch_dir)
        fresh = analog_pads.generate(klt, scratch / "fresh")
        gapped = scratch / "gapped.gds"
        ring_cells.draw(klt, f"{FILLER}_nc_vddio_gap", gapped_filler_params(), gapped)
        for cell in analog_pads.CELLS:
            design = analog_pads.read_design(cell)
            path = (out / "cells" / f"{cell}.gds").resolve()
            reference = (out / "reference" / f"{cell}.spice").resolve()
            inspected = inspect(klt, path)
            geometry, problems = judge_geometry(inspected)
            if inspected["cell"] != cell:
                problems.append(f"top cell is {inspected['cell']}")
            regen = _klt_json(klt, ["diff", str(path), str(fresh[cell][0])], ok=(0, 3))
            if regen["status"] != "identical" and regen.get("equivalent") is not True:
                problems.append("committed stream differs from the generator's output")
            if reference.read_bytes() != fresh[cell][1].read_bytes():
                problems.append("committed reference differs from the generator's output")
            ties = lu3(inspected)
            problems += judge_lu3(ties, sum(d["model"] != "rppd" for d in design["devices"]))
            entry = examine(klt, design, path, reference)
            entry["problems"] = problems + entry["problems"]
            entry.update({
                "design_sha256": _sha256(REPO / "design" / f"{cell}.spice"),
                "geometry": geometry,
                "lu3": {"target_um": LU3_TARGET_UM, "fingers": ties},
                "current_path": current_path(design, inspected),
            })

            planted = {}
            for index, (name, text) in enumerate(mismatched_references(reference.read_text()).items()):
                bad = scratch / f"{cell}_bad{index}.spice"
                bad.write_text(text)
                report = lvs(klt, path, bad)
                planted[name] = {"status": report["status"], "errors": report["errors"],
                                 "caught": report["status"] == "mismatch"}
            entry["planted_mismatches"] = planted

            # abutment
            fix = fixture_path(out, cell).resolve()
            fix_reference = (out / "reference" / f"{fixture_name(cell)}.spice").resolve()
            again = scratch / f"{fixture_name(cell)}.gds"
            compose_fixture(path, fixture_name(cell), again, filler, filler)
            fixture = examine(klt, design, fix, fix_reference)
            if again.read_bytes() != fix.read_bytes():
                fixture["problems"].append("committed fixture differs from a fresh composition")
            verdict = check_mini_ring.verify("ring", fix, fix_reference, fixture_name(cell), klt)
            fixture["check_mini_ring"] = {s.name: {"ok": s.ok, "status": s.status, "problems": list(s.problems)}
                                          for s in verdict.steps}
            if not verdict.ok:
                fixture["problems"].append("check_mini_ring.py ring fails")
            entry["abutment"] = fixture

            negative = {}
            broken = scratch / f"{cell}_gap.gds"
            compose_fixture(path, fixture_name(cell), broken, gapped, filler)
            _, gap_problems = judge_components(components(klt, broken))
            gap_nets = judge_nets(design, extract(klt, broken))[0]["nets"]
            negative["VDDIO cut in one abutted filler"] = {
                "layout_sha256": _sha256(broken), "extract_nets": gap_nets,
                "caught": bool(gap_problems) and gap_nets.count("VDDIO") == 2}
            for index, (name, (pair, shapes)) in enumerate(variants(cell).items()):
                short = scratch / f"{cell}_short{index}.gds"
                supply_pads.draw(klt, cell, analog_pads.draw_params(cell, design, shapes), short)
                top = scratch / f"{cell}_short{index}_fix.gds"
                compose_fixture(short, fixture_name(cell), top, filler, filler)
                _, short_problems = judge_components(components(klt, top))
                merged = [e["net"] for e in extract(klt, top).get("merged_net_labels", [])]
                negative[name] = {"layout_sha256": _sha256(top), "merged_nets": merged,
                                  "caught": bool(short_problems) and pair in merged}
            entry["negative_layouts"] = negative
            record["cells"][cell] = entry
    record["verdict"] = "pass" if passed(record) else "fail"
    return record


def passed(record: dict) -> bool:
    return bool(record["cells"]) and all(
        not entry["problems"]
        and not entry["abutment"]["problems"]
        and entry["planted_mismatches"] and all(p["caught"] for p in entry["planted_mismatches"].values())
        and entry["negative_layouts"] and all(n["caught"] for n in entry["negative_layouts"].values())
        for entry in record["cells"].values()
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the two analog pad cells.")
    parser.add_argument("--dir", type=Path, default=analog_pads.DEFAULT_OUT, help="directory of the streams")
    parser.add_argument("-o", "--output", type=Path, help="write the record here; never overwrites")
    parser.add_argument("--klt", default="klt", help="command that runs klt (default: klt)")
    parser.add_argument("--compose", action="store_true", help="only write the abutment fixtures")
    args = parser.parse_args(argv)
    try:
        if args.compose:
            generate_fixtures(args.dir)
            return 0
        record = check(shlex.split(args.klt), args.dir)
        if args.output:
            with open(args.output, "x") as handle:
                handle.write(json.dumps(record, indent=1) + "\n")
    except (toolchain_pin.PinError, check_mini_ring.CheckError, run_native_drc.NativeDrcError,
            RuntimeError, ValueError, OSError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    for cell, entry in record["cells"].items():
        print(f"{cell}: {'; '.join(entry['problems']) or 'PASS'}")
        print(f"{fixture_name(cell)}: {'; '.join(entry['abutment']['problems']) or 'PASS'}")
        for group in ("planted_mismatches", "negative_layouts"):
            for name, result in entry[group].items():
                print(f"  {name}: {'caught' if result['caught'] else 'NOT DETECTED'}")
    print(f"verdict: {record['verdict']}")
    return 0 if record["verdict"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
