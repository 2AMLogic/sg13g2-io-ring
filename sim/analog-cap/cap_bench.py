#!/usr/bin/env python3
"""Schematic TB.7-style capacitance and 125 C leakage of ``io_ana`` / ``io_ana_lc``.

    python3 cap_bench.py gen <gen-dir>
    python3 cap_bench.py collect <gen-dir> <record-dir> <outdir> <report>

Exploratory, pre-layout evidence (issue #73). TB.7 and GE.8 of
spec/io-ring.md are defined on the extracted layout, which does not exist, so
nothing here is a GE.8 verdict. One self-contained ngspice deck per point,
carried to the batch fleet as a ``klt sim`` deck list. Nothing here runs
ngspice itself.

Each deck holds, for each cell and each of the three pad biases, one copy of
the cell and one control copy with ``CONTROL_F`` added from ``PAD`` to AC
ground, each with its own pad source. The rails are ideal sources, so the
copies do not interact.
"""

from __future__ import annotations

import gzip
import json
import math
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
REPO = SIM.parent
sys.path.insert(0, str(SIM))
sys.path.insert(0, str(SIM / "clamp-vddio"))

import clamp_bench as cb  # noqa: E402
import gpio_common as gc  # noqa: E402
from harness.extract_pad import CapacitanceLimits, extract_pad_capacitance  # noqa: E402
from measurements import parse_measurements  # noqa: E402

CELLS = ("io_ana", "io_ana_lc")
DUT_FILES = tuple(f"{c}.spice" for c in CELLS)
LIMIT_F = {"io_ana": 350e-15, "io_ana_lc": 150e-15}          # GE.8, proposed
BIASES = ("zero", "half", "full")                             # 0, VDDIO/2, VDDIO
BIAS_FRACTION = {"zero": 0.0, "half": 0.5, "full": 1.0}
VARIANTS = ("dut", "ctl")
FREQUENCIES_HZ = {"1meg": 1e6, "100meg": 1e8, "1g": 1e9}     # TB.7 is 1 MHz
AC_V = 0.01
CONTROL_F = 100e-15
CONTROL_TOL_F = 0.1e-15
GMINS = {"gmin1e-12": 1e-12, "gmin1e-15": 1e-15}
LEAK_GMIN = "gmin1e-15"
R_WITNESS_V = 0.1

# Pad-plate estimate: spec section 2 / GE.8 rationale.
PLATE_SIDE_UM = 66.0                                          # CELL.4
PLATE_AF_PER_UM2 = 13.0                                       # [PS] 2.17, TopMetal2 over TopMetal1
PLATE_F = PLATE_SIDE_UM**2 * PLATE_AF_PER_UM2 * 1e-18

#: (process, temperature, supply code, resistor corner). The first is the TB.7 point.
POINTS = (
    ("tt", 25, "nn", "typ"), ("tt", 25, "nn", "bcs"), ("tt", 25, "nn", "wcs"),
    ("tt", -40, "ll", "typ"), ("tt", -40, "hh", "typ"),
    ("tt", 125, "ll", "typ"), ("tt", 125, "nn", "typ"), ("tt", 125, "hh", "typ"),
    ("ff", -40, "hh", "bcs"), ("ff", 125, "hh", "bcs"),
    ("ss", -40, "ll", "wcs"), ("ss", 125, "ll", "wcs"),
)
UNIT_TIMEOUT_S = 120


def point_id(proc: str, temp_c: int, code: str, res: str) -> str:
    return f"{gc.corner_name(proc, temp_c, code)}_res_{res}"


NOMINAL_ID = point_id(*POINTS[0])


def tag(cell: str, bias: str, variant: str) -> str:
    return f"{cell.removeprefix('io_')}_{bias}_{variant}".replace("ana_lc", "lc")


