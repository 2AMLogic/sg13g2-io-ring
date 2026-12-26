#!/usr/bin/env python3
"""Bench decks, batch requests, collection and checks for ``io_clamp_vddio``.

    python3 clamp_bench.py gen <gen-dir> [--only tb1,tb3,tb4,esd9,mc]
    python3 clamp_bench.py collect <gen-dir> <record-dir> <outdir>=<report>...
    python3 clamp_bench.py record <record-dir>

Exploratory evidence for spec/io-ring.md rows TB.1, TB.3, TB.4, ESD.9, the
ESD.9 mismatch Monte Carlo of section 7.1 and the negative controls NC.2,
NC.3 and NC.5 (issue #8). Every bench is one self-contained ngspice deck per
point; ``klt sim`` carries the deck list to the batch fleet (``gen`` writes
the decks and the request JSON files, ``run.sh`` submits and collects them).
Nothing here runs ngspice itself.

The proposed limits are read from the specification text and never relaxed.
A measured value over its limit is recorded with its value, conditions and a
proposed correction; a missing point, trace or control fails the bench.

Deck convention (all decks):

- Models are the pinned PDK's own ``.lib`` sections, named through
  ``$PDK_ROOT`` so the runner expands them on the executing host and a deck
  is byte-identical locally and on the fleet.
- The DUT is ``design/io_clamp_vddio.spice``, included by relative path.
- The control block opens with the four OSDI ``pre_osdi`` lines of
  ``sim/pdk.json``, pins one thread, and prints every result as
  ``m_<name> = <value>`` at ten digits.
- The discharge-channel trace is the PSP103 ``ids`` plus ``idedge`` of the
  discharge NMOS, oriented drain to source (``VDDIO`` to ``VSSIO``); the
  path charge is its trapezoidal integral over the closed stress window.
- Every device differential is formed from node voltages and reduced per
  window with ``MAX`` and ``MIN``; a check uses the larger magnitude.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
sys.path.insert(0, str(HERE))
REPO = SIM.parent
sys.path.insert(0, str(SIM))

from harness import extract_clamp, extract_esd  # noqa: E402

DUT_FILE = "io_clamp_vddio.spice"
PDK_JSON = json.loads((SIM / "pdk.json").read_text())
PDK_VARIANT = PDK_JSON["default_variant"]
PDK_REL = f"$PDK_ROOT/{PDK_VARIANT}"
MODEL_LIBS = PDK_JSON["model_libs"]
OSDI_FILES = [f"{PDK_REL}/{path}" for path in PDK_JSON["osdi"]]

SPEC_FILE = "spec/io-ring.md"
PROCS = ("tt", "ff", "ss", "fs", "sf")
TEMPS_C = (-40, 25, 125)
RESISTORS = ("typ", "bcs", "wcs")
CAPACITORS = ("typ", "bcs", "wcs")
RC_PAIRS = [(res, cap) for res in RESISTORS for cap in CAPACITORS]
NAMED_POINTS = (("tt", 25), ("ff", -40), ("ss", 125))
HIGH_RAIL_V = 3.63
NOMINAL_RAIL_V = 3.30

PULSE = extract_esd.EsdStimulus()            # ESD.4: 1.3 A, 10 ns rise, 100 ns fall
STRESS = PULSE.stress_window                 # 0 .. 110 ns, closed
PULSE_CHARGE_C = 0.5 * PULSE.peak_a * STRESS[1]     # 71.5 nC

#: Proposed limits of spec/io-ring.md (section 8 and ESD.5-ESD.9), as text.
LIMITS = {
    "path_charge_min_c": 0.5 * PULSE_CHARGE_C,   # 35.75 nC
    "rail_peak_max_v": 4.0,                      # ESD.5, provisional
    "hv_gate_pulse_max_v": 4.0,                  # ESD.6 in the 0-110 ns window, provisional
    "hv_gate_max_v": 3.30,                       # ESD.6 elsewhere
    "hv_drain_max_v": 5.3,                       # ESD.7
    "lv_gate_max_v": 1.65,                       # ESD.8 (the clamp has no sg13_lv device)
    "leakage_max_a": 100e-9,                     # TB.3 recovery, TB.4 late supply, ESD.9
    "ramp_channel_max_a": 100e-6,                # TB.4 in-ramp channel current
    "tb3_series_ohm": 50.0,
    "tb4_ramp_s": 100e-6,
    "tb4_stretch_ramp_s": 10e-6,
    "tb4_hold_s": 130e-6,
    "tb4_channel_window": (0.0, 100e-6),
    "tb4_supply_window": (120e-6, 130e-6),
    "tb3_recovery_window": (5e-6, 6e-6),
}

#: The cell's sizing: the ``params:`` defaults of ``DUT_FILE``. A bench that
#: needs another sizing (NC.2, NC.3, the no-feed-forward variant) overrides
#: it on its instance line and says so in its unit id.
DUT = {
    "wc": "4000u", "nfc": "80",
    "wdp": "400u", "ndp": "8", "wdn": "5u",
    "rt_l": "48u", "rt_b": "7", "ct": "82u", "cff": "58u",
}
SEED_BASE = 20261224
N_DRAWS = 1200
REPLAY_DRAWS = (7, 603, 1199)

DEVICES = ("clamp", "pdrv", "ndrv")
WITNESSES = ("w_ndrv", "w_clamp", "w_pdrv", "w_rppd")
DIFFERENTIALS = {
    # (gate, source) / (gate, drain) / (drain, source) node voltages of each
    # sg13_hv instance, from the pin order d g s b of the PDK wrapper.
    "clamp": {"vgs": ("v(xdut.gcl)", "v(vssr)"),
              "vgd": ("v(xdut.gcl)", "v(vddio)"),
              "vds": ("v(vddio)", "v(vssr)")},
    "pdrv": {"vgs": ("v(xdut.ntri)", "v(vddio)"),
             "vgd": ("v(xdut.ntri)", "v(xdut.gcl)"),
             "vds": ("v(xdut.gcl)", "v(vddio)")},
    "ndrv": {"vgs": ("v(xdut.ntri)", "v(vssr)"),
             "vgd": ("v(xdut.ntri)", "v(xdut.gcl)"),
             "vds": ("v(xdut.gcl)", "v(vssr)")},
}
CHANNEL = "@n.xdut.xclamp.nsg13_hv_nmos"
SAVED = [f"{CHANNEL}[ids]", f"{CHANNEL}[idedge]",
         "@n.xdut.xpdrv.nsg13_hv_pmos[ids]", "@n.xdut.xndrv.nsg13_hv_nmos[ids]"]
TRACE_VECTORS = ["vrail", "v(xdut.gcl)", "v(xdut.ntri)", "ids"]

_MEAS_RE = re.compile(
    r"^\s*m_(\w+)\s*=\s*([-+]?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?)(?:\s+at=\s*\S+|\s+from=\s*\S+\s+to=\s*\S+)?\s*$", re.M)
_ERROR_RE = re.compile(
    r"^\s*(?:Error|ERROR|Fatal|fatal error|doAnalyses:|.*: no such command available)", re.M)


# ----------------------------------------------------------------- decks

def tnum(seconds: float) -> str:
    """A time in an ngspice suffix form (exact for every value the benches use)."""
    if seconds == 0:
        return "0"
    for scale, suffix in ((1e-3, "m"), (1e-6, "u"), (1e-9, "n")):
        ratio = seconds / scale
        if abs(ratio - round(ratio)) < 1e-9:
            return f"{round(ratio)}{suffix}"
    return f"{seconds:.12g}"


def temp_name(temp_c: int) -> str:
    return f"{'m' if temp_c < 0 else ''}{abs(temp_c)}C"


def model_lines(proc: str, res: str, cap: str, mismatch: bool = False) -> list[str]:
    """PVT.1 and MC.2 sections: both MOS files, the resistor corner and cap_typ."""
    mm = "_mismatch" if mismatch else ""
    return [
        f'.lib "{PDK_REL}/{MODEL_LIBS["mos_lv"]}" mos_{proc}{mm}',
        f'.lib "{PDK_REL}/{MODEL_LIBS["mos_hv"]}" mos_{proc}{mm}',
        f'.lib "{PDK_REL}/{MODEL_LIBS["res"]}" res_{res}{mm}',
        f'.lib "{PDK_REL}/{MODEL_LIBS["cap"]}" cap_{cap}',
    ]


def control_head() -> list[str]:
    return [".control", *(f"pre_osdi '{path}'" for path in OSDI_FILES),
            "set num_threads=1", "set numdgt=10"]


def dut(overrides: dict | None = None, pin: str = "VSSIO") -> str:
    params = dict(DUT, **(overrides or {}))
    return f"Xdut VDDIO {pin} VDD VSS io_clamp_vddio " + " ".join(f"{k}={v}" for k, v in params.items())


def witness_lines() -> list[str]:
    """Fixed-bias copies of the DUT instances (the MC.7 witnesses).

    Each copy keeps the geometry of the DUT instance it derives from and the
    model section the deck loads. NMOS: VDS = VGS = 3.30 V, VBS = 0. PMOS:
    VSD = VSG = 3.30 V, VBD = 0. The resistor carries 1.0 V with its bulk at
    0 V. Separate sources on separate nodes, so the whole-clamp standby
    current keeps its specified operating conditions.
    """
    return [
        "Vwnd wnd 0 3.30", "Vwng wng 0 3.30",
        f"XWn wnd wng 0 0 sg13_hv_nmos w={DUT['wdn']} l=0.6u ng=1 m=1",
        "Vwcd wcd 0 3.30", "Vwcg wcg 0 3.30",
        f"XWc wcd wcg 0 0 sg13_hv_nmos w={DUT['wc']} l=0.6u ng={DUT['nfc']} m=1",
        "Vwps wps 0 3.30", "Vwpg wpg 0 0",
        f"XWp 0 wpg wps wps sg13_hv_pmos w={DUT['wdp']} l=0.5u ng={DUT['ndp']} m=1",
        "Vwra wra 0 1.0",
        f"XWr wra 0 0 rppd w=1u l={DUT['rt_l']} b={DUT['rt_b']} m=1",
    ]


def differential_lets() -> list[str]:
    return [f"let {d}_{q} = {a} - {b}"
            for d in DEVICES for q, (a, b) in DIFFERENTIALS[d].items()]


def window_measures(label: str, window: tuple[float, float], rail: bool) -> list[str]:
    start, end = tnum(window[0]), tnum(window[1])
    vectors = (["vrail"] if rail else []) + [f"{d}_{q}" for d in DEVICES for q in DIFFERENTIALS[d]]
    return [f"meas tran m_{vec}_{label}_{how.lower()} {how} {vec} FROM={start} TO={end}"
            for vec in vectors for how in ("MAX", "MIN")]


def find(name: str, at: float, vec: str | None = None) -> str:
    return f"meas tran m_{name} FIND {vec or name} AT={tnum(at)}"


def deck_pulse(powered: bool, proc: str, temp_c: int, res: str, cap: str,
               overrides: dict | None = None, stop: float | None = None,
               open_pulldown: bool = False) -> str:
    """TB.1 (unpowered, to 1 us) or TB.3 (powered through 50 ohm, to 10 us).

    The DUT's ``VSSIO`` pin sits on a 0 V sense source (``Vret``) above the
    grounded ``VSSIO`` node, so the return current of the fixture is a
    measured vector; only ``VSSIO`` is grounded either way.
    """
    stop = stop or (10e-6 if powered else 1e-6)
    post = (STRESS[1], stop)
    lines = [
        f"* {'tb3' if powered else 'tb1'}: io_clamp_vddio, {proc} {temp_name(temp_c)},"
        f" res_{res}, cap_{cap}, one ESD.4 pulse into VDDIO, to {tnum(stop)}"
        + (", driver pulldown open (hold-on fault)" if open_pulldown else ""),
        *model_lines(proc, res, cap), f".temp {temp_c}", f".include {DUT_FILE}",
        "Vssio VSSIO 0 0", "Vret VSSIO VSSR 0",
    ]
    if powered:
        lines += [f"Vsup VSUP 0 {NOMINAL_RAIL_V}", f"Rsup VSUP VSENSE {LIMITS['tb3_series_ohm']:g}",
                  "Vsense VSENSE VDDIO 0"]
    lines += [
        f"Iesd VSSIO VDDIO pwl(0 0 {tnum(PULSE.rise_s)} {PULSE.peak_a:g}"
        f" {tnum(STRESS[1])} 0)",
        dut(overrides, "VSSR") + (" open_pulldown=1" if open_pulldown else ""),
        ".save all " + " ".join(SAVED + ["vret#branch"] + (["vsense#branch"] if powered else [])),
        *control_head(),
        f"tran {'2n' if powered else '1n'} {tnum(stop)} 0 {'100p' if powered else '50p'}",
        "let vrail = v(vddio) - v(vssio)",
        f"let ids = {CHANNEL}[ids] + {CHANNEL}[idedge]",
        "let qch = integ(ids)", *differential_lets(),
        find("qch", STRESS[1], "qch"),
        *[f"meas tran m_vrail_{how.lower()} {how} vrail FROM=0 TO={tnum(STRESS[1])}"
          for how in ("MAX", "MIN")],
        *window_measures("w", STRESS, rail=False),
        *window_measures("p", post, rail=False),
    ]
    vectors = list(TRACE_VECTORS)
    if powered:
        rec0, rec1 = LIMITS["tb3_recovery_window"]
        lines += ["let isup = i(vsense)", "let iabs = abs(isup)",
                  f"meas tran m_irec MAX iabs FROM={tnum(rec0)} TO={tnum(rec1)}",
                  find("irec_last", rec1, "iabs"),
                  f"meas tran m_irec_mean AVG iabs FROM={tnum(rec0)} TO={tnum(rec1)}",
                  *[find(f"isup_{tnum(t)}", t, "isup") for t in (1e-6, 2e-6, 4e-6)]]
        vectors.append("isup")
    else:
        # The delivered pulse charge, from the ground return of the fixture.
        lines += ["let iin = -i(vret)", "let qp = integ(iin)", f"meas tran m_qpulse FIND qp AT={tnum(STRESS[1])}"]
        if stop > 1e-6:                       # the unpowered hold time, read where TB.3 reads
            lines += [find("gcl_6u", 6e-6, "v(xdut.gcl)"), find("ids_6u", 6e-6, "ids")]
    lines += [find("vrail_end", stop, "vrail"), find("gcl_end", stop, "v(xdut.gcl)"),
              find("ntri_end", stop, "v(xdut.ntri)")]
    return "\n".join(lines + trace_lines(vectors))


def trace_lines(vectors: list[str]) -> list[str]:
    """The exported trace: the solver's steps resampled on the analysis's tstep grid
    (1 ns TB.1, 2 ns TB.3, 50 ns TB.4), small enough to return from the fleet."""
    return [f"linearize {' '.join(vectors)}",
            "wrdata out/trace.csv " + " ".join(vectors), ".endc", ".end", ""]


def deck_ramp(proc: str, temp_c: int, res: str, cap: str, ramp_s: float) -> str:
    """TB.4: 0 to 3.63 V linear ramp, held to 130 us, maximum step 1 ns."""
    ramp, hold = tnum(ramp_s), tnum(LIMITS["tb4_hold_s"])
    cw = LIMITS["tb4_channel_window"]
    sw = LIMITS["tb4_supply_window"]
    lines = [
        f"* tb4: io_clamp_vddio, {proc} {temp_name(temp_c)}, res_{res}, cap_{cap},"
        f" VDDIO ramped 0 to {HIGH_RAIL_V} V in {ramp} and held to {hold}",
        *model_lines(proc, res, cap), f".temp {temp_c}", f".include {DUT_FILE}",
        "Vssio VSSIO 0 0", "Vret VSSIO VSSR 0",
        f"Vrail VDDIO 0 pwl(0 0 {ramp} {HIGH_RAIL_V} {hold} {HIGH_RAIL_V})",
        dut(overrides=None, pin="VSSR"), ".save all " + " ".join(SAVED + ["vrail#branch"]), *control_head(),
        f"tran 50n {hold} 0 1n",
        "let vrail = v(vddio) - v(vssio)",
        f"let ids = {CHANNEL}[ids] + {CHANNEL}[idedge]",
        "let ich = abs(ids)", "let isup = -i(vrail)", "let iabs = abs(isup)",
        *differential_lets(),
        f"meas tran m_iramp MAX ich FROM={tnum(cw[0])} TO={tnum(cw[1])}",
        f"meas tran m_iramp_post MAX ich FROM={tnum(cw[1])} TO={hold}",
        f"meas tran m_ileak MAX iabs FROM={tnum(sw[0])} TO={tnum(sw[1])}",
        find("ileak_last", sw[1], "iabs"),
        f"meas tran m_ileak_mean AVG iabs FROM={tnum(sw[0])} TO={tnum(sw[1])}",
        *[find(f"isup_{tnum(t)}", t, "isup") for t in (1e-6, 10e-6, 25e-6, 50e-6, 75e-6, 90e-6, cw[1], 110e-6)],
        *[find(f"gcl_{tnum(t)}", t, "v(xdut.gcl)") for t in (5e-6, 10e-6, 20e-6, 50e-6, cw[1], LIMITS["tb4_hold_s"])],
        find("vrail_end", LIMITS["tb4_hold_s"], "vrail"),
        find("ntri_end", LIMITS["tb4_hold_s"], "v(xdut.ntri)"),
        *window_measures("r", cw, rail=True),
        *window_measures("h", (cw[1], LIMITS["tb4_hold_s"]), rail=True),
    ]
    return "\n".join(lines + trace_lines(TRACE_VECTORS + ["isup"]))


def deck_standby(proc: str, temp_c: int, res: str, mismatch: bool, seed: int | None) -> str:
    """ESD.9 standby after 100 us, with the MC.7 fixed-bias witnesses.

    With a seed, ``setseed`` followed by ``reset`` precedes each solve: on
    ngspice-47 that is the one route that pins the instance-parameter
    ``agauss`` draws of the ``_mismatch`` sections (MC.5, see README.md).
    """
    kind = "esd9" if seed is None else ("mc mismatch" if mismatch else "mc plain")
    lines = [
        f"* {kind}: io_clamp_vddio, {proc} {temp_name(temp_c)}, res_{res}, cap_typ,"
        + (f" seed {seed}" if seed is not None else ""),
        *model_lines(proc, res, "typ", mismatch), f".temp {temp_c}", f".include {DUT_FILE}",
        "Vssio VSSIO 0 0", "Vret VSSIO VSSR 0", f"Vsup VDDIO 0 {NOMINAL_RAIL_V}",
        dut(pin="VSSR"), *witness_lines(),
        ".save all " + " ".join(SAVED + ["vsup#branch", "vwra#branch"]),
    ]
    seed_lines = [] if seed is None else [f"setseed {seed}", "reset", "set num_threads=1", "set numdgt=10"]
    standby = ["let isup = -i(vsup)", "let iabs = abs(isup)",
               find("isup", 100e-6, "iabs"), find("isup_90u", 90e-6, "iabs"),
               find("isup_0u", 1e-6, "iabs"), find("vgcl", 100e-6, "v(xdut.gcl)"),
               find("vntri", 100e-6, "v(xdut.ntri)"), find("vrail", 100e-6, "v(vddio)")]
    witness = ["let m_w_ndrv = @n.xwn.nsg13_hv_nmos[ids]",
               "let m_w_clamp = @n.xwc.nsg13_hv_nmos[ids]",
               "let m_w_pdrv = abs(@n.xwp.nsg13_hv_pmos[ids])",
               "let m_w_rppd = -i(vwra)", *differential_lets(),
               *[f"let m_{d}_{q} = {d}_{q}[0]" for d in DEVICES for q in DIFFERENTIALS[d]]]
    names = ["isup", "isup_90u", "isup_0u", "vgcl", "vntri", "vrail"]
    block = control_head() + seed_lines + ["tran 10u 100u", *standby,
                                           *[f"print m_{n}" for n in names]]
    block += seed_lines + ["op", *witness,
                           *[f"print m_{n}" for n in ("w_ndrv", "w_clamp", "w_pdrv", "w_rppd")],
                           *[f"print m_{d}_{q}" for d in DEVICES for q in DIFFERENTIALS[d]]]
    block += [".endc", ".end", ""]
    return "\n".join(lines + block)


# ----------------------------------------------------------------- plan

class Unit:
    def __init__(self, uid: str, kind: str, deck: str, timeout_s: int, point: dict, trace: bool = True):
        self.id, self.kind, self.deck, self.timeout_s = uid, kind, deck, timeout_s
        self.point, self.trace = point, trace

    def request_entry(self) -> dict:
        entry = {"id": self.id, "deck": f"{self.id}.spice", "inputs": [DUT_FILE],
                 "timeout_s": self.timeout_s}
        if self.trace:
            entry["outputs"] = ["out/trace.csv"]
        return entry


def _scale(value: str, factor: float) -> str:
    number = float(value[:-1]) * factor
    return f"{int(number) if number.is_integer() else number}{value[-1]}"


def plan(only: set[str] | None = None) -> dict[str, list[Unit]]:
    wanted = only if only is not None else {"tb1", "tb3", "tb4", "esd9", "mc"}
    groups: dict[str, list[Unit]] = {}

    def add(group: str, uid: str, kind: str, deck: str, timeout_s: int, point: dict, trace: bool = True):
        groups.setdefault(group, []).append(Unit(uid, kind, deck, timeout_s, point, trace))

    if "tb1" in wanted:
        for proc in PROCS:
            for temp in TEMPS_C:
                for res, cap in RC_PAIRS:
                    point = {"proc": proc, "temp_c": temp, "res": res, "cap": cap}
                    add("tb1", f"tb1_{proc}_{temp_name(temp)}_{res}_{cap}", "tb1",
                        deck_pulse(False, proc, temp, res, cap), 180, point)
        for proc, temp in NAMED_POINTS:                    # NC.3, clamp width / 10
            point = {"proc": proc, "temp_c": temp, "res": "typ", "cap": "typ"}
            add("tb1", f"nc3_{proc}_{temp_name(temp)}_typ_typ", "nc3",
                deck_pulse(False, proc, temp, "typ", "typ", {"wc": _scale(DUT["wc"], 0.1)}), 180, point)
        # TB.1 to 10 us, for information: the unpowered hold time the timer sets.
        point = {"proc": "tt", "temp_c": 25, "res": "typ", "cap": "typ"}
        add("tb1", "tb1long_tt_25C_typ_typ", "tb1long",
            deck_pulse(False, "tt", 25, "typ", "typ", stop=10e-6), 300, point)
        add("tb1", "tb1long_nc2_tt_25C_typ_typ", "nc2_unpowered",
            deck_pulse(False, "tt", 25, "typ", "typ", {"rt_l": _scale(DUT["rt_l"], 100)}, stop=10e-6), 300, point)
    if "tb3" in wanted:
        for res, cap in RC_PAIRS:
            point = {"proc": "tt", "temp_c": 25, "res": res, "cap": cap}
            add("tb3", f"tb3_tt_25C_{res}_{cap}", "tb3",
                deck_pulse(True, "tt", 25, res, cap), 300, point)
            add("tb3", f"nc2_tt_25C_{res}_{cap}", "nc2",            # NC.2, timer resistor x 100
                deck_pulse(True, "tt", 25, res, cap, {"rt_l": _scale(DUT["rt_l"], 100)}), 300, point)
            if (res, cap) == ("typ", "typ"):          # NC.2 as proposed below: pulldown open
                add("tb3", "nc2open_tt_25C_typ_typ", "nc2open",
                    deck_pulse(True, "tt", 25, res, cap, open_pulldown=True), 300, point)
            add("tb3", f"tb3_nocff_tt_25C_{res}_{cap}", "tb3_nocff",
                deck_pulse(True, "tt", 25, res, cap, {"cff": "4u"}), 300, point)
    if "tb4" in wanted:
        for proc, temp in NAMED_POINTS:
            for res, cap in RC_PAIRS:
                point = {"proc": proc, "temp_c": temp, "res": res, "cap": cap}
                tag = f"{proc}_{temp_name(temp)}_{res}_{cap}"
                add("tb4", f"tb4_{tag}_100u", "tb4",
                    deck_ramp(proc, temp, res, cap, LIMITS["tb4_ramp_s"]), 300, point)
                add("tb4", f"tb4_{tag}_10u", "tb4_stretch",
                    deck_ramp(proc, temp, res, cap, LIMITS["tb4_stretch_ramp_s"]), 300, point)
    if "esd9" in wanted:
        for res in RESISTORS:
            point = {"proc": "tt", "temp_c": 25, "res": res, "cap": "typ"}
            add("esd9", f"esd9_tt_25C_{res}", "esd9",
                deck_standby("tt", 25, res, False, None), 60, point, False)
    if "mc" in wanted:
        for res in RESISTORS:
            for mismatch, tag in ((True, "mm"), (False, "plain")):
                for i in range(N_DRAWS):
                    point = {"proc": "tt", "temp_c": 25, "res": res, "cap": "typ",
                             "seed": SEED_BASE + i, "draw": i, "mode": tag}
                    add("mc", f"mc_{tag}_{res}_s{i:04d}", f"mc_{tag}",
                        deck_standby("tt", 25, res, mismatch, SEED_BASE + i), 30, point, False)
                for i in REPLAY_DRAWS:
                    point = {"proc": "tt", "temp_c": 25, "res": res, "cap": "typ",
                             "seed": SEED_BASE + i, "draw": i, "mode": tag, "replay": True}
                    add("mc", f"mcr_{tag}_{res}_s{i:04d}", f"mcr_{tag}",
                        deck_standby("tt", 25, res, mismatch, SEED_BASE + i), 30, point, False)
    return groups


def request_for(units: list[Unit], max_workers: int = 16) -> dict:
    return {"backend": "batch", "models": {"pdk": PDK_VARIANT},
            "decks": [unit.request_entry() for unit in units],
            "options": {"max_workers": max_workers}}


# The backend's pre-submit check compares a deck list's serial bound (the sum
# of its unit timeouts plus the startup slack) with the fleet's whole-job
# ceiling. A job runs its units concurrently and every bench here solves in
# seconds, so a group whose serial bound passes the ceiling states the
# whole-job wall bound instead of being split into more fleet jobs: on the
# shared budget an instance admission is the scarce resource. No deck changes.
JOB_USABLE_S = 3480                           # the 3600 s ceiling less 120 s of startup
STARTUP_S = 120


def batch_block(units: list[Unit]) -> dict:
    """The request's ``batch`` block: the wall bound when the serial bound passes the ceiling, else empty."""
    if sum(u.timeout_s for u in units) + STARTUP_S > JOB_USABLE_S:
        return {"job_timeout_s": JOB_USABLE_S}
    return {}


