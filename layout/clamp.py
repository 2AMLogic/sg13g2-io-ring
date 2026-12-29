#!/usr/bin/env python3
"""Generate the VDDIO rail clamp cell, ``io_clamp_vddio``, its LVS reference and its fixture.

Device sizes and connectivity are read from ``design/io_clamp_vddio.spice``;
nothing here restates them, so a resize is a regeneration. The cell is 250 µm
high and as wide as the discharge NMOS needs, rounded up to 5 µm (CELL.14):

- the four rails of every ring cell (:mod:`rails`), no bond pad;
- under the ``VSSIO`` and ``VDDIO`` rails, the discharge NMOS as groups of at
  most :data:`GROUP_FINGERS` fingers, each between vertical ``pSD`` substrate
  ties (LU.3). The ties and the two horizontal bars close a P+ ring around
  every group (LU.2). Source strips rise into ``VSSIO``, drain strips into
  ``VDDIO``, straight through ``TopVia1``;
- below it, left to right, the driver PMOS in its n-well with a closed N+ ring,
  the timer ``rppd`` as a folded body, and the driver NMOS in its own P+ ring;
- at the die edge, the timer and feed-forward ``cap_cmim``. The timer capacitor
  is over ``MIM.g``, so it is drawn as parallel plates (:func:`plates`);
- ``VDD`` and ``VSS`` only pass through.

Internal nets: ``GCL`` on a ``Metal3`` trunk, ``NTRI`` on another.

Exploratory: the sizes are proposed (the powered benches fail with them), the
CELL rows are proposed and nothing here is signoff.

Usage::

    python3 layout/clamp.py [-o DIR] [--klt "uvx --from <klt_install> klt"]

``DIR`` receives ``cells/``, ``fixtures/`` and ``reference/``.
Exit status: 0 when everything was written, 1 otherwise.
"""

from __future__ import annotations

import argparse
import math
import re
import shlex
import sys
from collections.abc import Sequence
from pathlib import Path

import analog_pads
import gds_compose
import rails
import ring_cells
import supply_pads
import toolchain_pin

LAYOUT_DIR = Path(__file__).resolve().parent
DESIGN = LAYOUT_DIR.parent / "design" / "io_clamp_vddio.spice"
DEFAULT_OUT = LAYOUT_DIR / "clamp"
CELL = "io_clamp_vddio"
FIXTURE = f"fix_{CELL}"

ACTIV, GATPOLY, CONT = analog_pads.ACTIV, analog_pads.GATPOLY, analog_pads.CONT
PSD, SALBLOCK, NWELL = analog_pads.PSD, analog_pads.SALBLOCK, analog_pads.NWELL
EXTBLOCK, POLYRES = analog_pads.EXTBLOCK, analog_pads.POLYRES
TGO, MIM, VMIM = (44, 0), (36, 0), (129, 0)
M1, M2, M3 = analog_pads.METAL1, analog_pads.METAL2, analog_pads.METAL3
M4, M5, TM1 = analog_pads.METAL4, analog_pads.METAL5, rails.TOPMETAL1
VIA1, VIA2, VIA4 = analog_pads.VIA1, analog_pads.VIA2, analog_pads.VIA4
TOPVIA1, TOPVIA2, TM2 = analog_pads.TOPVIA1, supply_pads.TOPVIA2, supply_pads.TOPMETAL2

#: The MOS model of the design netlist -> the source/body rail it must sit on.
MOS_MODELS = ("sg13_hv_nmos", "sg13_hv_pmos")
RPPD_PS = 0.18  # leg spacing of a folded rppd, um (the model's ps default)
RPPD_KAPPA = 1.85
RPPD_DW = 0.006
SAL_ENC = 0.2  # SalBlock past the resistor body

#: MOS finger geometry along x (um): source/drain region and the metal strip on it.
SD = 1.2
STRIP = 0.9
GROUP_FINGERS = 8  # even: a group starts and ends on a source
TIE_W = 1.0  # ring bar and tie strip
TIE_GAP = 1.0  # tie to the first source/drain region
MARGIN_X = 6.5  # cell edge to the NMOS ring
#: Rows (um). The NMOS sits under the rails; everything else below VSSIO.
NMOS_Y0 = 153.0
NMOS_MAX_WF = 55.0
NMOS_STRAP = (151.2, 151.9)
NMOS_BOTTOM_BAR = 149.4
GCL_TRUNK = (86.0, 87.0)
NTRI_TRUNK = (90.0, 90.8)
TOP_TRUNK = (147.0, 148.2)
PMOS_X, PMOS_Y0 = 10.0, 92.0
RES_X, RES_Y0 = 45.0, 93.0
NDRV_X, NDRV_Y0 = 60.0, 95.0
TIMER_CAP = (6.0, 3.0)  # lower left corner of the MIM plate
CFF_CAP_X, CAP_Y0 = 100.0, 3.0
MIM_ENC = 0.6  # MIM.c, Metal5 around MIM
MIM_SPACE = 1.0  # between plates of one capacitor (MIM.b needs 0.6)
MIM_MAX_UM2 = 5625.0  # MIM.g: the largest plate one MIM device may have
VSSIO_RISER = (68.0, 74.0)
CUT_VMIM = (420, 1000, 420)  # side, pitch, margin in nm (MIM.d 0.36)


