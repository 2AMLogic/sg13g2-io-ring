#!/usr/bin/env python3
"""Generate the filler cells, the corner cell and their abutment fixtures.

Cells: ``io_fill_05``, ``io_fill_10``, ``io_fill_20``, ``io_fill_50`` (that many
µm wide, 250 µm high) and ``io_corner`` (250 x 250 µm). All are padless and
hold only the four ``TopMetal1`` rails of :mod:`rails`, their labels and the
cell outline.

Fixtures: per filler width, the corner with one filler abutted on each of its
two faces. ``fix_nc_vddio_gap`` is the negative control: the same shape with a
full-width gap in one filler's ``VDDIO`` rail, both pieces labelled. Each
layout gets a four-port LVS reference.

Exploratory: the CELL rows drawn are proposed, and nothing here is signoff.

Usage::

    python3 layout/ring_cells.py [-o DIR] [--klt "uvx --from <klt_install> klt"]

Exit status: 0 when every file was written, 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import math
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

import gds_compose
import rails
import toolchain_pin

DEFAULT_OUT = Path(__file__).resolve().parent / "ring_cells"

FILLERS = {"io_fill_05": 5, "io_fill_10": 10, "io_fill_20": 20, "io_fill_50": 50}  # CELL.12
CORNER = "io_corner"
CORNER_UM = 250  # CELL.10
#: The 45-degree edge at band offset d lies on x + y = MITRE_UM + d * sqrt(2),
#: snapped towards the rail's centre line: on the diagonal a rail is at most
#: 10 nm narrower than on its legs and never wider, because a 30 µm rail that
#: is a few nm over needs a slit (``Slt.c.TM1``). The
#: constant must put both ends of every diagonal inside the cell:
#: 143.6 <= MITRE_UM <= 148.5.
MITRE_UM = 146
#: Least shortfall of a diagonal's x + y span under nominal width * sqrt(2).
#: A 1.4 nm shortfall (a 29.999 um diagonal) passes ``Slt.c.TM1`` unturned but
#: fails it turned 90, 180 or 270 degrees and abutted; 6.4 nm passes.
MITRE_SLACK_NM = 2

NC_RAIL = "VDDIO"
NC_FILLER = "io_fill_20"
NC_CELL = f"{NC_FILLER}_nc_{NC_RAIL.lower()}_gap"
NC_TOP = f"fix_nc_{NC_RAIL.lower()}_gap"
NC_GAP_UM = (9, 11)  # 2 µm, as spec NC.1; TM1.b needs >= 1.64

#: Fixture top -> the filler on both corner faces.
FIXTURES = {f"fix_corner_{name[3:]}": name for name in FILLERS}


def mitre_sum_nm(offset_um: int, round_to_grid) -> int:
    """x + y (nm) of the diagonal edge at ``offset_um``, snapped to the grid."""
    grid = round(rails.GRID_UM * 1000)
    return round_to_grid((MITRE_UM + offset_um * math.sqrt(2)) * 1000 / grid) * grid


def corner_hull(rail: str, end_um: float = CORNER_UM) -> list[list[float]]:
    """One rail's outline in the corner frame, die edges at x = 0 and y = 0.

    The rail enters at x = ``end_um`` and leaves at y = ``end_um``, on the same
    band offsets. ``end_um`` beyond the corner describes the rail continued
    straight through abutted cells.
    """
    y0, y1 = rails.RAIL_BANDS[rail]
    grid = round(rails.GRID_UM * 1000)
    # snap inwards, and cap the span so MITRE_SLACK_NM is left (Slt.c)
    outer = mitre_sum_nm(y0, math.ceil)
    span = math.floor(((y1 - y0) * 1000 * math.sqrt(2) - MITRE_SLACK_NM) / grid) * grid
    inner = min(mitre_sum_nm(y1, math.floor), outer + span)
    a0 = (outer - y0 * 1000) / 1000
    a1 = (inner - y1 * 1000) / 1000
    return [
        [end_um, y0], [a0, y0], [y0, a0], [y0, end_um],
        [y1, end_um], [y1, a1], [a1, y1], [end_um, y1],
    ]


def filler_params(width_um: int) -> dict:
    return {
        "dbu_um": 0.001,
        "shapes": [rails.boundary_rect(width_um), *rails.rail_rects(width_um)],
        "labels": rails.rail_labels(width_um / 2),
    }


def gapped_filler_params() -> dict:
    """The negative control: ``NC_RAIL`` cut full width, each piece labelled."""
    width = FILLERS[NC_FILLER]
    y0, y1 = rails.RAIL_BANDS[NC_RAIL]
    gap0, gap1 = NC_GAP_UM
    params = filler_params(width)
    params["shapes"] = [s for s in params["shapes"] if s["rect_um"] != [0, y0, width, y1]]
    params["shapes"] += [
        {"layer": list(rails.TOPMETAL1), "rect_um": [x0, y0, x1, y1]}
        for x0, x1 in ((0, gap0), (gap1, width))
    ]
    params["labels"] = [label for label in params["labels"] if label["text"] != NC_RAIL]
    params["labels"] += [
        {"layer": list(rails.TOPMETAL1_TEXT), "text": NC_RAIL, "at_um": [x, (y0 + y1) / 2]}
        for x in (gap0 / 2, (gap1 + width) / 2)
    ]
    return params


def corner_params() -> dict:
    return {
        "dbu_um": 0.001,
        "shapes": [
            {"layer": list(rails.BOUNDARY), "rect_um": [0, 0, CORNER_UM, CORNER_UM]},
            *({"layer": list(rails.TOPMETAL1), "polygon_um": corner_hull(rail)} for rail in rails.RAIL_BANDS),
        ],
        "labels": [
            {"layer": list(rails.TOPMETAL1_TEXT), "text": name, "at_um": [CORNER_UM - 1, (y0 + y1) / 2]}
            for name, (y0, y1) in rails.RAIL_BANDS.items()
        ],
    }


def cell_params() -> dict[str, dict]:
    """The ``klt draw`` request of every leaf cell, the control's filler included."""
    return {
        **{name: filler_params(width) for name, width in FILLERS.items()},
        CORNER: corner_params(),
        NC_CELL: gapped_filler_params(),
    }