def generate(outdir: Path, only: set[str] | None = None) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    dut_text = (REPO / "design" / DUT_FILE).read_text()
    (outdir / DUT_FILE).write_text(dut_text)
    groups = plan(only)
    manifest = {"dut_sha256": sha256_text(dut_text), "spec_sha256": sha256_file(REPO / SPEC_FILE),
                "git_head": git_head(), "seed_base": SEED_BASE, "n_draws": N_DRAWS,
                "groups": {}}
    for name, units in groups.items():
        for unit in units:
            (outdir / f"{unit.id}.spice").write_text(unit.deck)
        request = request_for(units)
        if batch := batch_block(units):
            request["batch"] = batch
        (outdir / f"{name}.request.json").write_text(json.dumps(request, indent=1) + "\n")
        manifest["groups"][name] = [{"id": u.id, "kind": u.kind, "point": u.point,
                                     "deck_sha256": sha256_text(u.deck)} for u in units]
    (outdir / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    return manifest


def manifest_header(path: Path) -> dict:
    """What ``results.json`` keeps of the manifest: every field but the per-deck list, and its digest."""
    manifest = json.loads(path.read_text())
    header = {k: v for k, v in manifest.items() if k != "groups"}
    header["manifest_sha256"] = sha256_file(path)
    return header


# ----------------------------------------------------------------- evaluate

def parse_measurements(text: str) -> dict[str, float]:
    return {m.group(1): float(m.group(2)) for m in _MEAS_RE.finditer(text)}


def peak(m: dict[str, float], stem: str) -> float:
    """The larger magnitude of a signed vector's window maximum and minimum."""
    return max(abs(m[f"{stem}_max"]), abs(m[f"{stem}_min"]))


#: Relative tolerance of every check: the round-off of a ten-digit value
#: beside its limit (3 uV at 3.30 V, 0.1 pA at 100 nA). Not a margin.
TOLERANCE = 1e-6


def check(name: str, value: float, limit: float, rule: str = "max") -> dict:
    tol = TOLERANCE * abs(limit)
    return {"check": name, "value": value, "limit": limit, "rule": rule,
            "pass": (value >= limit - tol) if rule == "min" else (value <= limit + tol)}


def terminal_checks(m: dict[str, float], windows: dict[str, float]) -> list[dict]:
    """ESD.6 on every gate differential per window, ESD.7 on every drain."""
    out = []
    for d in DEVICES:
        for q in ("vgs", "vgd"):
            for label, ceiling in windows.items():
                out.append(check(f"ESD.6 {d} |{q.upper()}| {label}", peak(m, f"{d}_{q}_{label}"), ceiling))
        value = max(peak(m, f"{d}_vds_{label}") for label in windows)
        out.append(check(f"ESD.7 {d} |VDS|", value, LIMITS["hv_drain_max_v"]))
    return out


def evaluate_pulse(m: dict[str, float], kind: str) -> dict:
    checks, values = [], {"path_charge_c": m["qch"], "rail_peak_v": peak(m, "vrail"),
                          "gate_peak_v": peak(m, "clamp_vgs_w"), "rail_end_v": m["vrail_end"],
                          "gate_end_v": m["gcl_end"], "timer_end_v": m["ntri_end"]}
    if kind == "tb1":
        checks.append(check("path charge 0-110 ns (discharge NMOS channel)", m["qch"],
                            LIMITS["path_charge_min_c"], "min"))
        checks.append(check("ESD.5 rail peak 0-110 ns", values["rail_peak_v"], LIMITS["rail_peak_max_v"]))
        values["pulse_charge_c"] = m["qpulse"]
    elif kind in ("tb1long", "nc2_unpowered"):     # information only: no limit of its own
        values.update(pulse_charge_c=m["qpulse"], gate_at_6us_v=m["gcl_6u"], channel_at_6us_a=m["ids_6u"],
                      gate_at_10us_v=m["gcl_end"])
    elif kind == "nc3":
        checks.append(check("NC.3 path charge 0-110 ns", m["qch"], LIMITS["path_charge_min_c"], "min"))
        checks.append(check("NC.3 ESD.5 rail peak 0-110 ns", values["rail_peak_v"], LIMITS["rail_peak_max_v"]))
        values["pulse_charge_c"] = m["qpulse"]
    elif kind == "nc2open":
        checks.append(check("NC.2 (pulldown open) recovery leakage, largest |supply current| 5-6 us",
                            m["irec"], LIMITS["leakage_max_a"]))
        values.update(recovery_leakage_a=m["irec"], rail_end_v=m["vrail_end"])
    else:
        checks.append(check("recovery leakage, largest |supply current| 5-6 us", m["irec"],
                            LIMITS["leakage_max_a"]))
        checks.append(check("path charge 0-110 ns (discharge NMOS channel)", m["qch"],
                            LIMITS["path_charge_min_c"], "min"))
        values.update(recovery_leakage_a=m["irec"], recovery_last_a=m["irec_last"],
                      supply_1us_a=m["isup_1u"], supply_2us_a=m["isup_2u"], supply_4us_a=m["isup_4u"])
    windows = {"w": LIMITS["hv_gate_pulse_max_v"], "p": LIMITS["hv_gate_max_v"]}
    checks += terminal_checks(m, windows)
    return {"values": values, "checks": checks}


TB4_CHANNEL_CHECK = "|discharge-channel current| 0-100 us"


def evaluate_tb4(m: dict[str, float]) -> dict:
    checks = [check(TB4_CHANNEL_CHECK, m["iramp"], LIMITS["ramp_channel_max_a"]),
              check("late |supply current| 120-130 us", m["ileak"], LIMITS["leakage_max_a"])]
    checks += terminal_checks(m, {"r": LIMITS["hv_gate_max_v"], "h": LIMITS["hv_gate_max_v"]})
    values = {"in_ramp_channel_a": m["iramp"], "post_ramp_channel_a": m["iramp_post"],
              "late_supply_a": m["ileak"], "late_supply_last_a": m["ileak_last"],
              "rail_end_v": m["vrail_end"], "timer_end_v": m["ntri_end"],
              "gate_blip_v": max(m[f"gcl_{t}"] for t in ("5u", "10u", "20u", "50u", "100u", "130u"))}
    values.update({f"supply_{t}_a": m[f"isup_{t}"]
                   for t in ("1u", "10u", "25u", "50u", "75u", "90u", "100u", "110u")})
    return {"values": values, "checks": checks}


def evaluate_standby(m: dict[str, float]) -> dict:
    checks = [check("ESD.9 standby current after 100 us", m["isup"], LIMITS["leakage_max_a"])]
    values = {"standby_current_a": m["isup"], "standby_90us_a": m["isup_90u"],
              "standby_1us_a": m["isup_0u"], "v_gcl": m["vgcl"], "v_ntri": m["vntri"],
              "v_vddio": m["vrail"], "w_ndrv_a": m["w_ndrv"], "w_clamp_a": m["w_clamp"],
              "w_pdrv_a": m["w_pdrv"], "w_rppd_a": m["w_rppd"]}
    values.update({f"{d}_{q}": m[f"{d}_{q}"] for d in DEVICES for q in DIFFERENTIALS[d]})
    for d in DEVICES:
        for q in ("vgs", "vgd"):
            checks.append(check(f"ESD.6 {d} |{q.upper()}| standby", abs(m[f"{d}_{q}"]), LIMITS["hv_gate_max_v"]))
        checks.append(check(f"ESD.7 {d} |VDS| standby", abs(m[f"{d}_vds"]), LIMITS["hv_drain_max_v"]))
    return {"values": values, "checks": checks}


KINDS_PULSE = ("tb1", "nc3", "tb3", "nc2", "tb3_nocff", "tb1long", "nc2_unpowered", "nc2open")


def evaluate(kind: str, m: dict[str, float]) -> dict:
    if kind in KINDS_PULSE:
        return evaluate_pulse(m, kind)
    if kind in ("tb4", "tb4_stretch"):
        return evaluate_tb4(m)
    return evaluate_standby(m)


def required_measurements(kind: str) -> tuple[str, ...]:
    if kind in KINDS_PULSE:
        names = ["qch", "vrail_max", "vrail_min", "vrail_end", "gcl_end", "ntri_end"]
        names += [f"{d}_{q}_{w}_{h}" for d in DEVICES for q in DIFFERENTIALS[d]
                  for w in ("w", "p") for h in ("max", "min")]
        names += (["qpulse"] if kind in ("tb1", "nc3") else ["qpulse", "gcl_6u", "ids_6u"]) \
            if kind in ("tb1", "nc3", "tb1long", "nc2_unpowered") else [
                "irec", "irec_last", "irec_mean", "isup_1u", "isup_2u", "isup_4u"]
        return tuple(names)
    if kind in ("tb4", "tb4_stretch"):
        names = ["iramp", "iramp_post", "ileak", "ileak_last", "ileak_mean", "vrail_end", "ntri_end"]
        names += [f"isup_{t}" for t in ("1u", "10u", "25u", "50u", "75u", "90u", "100u", "110u")]
        names += [f"gcl_{t}" for t in ("5u", "10u", "20u", "50u", "100u", "130u")]
        names += [f"{d}_{q}_{w}_{h}" for d in DEVICES for q in DIFFERENTIALS[d]
                  for w in ("r", "h") for h in ("max", "min")]
        return tuple(names)
    names = ["isup", "isup_90u", "isup_0u", "vgcl", "vntri", "vrail", "w_ndrv", "w_clamp", "w_pdrv", "w_rppd"]
    names += [f"{d}_{q}" for d in DEVICES for q in DIFFERENTIALS[d]]
    return tuple(names)


def cross_check(kind: str, trace: Path) -> dict:
    """The harness extractors on the returned, resampled trace, beside the deck's own values.

    The deck reduces every quantity on the solver's own steps; the trace is
    the same run resampled (1 ns, 2 ns or 50 ns), so its peak can only be
    lower and its charge within a sampling step. Both are recorded; a check
    uses the deck's value.
    """
    time, columns = read_trace(trace)
    if kind in ("tb4", "tb4_stretch"):
        vrail, gcl, ntri, ids, isup = columns[:5]
        cw, sw = LIMITS["tb4_channel_window"], LIMITS["tb4_supply_window"]
        return {"in_ramp_channel_a": extract_clamp.window_abs_max(time, ids, cw).peak_abs,
                "late_supply_a": extract_clamp.window_abs_max(time, isup, sw).peak_abs,
                "rail_peak_v": extract_esd.peak_voltage(time, vrail, (time[0], time[-1])).peak_abs_v}
    vrail, gcl, ntri, ids = columns[:4]
    out = {"path_charge_c": extract_clamp.path_charge(time, ids, STRESS).charge_c,
           "rail_peak_v": extract_esd.peak_voltage(time, vrail, STRESS).peak_abs_v}
    if kind in ("tb3", "nc2", "tb3_nocff", "nc2open"):
        isup = columns[4]
        limits = extract_esd.EsdLimits(gate_voltage_max_v=LIMITS["rail_peak_max_v"],
                                       leakage_max_a=LIMITS["leakage_max_a"])
        result = extract_esd.extract_pulse(time, vrail, isup, stimulus=PULSE,
                                           recovery_window=LIMITS["tb3_recovery_window"], limits=limits)
        out["recovery_leakage_a"] = result.recovery.max_abs_a
        out["harness_verdict"] = {"voltage": result.voltage.passed, "leakage": result.leakage.passed}
    return out


def environment(reports: list[dict], groups: list[str | None] | None = None) -> dict:
    """What the run identifies itself by: engine, klt, worker and job facts.

    An unsharded report holds one remote block; a split deck report holds one
    entry per shard under ``remote.shards``, each carrying its own remote
    block (instance type, runner version, worker environment) under ``remote``.
    ``groups`` names the request group of each report in order; a job then
    lists the group(s) whose units it ran.
    """
    by_job: dict[str, dict] = {}
    env = {"engine_version": None, "klt_version": None, "max_workers": None,
           "jobs": [], "worker_pdk": None, "pdk_stamp_comparison": None}
    for index, report in enumerate(reports):
        label = groups[index] if groups else None
        e = report.get("environment", {})
        for key in ("engine_version", "klt_version", "max_workers"):
            if e.get(key) is not None:
                env[key] = e[key]
        remote = e.get("remote") or {}
        fleet = remote.get("fleet") or remote.get("shards") or [remote]
        for entry in fleet:
            block = {**entry, **entry["remote"]} if entry.get("remote") else entry
            job = block.get("job_id")
            if not job:
                continue
            if job in by_job:
                if label and label not in by_job[job]["groups"]:
                    by_job[job]["groups"].append(label)
                continue
            by_job[job] = {"job_id": job, "instance_type": block.get("instance_type"),
                           "state": block.get("state"), "elapsed_s": block.get("elapsed_seconds"),
                           "lifecycle": block.get("lifecycle"),
                           "runner_klt_version": block.get("runner_klt_version"),
                           "groups": [label] if label else []}
            env["jobs"].append(by_job[job])
            worker = block.get("worker_environment") or {}
            if worker.get("pdk") is not None:
                env["worker_pdk"] = worker["pdk"]
                env["pdk_stamp_comparison"] = (worker.get("pdk_stamp_comparison")
                                               or block.get("pdk_stamp_comparison"))
    return env


def evaluated(r: dict) -> bool:
    """The collector evaluated the committed deck and received its required outputs."""
    return ("values" in r and r.get("status") == "pass" and not r.get("missing")
            and not r.get("simulator_errors") and "deck_sha256_mismatch" not in (r.get("diagnostics") or []))


def mc_examples(results: list[dict]) -> list[dict]:
    """One evaluated standby draw per measured MC corner, preferring mismatch."""
    examples = {}
    for r in results:
        if not r["kind"].startswith("mc") or not evaluated(r):
            continue
        p = r["point"]
        corner = (p["proc"], p["temp_c"], p["res"], p["cap"])
        priority = (p["mode"] != "mm", p.get("replay", False), p["draw"])
        if corner not in examples or priority < examples[corner][0]:
            examples[corner] = (priority, r)
    return [r for _, r in examples.values()]


NO_TRACE_KINDS = ("esd9", "mc_mm", "mc_plain", "mcr_mm", "mcr_plain")


def collect(gen_dir: Path, pairs: list[tuple[Path, Path]], record_dir: Path | None = None) -> dict:
    """``pairs`` are (artifacts dir, report) per request; returns per-unit results."""
    manifest = json.loads((gen_dir / "manifest.json").read_text())
    meta = {u["id"]: u for group in manifest["groups"].values() for u in group}
    group_of = {u["id"]: name for name, group in manifest["groups"].items() for u in group}
    results, reports, labels = [], [], []
    stdout_paths = {}
    for outdir, report_path in pairs:
        opener = gzip.open if report_path.suffix == ".gz" else open
        with opener(report_path, "rt") as handle:
            report = json.load(handle)
        reports.append(report)
        units = report.get("units", [])
        labels.append(group_of[units[0]["id"]] if units else None)
        for unit in units:
            uid = unit["id"]
            point = meta[uid]["point"]
            kind = meta[uid]["kind"]
            stdout = outdir / uid / "stdout.bin"
            stdout_paths[uid] = stdout
            text = stdout.read_text(errors="replace") if stdout.exists() else ""
            m = parse_measurements(text)
            errors = [e.strip() for e in _ERROR_RE.findall(text)][:4]
            missing = sorted(name for name in required_measurements(kind) if name not in m)
            # The worker digests the deck it ran; a digest that is not the
            # manifest's means the unit is not evidence of the committed deck.
            ran = unit.get("deck_sha256")
            deck_mismatch = ran is not None and ran != meta[uid]["deck_sha256"]
            entry = {"id": uid, "kind": kind, "point": point, "status": unit.get("status"),
                     "exit_code": unit.get("exit_code"), "timed_out": unit.get("timed_out"),
                     "duration_s": unit.get("duration_s"),
                     "diagnostics": [d.get("code") for d in (unit.get("diagnostics") or [])],
                     "deck_sha256": ran, "missing": missing, "simulator_errors": errors}
            if deck_mismatch:
                entry["diagnostics"].append("deck_sha256_mismatch")
            trace = outdir / uid / "out" / "trace.csv"
            if kind not in NO_TRACE_KINDS:
                entry["trace"] = str(trace) if trace.exists() else None
            if entry["status"] == "pass" and not missing and not errors and not deck_mismatch:
                entry.update(evaluate(kind, m))
                entry["pass"] = all(c["pass"] for c in entry["checks"])
                if kind not in NO_TRACE_KINDS:
                    if trace.exists():
                        entry["harness"] = cross_check(kind, trace)
                    else:
                        entry["pass"] = False
                        entry["missing"].append("trace.csv")
            else:
                entry["pass"] = False
            entry["measurements"] = m
            results.append(entry)
    if record_dir is not None:
        for example in mc_examples(results):
            uid = example["id"]
            deck = gen_dir / f"{uid}.spice"
            if sha256_file(deck) != meta[uid]["deck_sha256"]:
                raise ValueError(f"{deck} differs from the manifest")
            (record_dir / "decks").mkdir(parents=True, exist_ok=True)
            (record_dir / "logs").mkdir(parents=True, exist_ok=True)
            shutil.copyfile(deck, record_dir / "decks" / deck.name)
            shutil.copyfile(stdout_paths[uid], record_dir / "logs" / f"{uid}.stdout.txt")
    return {"results": results, "environment": environment(reports, labels)}


# ----------------------------------------------------------------- reuse

CARRIED_FILES = ("submit.txt", "attach.txt", "report.json.gz")


def verify_manifest(manifest: dict) -> None:
    """The manifest is this checkout's plan before anything is collected against it.

    Its DUT and spec digests are the files'; every group it lists is what
    ``plan()`` renders now, deck for deck, so the decks name the model and
    OSDI files of ``sim/pdk.json`` and the DUT they include by path is the
    committed one.
    """
    if manifest["dut_sha256"] != sha256_file(REPO / "design" / DUT_FILE):
        raise ValueError("the manifest's DUT digest is not design/io_clamp_vddio.spice")
    if manifest["spec_sha256"] != sha256_file(REPO / SPEC_FILE):
        raise ValueError("the manifest's spec digest is not spec/io-ring.md")
    rendered = {u.id: u for units in plan(set(manifest["groups"])).values() for u in units}
    for name, units in manifest["groups"].items():
        ids = {u["id"] for u in units}
        if [u["id"] for u in units] != [uid for uid in rendered if uid in ids]:
            raise ValueError(f"group {name} of the manifest is not the plan")
        for entry in units:
            unit = rendered[entry["id"]]
            if (entry["deck_sha256"] != sha256_text(unit.deck) or entry["kind"] != unit.kind
                    or entry["point"] != unit.point):
                raise ValueError(f"deck {entry['id']} of the manifest is not what the code renders")


def read_json(path: Path) -> dict:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt") as handle:
        return json.load(handle)


def stamp_status(env: dict) -> str | None:
    """The worker's PDK stamp comparison as it reports it: a status word, or an object holding one."""
    comparison = env.get("pdk_stamp_comparison")
    return comparison.get("status") if isinstance(comparison, dict) else comparison


def environments_differ(*envs: dict) -> list[str]:
    """Why the runs behind these environment blocks are not comparable; empty when they are.

    The simulator version and the PDK the worker observed (variant, stamp,
    install) must be the same, and every worker must have found its PDK
    equal to the pinned release. The klt version is reported, not compared.
    """
    out = []
    for env in envs:
        if stamp_status(env) != "match":
            out.append(f"PDK stamp comparison {json.dumps(env.get('pdk_stamp_comparison'))} is not a match")
    picks = [("simulator version", lambda env: env.get("engine_version")),
             ("PDK variant", lambda env: (env.get("worker_pdk") or {}).get("variant")),
             ("PDK stamp", lambda env: (env.get("worker_pdk") or {}).get("stamp_sha256")),
             ("PDK install", lambda env: ((env.get("worker_pdk") or {}).get("install") or {}).get("sha256"))]
    for name, pick in picks:
        values = [pick(env) for env in envs]
        if len(set(json.dumps(v) for v in values)) > 1:
            out.append(f"{name} differs: {values}")
    return out


def unit_shape(units: list[dict]) -> list[tuple]:
    """What makes a planned unit the same unit in two manifests."""
    return [(u["id"], u["kind"], u["deck_sha256"], json.dumps(u["point"], sort_keys=True)) for u in units]


def reuse(source_dir: Path, groups: list[str], manifest: dict, gen_dir: Path, record_dir: Path,
          against: dict | None = None) -> tuple[list[dict], dict]:
    """The evaluated units of ``groups`` as an earlier record holds them, when that record ran this plan.

    Compatibility comes first, and a difference in the plan refuses the
    whole source: the source manifest's DUT and spec digests, seed base and
    draw count equal this plan's; group for group, the source planned the
    same units with the same decks, kinds and points and submitted the same
    request. Then, unit by unit, a result is taken only if it was evaluated
    there from the deck the worker digested as this plan's, this code
    reproduces its checks and values from its stored measurements, and a
    kind that returns a trace was cross-checked on it there. Nothing is
    re-run or re-evaluated: the results are copied as they stand, each
    tagged with its source. Against ``against``, this run's environment, the
    simulator and the worker PDK must be the same when it holds a job; with
    no job of its own nothing is compared and nothing is claimed. Only once
    every check has passed is anything written: the source's submit log,
    attach output and report of each group, the trace of each representative
    deck and the Monte Carlo example decks and logs are carried into
    ``record_dir`` byte for byte, and the source itself is not touched. A
    unit the source did not evaluate is not reused, and named.
    """
    source_dir, record_dir = Path(source_dir), Path(record_dir)
    source_id = source_dir.name
    source_manifest = json.loads((source_dir / "manifest.json").read_text())
    for key in ("dut_sha256", "spec_sha256", "seed_base", "n_draws"):
        if source_manifest[key] != manifest[key]:
            raise ValueError(f"record {source_id} planned another {key}: {source_manifest[key]}")
    payload = json.loads((source_dir / "results.json").read_text())
    held = {r["id"]: r for r in payload["results"]}
    block = {"record": source_id, "groups": list(groups), "units": 0, "jobs": [], "carried": {},
             "traces": [], "examples": [], "not_evaluated": [], "environment": payload.get("environment") or {}}
    block["environment_identical"] = None
    if (against or {}).get("jobs"):
        differences = environments_differ(against, block["environment"])
        if differences:
            raise ValueError(f"record {source_id} ran under another environment: " + "; ".join(differences))
        block["environment_identical"] = True
    committed = {j["job_id"] for j in block["environment"].get("jobs") or []}
    carry: list[tuple[Path, Path]] = []
    results, kinds_seen = [], set()
    for group in groups:
        planned, source_planned = manifest["groups"][group], source_manifest["groups"].get(group)
        if source_planned is None or unit_shape(source_planned) != unit_shape(planned):
            raise ValueError(f"record {source_id} planned another {group} group")
        committed_request = next((source_dir / "klt").glob(f"{group}.request.json*"), None)
        if committed_request is None:
            raise ValueError(f"record {source_id} keeps no {group} request")
        if read_json(committed_request) != read_json(gen_dir / f"{group}.request.json"):
            raise ValueError(f"record {source_id} submitted another {group} request")
        for suffix in CARRIED_FILES:
            path = source_dir / "klt" / f"{group}.{suffix}"
            if path.is_file():
                carry.append((path, record_dir / "klt" / path.name))
                block["carried"][path.name] = sha256_file(path)
        report_path = source_dir / "klt" / f"{group}.report.json.gz"
        if report_path.is_file():
            block["jobs"] += environment([read_json(report_path)], [group])["jobs"]
        for entry in planned:
            r = held.get(entry["id"])
            if r is None or not evaluated(r) or r.get("deck_sha256") != entry["deck_sha256"]:
                block["not_evaluated"].append(entry["id"])
                continue
            fresh = evaluate(r["kind"], r["measurements"])
            if fresh["checks"] != r["checks"] or fresh["values"] != r["values"]:
                raise ValueError(f"record {source_id}: {r['id']} was evaluated under other checks")
            if r["kind"] not in NO_TRACE_KINDS and "harness" not in r:
                raise ValueError(f"record {source_id}: {r['id']} was not cross-checked on its trace")
            results.append(dict(r, source=source_id))
            if r["kind"] not in kinds_seen and r["kind"] not in NO_TRACE_KINDS:
                kinds_seen.add(r["kind"])
                trace = source_dir / "traces" / f"{r['id']}.csv.gz"
                if trace.is_file():
                    carry.append((trace, record_dir / "traces" / trace.name))
                    block["traces"].append(trace.name)
    unknown = [j["job_id"] for j in block["jobs"] if j["job_id"] not in committed]
    if unknown:
        raise ValueError(f"record {source_id}: report job(s) {unknown} are not among its committed jobs")
    # The Monte Carlo example decks and worker logs the collector would have
    # archived had those units run here, from the source where it kept them.
    for example in mc_examples(results):
        uid = example["id"]
        deck = next(p for p in (source_dir / "decks" / f"{uid}.spice", gen_dir / f"{uid}.spice") if p.is_file())
        if sha256_file(deck) != example["deck_sha256"]:
            raise ValueError(f"record {source_id}: example deck {uid} is not the deck that ran")
        carry.append((deck, record_dir / "decks" / deck.name))
        log = source_dir / "logs" / f"{uid}.stdout.txt"
        if log.is_file():
            carry.append((log, record_dir / "logs" / log.name))
        block["examples"].append(uid)
    for source, destination in carry:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
    block["units"] = len(results)
    return results, block


# ----------------------------------------------------------------- trace

def read_trace(path: Path) -> tuple[list[float], list[list[float]]]:
    """A transient ``wrdata`` file contains a (time, value) pair for each vector."""
    rows = []
    with path.open() as handle:
        for row in csv.reader(handle, delimiter=" ", skipinitialspace=True):
            cells = [c for c in row if c]
            if cells:
                rows.append([float(c) for c in cells])
    if not rows:
        raise ValueError(f"{path}: empty trace")
    return [r[0] for r in rows], [[r[c] for r in rows] for c in range(1, len(rows[0]), 2)]


def digest(values: list[float]) -> dict | None:
    """N, mean, sample sigma, minimum and maximum; ``None`` for no values."""
    n = len(values)
    if n == 0:
        return None
    mean = math.fsum(values) / n
    var = math.fsum((v - mean) ** 2 for v in values) / (n - 1) if n > 1 else 0.0
    return {"n": n, "mean": mean, "sigma": math.sqrt(var), "min": min(values), "max": max(values)}


def planned_replays_match(replays: list[dict], seed_base: int) -> bool:
    seeds = sorted(r["seed"] for r in replays)
    return seeds == [seed_base + i for i in REPLAY_DRAWS] and all(r["identical"] for r in replays)


def monte_carlo(results: list[dict], seed_base: int = SEED_BASE) -> dict:
    """MC.4-MC.7 and NC.5 on the Monte Carlo units of one resistor corner."""
    out = {}
    planned_seeds = set(range(seed_base, seed_base + N_DRAWS))
    replay_seeds = {seed_base + i for i in REPLAY_DRAWS}
    for res in RESISTORS:
        block = {}
        matched_mm = {}
        for tag in ("mm", "plain"):
            draws = [r for r in results if r["kind"] == f"mc_{tag}" and r["point"]["res"] == res]
            replays = [r for r in results if r["kind"] == f"mcr_{tag}" and r["point"]["res"] == res]
            by_seed = {r["point"]["seed"]: r for r in draws}
            ok = [r for r in draws if evaluated(r)]
            current = [r["values"]["standby_current_a"] for r in ok]
            block[tag] = {
                "n_planned": N_DRAWS, "n_ok": len(ok), "n_pass": sum(r["pass"] for r in ok),
                "seeds_unique": len(by_seed) == len(draws),
                "seeds_as_planned": len(draws) == N_DRAWS and by_seed.keys() == planned_seeds,
                "standby_current_a": digest(current) if current else None,
                "witness": {name: digest([r["values"][f"{name}_a"] for r in ok])
                            for name in WITNESSES},
                "replay": [],
            }
            for rep in replays:
                seed = rep["point"]["seed"]
                first = by_seed.get(seed)
                same = (first is not None and first["pass"] and rep["pass"]
                        and evaluated(first) and evaluated(rep)
                        and first["measurements"] == rep["measurements"])
                block[tag]["replay"].append({"seed": seed, "identical": same,
                                             "first_pass": bool(first and first["pass"]),
                                             "replay_pass": rep["pass"]})
                if tag == "mm" and same and seed in replay_seeds:
                    matched_mm[seed] = rep["values"]
        mm, plain = block["mm"], block["plain"]
        plain_ok = [r for r in results if r["kind"] == "mc_plain" and r["point"]["res"] == res and evaluated(r)]
        plain_first = plain_ok[0]["measurements"] if plain_ok else {}
        invariant = (plain["seeds_as_planned"] and len(plain_ok) == N_DRAWS
                     and all(r["measurements"] == plain_first for r in plain_ok))
        distinct = {name: bool(mm["witness"][name]) and mm["witness"][name]["min"] != mm["witness"][name]["max"]
                    for name in WITNESSES}
        # MC.7 allows each witness its own pair of distinct, reproduced seeds.
        selected = {}
        for name in WITNESSES:
            seeds_by_value = {}
            for seed in sorted(matched_mm):
                seeds_by_value.setdefault(matched_mm[seed][f"{name}_a"], seed)
            seeds = list(seeds_by_value.values())
            selected[name] = seeds[:2] if len(seeds) >= 2 else []
        block["control"] = {
            "plain_all_seeds_identical": invariant,
            "plain_n_ok": len(plain_ok),
            "mm_witness_distinct": distinct,
            "mm_all_witnesses_vary": all(distinct.values()),
            "selected_witness_seeds": selected,
            "replays_identical": planned_replays_match(mm["replay"], seed_base),
            "plain_replays_identical": planned_replays_match(plain["replay"], seed_base),
        }
        ctrl = block["control"]
        ctrl["pass"] = (mm["seeds_as_planned"] and mm["n_ok"] == N_DRAWS
                        and ctrl["plain_all_seeds_identical"] and ctrl["mm_all_witnesses_vary"]
                        and all(selected.values()) and ctrl["replays_identical"] and ctrl["plain_replays_identical"])
        block["pass"] = ctrl["pass"] and mm["n_pass"] == plain["n_pass"] == N_DRAWS
        out[res] = block
    return out


# ----------------------------------------------------------------- helpers

def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def git_head() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True,
                              text=True, check=True).stdout.strip()
    except Exception:  # pragma: no cover - outside a checkout
        return "unknown"


