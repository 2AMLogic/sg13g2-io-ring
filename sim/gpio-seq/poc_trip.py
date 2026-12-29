#!/usr/bin/env python3
"""Trip point of ``io_gpio_poc``, the core-supply detector of ``io_gpio`` (issue #91).

    python3 poc_trip.py gen <gen-dir>
    klt sim <gen-dir>/poc.request.json --backend batch --wait-for-capacity 600 \\
        -o <out> --format json --report-out <report>
    python3 poc_trip.py collect <gen-dir> <report> <out> <record-dir>

One DC sweep of VDD per point of the sequencing bench, the detector alone. The trip
is the VDD at which ``poc`` falls through VDDIO/2; ``ivddio`` is the detector's
current with VDD at the corner's value.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import seq_bench as sb
from seq_bench import DUT, g


def deck(point: str) -> str:
    proc, temp, code = g.parse_corner_name(point)
    vdd, vddio = g.SUPPLIES[code]
    return "\n".join([
        f"* poc_trip {point} (sim/gpio-seq/poc_trip.py)", *sb.model_lines(proc), f".temp {temp:g}",
        f".include {DUT}",
        "VVDD vdd 0 0", f"VVDDIO vddio 0 {vddio:g}", "XDUT poc vdd vddio 0 io_gpio_poc", ".control",
        *[f"pre_osdi '{sb.PDK_REL}/libs.tech/ngspice/osdi/{n}.osdi'"
          for n in ("psp103", "psp103_nqs", "r3_cmc", "mosvar")],
        f"dc VVDD 0 {vdd:g} 0.002",
        f"meas dc trip when v(poc)={vddio / 2:g} fall=1",
        f"meas dc ivddio find i(VVDDIO) at={vdd:g}",
        ".endc", ".end", ""])


def gen(outdir: Path) -> None:
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / DUT).write_bytes(g.DESIGN.read_bytes())
    decks = []
    for point in sb.points_all():
        (outdir / f"{point}.spice").write_text(deck(point), encoding="utf-8")
        decks.append({"id": point, "deck": f"{point}.spice", "inputs": [DUT], "timeout_s": 60})
    request = {"backend": "batch", "models": {"pdk": sb.PDK["default_variant"]}, "decks": decks,
               "options": {"max_workers": 16}}
    (outdir / "poc.request.json").write_text(json.dumps(request, indent=1) + "\n", encoding="utf-8")


def collect(gendir: Path, report: Path, arts: Path, record: Path) -> None:
    rep = g.load_report(report)
    rows = []
    for point in sb.points_all():
        out = arts / point / "stdout.bin"
        text = out.read_text(errors="replace") if out.is_file() else ""
        m = {k: float(v) for k, v in re.findall(r"^(trip|ivddio)\s*=\s*(\S+)", text, re.M)}
        rows.append([f"`{point}`", f"{m['trip']:.3f}" if "trip" in m else "not run",
                     f"{-m['ivddio']:.3g}" if "ivddio" in m else "not run"])
    trips = [float(r[1]) for r in rows if r[1] != "not run"]
    currents = [float(r[2]) for r in rows if r[2] != "not run"]
    record.mkdir(parents=True, exist_ok=False)
    (record / "decks").mkdir()
    for name in (DUT, "tt_25C_ll.spice", "poc.request.json"):
        (record / "decks" / name).write_bytes((gendir / name).read_bytes())
    (record / "report.json").write_text(json.dumps(rep) + "\n", encoding="utf-8")
    (record / "record.md").write_text("\n".join([
        f"# {record.name}", "",
        "**Experiment**: trip point of `io_gpio_poc` against VDD (exploratory, issue #91; no spec row)",
        f"**Design netlist**: sha256 `{g.design_sha256()}` (copy in `decks/{DUT}`)",
        f"**Fleet receipt**: `{json.dumps(rep.get('environment', {}).get('remote'), sort_keys=True)}`",
        "**Command**: see `sim/gpio-seq/poc_trip.py`", "",
        f"{len(trips)} of {len(rows)} points measured. Trip {min(trips):.3f} .. {max(trips):.3f} V; "
        f"VDDIO current with VDD up {min(currents):.3g} .. {max(currents):.3g} A.", "",
        g.table(["Point", "Trip VDD (V)", "IVDDIO at nominal VDD (A)"], rows), ""]), encoding="utf-8")
    print((record / "record.md").read_text())


if __name__ == "__main__":
    if sys.argv[1] == "gen":
        gen(Path(sys.argv[2]))
    else:
        collect(*map(Path, sys.argv[2:6]))
