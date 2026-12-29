#!/usr/bin/env python3
"""Generate the two analog pad cells, ``io_ana`` and ``io_ana_lc``, and their LVS references.

Device sizes and connectivity are read from ``design/<cell>.spice``; nothing
here restates them. The frame of each cell (80 x 250 µm, spec/io-ring.md):

- the bond pad and the four rails of the supply pads (:mod:`supply_pads`,
  :mod:`rails`);
- a 30 µm ``TopMetal2`` strap from the pad plate over the circuit zone;
- the lower primary diodes (``dantenna``, return ``VSSIO``), then above them
  the upper primary diodes (``dpantenna``, return ``VDDIO``). Each finger sits
  in its own tie ring and is reached from above through a full via stack;
- above those the series ``rppd`` and the two secondary diodes;
- ``A`` leaves on ``Metal2`` to the core edge (CELL.13);
- the ``VSSIO`` return is a ``TopMetal1`` plate on the left that runs into its
  rail; the ``VDDIO`` return is a ``TopMetal1`` plate on the right, carried to
  its rail by a ``TopMetal2`` strap. ``VDD`` and ``VSS`` only pass through.

Diode and ring proportions follow the PDK's own ``sg13g2_DCNDiode``,
``sg13g2_DCPDiode`` and ``sg13g2_SecondaryProtection``. The PDK's outer guard
rings are **not** drawn.

Exploratory: the CELL rows are proposed and nothing here is signoff.

Usage::

    python3 layout/analog_pads.py [-o DIR] [--klt "uvx --from <klt_install> klt"]

``DIR`` receives ``cells/<cell>.gds`` and ``reference/<cell>.spice``.
Exit status: 0 when everything was written, 1 otherwise.
"""

from __future__ import annotations

import argparse
import re
import shlex
import sys
from collections.abc import Sequence
from pathlib import Path

import rails
import supply_pads
import toolchain_pin

LAYOUT_DIR = Path(__file__).resolve().parent
DESIGN_DIR = LAYOUT_DIR.parent / "design"
DEFAULT_OUT = LAYOUT_DIR / "analog_pads"
CELLS = ("io_ana", "io_ana_lc")

ACTIV, GATPOLY, CONT = (1, 0), (5, 0), (6, 0)
PSD, SALBLOCK, NWELL, EXTBLOCK = (14, 0), (28, 0), (31, 0), (111, 0)
POLYRES, RECOG_DIODE = (128, 0), (99, 31)
METAL1, METAL2, METAL3 = (8, 0), (10, 0), (30, 0)
METAL4, METAL5, TOPMETAL1 = (50, 0), (67, 0), rails.TOPMETAL1
VIA1, VIA2, VIA3, VIA4 = (19, 0), (29, 0), (49, 0), (66, 0)
TOPVIA1, TOPVIA2, TOPMETAL2 = (125, 0), supply_pads.TOPVIA2, supply_pads.TOPMETAL2
METAL2_TEXT = (10, 25)

#: cut layer -> (side, pitch, least distance from a cut to the drawn region's edge), nm.
CUTS = {
    CONT: (160, 360, 70),
    VIA1: (190, 480, 60),
    VIA2: (190, 480, 60),
    VIA3: (190, 480, 60),
    VIA4: (190, 480, 60),
    TOPVIA1: (420, 1000, 420),
    TOPVIA2: (900, 2000, 500),
}
#: Cut layers drawn on one lattice per layer.
LATTICE = (VIA1, VIA2, VIA3, VIA4)
#: Contact pitch in an array narrower than four cuts (Cnt.b rather than Cnt.b1).
CONT_PITCH_NARROW = 340

