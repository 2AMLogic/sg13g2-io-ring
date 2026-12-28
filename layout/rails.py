"""The rail bus every ring cell shares: spec/io-ring.md rows CELL.2 and CELL.7-CELL.11.

This is the one definition of the abutment contract. A cell generator imports
it and draws :func:`rail_rects` and :func:`rail_labels` for its own width, so
supply pads, fillers and any later cell cannot disagree about a band. All rows
it transcribes are *proposed*, not ratified. Dimensions are in µm, in the cell
frame: y = 0 at the die edge, increasing toward the core.
"""

from __future__ import annotations

#: Cell height (CELL.2 target) and the manufacturing grid (CELL.11).
CELL_HEIGHT_UM = 250
GRID_UM = 0.005

#: (GDS layer, datatype): rail metal and its text purpose, and the cell outline.
TOPMETAL1 = (126, 0)
TOPMETAL1_TEXT = (126, 25)
BOUNDARY = (189, 4)

#: CELL.8 bands, die edge first: name -> (y0, y1). CELL.7 widths follow.
RAIL_BANDS: dict[str, tuple[int, int]] = {
    "VSSIO": (150, 180),
    "VDDIO": (185, 215),
    "VSS": (220, 230),
    "VDD": (235, 245),
}


def boundary_rect(width_um: float) -> dict:
    """The cell outline, as a ``klt draw`` shape."""
    return {"layer": list(BOUNDARY), "rect_um": [0, 0, width_um, CELL_HEIGHT_UM]}


def rail_rects(width_um: float) -> list[dict]:
    """The four rails from x = 0 to the cell width (CELL.9), as ``klt draw`` shapes."""
    return [
        {"layer": list(TOPMETAL1), "rect_um": [0, y0, width_um, y1]}
        for y0, y1 in RAIL_BANDS.values()
    ]


def rail_labels(x_um: float) -> list[dict]:
    """One name label per rail, at ``x_um`` on the band's centre line."""
    return [
        {"layer": list(TOPMETAL1_TEXT), "text": name, "at_um": [x_um, (y0 + y1) / 2]}
        for name, (y0, y1) in RAIL_BANDS.items()
    ]