def _r(value: float) -> float:
    return round(value, 3)


# --- the design netlist ---------------------------------------------------


def _number(text: str, params: dict[str, float]) -> float:
    """A SPICE value: ``4000u``, ``80``, ``{wc}``. Lengths come out in µm."""
    if text.startswith("{") and text.endswith("}"):
        return params[text[1:-1].lower()]
    match = re.fullmatch(r"([0-9.]+)u?", text)
    if not match:
        raise ValueError(f"not a plain value: {text!r}")
    return float(match.group(1))


def read_design(path: Path = DESIGN) -> dict:
    """``{"pins": [...], "devices": [{name, nodes, model, params}]}`` at the default parameters."""
    lines: list[str] = []
    for raw in path.read_text().splitlines():
        if raw.startswith("+"):
            lines[-1] += " " + raw[1:].strip()
        elif raw.strip() and not raw.startswith("*"):
            lines.append(raw.strip())
    params: dict[str, float] = {}
    pins: list[str] = []
    devices = []
    skipping = False
    for line in lines:
        condition = re.fullmatch(r"\.if\s*\(\s*(\w+)\s*!=\s*([0-9.]+)\s*\)", line, re.IGNORECASE)
        if condition:
            skipping = params[condition.group(1).lower()] == float(condition.group(2))
            continue
        if line.lower() == ".endif":
            skipping = False
            continue
        if skipping:
            continue
        words = line.split()
        assigned = dict(word.lower().split("=", 1) for word in words if "=" in word)
        plain = [word for word in words if "=" not in word and word.lower() != "params:"]
        if plain[0].lower() == ".subckt":
            if plain[1].lower() != CELL:
                raise ValueError(f"{path}: subcircuit is {plain[1]}, not {CELL}")
            pins = [name.upper() for name in plain[2:]]
            params = {key: _number(value, {}) for key, value in assigned.items()}
        elif plain[0].upper().startswith("X"):
            devices.append({
                "name": plain[0][1:],
                "nodes": [name.upper() for name in plain[1:-1]],
                "model": plain[-1],
                "params": {key: _number(value, params) for key, value in assigned.items()},
            })
        elif plain[0].lower() != ".ends":
            raise ValueError(f"{path}: unexpected line {line!r}")
    return {"pins": pins, "devices": devices}


#: (model, nodes) -> the place the floorplan gives it, and the instance parameters it has.
PLACES = {
    ("rppd", ("VDDIO", "NTRI", "VSSIO")): ("resistor", {"w", "l", "b", "m"}),
    ("cap_cmim", ("NTRI", "VSSIO")): ("timer_cap", {"w", "l"}),
    ("cap_cmim", ("VDDIO", "GCL")): ("cff_cap", {"w", "l"}),
    ("sg13_hv_nmos", ("GCL", "NTRI", "VSSIO", "VSSIO")): ("ndrv", {"w", "l", "ng", "m"}),
    ("sg13_hv_pmos", ("GCL", "NTRI", "VDDIO", "VDDIO")): ("pdrv", {"w", "l", "ng", "m"}),
    ("sg13_hv_nmos", ("VDDIO", "GCL", "VSSIO", "VSSIO")): ("clamp", {"w", "l", "ng", "m"}),
}


def placed_devices(design: dict) -> dict:
    """The design's devices by their place; refuses what this floorplan cannot draw."""
    found: dict = {}
    for device in design["devices"]:
        key = (device["model"], tuple(device["nodes"]))
        if key not in PLACES:
            raise ValueError(f"no place in the floorplan for {device}")
        place, wanted = PLACES[key]
        if place in found:
            raise ValueError(f"two devices for {place}")
        params = device["params"]
        if set(params) != wanted or params.get("m", 1) != 1:
            raise ValueError(f"{device['name']}: expected parameters {sorted(wanted)} with m=1, got {params}")
        found[place] = device
    missing = {place for place, _ in PLACES.values()} - set(found)
    if missing:
        raise ValueError(f"the design lacks {sorted(missing)}")
    return found


def finger(device: dict) -> tuple[float, float, int]:
    """``(finger width, gate length, finger count)`` of a MOS device."""
    params = device["params"]
    count = int(params["ng"])
    width = params["w"] / count
    if count != params["ng"] or abs(width * 1000 - round(width * 1000 / 5) * 5) > 1e-6:
        raise ValueError(f"{device['name']}: {params['w']} um in {params['ng']} fingers is off the grid")
    return _r(width), params["l"], count


def rppd_length(params: dict) -> float:
    """The model's effective length of a folded body: ``(b+1) l + (2 weff/kappa + ps) b``."""
    bends = int(params["b"])
    return (bends + 1) * params["l"] + (2 / RPPD_KAPPA * (params["w"] + RPPD_DW) + RPPD_PS) * bends


