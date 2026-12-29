#!/usr/bin/env python3
"""Assemble the closed passive ring from the committed cells, and its two controls.

The ring is a 665 µm square: one ``io_corner`` in each of its four
orientations, and on each side the four fillers around one supply pad (a
different pad per side)::

    corner | fill_05 | fill_10 | pad | fill_20 | fill_50 | corner

Side ``k`` is the bottom side turned ``k * 90`` degrees about the die centre
(VDD bottom, VSS right, VDDIO top, VSSIO left), so every cell's die edge is on
the outside and nothing is mirrored. The committed cells are only placed, never
redrawn (:mod:`gds_compose` copies their records byte for byte).

Two broken rings are the negative controls:

- ``..._nc_vddio_cut2``: the bottom and top ``io_fill_20`` are replaced by the
  committed ``io_fill_20_nc_vddio_gap``. Two cuts, because one leaves a closed
  ring connected.
- ``..._nc_vss_vdd_short``: one extra cell, a ``TopMetal1`` bridge from ``VSS``
  to ``VDD``, laid over the bottom ``io_fill_50``. Only this bridge is drawn
  here.

This is the passive part of spec TB.8 only: no signal or clamp cell exists.
Exploratory, and nothing here is signoff.

Usage::

    python3 layout/passive_ring.py [-o DIR] [--klt "uvx --from <klt_install> klt"]

``klt`` is needed only to draw the bridge cell; the rings are composed here.
Exit status: 0 when every file was written, 1 otherwise.
"""

from __future__ import annotations

import argparse
import shlex
import sys
from collections.abc import Sequence
from pathlib import Path

import gds_compose
import rails
import ring_cells
import supply_pads
import toolchain_pin

DEFAULT_OUT = Path(__file__).resolve().parent / "passive_ring"

RING = "io_passive_ring"
NC_CUT = f"{RING}_nc_vddio_cut2"
NC_SHORT = f"{RING}_nc_vss_vdd_short"
LAYOUTS = (RING, NC_CUT, NC_SHORT)

#: Diagnostic streams that place a native DRC finding of the ring: the corner,
#: alone or with one ``io_fill_20`` on each face, turned about the origin.
#: name -> (angle, with fillers).
DIAGNOSTICS = {
    **{f"diag_corner_r{angle}": (angle, False) for angle in (0, 90, 180, 270)},
    **{f"diag_corner_fill_20_r{angle}": (angle, True) for angle in (90, 180, 270)},
}
DIAGNOSTIC_FILLER = "io_fill_20"

#: The supply pad of side k, counterclockwise from the bottom.
SIDE_PADS = ("io_pad_vdd", "io_pad_vss", "io_pad_vddio", "io_pad_vssio")
BEFORE_PAD = ("io_fill_05", "io_fill_10")
AFTER_PAD = ("io_fill_20", "io_fill_50")
CUT_SIDES = (0, 2)
CUT_CELL = "io_fill_20"

BRIDGE_CELL = "nc_bridge_vss_vdd"
BRIDGE_SIDE = 0
BRIDGE_IN = "io_fill_50"
BRIDGE_AT_UM = 10  # from the left edge of BRIDGE_IN
BRIDGE_WIDTH_UM = 3


def width_um(cell: str) -> int:
    if cell in SIDE_PADS:
        return supply_pads.CELL_WIDTH_UM
    return ring_cells.FILLERS[ring_cells.NC_FILLER if cell == ring_cells.NC_CELL else cell]


def side_cells(side: int) -> list[str]:
    return [*BEFORE_PAD, SIDE_PADS[side], *AFTER_PAD]


SIDE_UM = sum(width_um(cell) for cell in side_cells(0))
DIE_UM = 2 * ring_cells.CORNER_UM + SIDE_UM


def turn_about_die(x_um: int, y_um: int, side: int) -> tuple[int, int]:
    """A point of the bottom side's frame, turned ``side`` quarter turns about the die centre."""
    for _ in range(side):
        x_um, y_um = DIE_UM - y_um, x_um
    return x_um, y_um


def side_offsets(side: int) -> list[tuple[str, int]]:
    """``(cell, x in the unrotated side)`` for one side, corner excluded."""
    at, placed = ring_cells.CORNER_UM, []
    for cell in side_cells(side):
        placed.append((cell, at))
        at += width_um(cell)
    return placed