CENTRE_X = 40.0
#: Primary diode block, after sg13g2_DCNDiode / DCPDiode (µm).
RING_W = 1.26  # tie ring bar
RING_GAP_X = 1.38  # finger end to ring
RING_GAP_Y = 0.99  # finger side to ring
RAIL_BAR = 4.0  # outer ring bars on Metal2..Metal4, widened away from the fingers
LOWER_Y, UPPER_Y = 97.0, 114.0  # bottom of each primary block
#: Side return plates (x0, x1): VSSIO left, VDDIO right.
LEFT_X, RIGHT_X = (4.0, 19.0), (61.0, 76.0)
RETURN_PLATES = {
    "dantenna": (LEFT_X[0], 96.0, LEFT_X[1], 146.0),
    "dpantenna": (RIGHT_X[0], 109.0, RIGHT_X[1], 146.0),
}
CONNECT_IN = 2.0  # how far a ring bus reaches into its side plate
STRAP_TOP = 137.0  # end of the PAD strap
A_WIDTH = 2.0
A_BAR_Y = (139.2, 140.2)
RES_X = (39.5, 40.5)
RES_Y0 = 136.8
RES_HEAD = 0.43

PRIMARY = {"dantenna": "vssio", "dpantenna": "vddio"}


def _nm(um: float) -> int:
    return round(um * 1000)


def _um(nm: int) -> float:
    return nm / 1000


# --- the design netlist ---------------------------------------------------


def _number(text: str, params: dict[str, float]) -> float:
    """A SPICE length in µm: ``1.26u``, ``{wpri}``."""
    if text.startswith("{") and text.endswith("}"):
        return params[text[1:-1].lower()]
    match = re.fullmatch(r"([0-9.]+)u", text)
    if not match:
        raise ValueError(f"not a length in micrometres: {text!r}")
    return float(match.group(1))


def read_design(cell: str, path: Path | None = None) -> dict:
    """``{"pins": [...], "devices": [{name, nodes, model, w, l}]}`` of a design netlist."""
    path = path or DESIGN_DIR / f"{cell}.spice"
    lines: list[str] = []
    for raw in path.read_text().splitlines():
        if raw.startswith("+"):
            lines[-1] += " " + raw[1:].strip()
        elif raw.strip() and not raw.startswith("*"):
            lines.append(raw.strip())
    params: dict[str, float] = {}
    pins: list[str] = []
    devices = []
    for line in lines:
        words = line.split()
        assigned = dict(word.lower().split("=", 1) for word in words if "=" in word)
        plain = [word for word in words if "=" not in word]
        if plain[0].lower() == ".subckt":
            if plain[1].lower() != cell:
                raise ValueError(f"{path}: subcircuit is {plain[1]}, not {cell}")
            pins = [name.upper() for name in plain[2:]]
            params = {key: _number(value, {}) for key, value in assigned.items()}
        elif plain[0].upper().startswith("X"):
            if assigned.keys() != {"w", "l"}:
                raise ValueError(f"{path}: {plain[0]} requires exactly w and l; "
                                 f"got instance parameters {sorted(assigned)}")
            devices.append({
                "name": plain[0][1:],
                "nodes": [name.upper() for name in plain[1:-1]],
                "model": plain[-1],
                "w": _number(assigned["w"], params),
                "l": _number(assigned["l"], params),
            })
        elif plain[0].lower() != ".ends":
            raise ValueError(f"{path}: unexpected line {line!r}")
    return {"pins": pins, "devices": devices}


def placed_devices(design: dict) -> dict:
    """The design's devices by the place this floorplan gives each.

    Refuses a netlist whose connectivity it cannot draw, so a changed schematic
    cannot silently yield the old layout.
    """
    found: dict = {"primary_dantenna": [], "primary_dpantenna": []}
    shapes = {
        ("dantenna", ("VSSIO", "PAD")): "primary_dantenna",
        ("dpantenna", ("PAD", "VDDIO")): "primary_dpantenna",
        ("dantenna", ("VSSIO", "A")): "secondary_dantenna",
        ("dpantenna", ("A", "VDDIO")): "secondary_dpantenna",
        ("rppd", ("PAD", "A", "VSSIO")): "resistor",
    }
    for device in design["devices"]:
        place = shapes.get((device["model"], tuple(device["nodes"])))
        if place is None:
            raise ValueError(f"no place in the floorplan for {device}")
        if place.startswith("primary"):
            found[place].append(device)
        elif place in found:
            raise ValueError(f"two devices for {place}")
        else:
            found[place] = device
    for place in ("primary_dantenna", "primary_dpantenna"):
        sizes = {(d["w"], d["l"]) for d in found[place]}
        if len(found[place]) not in (1, 2) or len(sizes) != 1:
            raise ValueError(f"{place}: one or two equal fingers are drawn, got {found[place]}")
    missing = {"secondary_dantenna", "secondary_dpantenna", "resistor"} - set(found)
    if missing:
        raise ValueError(f"the design lacks {sorted(missing)}")
    return found


