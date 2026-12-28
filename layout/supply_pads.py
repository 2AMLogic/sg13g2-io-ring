#!/usr/bin/env python3
"""Generate the four supply pad cells: io_pad_vdd, io_pad_vss, io_pad_vddio, io_pad_vssio.

Each cell is 80 x 250 µm and holds **no devices and no pad-protection diodes**
(spec/io-ring.md §1; ESD.1 does not apply): a bond pad, the four rails
(:mod:`rails`) and one path from the pad plate to the rail the cell is named
for. That path is a 30 µm ``TopMetal2`` strap, which crosses the other rails
with no via, and a ``TopVia2`` array onto its own ``TopMetal1`` rail. The four
cells differ only in the strap's length and the via array's position.

Exploratory: the CELL rows it draws are proposed, and nothing here is signoff.

Usage::

    python3 layout/supply_pads.py [-o DIR] [--klt "uvx --from <klt_install> klt"]

Exit status: 0 when all four streams were written, 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

import rails
import toolchain_pin

DEFAULT_OUT = Path(__file__).resolve().parent / "supply_pads" / "cells"

#: Cell name -> the rail its pad plate is strapped to.
CELLS = {
    "io_pad_vdd": "VDD",
    "io_pad_vss": "VSS",
    "io_pad_vddio": "VDDIO",
    "io_pad_vssio": "VSSIO",
}

PASSIV = (9, 0)
DFPAD = (41, 0)
TOPVIA2 = (133, 0)
TOPMETAL2 = (134, 0)
TOPMETAL2_TEXT = (134, 25)

CELL_WIDTH_UM = 80  # CELL.1
PAD_CENTRE_UM = (40.0, 47.5)  # middle of the CELL.8 pad zone, y = 0 to 95
OPENING_UM = 60.0  # CELL.4
PLATE_UM = 66.0  # CELL.4
#: Slt.c: 30 µm is the widest metal that needs no slit (CELL.7).
STRAP_WIDTH_UM = 30.0
VIA_UM = 0.9  # TV2.a
VIA_PITCH_UM = 2.0  # TV2.b needs >= 1.96
#: Least distance from a via to the edge of the strap-over-rail overlap
#: (TV2.c and TV2.d need 0.5).
VIA_MARGIN_UM = 1.0


def _nm(um: float) -> int:
    return round(um * 1000)


def _square(layer: tuple[int, int], side_um: float) -> dict:
    cx, cy = PAD_CENTRE_UM
    half = side_um / 2
    return {"layer": list(layer), "rect_um": [cx - half, cy - half, cx + half, cy + half]}


def strap_rect(rail: str) -> list[float]:
    """The ``TopMetal2`` strap: from the plate's core edge to the rail's far edge."""
    cx, cy = PAD_CENTRE_UM
    half = STRAP_WIDTH_UM / 2
    return [cx - half, cy + PLATE_UM / 2, cx + half, rails.RAIL_BANDS[rail][1]]


def via_array(rail: str) -> dict:
    """The ``TopVia2`` array where the strap overlaps ``rail``, centred in it."""
    x0, x1 = strap_rect(rail)[0], strap_rect(rail)[2]
    y0, y1 = rails.RAIL_BANDS[rail]
    origin, count = [], []
    for low, high in ((x0, x1), (y0, y1)):
        span = _nm(high - low)
        n = (span - 2 * _nm(VIA_MARGIN_UM) - _nm(VIA_UM)) // _nm(VIA_PITCH_UM) + 1
        used = (n - 1) * _nm(VIA_PITCH_UM) + _nm(VIA_UM)
        # snap the origin to the 5 nm grid
        offset = (span - used) // 2 // 5 * 5
        origin.append((_nm(low) + offset) / 1000)
        count.append(n)
    x, y = origin
    return {
        "layer": list(TOPVIA2),
        "rect_um": [x, y, (_nm(x) + _nm(VIA_UM)) / 1000, (_nm(y) + _nm(VIA_UM)) / 1000],
        "array": {"pitch_um": [VIA_PITCH_UM, VIA_PITCH_UM], "count": count},
    }


def draw_params(rail: str, extra_shapes: Sequence[dict] = ()) -> dict:
    """The ``klt draw`` request for the pad strapped to ``rail``.

    ``extra_shapes`` exists for the checker's negative variants only.
    """
    shapes = [
        rails.boundary_rect(CELL_WIDTH_UM),
        *rails.rail_rects(CELL_WIDTH_UM),
        _square(TOPMETAL2, PLATE_UM),
        _square(DFPAD, PLATE_UM),
        _square(PASSIV, OPENING_UM),
        {"layer": list(TOPMETAL2), "rect_um": strap_rect(rail)},
        via_array(rail),
        *extra_shapes,
    ]
    labels = [
        *rails.rail_labels(5.0),
        {"layer": list(TOPMETAL2_TEXT), "text": "PAD", "at_um": list(PAD_CENTRE_UM)},
    ]
    return {"dbu_um": 0.001, "shapes": shapes, "labels": labels}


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
    """Write all four cells under ``out``; return cell name -> path."""
    toolchain_pin.ensure_capabilities(klt)
    out.mkdir(parents=True, exist_ok=True)
    written = {}
    for cell, rail in CELLS.items():
        written[cell] = out / f"{cell}.gds"
        draw(klt, cell, draw_params(rail), written[cell])
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the four supply pad cells as GDSII.")
    parser.add_argument("-o", "--output", type=Path, default=DEFAULT_OUT, help="output directory")
    parser.add_argument("--klt", default="klt", help="command that runs klt (default: klt)")
    args = parser.parse_args(argv)
    try:
        written = generate(shlex.split(args.klt), args.output)
    except (toolchain_pin.PinError, RuntimeError, OSError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    for path in written.values():
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