def fixture_placements(width_um: int) -> list[tuple[int, int, int]]:
    """``(angle, x nm, y nm)`` of the corner, the x-face filler and the y-face filler.

    The y-face filler is the straight cell turned 270 degrees, so its die edge
    is at x = 0 like the corner's. It is a rotation, never a mirror.
    """
    return [(0, 0, 0), (0, CORNER_UM * 1000, 0), (270, 0, (CORNER_UM + width_um) * 1000)]


def fixture_cells(top: str) -> tuple[str, str, str]:
    """The corner, x-face and y-face cells of one fixture."""
    if top == NC_TOP:
        return CORNER, NC_CELL, NC_FILLER
    return CORNER, FIXTURES[top], FIXTURES[top]


def layout_path(out: Path, name: str) -> Path:
    if name in FIXTURES or name == NC_TOP:
        return out / "fixtures" / f"{name}.gds"
    return out / "cells" / f"{name}.gds"


def reference_path(out: Path, name: str) -> Path:
    return out / "reference" / f"{name}.spice"


def reference_netlist(name: str) -> str:
    """The healthy reference: four ports, no devices, whatever the layout holds."""
    return (
        f"* Four-rail reference for {name}: no devices, one port per rail.\n"
        f".SUBCKT {name} VDD VSS VDDIO VSSIO\n.ENDS {name}\n"
    )


def draw(klt: Sequence[str], cell: str, params: dict, target: Path) -> None:
    """Write one cell with ``klt draw``; raise ``RuntimeError`` if it does not."""
    with tempfile.TemporaryDirectory() as scratch:
        request = Path(scratch) / "params.json"
        request.write_text(json.dumps(params))
        done = subprocess.run(
            [*klt, "draw", "--params", str(request), "--cell-name", cell,
             "-o", str(target.resolve()), "--format", "json"],
            capture_output=True, text=True, check=False,
        )
    if done.returncode != 0:
        raise RuntimeError(f"klt draw failed for {cell}: {done.stderr.strip()[-800:]}")


def generate(klt: Sequence[str], out: Path) -> dict[str, Path]:
    """Write every cell, fixture and reference under ``out``; return name -> stream."""
    toolchain_pin.ensure_capabilities(klt)
    for part in ("cells", "fixtures", "reference"):
        (out / part).mkdir(parents=True, exist_ok=True)
    written = {}
    for name, params in cell_params().items():
        written[name] = layout_path(out, name)
        draw(klt, name, params, written[name])
    for top in (*FIXTURES, NC_TOP):
        cells = fixture_cells(top)
        placements = fixture_placements(FILLERS[NC_FILLER if top == NC_TOP else FIXTURES[top]])
        written[top] = layout_path(out, top)
        gds_compose.compose(
            top, [(written[cell], *where) for cell, where in zip(cells, placements)], written[top]
        )
    for name in (*FILLERS, CORNER, *FIXTURES, NC_TOP):
        reference_path(out, name).write_text(reference_netlist(name))
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the filler and corner cells and their fixtures.")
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