def main(argv: list[str]) -> int:
    if len(argv) >= 3 and argv[1] == "gen":
        only = None
        if len(argv) == 5 and argv[3] == "--only":
            only = set(argv[4].split(","))
        elif len(argv) != 3:
            print(__doc__)
            return 2
        manifest = generate(Path(argv[2]), only)
        print(json.dumps({"outdir": argv[2], "dut_sha256": manifest["dut_sha256"],
                          "groups": {k: len(v) for k, v in manifest["groups"].items()}}, indent=1))
        return 0
    if len(argv) == 5 and argv[1] == "probe":
        gen_dir, out_dir, uid = Path(argv[2]), Path(argv[3]), argv[4]
        units = {u.id: u for group in plan().values() for u in group}
        unit = units[uid]
        gen_dir.mkdir(parents=True, exist_ok=True)
        (gen_dir / DUT_FILE).write_text((REPO / "design" / DUT_FILE).read_text())
        (gen_dir / f"{uid}.spice").write_text(unit.deck)
        request = gen_dir / f"probe_{uid}.request.json"
        request.write_text(json.dumps(request_for([unit], 1), indent=1) + "\n")
        cmd = ["klt", "sim", str(request), "--backend", "local", "-o", str(out_dir / uid),
               "--report-out", str(out_dir / f"{uid}.report.json")]
        print(" ".join(cmd), file=sys.stderr)
        return subprocess.run(cmd).returncode
    if len(argv) >= 4 and argv[1] == "collect":
        gen_dir, record_dir = Path(argv[2]), Path(argv[3])
        manifest = json.loads((gen_dir / "manifest.json").read_text())
        verify_manifest(manifest)
        pairs, reused = [], []
        rest = argv[4:]
        while rest:
            if rest[0] == "--reuse":          # --reuse <record-dir>=<group,group...>
                source, _, names = rest[1].partition("=")
                reused.append((Path(source), names.split(",")))
                rest = rest[2:]
                continue
            outdir, _, report = rest[0].partition("=")
            pairs.append((Path(outdir), Path(report)))
            rest = rest[1:]
        record_dir.mkdir(parents=True, exist_ok=True)
        (record_dir / "klt").mkdir(exist_ok=True)
        collected = collect(gen_dir, pairs, record_dir)
        env = collected["environment"]
        results, sources = collected["results"], {}
        for source_dir, names in reused:
            taken, block = reuse(source_dir, names, manifest, gen_dir, record_dir, against=env)
            sources[source_dir.name] = block
            results += taken
        # Exactly one result per unit, in the plan's order whatever order the
        # reports and the reused records listed theirs in.
        order = {u["id"]: i for i, u in enumerate(u for units in manifest["groups"].values() for u in units)}
        seen = Counter(r["id"] for r in results)
        doubled = sorted(uid for uid, n in seen.items() if n > 1)
        if doubled:
            raise ValueError(f"units with more than one result: {doubled[:6]}")
        results.sort(key=lambda r: order[r["id"]])
        header = manifest_header(gen_dir / "manifest.json")
        mc = monte_carlo(results, header["seed_base"])
        payload = {"manifest": header,
                   "environment": env,
                   "results": results, "monte_carlo": mc}
        if sources:
            payload["sources"] = sources
        record_dir.mkdir(parents=True, exist_ok=True)
        (record_dir / "results.json").write_text(json.dumps(payload, indent=1) + "\n")
        print(json.dumps({"units": len(results),
                          "passed": sum(1 for r in results if r["pass"]),
                          "failed": sum(1 for r in results if not r["pass"]),
                          "reused": {name: b["units"] for name, b in sources.items()},
                          "mc": {res: {"pass": b["pass"], "mm_pass": b["mm"]["n_pass"]}
                                 for res, b in mc.items()}}, indent=1))
        return 0
    if len(argv) == 3 and argv[1] == "record":
        from clamp_record import write_record
        write_record(Path(argv[2]))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