def reference_netlist(cell: str, design: dict) -> str:
    """The plain-element LVS reference: one element per design device, same sizes.

    A diode carries its drawn area and perimeter (``A = w l``, ``P = 2 (w + l)``);
    the resistor its drawn width and length.
    """
    out = [
        f"* {cell}: LVS reference derived from design/{cell}.spice by layout/analog_pads.py.",
        "* Plain elements, one per design device. VDD and VSS connect to nothing here.",
        f".subckt {cell} {' '.join(design['pins'])}",
    ]
    for device in design["devices"]:
        nodes, w, l = device["nodes"], device["w"], device["l"]
        if device["model"] == "rppd":
            ohms = 70.0 / w + 260.0 * l / (w + 0.006)  # the rppd symbol's own value
            out.append(f"R{device['name']} {' '.join(nodes)} {ohms:.6g} rppd W={w:g}U L={l:g}U")
        else:
            anode, cathode = nodes
            out.append(
                f"D{device['name']} {anode} {cathode} {device['model']} "
                f"A={w * l:.6g}P P={2 * (w + l):g}U"
            )
    out.append(".ends")
    return "\n".join(out) + "\n"


# --- drawing --------------------------------------------------------------


class Canvas:
    """``klt draw`` shapes, in µm, on the 5 nm grid."""

    def __init__(self) -> None:
        self.shapes: list[dict] = []

    def rect(self, layer: tuple[int, int], x0: float, y0: float, x1: float, y1: float) -> None:
        values = [_nm(v) for v in (x0, y0, x1, y1)]
        if any(v % 5 for v in values) or values[0] >= values[2] or values[1] >= values[3]:
            raise ValueError(f"bad rectangle on {layer}: {(x0, y0, x1, y1)}")
        self.shapes.append({"layer": list(layer), "rect_um": [_um(v) for v in values]})

    def cut(self, layer: tuple[int, int], x0: float, y0: float, x1: float, y1: float) -> int:
        """Fill a region with the largest centred array of cuts; return the count."""
        side, pitch, margin = CUTS[layer]
        region = [(_nm(x0), _nm(x1)), (_nm(y0), _nm(y1))]

        def fit(p: int) -> list[int]:
            return [(high - low - 2 * margin - side) // p + 1 for low, high in region]

        count = fit(pitch)
        if layer == CONT and min(count) < 4:
            pitch = CONT_PITCH_NARROW
            count = fit(pitch)
        if min(count) < 1:
            raise ValueError(f"no room for a {layer} cut in {(x0, y0, x1, y1)}")
        origin = [
            low + (high - low - (n - 1) * pitch - side) // 2 // 5 * 5
            for (low, high), n in zip(region, count)
        ]
        if layer in LATTICE:
            # Regions of one metal overlap. Their cuts stay legal only if they
            # sit on one lattice, so that shared cuts coincide. A region too
            # narrow to hold a lattice point for certain is centred instead.
            for axis, (low, high) in enumerate(region):
                first = -(-(low + margin) // pitch) * pitch
                if high - low - 2 * margin - side >= pitch:
                    origin[axis] = first
                    count[axis] = (high - margin - side - first) // pitch + 1
        x, y = origin
        self.shapes.append({
            "layer": list(layer),
            "rect_um": [_um(x), _um(y), _um(x + side), _um(y + side)],
            "array": {"pitch_um": [_um(pitch), _um(pitch)], "count": count},
        })
        return count[0] * count[1]

    def stack(self, metals: Sequence[tuple[int, int]], x0: float, y0: float, x1: float, y1: float) -> None:
        """The same rectangle on each metal, with the cuts between neighbours."""
        for metal in metals:
            self.rect(metal, x0, y0, x1, y1)
        for low, high in zip(metals, metals[1:]):
            self.cut(VIA_BETWEEN[(low, high)], x0, y0, x1, y1)


VIA_BETWEEN = {
    (METAL1, METAL2): VIA1, (METAL2, METAL3): VIA2, (METAL3, METAL4): VIA3,
    (METAL4, METAL5): VIA4, (METAL5, TOPMETAL1): TOPVIA1,
}


def block_geometry(devices: list[dict], y0: float) -> dict:
    """Ring bars and finger boxes of one primary diode block, bottom at ``y0``."""
    w, length = devices[0]["w"], devices[0]["l"]
    x0 = round(CENTRE_X - length / 2 - RING_GAP_X - RING_W, 3)
    x1 = round(x0 + length + 2 * (RING_GAP_X + RING_W), 3)
    pitch = round(w + 2 * RING_GAP_Y + RING_W, 3)
    bars, fingers = [], []
    for index in range(len(devices) + 1):
        low = round(y0 + index * pitch, 3)
        bars.append([x0, low, x1, round(low + RING_W, 3)])
    for index in range(len(devices)):
        low = round(bars[index][3] + RING_GAP_Y, 3)
        fingers.append([round(x0 + RING_W + RING_GAP_X, 3), low,
                        round(x1 - RING_W - RING_GAP_X, 3), round(low + w, 3)])
    sides = [[x0, y0, round(x0 + RING_W, 3), bars[-1][3]], [round(x1 - RING_W, 3), y0, x1, bars[-1][3]]]
    bus_bars = [bar.copy() for bar in bars]
    bus_bars[0][1] = round(bars[0][3] - RAIL_BAR, 3)
    bus_bars[-1][3] = round(bars[-1][1] + RAIL_BAR, 3)
    return {"x0": x0, "x1": x1, "y0": y0, "y1": bars[-1][3], "bars": bars, "sides": sides,
            "fingers": fingers, "bus_bars": bus_bars}


def return_bus(kind: str, side: Sequence[float], y0: float, y1: float) -> list[float]:
    """Horizontal connector from the ring side to just inside its return plate."""
    if kind == "dantenna":
        return [LEFT_X[1] - CONNECT_IN, y0, side[2], y1]
    return [side[0], y0, RIGHT_X[0] + CONNECT_IN, y1]


def _grow(box: Sequence[float], by: float) -> list[float]:
    return [round(box[0] - by, 3), round(box[1] - by, 3), round(box[2] + by, 3), round(box[3] + by, 3)]


def draw_primary(canvas: Canvas, kind: str, geometry: dict) -> None:
    """One diode block: fingers on ``PAD``, ring and bus on the diode's rail."""
    bars, sides = geometry["bars"], geometry["sides"]
    # the ring, with the side bars' contacts kept between the cross bars
    inner = [[s[0], bars[i][3], s[2], bars[i + 1][1]] for s in sides for i in range(len(bars) - 1)]
    for box in [*bars, *sides]:
        canvas.rect(ACTIV, *box)
        canvas.rect(METAL1, *box)
        if kind == "dantenna":  # p+ substrate tie ring
            canvas.rect(PSD, *_grow(box, 0.42))
    for box in [*bars, *inner]:
        canvas.cut(CONT, *box)
    if kind == "dpantenna":
        canvas.rect(NWELL, *_grow([geometry["x0"], geometry["y0"], geometry["x1"], geometry["y1"]], 0.62))

    for finger in geometry["fingers"]:
        canvas.rect(ACTIV, *finger)
        canvas.rect(RECOG_DIODE, *_grow(finger, 0.02))
        if kind == "dpantenna":
            canvas.rect(PSD, *_grow(finger, 0.42))
        canvas.cut(CONT, *finger)
        canvas.stack([METAL1, METAL2, METAL3, METAL4, METAL5], *finger)
        x0, y0, x1, y1 = finger
        middle = (y0 + y1) / 2
        land = [x0, round(middle - 1.25, 3), x1, round(middle + 1.25, 3)]
        canvas.rect(METAL5, *land)  # wider than the finger: a second TopVia1 row
        canvas.rect(TOPMETAL1, *land)
        canvas.cut(TOPVIA1, *land)
        canvas.cut(TOPVIA2, *land)

    # ring -> Metal2..Metal4 bus, out to the side plate
    bus = geometry["bus_bars"]
    for box, bar in zip(bus, bars):
        canvas.cut(VIA1, *bar)
        canvas.stack([METAL2, METAL3, METAL4], *box)
    y0, y1 = bus[0][1], bus[-1][3]
    connect = return_bus(kind, sides[0 if kind == "dantenna" else 1], y0, y1)
    canvas.stack([METAL2, METAL3, METAL4], *connect)
    for side in sides:
        for i in range(len(bars) - 1):
            canvas.cut(VIA1, side[0], bars[i][3], side[2], bars[i + 1][1])
            canvas.stack([METAL2, METAL3, METAL4], side[0], bars[i][3], side[2], bars[i + 1][1])


def draw_side_plates(canvas: Canvas) -> None:
    """The two returns, from their side of the cell into the named rail."""
    vssio_y1 = rails.RAIL_BANDS["VSSIO"][1]
    left = RETURN_PLATES["dantenna"]
    canvas.stack([METAL4, METAL5, TOPMETAL1], *left)
    canvas.rect(TOPMETAL1, left[0], left[1], left[2], vssio_y1)  # runs into the rail

    right = RETURN_PLATES["dpantenna"]
    canvas.stack([METAL4, METAL5, TOPMETAL1], *right)
    vddio = rails.RAIL_BANDS["VDDIO"]
    canvas.rect(TOPMETAL2, RIGHT_X[0], right[1], RIGHT_X[1], vddio[1])
    canvas.cut(TOPVIA2, *right)
    canvas.cut(TOPVIA2, RIGHT_X[0], vddio[0], RIGHT_X[1], vddio[1])


def secondary_geometry(devices: dict) -> dict:
    """The secondary diodes, after sg13g2_SecondaryProtection."""
    lower, upper = devices["secondary_dantenna"], devices["secondary_dpantenna"]
    # dantenna: a vertical finger left of the resistor, in a p+ ring
    w, length = lower["w"], lower["l"]
    x, y = 28.0, 137.5
    lower_ring = [x, y, round(x + w + 1.64, 3), round(y + length + 1.64, 3)]
    lower_finger = [round(x + 0.82, 3), round(y + 0.82, 3), round(x + 0.82 + w, 3), round(y + 0.82 + length, 3)]
    # dpantenna: a horizontal finger right of the resistor, in an n+ ring in NWell
    w, length = upper["w"], upper["l"]
    x, y = 47.0, 138.6
    upper_ring = [x, y, round(x + length + 1.64, 3), round(y + w + 1.64, 3)]
    upper_finger = [round(x + 0.82, 3), round(y + 0.82, 3), round(x + 0.82 + length, 3), round(y + 0.82 + w, 3)]
    return {"dantenna": {"ring": lower_ring, "finger": lower_finger},
            "dpantenna": {"ring": upper_ring, "finger": upper_finger}}


def _frame(box: Sequence[float], width: float) -> dict[str, list[float]]:
    x0, y0, x1, y1 = box
    return {
        "bottom": [x0, y0, x1, round(y0 + width, 3)],
        "top": [x0, round(y1 - width, 3), x1, y1],
        "left": [x0, round(y0 + width, 3), round(x0 + width, 3), round(y1 - width, 3)],
        "right": [round(x1 - width, 3), round(y0 + width, 3), x1, round(y1 - width, 3)],
    }


def draw_secondary(canvas: Canvas, geometry: dict) -> None:
    ring_width = 0.34
    for kind, boxes in geometry.items():
        frame = _frame(boxes["ring"], ring_width)
        for side, box in frame.items():
            canvas.rect(ACTIV, *box)
            canvas.rect(METAL1, *box)
            inset = 0.03 if side in ("left", "right") else 0.0  # Cnt.b at the corners
            canvas.cut(CONT, box[0], round(box[1] + inset, 3), box[2], round(box[3] - inset, 3))
            if kind == "dantenna":
                canvas.rect(PSD, *_grow(box, 0.18))
        finger = boxes["finger"]
        canvas.rect(ACTIV, *finger)
        canvas.rect(RECOG_DIODE, *_grow(finger, 0.02))
        canvas.cut(CONT, *finger)
        canvas.rect(METAL1, *finger)
        # the rail leaves from the ring side away from the resistor
        outer = frame["left" if kind == "dantenna" else "right"]
        canvas.cut(VIA1, *outer)
        canvas.stack([METAL2, METAL3], *outer)
        if kind == "dpantenna":
            canvas.rect(NWELL, *_grow(boxes["ring"], 0.62))
            canvas.rect(PSD, *_grow(finger, 0.18))
        bus = return_bus(kind, outer, outer[1], outer[3])
        canvas.stack([METAL3, METAL4], *bus)


def draw_resistor_and_a(canvas: Canvas, resistor: dict, secondary: dict) -> None:
    """The series ``rppd`` (PAD below, A above) and the ``A`` wiring on ``Metal2``."""
    x0 = round(CENTRE_X - resistor["w"] / 2, 3)
    x1 = round(x0 + resistor["w"], 3)
    y0 = RES_Y0
    y1 = round(y0 + resistor["l"], 3)
    low_end, high_end = round(y0 - RES_HEAD, 3), round(y1 + RES_HEAD, 3)
    canvas.rect(POLYRES, x0, y0, x1, y1)
    canvas.rect(SALBLOCK, round(x0 - 0.2, 3), y0, round(x1 + 0.2, 3), y1)
    for layer in (PSD, EXTBLOCK):
        canvas.rect(layer, round(x0 - 0.18, 3), round(low_end - 0.18, 3),
                    round(x1 + 0.18, 3), round(high_end + 0.18, 3))
    canvas.rect(GATPOLY, x0, low_end, x1, y0)
    canvas.rect(GATPOLY, x0, y1, x1, high_end)
    canvas.cut(CONT, x0, low_end, x1, round(low_end + 0.3, 3))
    canvas.cut(CONT, x0, round(high_end - 0.3, 3), x1, high_end)

    # PAD: from the lower head down to a via stack under the strap
    canvas.rect(METAL1, x0, 135.0, x1, round(low_end + 0.3, 3))
    pad_land = [38.5, 133.0, 41.5, 136.0]
    canvas.stack([METAL1, METAL2, METAL3, METAL4, METAL5, TOPMETAL1], *pad_land)
    canvas.cut(TOPVIA2, *pad_land)

    # A: upper head -> Metal2 bar to both secondary diodes -> core edge
    if A_BAR_Y[0] < high_end - 0.3:
        raise ValueError("the resistor reaches into the A bar")
    canvas.rect(METAL1, x0, round(high_end - 0.3, 3), x1, A_BAR_Y[1])
    canvas.cut(VIA1, x0, A_BAR_Y[0], x1, A_BAR_Y[1])
    lower = secondary["dantenna"]["finger"]
    upper = secondary["dpantenna"]["finger"]
    canvas.rect(METAL2, lower[0], A_BAR_Y[0], upper[2], A_BAR_Y[1])
    canvas.rect(METAL2, *lower)
    canvas.cut(VIA1, *lower)
    canvas.rect(METAL2, *upper)
    canvas.cut(VIA1, *upper)
    canvas.rect(METAL2, CENTRE_X - A_WIDTH / 2, A_BAR_Y[0], CENTRE_X + A_WIDTH / 2, rails.CELL_HEIGHT_UM)


def build(design: dict) -> tuple[Canvas, dict]:
    """Every shape of one cell but its labels, and where the diodes and ties are."""
    devices = placed_devices(design)
    canvas = Canvas()
    canvas.shapes += [
        rails.boundary_rect(supply_pads.CELL_WIDTH_UM),
        *rails.rail_rects(supply_pads.CELL_WIDTH_UM),
        supply_pads._square(TOPMETAL2, supply_pads.PLATE_UM),
        supply_pads._square(supply_pads.DFPAD, supply_pads.PLATE_UM),
        supply_pads._square(supply_pads.PASSIV, supply_pads.OPENING_UM),
    ]
    half = supply_pads.STRAP_WIDTH_UM / 2
    plate_top = supply_pads.PAD_CENTRE_UM[1] + supply_pads.PLATE_UM / 2
    canvas.rect(TOPMETAL2, CENTRE_X - half, plate_top, CENTRE_X + half, STRAP_TOP)

    lower = block_geometry(devices["primary_dantenna"], LOWER_Y)
    upper = block_geometry(devices["primary_dpantenna"], UPPER_Y)
    draw_primary(canvas, "dantenna", lower)
    draw_primary(canvas, "dpantenna", upper)
    draw_side_plates(canvas)
    secondary = secondary_geometry(devices)
    draw_secondary(canvas, secondary)
    draw_resistor_and_a(canvas, devices["resistor"], secondary)

    # LU.3: each diode finger and the tie Activ around it
    ties = []
    for name, block in (("primary dantenna", lower), ("primary dpantenna", upper)):
        ties += [{"diode": name, "finger_um": f, "ties_um": [*block["bars"], *block["sides"]]}
                 for f in block["fingers"]]
    for kind, boxes in secondary.items():
        ties.append({"diode": f"secondary {kind}", "finger_um": boxes["finger"],
                     "ties_um": list(_frame(boxes["ring"], 0.34).values())})
    return canvas, {"ties": ties}


def draw_params(cell: str, design: dict | None = None, extra_shapes: Sequence[dict] = (),
                extra_labels: Sequence[dict] = ()) -> dict:
    """The ``klt draw`` request for one cell.

    ``extra_shapes`` and ``extra_labels`` exist for the checker's negative variants.
    """
    canvas, _ = build(design or read_design(cell))
    labels = [
        *rails.rail_labels(2.0),
        {"layer": list(supply_pads.TOPMETAL2_TEXT), "text": "PAD", "at_um": list(supply_pads.PAD_CENTRE_UM)},
        {"layer": list(METAL2_TEXT), "text": "A", "at_um": [CENTRE_X, rails.CELL_HEIGHT_UM - 2.0]},
        *extra_labels,
    ]
    return {"dbu_um": 0.001, "shapes": [*canvas.shapes, *extra_shapes], "labels": labels}


def generate(klt: Sequence[str], out: Path) -> dict[str, tuple[Path, Path]]:
    """Write both cells and references under ``out``; cell -> (stream, netlist)."""
    toolchain_pin.ensure_capabilities(klt)
    written = {}
    for cell in CELLS:
        stream = out / "cells" / f"{cell}.gds"
        netlist = out / "reference" / f"{cell}.spice"
        stream.parent.mkdir(parents=True, exist_ok=True)
        netlist.parent.mkdir(parents=True, exist_ok=True)
        design = read_design(cell)
        supply_pads.draw(klt, cell, draw_params(cell, design), stream)
        netlist.write_text(reference_netlist(cell, design))
        written[cell] = (stream, netlist)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the two analog pad cells and their LVS references.")
    parser.add_argument("-o", "--output", type=Path, default=DEFAULT_OUT, help="output directory")
    parser.add_argument("--klt", default="klt", help="command that runs klt (default: klt)")
    args = parser.parse_args(argv)
    try:
        written = generate(shlex.split(args.klt), args.output)
    except (toolchain_pin.PinError, RuntimeError, OSError, ValueError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    for stream, netlist in written.values():
        print(stream)
        print(netlist)
    return 0


if __name__ == "__main__":
    sys.exit(main())