def deck(proc: str, temp_c: int, code: str, res: str) -> str:
    vdd, vddio = gc.SUPPLIES[code]
    lines = [
        f"* analog-cap: io_ana, io_ana_lc, {point_id(proc, temp_c, code, res)}",
        *cb.model_lines(proc, res, "typ"),
        f'.lib "{cb.PDK_REL}/libs.tech/ngspice/models/cornerDIO.lib" dio_tt',
        f".temp {temp_c}", *(f".include {name}" for name in DUT_FILES),
        f"Vvdd vdd 0 {vdd}", f"Vvddio vddio 0 {vddio}", "Vvss vss 0 0", "Vvssio vssio 0 0",
        f"Vrw rw 0 {R_WITNESS_V}", "Xrw rw 0 0 rppd w=1u l=2u",
    ]
    tags = []
    for cell in CELLS:
        for bias in BIASES:
            for variant in VARIANTS:
                t = tag(cell, bias, variant)
                tags.append(t)
                lines += [f"V{t} p_{t} 0 dc {BIAS_FRACTION[bias] * vddio:.6g} ac {AC_V}",
                          f"X{t} p_{t} a_{t} vdd vss vddio vssio {cell}"]
                if variant == "ctl":
                    lines.append(f"C{t} p_{t} 0 {CONTROL_F:.6g}")
    lines += cb.control_head()
    for label, gmin in GMINS.items():
        key = label.replace("-", "m")
        lines += [f"option gmin={gmin:g} abstol=1e-18 reltol=1e-6", "op"]
        for t in tags:
            if t.endswith("_dut"):
                lines += [f"let m_leak_{key}_{t} = -i(v{t})", f"print m_leak_{key}_{t}"]
        lines += ["let m_r_ohm_" + key + f" = {R_WITNESS_V} / (-i(vrw))", "print m_r_ohm_" + key]
    for label, f in FREQUENCIES_HZ.items():
        lines.append(f"ac lin 1 {f:g} {f:g}")
        for t in tags:
            for part, fn in (("re", "real"), ("im", "imag")):
                lines += [f"let m_{part}_{label}_{t} = {fn}(-i(v{t}))", f"print m_{part}_{label}_{t}"]
    return "\n".join(lines + [".endc", ".end", ""])


def units() -> list:
    return [cb.Unit(point_id(*p), "cap", deck(*p), UNIT_TIMEOUT_S,
                    dict(zip(("proc", "temp_c", "code", "res"), p)), trace=False) for p in POINTS]


def request_for(us: list) -> dict:
    entries = []
    for unit in us:
        entry = unit.request_entry()
        entry["inputs"] = list(DUT_FILES)
        entries.append(entry)
    return {"backend": "batch", "models": {"pdk": cb.PDK_VARIANT}, "decks": entries,
            "options": {"max_workers": 8}}