def plates(params: dict) -> tuple[int, float, float]:
    """``(count, width, height)`` of the equal MIM plates that draw one capacitor.

    ``MIM.g`` limits one plate to :data:`MIM_MAX_UM2`, so a larger design
    capacitor is drawn as parallel plates of the same total area. That keeps
    ``w * l`` exactly and adds perimeter.
    """
    count = max(1, math.ceil(params["w"] * params["l"] / MIM_MAX_UM2 - 1e-9))
    height = params["l"] / count
    if abs(height * 1000 - round(height * 200) * 5) > 1e-6:
        raise ValueError(f"{params} does not split into {count} plates on the grid")
    return count, params["w"], _r(height)


def reference_netlist(design: dict, name: str = CELL) -> str:
    """The LVS reference, one ``X`` card per design device, for ``subckt-call`` LVS.

    Sizes are the design's: MOS total width and length, capacitor sides, and the
    folded resistor's model length. A capacitor over ``MIM.g`` has one card per
    drawn plate (:func:`plates`). ``VDD`` and ``VSS`` connect to nothing.
    """
    devices = placed_devices(design)
    out = [
        f"* {name}: LVS reference derived from design/{CELL}.spice by layout/clamp.py.",
        f".subckt {name} {' '.join(design['pins'])}",
    ]
    for place in ("resistor", "timer_cap", "ndrv", "pdrv", "cff_cap", "clamp"):
        device = devices[place]
        p = device["params"]
        head = f"X{device['name']} {' '.join(device['nodes'])} {device['model']}"
        if device["model"] == "rppd":
            out.append(f"{head} w={p['w']:g}u l={rppd_length(p):.6f}u b={int(p['b'])} ps={RPPD_PS:g}u")
        elif device["model"] == "cap_cmim" and plates(p)[0] > 1:
            count, width, height = plates(p)
            out += [f"X{device['name']}_{i} {' '.join(device['nodes'])} cap_cmim w={width:g}u l={height:g}u"
                    for i in range(count)]
        else:  # MOS and an unsplit cap_cmim state the design's w and l
            out.append(f"{head} w={p['w']:g}u l={p['l']:g}u")
    out.append(".ends")
    return "\n".join(out) + "\n"


# --- drawing --------------------------------------------------------------


