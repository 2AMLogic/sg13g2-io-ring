#!/usr/bin/env python3
"""TB.7 on the extracted analog pad cells: ``PAD`` capacitance against GE.8.

For each committed cell, ``klt extract --parasitics`` (``PAD`` and ``A`` as
critical nets, so their same-layer coupling is modelled) gives the devices and
the lumped interconnect R and C. The connectivity is first checked against the
design (ESD.1). The netlist is then simulated in ngspice with the pinned PDK
models at ``tt_25C_nn``: 1 MHz, 10 mV AC at ``PAD`` at 0 V, ``VDDIO``/2 and
``VDDIO``; rails AC grounded, ``VSS`` = ``VSSIO`` = substrate = 0 V, ``A``
unloaded. ``C = Im(I/V) / (2 pi f)``, current positive into the cell.

Three copies of each netlist are measured:

- ``extracted`` -- everything the extraction reports: **the TB.7 reading**;
- ``control`` -- the same plus 100 fF from ``PAD`` to the substrate inside the
  DUT, which must read 100 fF higher;
- ``devices`` -- the extracted capacitors removed, to show what the
  interconnect adds.

One corner, one ``ngspice -b`` run. Exit status: 0 when the measurement ran and
its control passed, whatever the GE.8 outcome; 1 otherwise.

Usage::

    python3 layout/analog_pad_cap.py --pdk-dir <pdk>/ihp-sg13g2 [-o RECORD.json] [--klt CMD]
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
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

import analog_pads
import check_analog_pads
import run_native_drc
import toolchain_pin

LAYOUT_DIR = Path(__file__).resolve().parent
REPO = LAYOUT_DIR.parent
sys.path.insert(0, str(REPO / "sim"))

from harness.extract_pad import CapacitanceLimits, extract_pad_capacitance  # noqa: E402
from measurements import parse_measurements  # noqa: E402

SCHEMA = "sg13g2-io-ring/analog-pad-capacitance-record/1"
SOURCES = ("analog_pads.py", "analog_pad_cap.py", "check_analog_pads.py", "toolchain_pin.py")
LIMIT_F = {"io_ana": 350e-15, "io_ana_lc": 150e-15}  # GE.8, proposed
VDD, VDDIO = 1.2, 3.3  # supply code nn
TEMP_C = 25
BIASES = {"0 V": 0.0, "VDDIO/2": VDDIO / 2, "VDDIO": VDDIO}
FREQUENCY_HZ = 1e6
AC_V = 0.01
CONTROL_F = 100e-15
CONTROL_TOL_F = 0.1e-15
VARIANTS = ("extracted", "control", "devices")
GLOBAL_SUBSTRATE = ".global vsubs"

OMITTED = (
    "coupling between conductors on non-adjacent metal levels (for example the TopMetal2 strap over the "
    "Metal2 to Metal5 rail buses)",
    "shielding: a conductor's substrate capacitance is charged in full even where other metal lies between",
    "same-layer coupling of nets other than PAD and A",
    "parasitics of diffusion, poly and contacts, beyond what the diode and rppd models contain",
    "any capacitance to passivation, bond wire, package or a neighbouring cell",
    "calibration: the deck's coefficients are transcribed from the PDK's magic technology file, nominal "
    "corner, and klt describes them as order-of-magnitude and uncalibrated to silicon",
    "diode spread and forward behaviour: the diode models are typical-only and intended for reverse bias",
)


def _lw_um(area_um2: float, perimeter_um: float) -> tuple[float, float]:
    """The sides of a rectangle from its area and perimeter, shorter first."""
    half = perimeter_um / 2
    root = math.sqrt(max(half * half - 4 * area_um2, 0.0))
    return round((half - root) / 2, 3), round((half + root) / 2, 3)


def simulation_netlist(text: str, name: str, variant: str = "extracted") -> tuple[list[str], str]:
    """The extracted netlist as an ngspice subcircuit ``name``: pins, then text.

    Device cards become calls of the PDK subcircuits with the **extracted**
    sizes. The deck emits the common substrate declaration once for all copies.
    """
    if variant not in VARIANTS:
        raise ValueError(f"unknown TB.7 variant {variant!r}")
    pins: list[str] = []
    body: list[str] = []
    has_substrate = False
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("*"):
            continue
        words = line.split()
        if " ".join(words).lower() == GLOBAL_SUBSTRATE:
            has_substrate = True
        elif words[0] == ".SUBCKT":
            pins = words[2:]
            body.append(f".subckt {name} {' '.join(pins)}")
        elif words[0] == ".ENDS":
            if variant == "control":
                body.append(f"Ctb7_control PAD vsubs {CONTROL_F:g}")
            body.append(f".ends {name}")
        elif words[0].startswith("D$"):
            anode, cathode, model = words[1:4]
            size = dict(w.split("=") for w in words[4:])
            w, l = _lw_um(float(size["A"].rstrip("P")), float(size["P"].rstrip("U")))
            body.append(f"XD{words[0][2:]} {anode} {cathode} {model} w={w:g}u l={l:g}u")
        elif words[0].startswith("X$") and "rppd" in words:
            size = dict(w.split("=") for w in words if "=" in w)
            body.append(f"XR{words[0][2:]} {' '.join(words[1:4])} rppd "
                        f"w={size['W'].rstrip('U')}u l={size['L'].rstrip('U')}u")
        elif words[0][0] in "RC" and len(words) == 4:
            if variant != "devices" or words[0][0] != "C":
                body.append(line)
        else:
            raise ValueError(f"unexpected card in the extracted netlist: {line!r}")
    if not pins:
        raise ValueError("no subcircuit in the extracted netlist")
    if not has_substrate:
        raise ValueError(f"missing {GLOBAL_SUBSTRATE} in the extracted netlist")
    return pins, "\n".join(body) + "\n"


def deck(netlists: dict[str, str], pdk_dir: Path) -> str:
    """One deck: every cell, bias and variant, each with its own ``PAD`` source."""
    pdk = json.loads((REPO / "sim" / "pdk.json").read_text())
    lines = [
        "* analog pad TB.7 on extracted netlists",
        f'.lib "{pdk_dir}/{pdk["model_libs"]["res"]}" res_typ',
        f'.lib "{pdk_dir}/libs.tech/ngspice/models/cornerDIO.lib" dio_tt',
        f".temp {TEMP_C}",
        GLOBAL_SUBSTRATE,
        f"Vvdd vdd 0 {VDD}", f"Vvddio vddio 0 {VDDIO}",
        "Vvss vss 0 0", "Vvssio vssio 0 0", "Vvsubs vsubs 0 0",
    ]
    cards = {"PAD": "pad", "VDD": "vdd", "VSS": "vss", "VDDIO": "vddio", "VSSIO": "vssio", "A": "a"}
    tags = []
    for cell, text in netlists.items():
        for variant in VARIANTS:
            name = f"{cell}_{variant}"
            pins, subckt = simulation_netlist(text, name, variant)
            lines.append(subckt)
            for i, bias in enumerate(BIASES.values()):
                t = f"{cell}_{i}_{variant}"
                tags.append(t)
                nodes = {"PAD": f"p_{t}", "A": f"a_{t}"}
                connect = " ".join(nodes.get(pin, cards[pin]) for pin in pins)
                lines += [f"V{t} p_{t} 0 dc {bias:g} ac {AC_V}",
                          f"X{t} {connect} {name}"]
    lines += [".control", *(f"pre_osdi '{pdk_dir}/{path}'" for path in pdk["osdi"]),
              "set num_threads=1", "set numdgt=10", "option reltol=1e-6 abstol=1e-18",
              f"ac lin 1 {FREQUENCY_HZ:g} {FREQUENCY_HZ:g}"]
    for t in tags:
        for part, function in (("re", "real"), ("im", "imag")):
            lines += [f"let m_{part}_{t} = {function}(-i(v{t}))", f"print m_{part}_{t}"]
    return "\n".join([*lines, ".endc", ".end", ""])


def evaluate(measured: dict[str, float], cells: Sequence[str]) -> dict:
    """Capacitance per variant and bias, the control, and the GE.8 comparison."""
    out = {}
    for cell in cells:
        limit = CapacitanceLimits(LIMIT_F[cell])
        farads = {
            variant: {
                label: extract_pad_capacitance(
                    FREQUENCY_HZ, AC_V,
                    complex(measured[f"re_{cell}_{i}_{variant}".lower()], measured[f"im_{cell}_{i}_{variant}".lower()]),
                    limits=limit,
                ).c_pad_f
                for i, label in enumerate(BIASES)
            }
            for variant in VARIANTS
        }
        rise = [farads["control"][b] - farads["extracted"][b] for b in BIASES]
        worst = max(farads["extracted"].values())
        control_pass = all(abs(r - CONTROL_F) <= CONTROL_TOL_F for r in rise)
        out[cell] = {
            "capacitance_ff": {v: {b: round(c * 1e15, 3) for b, c in row.items()} for v, row in farads.items()},
            "control_rise_ff": [round(r * 1e15, 4) for r in rise],
            "control_pass": control_pass,
            "largest_ff": round(worst * 1e15, 3),
            "limit_ff": round(LIMIT_F[cell] * 1e15, 3),
            "margin_ff": round((LIMIT_F[cell] - worst) * 1e15, 3),
            "ge8": "not established" if not control_pass else ("pass" if worst <= LIMIT_F[cell] else "fail"),
        }
    return out


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(klt: Sequence[str], pdk_dir: Path, out: Path, ngspice: str) -> dict:
    pin = toolchain_pin.load_pin()
    toolchain_pin.ensure_capabilities(klt, pin=pin)
    version = run_native_drc.klt_build(klt, pin)
    pdk = run_native_drc.load_pin()
    marker = next((p for p in (pdk_dir / ".fetched-version", pdk_dir.parent / ".fetched-version") if p.is_file()), None)
    if marker is None or marker.read_text().strip().lstrip("v") != pdk.pdk_release.lstrip("v"):
        raise RuntimeError(f"{pdk_dir} is not marked as PDK release {pdk.pdk_release}")
    sim_pdk = json.loads((REPO / "sim" / "pdk.json").read_text())
    models = [sim_pdk["model_libs"]["res"], "libs.tech/ngspice/models/cornerDIO.lib",
              "libs.tech/ngspice/models/diodes.lib", *sim_pdk["osdi"]]
    record = {
        "schema": SCHEMA,
        "exploratory": "exploratory: GE.8 and TB.7 are proposed; this record claims no spec row",
        "generated_utc": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
        "klt": {"version": version["version"], "git_commit": version["git_commit"]},
        "pdk": {"release": pdk.pdk_release, "commit": pdk.pdk_commit,
                "model_sha256": {m: _sha256(pdk_dir / m) for m in models}},
        "spec_sha256": _sha256(REPO / "spec" / "io-ring.md"),
        "source_sha256": {name: _sha256(LAYOUT_DIR / name) for name in SOURCES},
        "conditions": {"point": "tt_25C_nn, res_typ, dio_tt", "frequency_hz": FREQUENCY_HZ, "ac_v": AC_V,
                       "vdd_v": VDD, "vddio_v": VDDIO, "biases_v": BIASES,
                       "substrate": "global vsubs held at 0 V DC and AC", "a": "unloaded",
                       "control": "100 fF between PAD and vsubs inside the DUT"},
        "omitted_by_extraction": list(OMITTED),
        "cells": {},
    }
    netlists = {}
    with tempfile.TemporaryDirectory() as scratch_dir:
        scratch = Path(scratch_dir)
        for cell in analog_pads.CELLS:
            path = (out / "cells" / f"{cell}.gds").resolve()
            netlist = scratch / f"{cell}.cir"
            report = check_analog_pads._klt_json(klt, [
                "extract", str(path), "--deck", "sg13g2", "--parasitics",
                "--critical-net", "PAD", "--critical-net", "A", "-o", str(netlist)])
            _, problems = check_analog_pads.judge_nets(analog_pads.read_design(cell), report)
            if problems:
                raise RuntimeError(f"{cell}: extracted connectivity does not match ESD.1: {'; '.join(problems)}")
            netlists[cell] = netlist.read_text()
            resistors = [d["params"]["r_ohm"] for d in report["devices"] if d["class"] == "rppd"]
            nets = {n["net"]: n for n in report["parasitics"]["nets"]}
            record["cells"][cell] = {
                "layout_sha256": _sha256(path),
                "deck_content_hash": report["provenance"]["deck"]["content_hash"],
                "resistor_extracted_ohm": resistors[0],
                "interconnect": {
                    name: {"capacitance_to_substrate_ff": round(nets[name]["capacitance_ff"], 3),
                           "series_resistance_ohm": round(nets[name]["resistance_ohm"], 3),
                           "coupled_ff": {c["net"]: round(c["capacitance_ff"], 3) for c in nets[name]["coupled"]}}
                    for name in ("PAD", "A")
                },
                "netlist": netlists[cell].splitlines(),
            }
        text = deck(netlists, pdk_dir.resolve())
        (scratch / "tb7.spice").write_text(text)
        done = subprocess.run([ngspice, "-n", "-b", "tb7.spice"], cwd=scratch,
                              capture_output=True, text=True, check=False, timeout=300)
        if done.returncode != 0:
            raise RuntimeError(f"ngspice exited {done.returncode}: {(done.stdout + done.stderr)[-1500:]}")
        banner = subprocess.run([ngspice, "--version"], capture_output=True, text=True, check=False).stdout
        record["ngspice"] = next((line.strip("* ") for line in banner.splitlines() if "ngspice-" in line), banner)
        measured = parse_measurements(done.stdout)
    for cell, result in evaluate(measured, analog_pads.CELLS).items():
        record["cells"][cell].update(result)
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extracted PAD capacitance of the analog pad cells (TB.7).")
    parser.add_argument("--dir", type=Path, default=analog_pads.DEFAULT_OUT, help="directory of the streams")
    parser.add_argument("--pdk-dir", type=Path, required=True, help="the ihp-sg13g2 variant directory")
    parser.add_argument("-o", "--output", type=Path, help="write the record here; never overwrites")
    parser.add_argument("--klt", default="klt", help="command that runs klt (default: klt)")
    parser.add_argument("--ngspice", default="ngspice", help="the ngspice binary")
    args = parser.parse_args(argv)
    try:
        record = run(shlex.split(args.klt), args.pdk_dir, args.dir, args.ngspice)
        if args.output:
            with open(args.output, "x") as handle:
                handle.write(json.dumps(record, indent=1) + "\n")
    except (toolchain_pin.PinError, run_native_drc.NativeDrcError, RuntimeError, ValueError, KeyError,
            OSError, subprocess.TimeoutExpired) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    for cell, result in record["cells"].items():
        print(f"{cell}: R = {result['resistor_extracted_ohm']:.1f} ohm, C = {result['capacitance_ff']}")
        print(f"  largest {result['largest_ff']} fF against {result['limit_ff']} fF: GE.8 {result['ge8']}"
              f" (margin {result['margin_ff']} fF); control {'pass' if result['control_pass'] else 'FAIL'}")
    return 0 if all(r["control_pass"] for r in record["cells"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