def placements(top: str) -> list[tuple[str, int, int, int]]:
    """``(cell, angle, x nm, y nm)`` of every instance in layout ``top``."""
    if top not in LAYOUTS:
        raise ValueError(f"unknown layout {top}")
    found = []
    for side in range(4):
        for cell, at in [(ring_cells.CORNER, 0), *side_offsets(side)]:
            if top == NC_CUT and side in CUT_SIDES and cell == CUT_CELL:
                cell = ring_cells.NC_CELL
            x, y = turn_about_die(at, 0, side)
            found.append((cell, side * 90, x * 1000, y * 1000))
    if top == NC_SHORT:
        at = dict(side_offsets(BRIDGE_SIDE))[BRIDGE_IN] + BRIDGE_AT_UM
        x, y = turn_about_die(at, 0, BRIDGE_SIDE)
        found.append((BRIDGE_CELL, BRIDGE_SIDE * 90, x * 1000, y * 1000))
    return found


def bridge_params() -> dict:
    """A ``TopMetal1`` strip from inside ``VSS`` to inside ``VDD``."""
    y0 = rails.RAIL_BANDS["VSS"][1] - 2
    y1 = rails.RAIL_BANDS["VDD"][0] + 2
    return {
        "dbu_um": 0.001,
        "shapes": [{"layer": list(rails.TOPMETAL1), "rect_um": [0, y0, BRIDGE_WIDTH_UM, y1]}],
        "labels": [],
    }


def cell_path(cell: str, out: Path) -> Path:
    """The committed stream of one instanced cell."""
    if cell == BRIDGE_CELL:
        return out / "cells" / f"{cell}.gds"
    if cell in SIDE_PADS:
        return supply_pads.DEFAULT_OUT / f"{cell}.gds"
    return ring_cells.layout_path(ring_cells.DEFAULT_OUT, cell)


def layout_path(out: Path, top: str) -> Path:
    return out / f"{top}.gds"


def reference_path(out: Path, top: str) -> Path:
    return out / "reference" / f"{top}.spice"


def compose(top: str, out: Path, target: Path) -> None:
    """Write layout ``top`` to ``target``; ``out`` holds the bridge cell."""
    gds_compose.compose(
        top, [(cell_path(cell, out), angle, x, y) for cell, angle, x, y in placements(top)], target
    )


def diagnostic_path(out: Path, name: str) -> Path:
    return out / "diagnostics" / f"{name}.gds"


def compose_diagnostic(name: str, target: Path) -> None:
    """Committed cells only, the whole group turned about the origin."""
    angle, with_fillers = DIAGNOSTICS[name]
    placed = [(ring_cells.CORNER, 0, 0, 0)]
    if with_fillers:
        placed = [
            (ring_cells.CORNER if i == 0 else DIAGNOSTIC_FILLER, a, x, y)
            for i, (a, x, y) in enumerate(ring_cells.fixture_placements(ring_cells.FILLERS[DIAGNOSTIC_FILLER]))
        ]
    turned = []
    for cell, at, x, y in placed:
        for _ in range(angle // 90):
            x, y = -y, x
        turned.append((cell_path(cell, DEFAULT_OUT), (at + angle) % 360, x, y))
    gds_compose.compose(name, turned, target)


def generate(klt: Sequence[str], out: Path) -> dict[str, Path]:
    """Write the bridge cell, the layouts, references and diagnostics under ``out``."""
    toolchain_pin.ensure_capabilities(klt)
    for part in ("cells", "reference"):
        (out / part).mkdir(parents=True, exist_ok=True)
    bridge = cell_path(BRIDGE_CELL, out)
    ring_cells.draw(klt, BRIDGE_CELL, bridge_params(), bridge)
    written = {BRIDGE_CELL: bridge}
    for top in LAYOUTS:
        written[top] = layout_path(out, top)
        compose(top, out, written[top])
        reference_path(out, top).write_text(ring_cells.reference_netlist(top))
    (out / "diagnostics").mkdir(exist_ok=True)
    for name in DIAGNOSTICS:
        written[name] = diagnostic_path(out, name)
        compose_diagnostic(name, written[name])
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the passive ring and its negative controls.")
    parser.add_argument("-o", "--output", type=Path, default=DEFAULT_OUT, help="output directory")
    parser.add_argument("--klt", default="klt", help="command that runs klt (default: klt)")
    args = parser.parse_args(argv)
    try:
        written = generate(shlex.split(args.klt), args.output)
    except (toolchain_pin.PinError, RuntimeError, ValueError, OSError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    for path in written.values():
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
