#!/usr/bin/env python3
"""Estimate the passive ring's VDDIO rail drop from its GDSII polygons.

Run python3 layout/rail_resistance.py [ring.gds] to print the exploratory
JSON record. The reference cells and placements define the supported fixture.
Only the VDDIO strip may vary. Unsupported geometry exits with status 1.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import gds_compose as gds
import passive_ring
import rails
import ring_cells

RING = passive_ring.RING
DEFAULT_GDS = passive_ring.layout_path(passive_ring.DEFAULT_OUT, RING)
SHEET_OHM = 0.021  # spec/io-ring.md RAIL.1, [PS] §2.13
CURRENT_A = 1.3
BUDGET_V = 0.5
BAND_NM = tuple(y * 1000 for y in rails.RAIL_BANDS["VDDIO"])
TM1_HEADER = (
    gds._record(gds.BOUNDARY),
    gds._record(gds.LAYER, struct.pack(">h", rails.TOPMETAL1[0])),
    gds._record(gds.DATATYPE, struct.pack(">h", rails.TOPMETAL1[1])),
)


@dataclass(frozen=True)
class Strip:
    length_um: float
    width_um: float

    @property
    def ohm(self) -> float:
        return SHEET_OHM * self.length_um / self.width_um


def elements(body: bytes):
    """Complete GDS elements, retaining even fields outside the rail model."""
    element = []
    for tag, raw in gds._records(body + gds._record(gds.ENDLIB)):
        if tag in (gds.BGNSTR, gds.STRNAME, gds.ENDSTR, gds.ENDLIB):
            continue
        element.append(raw)
        if tag == gds.ENDEL:
            yield tuple(element)
            element = []
    if element:
        raise ValueError("incomplete GDS element")


def vertices(element: tuple[bytes, ...]) -> list[tuple[int, int]]:
    if len(element) != 5 or element[:3] != TM1_HEADER or element[3][2:4] != struct.pack(">H", gds.XY):
        raise ValueError("expected one unmodified TopMetal1 boundary")
    points = list(struct.iter_unpack(">ii", element[3][4:]))
    if len(points) < 4 or points[-1] != points[0]:
        raise ValueError("open or empty TopMetal1 boundary")
    return points[:-1]


def read_outline(cell: str, body: bytes, reference: bytes, face: int) -> list[tuple[int, int]]:
    """Account for every element, including the other rails, vias and labels.

    Remove the verified leaf's fixed elements as a multiset. The remaining
    boundary in the supplied stream is the polygon to measure. This also
    rejects split rails, extra conductors and unrecognised elements.
    """
    fixed = Counter(elements(reference))
    ports = {(face, y) for y in BAND_NM}
    matches = [e for e in fixed if e[:3] == TM1_HEADER and ports.issubset(vertices(e))]
    if len(matches) != 1:
        raise ValueError(f"{cell}: reference has no unique VDDIO port")
    fixed[matches[0]] -= 1
    drawn = Counter(elements(body))
    if fixed - drawn:
        raise ValueError(f"{cell}: geometry outside the supported VDDIO strip changed")
    remaining = list((drawn - fixed).elements())
    if len(remaining) != 1:
        raise ValueError(f"{cell}: expected one VDDIO polygon, found {len(remaining)}")
    return vertices(remaining[0])


def strips(cell: str, points: list[tuple[int, int]], face: int) -> list[Strip]:
    """Rectangular strips or the drawn symmetric straight/45°/straight mitre."""
    ends = sorted(y for x, y in points if x == face)
    if len(ends) != 2:
        raise ValueError(f"{cell}: rail does not span its abutment face")
    low, high = ends
    if not (BAND_NM[0] <= low < high <= BAND_NM[1] and low + high == sum(BAND_NM)):
        raise ValueError(f"{cell}: expected a centred VDDIO port within its rail band")
    # Walk from the lower end of the right face around the rail to its upper end.
    i = points.index((face, low))
    loop = points[i:] + points[:i]
    if loop[1] == (face, high):
        loop = [loop[0], *reversed(loop[1:])]
    width = (high - low) / 1000
    if cell != ring_cells.CORNER:
        if loop != [(face, low), (0, low), (0, high), (face, high)]:
            raise ValueError(f"{cell}: expected a full-length rectangular VDDIO rail")
        return [Strip(face / 1000, width)]

    if len(loop) != 8:
        raise ValueError(f"{cell}: expected an eight-vertex VDDIO mitre")
    a, b = loop[1][0], loop[-2][0]
    expected = [(face, low), (a, low), (low, a), (low, face),
                (high, face), (high, b), (b, high), (face, high)]
    if loop != expected or not (low < a < face and high < b < face and a + low < b + high):
        raise ValueError(f"{cell}: expected two straight legs and parallel 45-degree edges")
    # Keep the diagonal inside the verified VDDIO envelope too, away from
    # adjacent rails. A narrower strip can have different bend vertices.
    nominal = ring_cells.corner_hull("VDDIO")
    outer = round(sum(nominal[1]) * 1000)
    inner = round(sum(nominal[5]) * 1000)
    if a + low < outer or b + high > inner:
        raise ValueError(f"{cell}: diagonal lies outside the VDDIO envelope")
    bend = (a + b) / 2
    mid = (low + high) / 2
    leg = Strip((face - bend) / 1000, width)
    diagonal = Strip(
        math.sqrt(2) * (bend - mid) / 1000,
        ((b + high) - (a + low)) / math.sqrt(2) / 1000,
    )
    return [leg, diagonal, leg]


def measure(path: Path) -> dict:
    placed = passive_ring.placements(RING)  # in order around the ring
    # Compare to the assembler and independently committed leaf streams. This
    # fixes topology, rotations and the pad landing, while allowing a control
    # to change rail dimensions in the embedded leaves of the GDS under test.
    with tempfile.TemporaryDirectory() as tmp:
        ref = Path(tmp) / "reference.gds"
        passive_ring.compose(RING, passive_ring.DEFAULT_OUT, ref)
        _, reference = gds.split(ref)
    library, cells = gds.split(path)
    if library.get(gds.UNITS, b"")[-8:] != gds.real8(1e-9):
        raise ValueError("expected a 1 nm database unit")
    if cells.keys() != reference.keys() or Counter(elements(cells[RING])) != Counter(elements(reference[RING])):
        raise ValueError("expected the passive ring cells in their abutted placements")

    counts = Counter(cell for cell, *_ in placed)
    parts = {}
    for cell, count in sorted(counts.items()):
        face = (ring_cells.CORNER_UM if cell == ring_cells.CORNER else passive_ring.width_um(cell)) * 1000
        outline = read_outline(cell, cells[cell], reference[cell], face)
        sections = strips(cell, outline, face)
        parts[cell] = {
            "instances": count,
            "strips_um": [{"length": s.length_um, "width": s.width_um} for s in sections],
            "length_um": math.fsum(s.length_um for s in sections),
            "ohm": math.fsum(s.ohm for s in sections),
        }

    names = [cell for cell, *_ in placed]
    length = math.fsum(parts[name]["length_um"] for name in names)
    loop = math.fsum(parts[name]["ohm"] for name in names)
    # Clamp at the bottom pad's rail midpoint, strike at the top pad's strap
    # centre. The arc includes half of each of those two cells.
    start, end = names.index("io_pad_vdd"), names.index("io_pad_vddio")

    def arms(key: str, total: float) -> list[float]:
        between = math.fsum(parts[name][key] for name in names[start + 1:end])
        first = between + (parts[names[start]][key] + parts[names[end]][key]) / 2
        return [first, total - first]

    distances = arms("length_um", length)
    r1, r2 = arms("ohm", loop)
    budget_ohm = BUDGET_V / CURRENT_A
    nominal_width = (BAND_NM[1] - BAND_NM[0]) / 1000
    return {
        "status": "exploratory",
        "rail_1": "Unverified. The ring has no drawn clamp.",
        "gds": path.name,
        "gds_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "basis": "spec/io-ring.md RAIL.1 and TB.8, TopMetal1 [PS] §2.13",
        "sheet_ohm_per_square": SHEET_OHM,
        "pulse_a": CURRENT_A,
        "drop_budget_v": BUDGET_V,
        "model": "Series sum of sheet resistance times centre-line length / perpendicular width. "
                 "Each mitre has two axial legs and one diagonal. The model assumes ideal seams and "
                 "rail terminals and omits local current crowding, pad/contact impedance and inductance.",
        "scope": "The only drawn RAIL.1 endpoint is io_pad_vddio. The io_gpio, io_ana and io_ana_lc "
                 "endpoints and clamps are hypothetical rail positions. The estimate excludes current capacity.",
        "cells": parts,
        "loop_length_um": length,
        "loop_ohm": loop,
        "placement": {
            "endpoint": "io_pad_vddio, centre of the strap landing on the top rail",
            "ideal_clamp": "bottom VDDIO rail midpoint of io_pad_vdd",
            "arms_length_um": distances,
            "arms_ohm": [r1, r2],
            "each_arm_alone_drop_v": [CURRENT_A * r1, CURRENT_A * r2],
            "split_parallel_drop_v": CURRENT_A * r1 * r2 / loop,
        },
        "coverage": "Allow a hypothetical strike anywhere on the rail. Space ideal equipotential "
                    "clamps equally in accumulated resistance. Worst strike is midway in resistance "
                    "between adjacent clamps (two arcs to the same clamp for one clamp).",
        "nominal_straight_width_um": nominal_width,
        "single_arm": placement_limit(loop, budget_ohm, nominal_width, split=False),
        "two_way_split": placement_limit(loop, budget_ohm, nominal_width, split=True),
    }


def placement_limit(loop: float, budget_ohm: float, width_um: float, *, split: bool) -> dict:
    # For N equal-resistance intervals, the midpoint has Rloop/(2N)
    # on each arm. Two equal arms in parallel halve that resistance.
    arms = 2 if split else 1
    return {
        "worst_one_clamp_ohm": loop / (2 * arms),
        "worst_one_clamp_drop_v": CURRENT_A * loop / (2 * arms),
        "max_nearest_arm_ohm": budget_ohm * arms,
        "max_midpoint_to_clamp_um_uniform_rail": budget_ohm * arms * width_um / SHEET_OHM,
        "minimum_ideal_clamps_on_drawn_ring": math.ceil(loop / (2 * arms * budget_ohm)),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gds", type=Path, nargs="?", default=DEFAULT_GDS)
    args = parser.parse_args()
    try:
        record = measure(args.gds)
    except (ValueError, OSError, struct.error) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(record, indent=2, allow_nan=False, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