class Canvas(analog_pads.Canvas):
    def bar(self, x0: float, y0: float, x1: float, y1: float, p_plus: bool) -> None:
        """A contacted tie bar: ``Activ`` + ``Metal1``, with ``pSD`` for a substrate tie."""
        self.rect(ACTIV, x0, y0, x1, y1)
        self.rect(M1, x0, y0, x1, y1)
        if p_plus:
            self.rect(PSD, _r(x0 - 0.2), _r(y0 - 0.2), _r(x1 + 0.2), _r(y1 + 0.2))

    def vmim(self, x0: float, y0: float, x1: float, y1: float) -> None:
        side, pitch, margin = CUT_VMIM
        region = [(round(x0 * 1000), round(x1 * 1000)), (round(y0 * 1000), round(y1 * 1000))]
        count = [(high - low - 2 * margin - side) // pitch + 1 for low, high in region]
        x, y = [(low + margin) / 1000 for low, _ in region]
        self.shapes.append({
            "layer": list(VMIM),
            "rect_um": [x, y, _r(x + side / 1000), _r(y + side / 1000)],
            "array": {"pitch_um": [pitch / 1000, pitch / 1000], "count": count},
        })

    def pad(self, low: tuple, high: tuple, x0: float, y0: float, x1: float, y1: float) -> None:
        """A via stack from metal ``low`` to metal ``high``."""
        metals = [M1, M2, M3, M4, M5, TM1]
        self.stack(metals[metals.index(low): metals.index(high) + 1], x0, y0, x1, y1)


def group_width(fingers: int, length: float) -> float:
    return _r((fingers + 1) * SD + fingers * length)


def split_groups(count: int) -> list[int]:
    """``count`` fingers as groups of an even number, at most :data:`GROUP_FINGERS` each."""
    if count % 2:
        raise ValueError(f"an odd finger count ({count}) leaves a drain at a tie")
    groups = [GROUP_FINGERS] * (count // GROUP_FINGERS)
    if count % GROUP_FINGERS:
        groups.append(count % GROUP_FINGERS)
    return groups


def nmos_geometry(device: dict) -> dict:
    """The discharge NMOS: its groups, the tie strips between them and the cell width."""
    wf, length, count = finger(device)
    if wf > NMOS_MAX_WF:
        raise ValueError(f"clamp finger width {wf} um does not fit under the VDDIO rail")
    x = MARGIN_X
    ties, groups = [], []
    for fingers in split_groups(count):
        ties.append([_r(x), _r(x + TIE_W)])
        start = _r(x + TIE_W + TIE_GAP)
        groups.append({"x0": start, "fingers": fingers})
        x = _r(start + group_width(fingers, length) + TIE_GAP)
    ties.append([_r(x), _r(x + TIE_W)])
    top_bar = _r(NMOS_Y0 + wf + 1.6)
    return {"wf": wf, "l": length, "groups": groups, "ties": ties, "x1": _r(x + TIE_W), "top_bar": top_bar}


def cell_width(design: dict) -> int:
    """The least multiple of 5 µm that holds the NMOS and the capacitors (CELL.14)."""
    devices = placed_devices(design)
    cff = devices["cff_cap"]["params"]["w"]
    need = max(nmos_geometry(devices["clamp"])["x1"] + MARGIN_X, CFF_CAP_X + cff + 6.0)
    return math.ceil(need / 5 - 1e-9) * 5


def mos_group(canvas: Canvas, x0: float, y0: float, wf: float, length: float, fingers: int,
              strap: tuple[float, float]) -> dict:
    """One island of ``fingers`` gates on a shared gate strap at ``strap``.

    Returns the centre x of each source (even) and drain (odd) region.
    """
    x1 = _r(x0 + group_width(fingers, length))
    y1 = _r(y0 + wf)
    canvas.rect(ACTIV, x0, y0, x1, y1)
    regions = [_r(x0 + i * (SD + length) + SD / 2) for i in range(fingers + 1)]
    for x in regions:
        canvas.rect(M1, _r(x - STRIP / 2), y0, _r(x + STRIP / 2), y1)
        canvas.cut(CONT, _r(x - STRIP / 2), y0, _r(x + STRIP / 2), y1)
    for i in range(fingers):
        gate = _r(x0 + SD + i * (SD + length))
        canvas.rect(GATPOLY, gate, strap[0], _r(gate + length), _r(y1 + 0.4))
    first, last = _r(x0 + SD), _r(x1 - SD)
    canvas.rect(GATPOLY, first, strap[0], last, strap[1])
    canvas.rect(M1, first, strap[0], last, strap[1])
    canvas.cut(CONT, first, strap[0], last, strap[1])
    return {"sources": regions[0::2], "drains": regions[1::2], "x0": x0, "x1": x1, "y0": y0, "y1": y1,
            "strap": [first, strap[0], last, strap[1]]}


def strip(canvas: Canvas, metals: Sequence[tuple], x: float, y0: float, y1: float) -> None:
    canvas.stack(metals, _r(x - STRIP / 2), y0, _r(x + STRIP / 2), y1)


def into_rail(canvas: Canvas, x: float, rail: str, low: float | None = None, high: float | None = None) -> None:
    """``Metal5`` and vias from a ``Metal4`` strip centred on ``x`` up into ``rail``."""
    y0, y1 = rails.RAIL_BANDS[rail]
    y0, y1 = max(y0 + 0.6, low or 0), min(y1 - 0.6, high or math.inf)
    x0, x1 = _r(x - STRIP / 2), _r(x + STRIP / 2)
    canvas.rect(M5, x0, y0, x1, y1)
    canvas.cut(VIA4, x0, y0, x1, y1)
    # TopVia1 wants 0.42 um of TopMetal1 around it, which the rail gives
    canvas.cut(TOPVIA1, _r(x - 0.65), y0, _r(x + 0.65), y1)


def draw_clamp(canvas: Canvas, geometry: dict) -> list[dict]:
    """The discharge NMOS under the rails; returns its groups."""
    wf, top_bar = geometry["wf"], geometry["top_bar"]
    y_top = _r(NMOS_Y0 + wf)
    left, right = geometry["ties"][0][0], geometry["x1"]
    bars = (NMOS_BOTTOM_BAR, top_bar)
    for y in bars:
        canvas.bar(left, y, right, _r(y + TIE_W), p_plus=True)
        canvas.cut(CONT, left, y, right, _r(y + TIE_W))
    for x0, x1 in geometry["ties"]:
        centre = _r((x0 + x1) / 2)
        canvas.bar(x0, _r(bars[0] + TIE_W), x1, bars[1], p_plus=True)
        canvas.cut(CONT, x0, _r(bars[0] + TIE_W), x1, bars[1])
        strip(canvas, [M1, M2, M3, M4], centre, bars[0], _r(top_bar + TIE_W))
        into_rail(canvas, centre, "VSSIO", low=154.0)
    groups = []
    drain_top = rails.RAIL_BANDS["VDDIO"][1] - 0.5
    for group in geometry["groups"]:
        made = mos_group(canvas, group["x0"], NMOS_Y0, wf, geometry["l"], group["fingers"], NMOS_STRAP)
        for x in made["sources"]:
            strip(canvas, [M1, M2, M3, M4], x, NMOS_Y0, y_top)
            into_rail(canvas, x, "VSSIO", low=154.0, high=y_top)
        for x in made["drains"]:
            strip(canvas, [M1, M2], x, NMOS_Y0, y_top)
            strip(canvas, [M2, M3, M4], x, NMOS_Y0, drain_top)
            into_rail(canvas, x, "VDDIO")
        # the gate strap drops to the GCL trunk below the P+ ring, under source strips
        for x in made["sources"][1:-1]:
            drop = [_r(x - 0.25), TOP_TRUNK[0], _r(x + 0.25), NMOS_STRAP[1]]
            canvas.cut(VIA1, drop[0], NMOS_STRAP[0], drop[2], NMOS_STRAP[1])
            canvas.rect(M2, *drop)
            canvas.cut(VIA2, drop[0], TOP_TRUNK[0], drop[2], TOP_TRUNK[1])
        groups.append(made)
    canvas.rect(TGO, _r(left - 0.5), _r(bars[0] - 0.5), _r(right + 0.5), _r(top_bar + TIE_W + 0.5))
    return groups


def ring(canvas: Canvas, box: Sequence[float], p_plus: bool) -> None:
    """A closed tie ring with outline ``box``, its ``ThickGateOx`` and, n+, its n-well."""
    frame = analog_pads._frame(box, TIE_W)
    for name, side in frame.items():
        canvas.bar(*side, p_plus=p_plus)
        inset = 0.03 if name in ("left", "right") else 0.0  # Cnt.b at the corners
        canvas.cut(CONT, side[0], _r(side[1] + inset), side[2], _r(side[3] - inset))
    grown = [_r(box[0] - 0.5), _r(box[1] - 0.5), _r(box[2] + 0.5), _r(box[3] + 0.5)]
    canvas.rect(TGO, *grown)
    if not p_plus:
        canvas.rect(NWELL, _r(box[0] - 0.62), _r(box[1] - 0.62), _r(box[2] + 0.62), _r(box[3] + 0.62))


def draw_pdrv(canvas: Canvas, device: dict) -> dict:
    """The driver PMOS: sources up to ``VDDIO``, drains down to the ``GCL`` trunk."""
    wf, length, count = finger(device)
    if wf > 50 or count > GROUP_FINGERS or count % 2:
        raise ValueError(f"{device['name']}: one group of an even count up to {GROUP_FINGERS}, 50 um wide, is drawn")
    y_top = _r(PMOS_Y0 + wf)
    group = mos_group(canvas, PMOS_X, PMOS_Y0, wf, length, count, (90.0, 90.8))
    canvas.rect(PSD, _r(group["x0"] - 0.4), _r(PMOS_Y0 - 0.4), _r(group["x1"] + 0.4), _r(y_top + 0.4))
    box = [_r(group["x0"] - 2.0), 87.6, _r(group["x1"] + 2.0), _r(y_top + 4.0)]
    ring(canvas, box, p_plus=False)
    bus = (_r(y_top + 1.5), _r(y_top + 3.9))  # Metal2 source bus over the ring's top bar
    for x in group["sources"]:
        strip(canvas, [M1, M2], x, PMOS_Y0, y_top)
        strip(canvas, [M2], x, PMOS_Y0, bus[1])
    for x in group["drains"]:
        strip(canvas, [M1, M2], x, PMOS_Y0, y_top)
        strip(canvas, [M2], x, GCL_TRUNK[0], y_top)
        canvas.cut(VIA2, _r(x - STRIP / 2), GCL_TRUNK[0], _r(x + STRIP / 2), GCL_TRUNK[1])
    canvas.cut(VIA1, group["x0"], _r(box[3] - TIE_W), group["x1"], box[3])
    canvas.pad(M2, TM1, group["x0"], bus[0], group["x1"], bus[1])
    # VDDIO: TopMetal2 strap over VSSIO into the rail
    strap = [_r(group["x0"] + 4.0), bus[0], _r(group["x0"] + 10.0), rails.RAIL_BANDS["VDDIO"][1] - 1.0]
    canvas.rect(TM2, *strap)
    canvas.cut(TOPVIA2, strap[0], bus[0], strap[2], bus[1])
    canvas.cut(TOPVIA2, strap[0], rails.RAIL_BANDS["VDDIO"][0], strap[2], strap[3])
    # gate: the strap reaches left to a via stack on the NTRI trunk
    canvas.rect(GATPOLY, _r(group["x0"] - 0.8), 90.0, group["strap"][0], 90.8)
    canvas.rect(M1, _r(group["x0"] - 0.8), 90.0, _r(group["x0"] - 0.1), 90.8)
    canvas.cut(CONT, _r(group["x0"] - 0.8), 90.0, _r(group["x0"] - 0.1), 90.8)
    canvas.pad(M1, M3, _r(group["x0"] - 0.8), 90.0, _r(group["x0"] - 0.1), 90.8)
    return {**group, "ring": box, "bus": bus}


def draw_ndrv(canvas: Canvas, device: dict) -> dict:
    """The driver NMOS in its own P+ ring: source to ``VSSIO``, drain to ``GCL``."""
    wf, length, count = finger(device)
    if count != 1 or wf > 40:
        raise ValueError(f"{device['name']}: one finger up to 40 um is drawn")
    x0, y1 = NDRV_X, _r(NDRV_Y0 + wf)
    x1 = _r(x0 + group_width(1, length))
    canvas.rect(ACTIV, x0, NDRV_Y0, x1, y1)
    source, drain = _r(x0 + SD / 2), _r(x1 - SD / 2)
    for x in (source, drain):
        canvas.rect(M1, _r(x - STRIP / 2), NDRV_Y0, _r(x + STRIP / 2), y1)
        canvas.cut(CONT, _r(x - STRIP / 2), NDRV_Y0, _r(x + STRIP / 2), y1)
        strip(canvas, [M1, M2], x, NDRV_Y0, y1)
    box = [_r(x0 - 2.0), _r(NDRV_Y0 - 3.8), _r(x1 + 2.0), _r(y1 + 2.5)]
    ring(canvas, box, p_plus=True)
    # gate: poly down and left to a contact, then Metal2 to the NTRI trunk
    gate = _r(x0 + SD)
    contact = [_r(x0 - 0.6), 93.0, _r(x0 + 0.2), 93.8]
    canvas.rect(GATPOLY, gate, contact[1], _r(gate + length), _r(y1 + 0.4))
    canvas.rect(GATPOLY, contact[0], contact[1], _r(gate + length), contact[3])
    canvas.cut(CONT, *contact)
    canvas.rect(M1, *contact)
    canvas.cut(VIA1, *contact)
    canvas.rect(M2, contact[0], NTRI_TRUNK[0], contact[2], contact[3])
    canvas.cut(VIA2, contact[0], NTRI_TRUNK[0], contact[2], NTRI_TRUNK[1])
    # source up to the ring's top bar
    strip(canvas, [M2], source, NDRV_Y0, box[3])
    canvas.cut(VIA1, _r(source - STRIP / 2), _r(box[3] - TIE_W), _r(source + STRIP / 2), box[3])
    # drain down to the GCL trunk
    strip(canvas, [M2], drain, GCL_TRUNK[0], y1)
    canvas.cut(VIA2, _r(drain - STRIP / 2), GCL_TRUNK[0], _r(drain + STRIP / 2), GCL_TRUNK[1])
    # ring to the VSSIO riser
    land = [_r(box[2] - TIE_W), 98.0, VSSIO_RISER[1], 100.0]
    canvas.cut(VIA1, land[0], land[1], box[2], land[3])
    canvas.rect(M2, *land)
    canvas.pad(M2, TM1, VSSIO_RISER[0], land[1], VSSIO_RISER[1], land[3])
    return {"ring": box, "activ": [x0, NDRV_Y0, x1, y1], "gate": contact}


def draw_resistor(canvas: Canvas, params: dict) -> dict:
    """The folded timer ``rppd``: the first head at the bottom, the last where its leg ends.

    An odd ``b`` puts both heads at the bottom; an even one puts the last on top.
    """
    width, leg, bends = params["w"], params["l"], int(params["b"])
    if bends < 1 or bends != params["b"] or leg > 49 or bends > 9 or width != 1:
        raise ValueError(f"rppd w={width} l={leg} b={params['b']}: b of 1 to 9, w = 1 and l up to 49 um are drawn")
    top = _r(RES_Y0 + leg)
    pitch = width + RPPD_PS
    legs = [_r(RES_X + i * pitch) for i in range(bends + 1)]
    # Sal.c needs SalBlock 0.2 um past the bottom bends, so those start that far
    # above the port edges. The two port legs keep the full leg length, which is
    # what the model length is measured from.
    inner = _r(RES_Y0 + SAL_ENC)
    up = bends % 2 == 0  # the last leg runs upward and ends at the top
    for i, x in enumerate(legs):
        y0 = RES_Y0 if i == 0 or (i == bends and not up) else inner
        y1 = _r(top + SAL_ENC) if i == bends and up else top
        canvas.rect(POLYRES, x, y0, _r(x + width), y1)
    for i, x in enumerate(legs[:-1]):
        y = _r(top - width) if i % 2 == 0 else inner
        canvas.rect(POLYRES, _r(x + width), y, _r(x + pitch), _r(y + width))
    right = _r(legs[-1] + width)
    low = _r(RES_Y0 - analog_pads.RES_HEAD)
    high = _r(top + SAL_ENC + analog_pads.RES_HEAD) if up else top
    canvas.rect(SALBLOCK, _r(RES_X - SAL_ENC), RES_Y0, _r(right + SAL_ENC), _r(top + SAL_ENC))
    for layer in (PSD, EXTBLOCK):
        canvas.rect(layer, _r(RES_X - 0.18), _r(low - 0.18), _r(right + 0.18), _r(max(high, top) + 0.18))

    def head(x: float, y0: float, y1: float, contact_y: float) -> list[float]:
        canvas.rect(GATPOLY, x, y0, _r(x + width), y1)
        canvas.cut(CONT, x, contact_y, _r(x + width), _r(contact_y + 0.3))
        return [x, y0, _r(x + width), y1]

    # first head: VDDIO, on Metal4 across to the PMOS source stack
    vddio = head(legs[0], low, RES_Y0, low)
    canvas.rect(M1, vddio[0], 88.2, vddio[2], _r(low + 0.3))
    canvas.pad(M1, M4, vddio[0], 88.2, vddio[2], 89.4)
    # last head: NTRI, down to its trunk (over the body when it starts on top)
    if up:
        ntri = head(legs[-1], _r(top + SAL_ENC), high, _r(high - 0.3))
    else:
        ntri = head(legs[-1], low, RES_Y0, low)
    canvas.rect(M1, ntri[0], NTRI_TRUNK[0], ntri[2], ntri[3] if up else _r(low + 0.3))
    canvas.pad(M1, M3, ntri[0], NTRI_TRUNK[0], ntri[2], NTRI_TRUNK[1])
    return {"vddio": vddio, "ntri": ntri, "box": [RES_X, low, right, max(high, top)]}


def draw_cap(canvas: Canvas, x0: float, y0: float, params: dict, strip_y: tuple[float, float]) -> dict:
    """One capacitor: its plates stacked over one ``Metal5``, a ``TopMetal1`` bar on each.

    ``strip_y`` is the bar's span within the lowest plate. Returns the outline
    of the plates and the bars.
    """
    count, width, height = plates(params)
    x1 = _r(x0 + width)
    bars = []
    for i in range(count):
        low = _r(y0 + i * (height + MIM_SPACE))
        canvas.rect(MIM, x0, low, x1, _r(low + height))
        bar = [_r(x0 + 1.0), _r(low + strip_y[0]), _r(x1 - 1.0), _r(low + strip_y[1])]
        canvas.rect(TM1, *bar)
        canvas.vmim(*bar)
        bars.append(bar)
    top = _r(y0 + count * height + (count - 1) * MIM_SPACE)
    canvas.rect(M5, _r(x0 - MIM_ENC), _r(y0 - MIM_ENC), _r(x1 + MIM_ENC), _r(top + MIM_ENC))
    return {"outline": [x0, y0, x1, top], "bars": bars}


def draw_caps(canvas: Canvas, devices: dict) -> dict:
    timer = devices["timer_cap"]["params"]
    cff = devices["cff_cap"]["params"]
    for params in (timer, cff):
        if params["w"] != params["l"] or not 30 <= params["w"] <= 82:
            raise ValueError(f"a square capacitor of side 30 to 82 um is drawn, got {params}")
    if TIMER_CAP[0] + timer["w"] + MIM_ENC + 5 > CFF_CAP_X or plates(cff)[0] != 1:
        raise ValueError("the capacitors do not fit their places")
    first = draw_cap(canvas, *TIMER_CAP, timer, (18.0, 26.0))
    # top plates: NTRI, one riser over the bars and up to the trunk
    canvas.rect(TM1, 38.0, first["bars"][0][1], 42.0, 89.6)
    canvas.pad(M3, TM1, 38.0, 87.6, 42.0, 89.6)
    canvas.rect(M3, 39.0, 87.6, 41.0, NTRI_TRUNK[1])
    # bottom plate: VSSIO, tabbed up to the riser from its rail
    canvas.rect(M5, VSSIO_RISER[0], first["outline"][3], VSSIO_RISER[1], 89.4)
    canvas.pad(M5, TM1, VSSIO_RISER[0], 87.2, VSSIO_RISER[1], 89.4)
    canvas.rect(TM1, VSSIO_RISER[0], 87.2, VSSIO_RISER[1], rails.RAIL_BANDS["VSSIO"][1])

    second = draw_cap(canvas, CFF_CAP_X, CAP_Y0, cff, (17.0, 25.0))
    # top plate: VDDIO, TopMetal2 strap over VSSIO into the rail
    strap = [121.0, 20.0, 127.0, rails.RAIL_BANDS["VDDIO"][1] - 1.0]
    canvas.rect(TM2, *strap)
    canvas.cut(TOPVIA2, strap[0], 20.0, strap[2], 28.0)
    canvas.cut(TOPVIA2, strap[0], rails.RAIL_BANDS["VDDIO"][0], strap[2], strap[3])
    # bottom plate: GCL, a tab outside the MIM, then Metal2 up to the trunk
    edge = second["outline"][3]
    canvas.rect(M5, 128.0, edge, 132.0, _r(edge + 4.4))
    canvas.pad(M2, M5, 128.0, _r(edge + 2.0), 132.0, _r(edge + 4.4))
    canvas.rect(M2, 129.0, _r(edge + 2.0), 130.0, GCL_TRUNK[1])
    canvas.cut(VIA2, 129.0, GCL_TRUNK[0], 130.0, GCL_TRUNK[1])
    return {"timer": first, "cff": second}


def draw_trunks(canvas: Canvas, pdrv: dict, resistor: dict, ndrv: dict, groups: list[dict]) -> None:
    """``GCL`` and ``NTRI`` on ``Metal3``, and the resistor's ``VDDIO`` route on ``Metal4``."""
    canvas.rect(M3, pdrv["x0"], GCL_TRUNK[0], 130.0, GCL_TRUNK[1])
    canvas.rect(M3, _r(pdrv["x0"] - 0.8), NTRI_TRUNK[0], ndrv["gate"][2], NTRI_TRUNK[1])
    drops = [x for group in groups for x in group["sources"][1:-1]]
    # a riser clear of every gate drop, so that their Via2 arrays never clash
    at = 34.0
    while any(abs(x - (at + 0.5)) < 1.5 for x in drops):
        at += 1.0
    riser = [at, at + 1.0]
    canvas.rect(M3, min(riser[0], *(_r(x - 0.25) for x in drops)), TOP_TRUNK[0],
                max(riser[1], *(_r(x + 0.25) for x in drops)), TOP_TRUNK[1])
    canvas.rect(M2, riser[0], GCL_TRUNK[0], riser[1], TOP_TRUNK[1])
    for y in (GCL_TRUNK, TOP_TRUNK):
        canvas.cut(VIA2, riser[0], y[0], riser[1], y[1])
    head = resistor["vddio"]
    bus = pdrv["bus"]
    canvas.rect(M4, _r(head[0] - 1.5), 88.2, head[2], 89.4)
    canvas.rect(M4, _r(head[0] - 1.5), 88.2, _r(head[0] - 0.5), bus[1])
    canvas.rect(M4, pdrv["x1"], bus[0], _r(head[0] - 0.5), bus[1])


def build(design: dict) -> tuple[Canvas, dict]:
    """Every shape of the cell but its labels, and where the MOS and ties are."""
    devices = placed_devices(design)
    width = cell_width(design)
    canvas = Canvas()
    canvas.shapes += [rails.boundary_rect(width), *rails.rail_rects(width)]
    geometry = nmos_geometry(devices["clamp"])
    groups = draw_clamp(canvas, geometry)
    pdrv = draw_pdrv(canvas, devices["pdrv"])
    resistor = draw_resistor(canvas, devices["resistor"]["params"])
    ndrv = draw_ndrv(canvas, devices["ndrv"])
    caps = draw_caps(canvas, devices)
    draw_trunks(canvas, pdrv, resistor, ndrv, groups)
    return canvas, {"width": width, "nmos": geometry, "pdrv": pdrv, "ndrv": ndrv,
                    "resistor": resistor, "caps": caps}


def draw_params(design: dict | None = None, extra_shapes: Sequence[dict] = (),
                drop: Sequence[dict] = ()) -> dict:
    """The ``klt draw`` request of the cell.

    ``extra_shapes`` and ``drop`` (shapes to leave out) exist for the checker's
    negative variants.
    """
    canvas, _ = build(design or read_design())
    shapes = [shape for shape in canvas.shapes if shape not in drop]
    if len(shapes) != len(canvas.shapes) - len(drop):
        raise ValueError("a shape to drop is not drawn exactly once")
    return {"dbu_um": 0.001, "shapes": [*shapes, *extra_shapes], "labels": rails.rail_labels(2.0)}


# --- the abutment fixture -------------------------------------------------


def fixture_cells(cell_stream: Path, filler: Path | None = None) -> list[tuple[str, Path, int]]:
    """``(name, stream, width µm)`` along the fixture, west to east.

    A corner, then the clamp between the two I/O supply pads, and the two core
    supply pads beyond: each rail carries its supply pad's ``PAD``.
    """
    fill = "io_fill_05"
    plain = ring_cells.layout_path(ring_cells.DEFAULT_OUT, fill)

    def pad(name: str) -> tuple[str, Path, int]:
        return name, supply_pads.DEFAULT_OUT / f"{name}.gds", supply_pads.CELL_WIDTH_UM

    width = cell_width(read_design())
    return [
        (ring_cells.CORNER, ring_cells.layout_path(ring_cells.DEFAULT_OUT, ring_cells.CORNER), ring_cells.CORNER_UM),
        (fill, filler or plain, ring_cells.FILLERS[fill]),
        pad("io_pad_vddio"),
        (CELL, cell_stream, width),
        pad("io_pad_vssio"),
        (fill, plain, ring_cells.FILLERS[fill]),
        pad("io_pad_vdd"),
        pad("io_pad_vss"),
    ]


def compose_fixture(cell_stream: Path, target: Path, filler: Path | None = None) -> None:
    """The fixture: every cell abutted on the die edge, none turned or mirrored."""
    placements, x = [], 0
    for _, stream, width in fixture_cells(cell_stream, filler):
        placements.append((stream, 0, x * 1000, 0))
        x += width
    gds_compose.compose(FIXTURE, placements, target)


def layout_path(out: Path, name: str) -> Path:
    return out / ("fixtures" if name == FIXTURE else "cells") / f"{name}.gds"


def reference_path(out: Path, name: str) -> Path:
    return out / "reference" / f"{name}.spice"


def generate(klt: Sequence[str], out: Path) -> dict[str, Path]:
    """Write the cell, the fixture and both references under ``out``."""
    toolchain_pin.ensure_capabilities(klt)
    for part in ("cells", "fixtures", "reference"):
        (out / part).mkdir(parents=True, exist_ok=True)
    design = read_design()
    cell = layout_path(out, CELL)
    supply_pads.draw(klt, CELL, draw_params(design), cell)
    compose_fixture(cell, layout_path(out, FIXTURE))
    for name in (CELL, FIXTURE):
        reference_path(out, name).write_text(reference_netlist(design, name))
    return {name: layout_path(out, name) for name in (CELL, FIXTURE)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the VDDIO clamp cell, its fixture and references.")
    parser.add_argument("-o", "--output", type=Path, default=DEFAULT_OUT, help="output directory")
    parser.add_argument("--klt", default="klt", help="command that runs klt (default: klt)")
    args = parser.parse_args(argv)
    try:
        written = generate(shlex.split(args.klt), args.output)
    except (toolchain_pin.PinError, RuntimeError, OSError, ValueError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    for path in written.values():
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