def generate(outdir: Path) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    hashes = {}
    for name in DUT_FILES:
        text = (REPO / "design" / name).read_text()
        (outdir / name).write_text(text)
        hashes[name] = cb.sha256_text(text)
    us = units()
    for unit in us:
        (outdir / f"{unit.id}.spice").write_text(unit.deck)
    manifest = {"dut_sha256": hashes, "spec_sha256": cb.sha256_file(REPO / cb.SPEC_FILE),
                "git_head": cb.git_head(), "units": [u.manifest_entry() for u in us]}
    (outdir / "all.request.json").write_text(json.dumps(request_for(us), indent=1) + "\n")
    (outdir / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    return manifest


# ----------------------------------------------------------------- evaluate

def required() -> list[str]:
    names = []
    for label in GMINS:
        key = label.replace("-", "m")
        names.append(f"r_ohm_{key}")
        names += [f"leak_{key}_{tag(c, b, 'dut')}" for c in CELLS for b in BIASES]
    names += [f"{part}_{f}_{tag(c, b, v)}" for f in FREQUENCIES_HZ for part in ("re", "im")
              for c in CELLS for b in BIASES for v in VARIANTS]
    return names


def evaluate(m: dict[str, float]) -> dict:
    """Capacitance, control and leakage of one complete deck. Raises ``KeyError``
    on a missing value and ``ValueError`` on a non-capacitive reading."""
    absent = [n for n in required() if n not in m]
    if absent:
        raise KeyError(f"{len(absent)} measurement(s) missing, first {absent[0]}")
    cells = {}
    for cell in CELLS:
        cap, control, leak = {}, [], {}
        for f_label, f in FREQUENCIES_HZ.items():
            for bias in BIASES:
                read = {}
                for variant in VARIANTS:
                    t = tag(cell, bias, variant)
                    read[variant] = extract_pad_capacitance(
                        f, AC_V, complex(m[f"re_{f_label}_{t}"], m[f"im_{f_label}_{t}"]),
                        limits=CapacitanceLimits(LIMIT_F[cell])).c_pad_f
                cap.setdefault(f_label, {})[bias] = read["dut"]
                delta = read["ctl"] - read["dut"]
                control.append({"frequency": f_label, "bias": bias, "delta_f": delta,
                                "pass": abs(delta - CONTROL_F) <= CONTROL_TOL_F})
        for label in GMINS:
            key = label.replace("-", "m")
            leak[label] = {b: m[f"leak_{key}_{tag(cell, b, 'dut')}"] for b in BIASES}
        cells[cell] = {"c_f": cap, "control": control, "leak_a": leak,
                       "control_pass": all(c["pass"] for c in control)}
    return {"r_ohm": m[f"r_ohm_{LEAK_GMIN.replace('-', 'm')}"], "cells": cells}


def ge8(results: dict[str, dict]) -> dict:
    """The schematic-only comparison per cell. ``results`` is by point id; the
    TB.7 point is ``NOMINAL_ID``. No outcome is a GE.8 pass: a sum under the
    limit is provisional, and a failed or incomplete control voids it."""
    out = {}
    complete = all(point_id(*p) in results for p in POINTS)
    control_ok = complete and all(r["cells"][c]["control_pass"] for r in results.values() for c in CELLS)
    for cell in CELLS:
        row = {"limit_f": LIMIT_F[cell], "plate_f": PLATE_F}
        if NOMINAL_ID in results:
            row["device_f"] = max(results[NOMINAL_ID]["cells"][cell]["c_f"]["1meg"].values())
            row["device_worst_f"], row["worst_point"] = max(
                (max(r["cells"][cell]["c_f"]["1meg"].values()), uid) for uid, r in results.items())
            row["sum_f"] = row["device_f"] + PLATE_F
            row["sum_worst_f"] = row["device_worst_f"] + PLATE_F
        if not control_ok or "sum_f" not in row:
            row["outcome"] = "not established"
        else:
            row["outcome"] = ("under the limit, provisional" if row["sum_worst_f"] <= LIMIT_F[cell]
                              else "over the limit")
        out[cell] = row
    return out


# ----------------------------------------------------------------- collect

def ff(value: float) -> str:
    return f"{value * 1e15:.2f}"


def markdown(data: dict) -> str:
    man, env, res = data["manifest"], data["environment"], data["results"]
    lines = [
        "# Analog pad capacitance and leakage: schematic, pre-layout (exploratory)", "",
        "**Exploratory.** GE.8 and TB.7 are proposed and are defined on the extracted layout, which does",
        "not exist. Nothing below is a GE.8 verdict or an ESD claim. No limit was changed.", "",
        f"- Spec: `spec/io-ring.md` sha256 `{man['spec_sha256']}`; repository commit `{man['git_head']}`.",
        *[f"- Netlist: `design/{n}` sha256 `{h}`." for n, h in man["dut_sha256"].items()],
        f"- Run: ngspice {env.get('engine_version')}, klt {env.get('klt_version')}, batch job "
        + ", ".join(f"`{j['job_id']}`" for j in env.get("jobs", [])) + f"; PDK release {cb.PDK_VERSION}.",
        "- **Diode process spread is not covered**: `dantenna` / `dpantenna` are typical-only models",
        "  intended for reverse bias, with no corner and no mismatch (spec 6.1, PVT.5). The process letter",
        "  of a point selects MOS sections only and these cells have no MOS device; only temperature, supply",
        "  and the `rppd` resistor corner can move a number.",
        "- Fixture: rails are ideal sources (AC ground), `VSS` = `VSSIO` = 0 V, `A` unloaded, 10 mV AC at `PAD`.",
        "  The bond pad is not in the netlist (`sg13g2_bondpad` is a placeholder).", "",
    ]
    missing = [u for u in data["expected"] if u not in res]
    if missing:
        lines += ["**Incomplete.** No result for: " + ", ".join(missing) + ".",
                  *[f"- {u}: {why}" for u, why in data["failures"].items()], ""]

    lines += ["## GE.8 comparison (schematic only, pre-layout)", "",
              f"Pad-plate estimate: {PLATE_SIDE_UM:g} x {PLATE_SIDE_UM:g} um `TopMetal2` plate (CELL.4) x "
              f"{PLATE_AF_PER_UM2:g} aF/um2 (`[PS]` 2.17, over a full `TopMetal1` plane) = {ff(PLATE_F)} fF. "
              "It has no fringe term, and the plane under the pad is an assumption.",
              "Device capacitance is the largest of the three biases at 1 MHz. **Missing: all unextracted",
              "interconnect** (pad-to-diode and diode-to-rail metal, the route to `A`), so a sum under the",
              "limit is provisional.", ""]
    rows = []
    for cell, r in data["ge8"].items():
        if "sum_f" not in r:
            rows.append([f"`{cell}`", "-", ff(PLATE_F), "-", "-", ff(r["limit_f"]), "-", r["outcome"]])
            continue
        rows.append([f"`{cell}`", ff(r["device_f"]), ff(PLATE_F), ff(r["sum_f"]),
                     f"{ff(r['sum_worst_f'])} (`{r['worst_point']}`)", ff(r["limit_f"]),
                     ff(r["limit_f"] - r["sum_worst_f"]), r["outcome"]])
    lines += [gc.table(["Cell", "Device, `tt_25C_nn` (fF)", "Plate est. (fF)", "Sum (fF)",
                        "Worst sum over points (fF)", "Limit (fF)", "Margin, worst (fF)", "Outcome"], rows), ""]

    lines += ["## Control", "",
              f"A copy of each cell with {ff(CONTROL_F)} fF from `PAD` to AC ground must read "
              f"{ff(CONTROL_F)} +/- {CONTROL_TOL_F * 1e15:g} fF above the plain copy, at every point, bias "
              "and frequency. A failure voids the comparison above.", ""]
    for cell in CELLS:
        checks = [c for r in res.values() for c in r["cells"][cell]["control"]]
        if checks:
            deltas = [c["delta_f"] for c in checks]
            lines.append(f"- `{cell}`: {sum(c['pass'] for c in checks)} of {len(checks)} pass; rise "
                         f"{min(deltas) * 1e15:.4f} to {max(deltas) * 1e15:.4f} fF.")

    lines += ["", "## Device capacitance at `PAD` (fF)", "",
              "`Im(I/V)/omega`, nothing de-embedded. TB.7 is 1 MHz; 100 MHz and 1 GHz are extra. The diode",
              "models' series resistance lowers the high-frequency reading; that term is not validated.",
              "`R` is the `PAD`-`A` `rppd` at 0.1 V.", ""]
    head = ["Point", "Cell", "R (ohm)"] + [f"{f} {b}" for f in FREQUENCIES_HZ for b in BIASES]
    rows = [[f"`{uid}`", f"`{cell}`", f"{r['r_ohm']:.1f}"]
            + [ff(r["cells"][cell]["c_f"][f][b]) for f in FREQUENCIES_HZ for b in BIASES]
            for uid, r in res.items() for cell in CELLS]
    lines += [gc.table(head, rows), "",
              "Biases: `zero` = 0 V, `half` = `VDDIO`/2, `full` = `VDDIO` of the point's supply code.", ""]

    lines += ["## Pad leakage at 125 C", "",
              "DC current into `PAD`, positive into the cell, at `gmin` 1e-15 S; the value at ngspice's default",
              "1e-12 S is beside it to show how much of a reading is solver conductance. Typical-only diode",
              "models. **No spec row limits analog-pad leakage: no pass or fail is claimed.**", ""]
    rows = []
    for uid, r in res.items():
        if data["points"][uid]["temp_c"] != 125:
            continue
        for cell in CELLS:
            leak = r["cells"][cell]["leak_a"]
            rows.append([f"`{uid}`", f"`{cell}`"]
                        + [f"{leak[g][b]:.3e}" for g in (LEAK_GMIN, "gmin1e-12") for b in BIASES])
    lines += [gc.table(["Point", "Cell"] + [f"{b} (A), gmin {g}" for g in ("1e-15", "1e-12") for b in BIASES], rows),
              "", "## Sizing trade-off and ESD", "",
              "Each `io_ana` primary diode is two fingers of 1.26 x 27.78 um (the PDK's `sg13g2_IOPadAnalog`);",
              "`io_ana_lc` keeps one, halving the primary diode area. **ESD adequacy of either cell is",
              "unverified** by this capacitance bench. For TB.2 see the pulse bench. The diode models lack validation",
              "in forward conduction (`sim/gpio-esd/README.md`).", ""]
    return "\n".join(lines)


def collect(gen_dir: Path, outdir: Path, report_path: Path) -> dict:
    manifest = json.loads((gen_dir / "manifest.json").read_text())
    planned = {u["id"]: u for u in manifest["units"]}
    report = gc.load_report(report_path)
    results, failures, raw = {}, {}, {}
    for unit in report.get("units", []):
        uid = unit["id"]
        stream = outdir / uid / "stdout.bin"
        m = parse_measurements(stream.read_text(errors="replace")) if stream.exists() else {}
        raw[uid] = m
        diagnostics = [d.get("code") for d in unit.get("diagnostics") or []]
        if unit.get("status") != "pass":
            failures[uid] = f"unit status {unit.get('status')!r} {diagnostics}"
        elif "deck_sha256_mismatch" in diagnostics:
            failures[uid] = "deck_sha256_mismatch"
        else:
            try:
                results[uid] = evaluate(m)
            except (KeyError, ValueError) as err:
                failures[uid] = str(err)
    for uid in planned:
        if uid not in results:
            failures.setdefault(uid, "no result returned")
    ordered = {uid: results[uid] for uid in planned if uid in results}
    header = {k: v for k, v in manifest.items() if k != "units"}
    header["manifest_sha256"] = cb.sha256_file(gen_dir / "manifest.json")
    return {"manifest": header, "environment": cb.environment([report]), "expected": list(planned),
            "points": {u: planned[u]["point"] for u in planned}, "failures": failures,
            "results": ordered, "ge8": ge8(ordered), "measurements": raw}


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "gen":
        generate(Path(argv[1]))
        return 0
    if len(argv) == 5 and argv[0] == "collect":
        gen_dir, record, outdir, report = (Path(a) for a in argv[1:])
        data = collect(gen_dir, outdir, report)
        (record / "klt").mkdir(parents=True, exist_ok=True)
        (record / "decks").mkdir(exist_ok=True)
        shutil.copy(gen_dir / "manifest.json", record / "manifest.json")
        shutil.copy(gen_dir / "all.request.json", record / "klt" / "all.request.json")
        for name in (*DUT_FILES, f"{NOMINAL_ID}.spice"):
            shutil.copy(gen_dir / name, record / "decks" / name)
        with gzip.open(record / "klt" / "report.json.gz", "wt") as handle:
            json.dump(gc.load_report(report), handle)
        (record / "results.json").write_text(json.dumps(data, indent=1) + "\n")
        (record / "record.md").write_text(markdown(data))
        controls = all(r["cells"][c]["control_pass"] for r in data["results"].values() for c in CELLS)
        return 0 if not data["failures"] and controls else 1
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
