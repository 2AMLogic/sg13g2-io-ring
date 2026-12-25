#!/usr/bin/env python3
"""Mismatch Monte Carlo of ``io_gpio``: rows GE.3, GE.4, GE.6 and GE.7 of section 7.1
(MC.1-MC.7) with the NC.5 control, as `klt sim` deck-list requests.

    python3 mc_bench.py gen <gen-dir> [--only ge34,ge6,ge7]
    python3 mc_bench.py probe <gen-dir> <out-dir> <unit-id>
    python3 mc_bench.py collect <gen-dir> <record-dir> <artifacts-dir>=<report>...
    python3 mc_bench.py record <record-dir>

Exploratory evidence for issue #7 against the **proposed** per-draw limits of
`spec/io-ring.md` section 7.1. A limit is never relaxed: a draw over a limit is
a failure with its proposed correction, and a draw that did not run, did not
converge or lacks a measurement fails its point (MC.6). Nothing here runs
ngspice: ``gen`` writes one self-contained deck per draw, ``run.sh`` carries the
deck lists to the batch fleet, ``collect`` parses what came back.

Plan (MC.3, MC.4):

- ``ge34``  GE.3 and GE.4, the receiver ramp of TB.6, at the four points of the
  section 7.1 table with ``res_typ``: 1200 draws each.
- ``ge6``   GE.6, the three pad biases of TB.5, at ``tt_25C_nn`` and
  ``ff_125C_hh`` with ``res_typ``: 1200 draws each.
- ``ge7``   GE.7, the pull at midrail, at the four points x ``res_typ``,
  ``res_bcs``, ``res_wcs``: 1200 draws each.
- ``ctl``   NC.5: the replay of two planned seeds per point, and the same two
  seeds on the plain sections.

Sections (MC.2): ``mos_<p>_mismatch`` of both MOS libraries and the
``_mismatch`` section of the point's resistor corner; ``cap_typ`` and the
typical diodes stay plain (section 6.1). Seed (MC.5): ``SEED_BASE + draw``;
each deck runs ``setseed <seed>`` and then ``reset``, the re-parse that pins the
instance-parameter ``agauss`` draws on ngspice-47 (as ``sim/clamp-vddio`` found
and recorded), before each of its solves.

Witnesses (MC.7): fixed-bias copies of one DUT instance of each family the
mismatch sections cover, with that instance's geometry, solved at a separate
operating point after the row's own analysis: HV NMOS and HV PMOS at
VDS = VGS = 3.30 V (PMOS VSD = VSG = 3.30 V), LV NMOS and LV PMOS at 1.20 V, and
an ``rppd`` with 1.0 V across it.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
sys.path.insert(0, str(SIM))
import gpio_common as g  # noqa: E402

DUT_FILE = "io_gpio.spice"
PDK_JSON = g.model_libs()
PDK_VARIANT = PDK_JSON["default_variant"]
#: the PDK's model directory, from the first `model_libs` entry, so a deck names
#: the pinned files through `$PDK_ROOT` exactly as `sim/pdk.json` does.
MODELS = "$PDK_ROOT/" + PDK_VARIANT + "/" + Path(next(iter(PDK_JSON["model_libs"].values()))).parent.as_posix()
LIBS = {k: Path(v).name for k, v in PDK_JSON["model_libs"].items()}
OSDI = [f"$PDK_ROOT/{PDK_VARIANT}/{p}" for p in PDK_JSON["osdi"]]
SPEC_FILE = "spec/io-ring.md"

SEED_BASE = 20261225
N_DRAWS = 1200
REPLAY_DRAWS = (7, 603)

#: MC.3 points. GE.3/GE.4 and GE.7 share four; GE.6 has its own two.
GE34_POINTS = ("tt_25C_nn", "ff_m40C_hh", "ss_125C_ll", "ff_125C_hh")
GE6_POINTS = ("tt_25C_nn", "ff_125C_hh")
RESISTORS = ("typ", "bcs", "wcs")
#: group -> the specification rows it grades, as a record names them.
ROW_LABEL = {"ge34": "GE.3 and GE.4", "ge6": "GE.6", "ge7": "GE.7"}
GROUPS = {
    "ge34": [(c, "typ") for c in GE34_POINTS],
    "ge6": [(c, "typ") for c in GE6_POINTS],
    "ge7": [(c, r) for c in GE34_POINTS for r in RESISTORS],
}

#: TB.6 receiver ramp (GE.3, GE.4): PAD 0 -> VDDIO -> 0 over 1 ms.
RAMP_HALF_S = 0.5e-3
RAMP_STOP_S = 1.05e-3
RAMP_TRAN = "1u 1.05m 0 1u"
TIMEOUT_S = {"ge34": 120, "ge6": 30, "ge7": 30}
MAX_WORKERS = 16

#: the MC.7 witnesses: (name, family, DUT subcircuit, its width parameter, its
#: length parameter, the wrapper's inner device) and the fixed biases.
WITNESS_SPEC = (
    ("hvn", "sg13_hv_nmos", "io_gpio_pulldown", "wsw", "lsw", "nsg13_hv_nmos", 3.30),
    ("hvp", "sg13_hv_pmos", "io_gpio_driver_slice", "wp", "lp", "nsg13_hv_pmos", 3.30),
    ("lvn", "sg13_lv_nmos", "io_gpio_downshift", "wlvn", "llv", "nsg13_lv_nmos", 1.20),
    ("lvp", "sg13_lv_pmos", "io_gpio_downshift", "wlvp", "llv", "nsg13_lv_pmos", 1.20),
)
WITNESS_RPPD = ("rp", "io_gpio_pulldown", "wr", "lr")
WITNESSES = tuple(w[0] for w in WITNESS_SPEC) + (WITNESS_RPPD[0],)
WITNESS_NAMES = [f"w_{n}" for n in WITNESSES]

_MEAS_RE = re.compile(
    r"^\s*m_(\w+)\s*=\s*([-+]?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?)(?:\s+at=\s*\S+|\s+from=\s*\S+\s+to=\s*\S+)?\s*$", re.M)
#: a line of either engine stream that means the unit produced no complete result
_ERROR_RE = re.compile(
    r"^.*(?:Error\b|ERROR|Fatal|fatal error|doAnalyses:|simulation\(s\) aborted|: no such command available"
    r"|is not available or has zero length|\bfailed!).*$", re.M)


# ----------------------------------------------------------------- decks

def model_lines(process: str, resistor: str, mismatch: bool) -> list[str]:
    """PVT.1 and MC.2 sections: both MOS files, the resistor corner, cap_typ, the
    typical diodes (PVT.5). The mismatch sections replace the plain ones."""
    mm = "_mismatch" if mismatch else ""
    lib = lambda key: f"{MODELS}/{LIBS[key]}"  # noqa: E731
    return [f'.lib "{lib("mos_lv")}" mos_{process}{mm}',
            f'.lib "{lib("mos_hv")}" mos_{process}{mm}',
            f'.lib "{lib("res")}" res_{resistor}{mm}',
            f'.lib "{lib("cap")}" cap_typ',
            f'.lib "{MODELS}/cornerDIO.lib" dio_tt']


def latch_nodeset(pd_high: bool) -> list[str]:
    """`.nodeset` on the latch nodes of every up-shifter of the cell, to the state
    its static input dictates (OE and DOUT low: the four driver shifters hold
    `la` low; the pull-down shifter follows PD).

    An operating-point solve of a cross-coupled latch has a second, unstable
    equilibrium at which both driver gates conduct. Without the hint, 6 of the
    first 14,400 pull draws converged to it and read a pull resistance of a few
    ohms (a driver slice on, 0.77 A at midrail). The hint selects the stable
    state a powered cell is in; it changes no other draw's verdict, and moves healthy
    pull draws by at most 5.4e-4 relative."""
    states = []
    subckts = g.parse_netlist(g.DESIGN.read_text(encoding="utf-8"))
    for tokens in subckts["io_gpio"].lines:
        if tokens[-1].lower() == "io_gpio_upshift":
            name, source = tokens[0].lower(), tokens[1].lower()
            high = source == "pullen" and pd_high
            states += [(f"xdut.{name}.la", high), (f"xdut.{name}.lb", not high)]
    return [".nodeset " + " ".join(f"v({node})={'VDDIO' if high else '0'}" for node, high in states)]


def witness_lines() -> list[str]:
    """The MC.7 witnesses: one fixed-bias copy per family, each with the geometry
    of one device of the DUT instance it derives from (``m = 1``). ``XMP_PAD``
    has ``m = 10`` in the DUT, so the ``hvp`` witness spreads sqrt(10) times as
    much as that instance; the other four DUT instances have ``m = 1``. NMOS: drain and
    gate at the bias, source and body at 0. PMOS: source and body at the bias,
    gate and drain at 0. The ``rppd`` carries 1.0 V."""
    lines = []
    for name, model, subckt, wkey, lkey, _, bias in WITNESS_SPEC:
        w, length = g.subckt_default(subckt, wkey), g.subckt_default(subckt, lkey)
        n = name.upper()
        lines += [f"VW{n}D w{name}d 0 {bias:g}", f"VW{n}G w{name}g 0 {bias:g}" if "nmos" in model
                  else f"VW{n}G w{name}g 0 0"]
        if "nmos" in model:
            lines.append(f"XW{n} w{name}d w{name}g 0 0 {model} w={w} l={length} m=1")
        else:
            lines.append(f"XW{n} 0 w{name}g w{name}d w{name}d {model} w={w} l={length} m=1")
    _, subckt, wkey, lkey = WITNESS_RPPD
    lines += ["VWRPD wrp 0 1.0",
              f"XWRP wrp 0 0 rppd w={g.subckt_default(subckt, wkey)} l={g.subckt_default(subckt, lkey)} m=1"]
    return lines


def witness_lets() -> list[str]:
    lines = []
    for name, model, _, _, _, inner, _ in WITNESS_SPEC:
        lines.append(f"let m_w_{name} = abs(@n.xw{name.upper()}.{inner}[ids])")
    lines.append("let m_w_rp = abs(i(vwrpd))")
    return lines


def deck(group: str, corner: str, resistor: str, mismatch: bool, seed: int) -> str:
    """One draw: the row's analysis and the witnesses, both after ``setseed`` and ``reset``."""
    process, temp, code = g.parse_corner_name(corner)
    vdd, vddio = g.SUPPLIES[code]
    mode = "mismatch" if mismatch else "plain"
    lines = [
        f"* gpio_mc {group} {mode}: io_gpio, {corner} (VDD {vdd:g} V, VDDIO {vddio:g} V),"
        f" res_{resistor}, seed {seed}",
        *model_lines(process, resistor, mismatch), f".temp {temp:g}", f".include {DUT_FILE}",
        f"VVDD vdd 0 {vdd:g}", "VVSS vss 0 0", f"VVDDIO vddio 0 {vddio:g}", "VVSSIO vssio 0 0",
        "VDOUT dout vss 0", "VOE oe vss 0", "VDRV drv vss 0", "VPD pd vss 0",
        "XDUT pad din dout oe pd drv vdd vss vddio vssio io_gpio",
        *([] if group == "ge34" else [line.replace("VDDIO", f"{vddio:g}") for line in latch_nodeset(group == "ge7")]),
        *witness_lines(),
    ]
    seed_lines = [f"setseed {seed}", "reset", "set num_threads=1", "set numdgt=10"]
    if group == "ge34":
        lines += ["* VPAD: 0 -> VDDIO in 0.5 ms, back to 0 in 0.5 ms; OE and PD low (the driver is off).",
                  "VPAD pad vssio " + _pwl(vddio)]
        names = ["vih", "vil", "hyst", "din_hi", "din_lo"]
        block = seed_lines + [f"tran {RAMP_TRAN}",
                              f"meas tran m_vih FIND v(pad) WHEN v(din)={vdd / 2:g} RISE=1",
                              f"meas tran m_vil FIND v(pad) WHEN v(din)={vdd / 2:g} FALL=1",
                              "let m_hyst = m_vih - m_vil",
                              f"meas tran m_din_hi FIND v(din) AT={RAMP_HALF_S:g}",
                              f"meas tran m_din_lo FIND v(din) AT={RAMP_STOP_S - 10e-6:g}"]
    else:
        lines.append("* VPAD forces the pad relative to VSSIO and carries the cell's pad current.")
        lines.append("VPAD pad vssio 0")
        if group == "ge6":
            # Each value is printed where it is made: the next solve replaces the
            # plot the earlier vectors lived in.
            names = ["leak0", "leakm", "leakh"]
            block = seed_lines + ["op", "let m_leak0 = abs(i(vpad))", "print m_leak0",
                                  f"alter vpad = {vddio / 2:g}", "op", "let m_leakm = abs(i(vpad))", "print m_leakm",
                                  f"alter vpad = {vddio:g}", "op", "let m_leakh = abs(i(vpad))", "print m_leakh"]
        else:
            names = ["rpull", "pull_i", "pull_v"]
            block = seed_lines + [f"alter vpd = {vdd:g}", f"alter vpad = {vddio / 2:g}", "op",
                                  "let m_pull_v = v(pad)", "let m_pull_i = abs(i(vpad))",
                                  "let m_rpull = v(pad)/abs(i(vpad))"]
    if group != "ge6":                      # the leakage values are printed where they are made
        block += [f"print m_{n}" for n in names]
    block += seed_lines + ["op", *witness_lets(), *[f"print m_{n}" for n in WITNESS_NAMES]]
    lines += [".control", *(f"pre_osdi '{p}'" for p in OSDI), *block, ".endc", ".end", ""]
    return "\n".join(lines)


def _pwl(vddio: float) -> str:
    return f"PWL(0 0 {RAMP_HALF_S:g} {vddio:g} {2 * RAMP_HALF_S:g} 0 {RAMP_STOP_S:g} 0)"


def measurements_of(group: str) -> tuple[str, ...]:
    return {"ge34": ("vih", "vil", "hyst", "din_hi", "din_lo"),
            "ge6": ("leak0", "leakm", "leakh"),
            "ge7": ("rpull", "pull_i", "pull_v")}[group] + tuple(WITNESS_NAMES)


# ----------------------------------------------------------------- plan

class Unit:
    def __init__(self, uid: str, group: str, kind: str, deck: str, point: dict):
        self.id, self.group, self.kind, self.deck, self.point = uid, group, kind, deck, point

    def entry(self) -> dict:
        return {"id": self.id, "deck": f"{self.id}.spice", "inputs": [DUT_FILE],
                "timeout_s": TIMEOUT_S[self.group]}


def unit_id(group: str, corner: str, resistor: str, mode: str, draw: int) -> str:
    return f"{group}_{corner}_{resistor}_{mode}_s{draw:04d}"


def plan(only: set[str] | None = None) -> dict[str, list[Unit]]:
    wanted = only if only is not None else {"ge34", "ge6", "ge7"}
    groups: dict[str, list[Unit]] = {}
    for name in wanted:
        for corner, resistor in GROUPS[name]:
            for i in range(N_DRAWS):
                point = {"corner": corner, "res": resistor, "seed": SEED_BASE + i, "draw": i, "mode": "mm"}
                uid = unit_id(name, corner, resistor, "mm", i)
                groups.setdefault(name, []).append(Unit(uid, name, "mm", deck(name, corner, resistor, True, SEED_BASE + i), point))
    if wanted:
        for name, points in GROUPS.items():
            if name not in wanted:
                continue
            for corner, resistor in points:
                for i in REPLAY_DRAWS:
                    for mode, mismatch in (("mmr", True), ("plain", False)):
                        point = {"corner": corner, "res": resistor, "seed": SEED_BASE + i, "draw": i, "mode": mode}
                        uid = unit_id(name, corner, resistor, mode, i)
                        groups.setdefault("ctl", []).append(Unit(uid, name, mode, deck(name, corner, resistor, mismatch, SEED_BASE + i), point))
    return groups


#: The stated whole-job wall bound of one fleet slice (`batch.job_timeout_s`): a
#: draw takes about 1.5 s (the ramp) or 0.7 s (an operating point) on the fleet
#: image, so a slice of 1200 or 2400 draws runs in minutes on its 16-worker pool.
#: It replaces the serial bound (sum of per-deck timeouts), which the fleet's
#: whole-job ceiling would otherwise refuse.
JOB_TIMEOUT_S = 2400


def request_for(units: list[Unit]) -> dict:
    return {"backend": "batch", "models": {"pdk": PDK_VARIANT},
            "batch": {"job_timeout_s": JOB_TIMEOUT_S},
            "decks": [u.entry() for u in units], "options": {"max_workers": MAX_WORKERS}}


def generate(outdir: Path, only: set[str] | None = None) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    dut_text = (g.DESIGN).read_text(encoding="utf-8")
    (outdir / DUT_FILE).write_text(dut_text)
    groups = plan(only)
    manifest = {"dut_sha256": g.design_sha256(), "spec_sha256": g.sha256_of(g.SPEC),
                "git_head": git_head(), "seed_base": SEED_BASE, "n_draws": N_DRAWS,
                "replay_draws": list(REPLAY_DRAWS), "groups": {}}
    for name, units in groups.items():
        for unit in units:
            (outdir / f"{unit.id}.spice").write_text(unit.deck, encoding="utf-8")
        (outdir / f"{name}.request.json").write_text(json.dumps(request_for(units), indent=1) + "\n")
        manifest["groups"][name] = [{"id": u.id, "group": u.group, "kind": u.kind, "point": u.point,
                                     "deck_sha256": sha256_text(u.deck)} for u in units]
    (outdir / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    return manifest


# ----------------------------------------------------------------- evaluate

def parse_measurements(text: str) -> dict[str, float]:
    return {m.group(1): float(m.group(2)) for m in _MEAS_RE.finditer(text)}


def leak_limit(corner: str) -> float:
    return g.LEAK_LIMITS[corner]


def checks_for(group: str, corner: str, m: dict[str, float]) -> list[dict]:
    """MC.6: every applicable limit of the row, at every bias of its matrix entry."""
    out = []
    if group == "ge34":
        out.append(_check("GE.3 rising threshold VIH", m["vih"], g.VIH_MAX_V, "max"))
        out.append(_check("GE.3 falling threshold VIL", m["vil"], g.VIL_MIN_V, "min"))
        out.append(_check("GE.4 hysteresis VIH - VIL", m["hyst"], g.HYST_MIN_V, "min"))
    elif group == "ge6":
        limit = leak_limit(corner)
        for name, bias in (("leak0", "pad at 0"), ("leakm", "pad at VDDIO/2"), ("leakh", "pad at VDDIO")):
            out.append(_check(f"GE.6 |I_PAD| {bias}", m[name], limit, "max"))
    else:
        out.append(_check("GE.7 pull resistance, low", m["rpull"], g.RPULL_MIN_OHM, "min"))
        out.append(_check("GE.7 pull resistance, high", m["rpull"], g.RPULL_MAX_OHM, "max"))
    return out


def _check(name: str, value: float, limit: float, rule: str) -> dict:
    tol = 1e-9 * abs(limit)
    return {"check": name, "value": value, "limit": limit, "rule": rule,
            "pass": (value >= limit - tol) if rule == "min" else (value <= limit + tol)}


def digest(values: list[float]) -> dict | None:
    n = len(values)
    if n == 0:
        return None
    mean = math.fsum(values) / n
    var = math.fsum((v - mean) ** 2 for v in values) / (n - 1) if n > 1 else 0.0
    return {"n": n, "mean": mean, "sigma": math.sqrt(var), "min": min(values), "max": max(values)}


def environment(reports: list[dict]) -> dict:
    """What the run identifies itself by: engine, klt, and one block per fleet job
    (a split request reports its jobs under ``remote.shards[]``, a single job
    directly under ``remote``)."""
    env = {"engine_version": None, "klt_version": None, "max_workers": None,
           "jobs": [], "worker_pdk": None}
    seen = set()
    for report in reports:
        e = report.get("environment", {})
        for key in ("engine_version", "klt_version", "max_workers"):
            if e.get(key) is not None:
                env[key] = e[key]
        remote = e.get("remote") or {}
        shards = remote.get("shards") or remote.get("fleet") or []
        if shards:
            blocks = [(b.get("job_id"), b.get("remote") or b, b.get("worker_pdk"),
                       b.get("pdk_stamp_comparison"), b.get("capacity_wait")) for b in shards]
        else:
            blocks = [(remote.get("job_id"), remote, (remote.get("worker_environment") or {}).get("pdk"),
                       remote.get("pdk_stamp_comparison"), None)]
        for job_id, inner, pdk, stamp, wait in blocks:
            if job_id and job_id not in seen:
                seen.add(job_id)
                env["jobs"].append({"job_id": job_id, "state": inner.get("state"),
                                    "instance_type": inner.get("instance_type"),
                                    "elapsed_s": inner.get("elapsed_seconds"),
                                    "runner_klt_version": inner.get("runner_klt_version"),
                                    "pdk_stamp": (stamp or {}).get("status"),
                                    "capacity_wait": wait})
            if pdk is not None and env["worker_pdk"] is None:
                env["worker_pdk"] = pdk
    return env


def collect(gen_dir: Path, pairs: list[tuple[Path, Path]]) -> dict:
    manifest = json.loads((gen_dir / "manifest.json").read_text())
    meta = {u["id"]: u for group in manifest["groups"].values() for u in group}
    results, reports = [], []
    for outdir, report_path in pairs:
        opener = gzip.open if report_path.suffix == ".gz" else open
        with opener(report_path, "rt") as handle:
            report = json.load(handle)
        reports.append(report)
        for unit in report.get("units", []):
            uid = unit["id"]
            if uid not in meta:
                continue
            info = meta[uid]
            group, kind = info["group"], info["kind"]
            text, errors = "", []
            for stream in ("stdout.bin", "stderr.bin"):
                path = outdir / uid / stream
                if not path.exists():
                    continue
                body = path.read_text(errors="replace")
                text += body
                errors += [f"{stream[:-4]}: {e.strip()}" for e in _ERROR_RE.findall(body)][:4]
            m = parse_measurements(text)
            missing = sorted(name for name in measurements_of(group) if name not in m)
            entry = {"id": uid, "group": group, "kind": kind, "point": info["point"],
                     "status": unit.get("status"), "exit_code": unit.get("exit_code"),
                     "timed_out": unit.get("timed_out"), "duration_s": unit.get("duration_s"),
                     "diagnostics": [d.get("code") for d in (unit.get("diagnostics") or [])],
                     "missing": missing, "simulator_errors": errors, "measurements": m}
            entry["ran"] = entry["status"] == "pass" and not missing and not errors
            if kind == "plain":
                entry["checks"], entry["pass"] = [], entry["ran"]
            else:
                entry["checks"] = checks_for(group, info["point"]["corner"], m) if entry["ran"] else []
                entry["pass"] = entry["ran"] and all(c["pass"] for c in entry["checks"])
            results.append(entry)
    return {"results": results, "environment": environment(reports)}


def monte_carlo(results: list[dict]) -> dict:
    """MC.4-MC.7 and NC.5 per point and resistor corner."""
    out = {}
    for group, points in GROUPS.items():
        for corner, resistor in points:
            key = f"{group}_{corner}_{resistor}"
            draws = [r for r in results if r["group"] == group and r["kind"] == "mm"
                     and r["point"]["corner"] == corner and r["point"]["res"] == resistor]
            by_seed = {r["point"]["seed"]: r for r in draws}
            ok = [r for r in draws if r["pass"]]
            quantities = measurements_of(group)
            names = [q for q in quantities if not q.startswith("w_")]
            block = {
                "group": group, "corner": corner, "res": resistor,
                "n_planned": N_DRAWS, "n_back": len(draws), "n_ok": len(ok), "n_pass": len(ok),
                "seeds_unique": len(by_seed) == len(draws),
                "n_ran": sum(1 for r in draws if r["ran"]),
                "digest": {q: digest([r["measurements"][q] for r in ok]) for q in names},
                "witness": {w: digest([r["measurements"][w] for r in ok if w in r["measurements"]]) for w in WITNESS_NAMES},
                "failures": [{"seed": r["point"]["seed"], "check": c["check"], "value": c["value"], "limit": c["limit"]}
                             for r in draws if r["ran"] and not r["pass"] for c in r["checks"] if not c["pass"]][:20],
                "not_run": [{"seed": r["point"]["seed"], "status": r["status"], "diagnostics": r.get("diagnostics"),
                             "missing": r["missing"], "errors": r["simulator_errors"]}
                            for r in draws if not r["ran"]][:20],
                "n_aborted": sum(1 for r in draws if not r["ran"]),
                "n_failing": sum(1 for r in draws if r["ran"] and not r["pass"]),
                "replay": [], "plain": [],
            }
            for r in results:
                if r["group"] != group or r["point"]["corner"] != corner or r["point"]["res"] != resistor:
                    continue
                if r["kind"] == "mmr":
                    first = by_seed.get(r["point"]["seed"])
                    block["replay"].append({"seed": r["point"]["seed"], "ran": r["ran"],
                                            "identical": bool(first and first["ran"] and r["ran"]
                                                              and first["measurements"] == r["measurements"])})
                elif r["kind"] == "plain":
                    block["plain"].append(r)
            plain_ok = [r for r in block["plain"] if r["ran"]]
            invariant = len(plain_ok) == len(REPLAY_DRAWS) and all(
                r["measurements"] == plain_ok[0]["measurements"] for r in plain_ok)
            vary = {w: bool(block["witness"][w]) and block["witness"][w]["min"] != block["witness"][w]["max"]
                    for w in WITNESS_NAMES}
            replays_ok = len(block["replay"]) == len(REPLAY_DRAWS) and all(x["identical"] for x in block["replay"])
            sel = [by_seed.get(SEED_BASE + i) for i in REPLAY_DRAWS]
            selected_distinct = (all(s is not None and s["ran"] for s in sel)
                                 and all(sel[0]["measurements"][w] != sel[1]["measurements"][w]
                                         for w in WITNESS_NAMES))
            block["control"] = {"plain_invariant": invariant, "plain_n_ran": len(plain_ok),
                                "witness_vary": vary, "all_witnesses_vary": all(vary.values()),
                                "replays_identical": replays_ok, "selected_seeds_distinct": selected_distinct}
            c = block["control"]
            c["pass"] = invariant and c["all_witnesses_vary"] and replays_ok and selected_distinct
            # MC.6: one failing draw fails the point, and a draw that did not converge fails.
            block["n_missing"] = N_DRAWS - block["n_back"]
            block["pass"] = (block["n_pass"] == N_DRAWS and block["seeds_unique"] and c["pass"])
            block["verdict"] = ("pass" if block["pass"] else
                                "FAIL" if block["n_failing"] or block["n_aborted"] else
                                "not run" if block["n_back"] == 0 else "INCOMPLETE")
            out[key] = block
    return out


def draws_tsv(results: list[dict]) -> str:
    """Every unit's values by seed: the per-draw data the digests summarise."""
    quantities = sorted({q for r in results for q in r["measurements"]})
    header = ["group", "corner", "res", "mode", "seed", "status", "pass"] + [f"m_{q}" for q in quantities]
    rows = []
    for r in sorted(results, key=lambda r: (r["group"], r["point"]["corner"], r["point"]["res"], r["kind"], r["point"]["seed"])):
        rows.append([r["group"], r["point"]["corner"], r["point"]["res"], r["kind"], r["point"]["seed"],
                     r["status"], int(bool(r["pass"]))] + [r["measurements"].get(q, "") for q in quantities])
    return "\n".join("\t".join(str(c) for c in row) for row in [header] + rows) + "\n"


# ----------------------------------------------------------------- record

def _fmt(value, digits=4) -> str:
    return g.fmt(value, digits)


def _cell(d: dict | None, key: str, scale=1.0, fmt="{:.4g}") -> str:
    return "—" if d is None else fmt.format(d[key] * scale)


def record_text(record_dir: Path, n_back: int, mc: dict, prov: dict, commands: list[str], notes: list[str]) -> str:
    record_id = record_dir.name
    status = "pass"
    verdicts = [b["verdict"] for b in mc.values()]
    if "FAIL" in verdicts:
        status = "FAIL"
    elif not verdicts or any(v != "pass" for v in verdicts):
        status = "INCOMPLETE"
    head = g.header_lines(record_id, status, "Mismatch Monte Carlo of `io_gpio` (spec/io-ring.md section 7.1: "
                           "MC.1-MC.7, NC.5) on rows GE.3, GE.4, GE.6 and GE.7",
                           prov) + [
        "", f"**Claim**: {claim(mc)}", "",
        f"**Completeness**: {completeness(n_back, mc)}", "",
        *( [f"**Collected at**: `{prov['collector']}` (the decks were generated and submitted at the repo commit "
           f"above; the collector changed in between and touches no deck)."]
           if prov.get("collector") and prov["collector"] != prov["commit"] else [] )]
    out = head + ["", "## Plan and method", "",
                  f"- Seed base `{SEED_BASE}` (seed = base + draw, {N_DRAWS} draws per point and resistor corner, MC.4-MC.5); "
                  f"replay and plain control at draws {', '.join(str(i) for i in REPLAY_DRAWS)}.",
                  "- Sections (MC.2): `mos_<p>_mismatch` of both MOS libraries and the `_mismatch` section of the point's "
                  "resistor corner; `cap_typ` and the diodes stay typical (section 6.1).",
                  "- Seeding: `setseed <seed>` then `reset` before each solve; on ngspice-47 the re-parse is what pins the "
                  "instance-parameter `agauss` draws (`sim/clamp-vddio/README.md`, \"Seeding\").",
                  "- Witnesses (MC.7): one fixed-bias copy per family, with the geometry of a DUT instance: HV NMOS "
                  "(`XMNPD` of the pull-down) and HV PMOS (`XMP_PAD` of a driver slice) at VDS = VGS = 3.30 V "
                  "(PMOS VSD = VSG = 3.30 V); LV NMOS and LV PMOS (`XLV_N`, `XLV_P` of the down-shifter) at 1.20 V; "
                  "`rppd` (`XRPD` of the pull-down) with 1.0 V across it.",
                  "- Each witness is one device (`m = 1`). `XMP_PAD` has `m = 10` in the DUT and mismatch sigma scales "
                  "as 1/sqrt(m*l*w), so the `hvp` witness sigma is sqrt(10) (about 3.2) times that instance's; the "
                  "other four DUT instances have `m = 1`.",
                  "", "## Commands", "", "```", *commands, "```", ""]
    out += ["", *g.environment_lines(prov, "batch (`klt sim` deck lists)")[1:]]
    jobs = prov.get("jobs") or []
    if jobs:
        waits = [(j["capacity_wait"] or {}) for j in jobs]
        waited = [w.get("waited_s") or 0.0 for w in waits]
        stamps = sorted({str(j["pdk_stamp"]) for j in jobs if j.get("pdk_stamp")}) or ["not reported"]
        types = ", ".join(sorted({f"`{j['instance_type']}`" for j in jobs}))
        out += [f"- Fleet jobs: {len(jobs)}, on {types} (runner klt "
                f"`{jobs[0]['runner_klt_version']}`, pool of `{prov.get('max_workers')}` workers, PDK stamp "
                f"{', '.join(stamps)}); states "
                f"{', '.join(sorted({str(j['state']) for j in jobs}))}. Capacity waits: "
                f"{sum(1 for w in waits if (w.get('attempts') or 0) > 0)} job(s) re-launched, "
                f"longest wait {max(waited):.0f} s of the 600 s asked. Job ids: "
                + ", ".join(f"`{j['job_id']}`" for j in jobs) + "."]
    out += [""]
    out += ["", "## Digests", ""]
    for group, title in (("ge34", "GE.3 and GE.4: receiver ramp (TB.6)"), ("ge6", "GE.6: tri-state leakage (TB.5)"),
                         ("ge7", "GE.7: pull resistance (TB.5)")):
        blocks = [b for b in mc.values() if b["group"] == group]
        out += [f"### {title}", ""]
        if group == "ge34":
            out += ["| Point | Res | Draws back / ran / passing | VIH mean / sigma / min / max (V) | VIL mean / sigma / min / max (V) | Hyst mean / sigma / min / max (V) | Verdict |",
                    "|---|---|---|---|---|---|---|"]
            for b in blocks:
                d = b["digest"]
                out.append(f"| `{b['corner']}` | `res_{b['res']}` | {b['n_back']} / {b['n_ran']} / {b['n_pass']} | "
                           f"{_four(d['vih'])} | {_four(d['vil'])} | {_four(d['hyst'])} | {b['verdict']} |")
        elif group == "ge6":
            out += ["| Point | Res | Draws back / ran / passing | Limit (A) | I(0) mean / sigma / max | I(mid) mean / sigma / max | I(VDDIO) mean / sigma / max (A) | Verdict |",
                    "|---|---|---|---|---|---|---|---|"]
            for b in blocks:
                d = b["digest"]
                lim = leak_limit(b["corner"])
                out.append(f"| `{b['corner']}` | `res_{b['res']}` | {b['n_back']} / {b['n_ran']} / {b['n_pass']} | {lim:g} | "
                           f"{_three(d['leak0'])} | {_three(d['leakm'])} | {_three(d['leakh'])} | {b['verdict']} |")
        else:
            out += ["| Point | Res | Draws back / ran / passing | R mean (kΩ) | sigma (kΩ) | min (kΩ) | max (kΩ) | Limit | Verdict |",
                    "|---|---|---|---|---|---|---|---|---|"]
            for b in blocks:
                d = b["digest"]
                out.append(f"| `{b['corner']}` | `res_{b['res']}` | {b['n_back']} / {b['n_ran']} / {b['n_pass']} | "
                           f"{_cell(d['rpull'], 'mean', 1e-3)} | {_cell(d['rpull'], 'sigma', 1e-3)} | "
                           f"{_cell(d['rpull'], 'min', 1e-3)} | {_cell(d['rpull'], 'max', 1e-3)} | 20 to 60 kΩ | {b['verdict']} |")
        out.append("")
    out += ["### Witnesses (MC.7), mean / sigma / min / max over the passing mismatch draws", "",
            "| Point | Res | " + " | ".join(w for w in WITNESS_NAMES) + " |",
            "|---|---|" + "---|" * len(WITNESS_NAMES)]
    for b in mc.values():
        out.append(f"| `{b['corner']}` | `res_{b['res']}` | "
                   + " | ".join(_sci(b["witness"][w]) for w in WITNESS_NAMES) + " |")
    out += ["", "## NC.5: replay and plain control", "",
            "| Row | Point | Res | Selected seeds distinct | Replays identical | Plain control invariant | Witness | Verdict |",
            "|---|---|---|---|---|---|---|---|"]
    for b in mc.values():
        c = b["control"]
        out.append(f"| {ROW_LABEL[b['group']]} | `{b['corner']}` | `res_{b['res']}` | {'yes' if c['selected_seeds_distinct'] else 'NO'} | "
                   f"{'yes' if c['replays_identical'] else 'NO'} | "
                   f"{'yes' if c['plain_invariant'] else 'NO'} ({c['plain_n_ran']} of {len(REPLAY_DRAWS)} ran) | "
                   f"{'all vary' if c['all_witnesses_vary'] else 'constant: ' + ', '.join(w for w, v in c['witness_vary'].items() if not v)} | "
                   f"{'pass' if c['pass'] else 'INVALID'} |")
    out += ["", "## Findings", ""] + (findings(mc) or ["None: every draw met every limit at every point."]) + [""]
    out += ["## Limitations (as the specification states them)", "",
            "- The models are skewed-mean corner sections; process and mismatch are never drawn together "
            "(`cornerMOShv.lib` header). The Monte Carlo is local mismatch only.",
            "- ESD diodes have no corner and no mismatch model: `diodes.lib` and `sg13g2_esd.lib` are typical-only "
            "(section 6.1). A draw says nothing about diode spread.",
            "- Limits are the proposed values of section 7.1; results are exploratory under the operator ruling of 2026-12-24 on #17.",
            ""]
    if notes:
        out += ["## Fleet", ""] + [f"- {n.lstrip('- ').strip()}" for n in notes if n.strip()] + [""]
    out += ["## Files", "",
            "- `klt/`: the requests as submitted (gzip) and the `klt sim` envelopes; `decks/`: one deck per kind and the DUT.",
            "- `draws.tsv.gz`: every unit's status, pass flag, measured values and witnesses by seed (mismatch, replay and plain).",
            "- `logs/`: the engine output of one unit per point, resistor corner and kind (draw 7, a selected seed).",
            "- `results.json`: the digests, the NC.5 outcomes, the environment, and every unit that did not pass.",
            "- `manifest.json.gz`: the DUT and spec digests, git head, seed base and every deck's sha256.", ""]
    return "\n".join(out)


def _four(d: dict | None) -> str:
    return "—" if d is None else f"{d['mean']:.4f} / {d['sigma']:.4f} / {d['min']:.4f} / {d['max']:.4f}"


def _three(d: dict | None) -> str:
    return "—" if d is None else f"{d['mean']:.3e} / {d['sigma']:.3e} / {d['max']:.3e}"


def _sci(d: dict | None) -> str:
    return "—" if d is None else f"{d['mean']:.4e} / {d['sigma']:.2e} / {d['min']:.4e} / {d['max']:.4e}"


def claim(mc: dict) -> str:
    buckets = {"met at every draw": [], "FAILED": [], "not established (no or partial data)": []}
    for key, b in mc.items():
        name = f"{ROW_LABEL[b['group']]} at `{b['corner']}`" + (f", `res_{b['res']}`" if b['group'] == "ge7" else "")
        bucket = {"pass": "met at every draw", "FAIL": "FAILED"}.get(b["verdict"], "not established (no or partial data)")
        buckets[bucket].append(name)
    return "; ".join(f"{k}: {', '.join(v)}" for k, v in buckets.items() if v) + "."


def completeness(n_back: int, mc: dict) -> str:
    planned = sum(len(v) for v in GROUPS.values()) * N_DRAWS
    back = n_back
    failing = sum(b["n_failing"] for b in mc.values())
    aborted = sum(b["n_aborted"] for b in mc.values())
    return (f"{back} of {planned} mismatch draws came back; {failing} over a limit; "
            f"{aborted} came back without a complete result; {planned - back} not run.")


def findings(mc: dict) -> list[str]:
    out = []
    for key, b in mc.items():
        where = f"{ROW_LABEL[b['group']]} at `{b['corner']}`" + (f", `res_{b['res']}`" if b['group'] == "ge7" else "")
        worst = {}
        for f in b["failures"]:
            if f["check"] not in worst or abs(f["value"] - f["limit"]) > abs(worst[f["check"]]["value"] - worst[f["check"]]["limit"]):
                worst[f["check"]] = f
        for check, f in worst.items():
            out.append(f"- **Recorded as a failure of the {check.split(' ')[0]} per-draw limit** at {where}: "
                       f"`{check}` measured {f['value']:.6g} against the limit {f['limit']:.6g} "
                       f"(seed {f['seed']}); {b['n_failing']} of {b['n_back']} draws fail the point. Proposed "
                       "correction: a sizing or topology change of the devices this row measures, or a decision "
                       "record on the limit for #17; nothing here relaxes the limit.")
        if b["n_aborted"]:
            first = b["not_run"][0]
            out.append(f"- **Recorded as a failure under MC.6 (a draw that does not converge fails)** at {where}: "
                       f"{b['n_aborted']} of {b['n_back']} draws came back without a complete result "
                       f"(klt status `{first['status']}`; first error: {first['errors'][:1] or first['missing']}). "
                       + ("Proposed correction for #17: the receiver's switching-point abort is the event the "
                          "TB.6 record `cae604e` has at `sf_m40C_hh`; it needs a diagnosed deck or a "
                          "simulation-model decision record before the point can meet MC.6, and it is not a "
                          "mismatch outcome." if b["group"] == "ge34" else
                          "Proposed correction: diagnose the abort (deck, solver options) before the point can "
                          "meet MC.6; it is not a mismatch outcome."))
        if b["n_missing"]:
            out.append(f"- {b['n_missing']} draw(s) at {where} never came back from the fleet: not run.")
        c = b["control"]
        if not c["pass"]:
            out.append(f"- NC.5 is invalid at {where}: replays identical {c['replays_identical']}, plain control invariant "
                       f"{c['plain_invariant']}, every witness varies {c['all_witnesses_vary']}, selected seeds distinct "
                       f"{c['selected_seeds_distinct']}. The point is not counted either way.")
    return out


# ----------------------------------------------------------------- helpers

def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def git_head() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=g.REPO, capture_output=True, text=True, check=True).stdout.strip()
    except Exception:  # pragma: no cover - outside a checkout
        return "unknown"


def main(argv: list[str]) -> int:
    if len(argv) >= 3 and argv[1] == "gen":
        only = None
        if len(argv) == 5 and argv[3] == "--only":
            only = set(argv[4].split(","))
        manifest = generate(Path(argv[2]), only)
        print(json.dumps({"outdir": argv[2], "dut_sha256": manifest["dut_sha256"],
                          "groups": {k: len(v) for k, v in manifest["groups"].items()}}, indent=1))
        return 0
    if len(argv) == 5 and argv[1] == "probe":
        gen_dir, out_dir, uid = Path(argv[2]), Path(argv[3]), argv[4]
        units = {u.id: u for group in plan().values() for u in group}
        unit = units[uid]
        gen_dir.mkdir(parents=True, exist_ok=True)
        (gen_dir / DUT_FILE).write_text(g.DESIGN.read_text(encoding="utf-8"))
        (gen_dir / f"{uid}.spice").write_text(unit.deck, encoding="utf-8")
        request = gen_dir / f"probe_{uid}.request.json"
        request.write_text(json.dumps(request_for([unit]), indent=1) + "\n")
        cmd = ["klt", "sim", str(request), "--backend", "local", "-o", str(out_dir / uid),
               "--report-out", str(out_dir / f"{uid}.report.json")]
        print(" ".join(cmd), file=sys.stderr)
        return subprocess.run(cmd).returncode
    if len(argv) >= 4 and argv[1] == "collect":
        gen_dir, record_dir = Path(argv[2]), Path(argv[3])
        pairs = []
        for arg in argv[4:]:
            artifacts, _, report = arg.partition("=")
            pairs.append((Path(artifacts), Path(report)))
        collected = collect(gen_dir, pairs)
        results = collected["results"]
        mc = monte_carlo(results)
        manifest_path = gen_dir / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        keep_logs(record_dir, pairs, [u for group in manifest["groups"].values() for u in group
                                      if u["point"]["draw"] == REPLAY_DRAWS[0]])
        (record_dir / "manifest.json.gz").write_bytes(gzip.compress(manifest_path.read_bytes(), 9))
        summary = {
            "monte_carlo": mc, "environment": collected["environment"],
            "manifest_header": {k: v for k, v in manifest.items() if k != "groups"},
            "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
            "counts": {"units": len(results), "mismatch_draws_back": sum(1 for r in results if r["kind"] == "mm"),
                       "by_kind": {k: sum(1 for r in results if r["kind"] == k) for k in ("mm", "mmr", "plain")},
                       "units_not_passing": sum(1 for r in results if not r["pass"])},
            "units_not_passing": [r for r in results if not r["pass"]],
        }
        (record_dir / "results.json").write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n")
        with gzip.open(record_dir / "draws.tsv.gz", "wt") as fh:
            fh.write(draws_tsv(results))
        print(json.dumps({k: {"verdict": v["verdict"], "n_pass": v["n_pass"], "n_back": v["n_back"]}
                          for k, v in mc.items()}, indent=1))
        return 0
    if len(argv) == 3 and argv[1] == "record":
        return write_record(Path(argv[2]))
    print(__doc__)
    return 2


def keep_logs(record_dir: Path, pairs: list[tuple[Path, Path]], units: list[dict]) -> None:
    """One engine log per point, resistor corner and kind (both streams), the
    `[SIB]` convention: a representative deck and log, never all of them."""
    (record_dir / "logs").mkdir(parents=True, exist_ok=True)
    for unit in units:
        for outdir, _ in pairs:
            stdout, stderr = outdir / unit["id"] / "stdout.bin", outdir / unit["id"] / "stderr.bin"
            if stdout.exists():
                text = stdout.read_text(errors="replace")
                if stderr.exists() and stderr.stat().st_size:
                    text += "\n--- stderr ---\n" + stderr.read_text(errors="replace")
                (record_dir / "logs" / f"{unit['id']}.log").write_text(text, encoding="utf-8")
                break


def load_manifest(record_dir: Path) -> dict:
    path = record_dir / "manifest.json.gz"
    if path.exists():
        with gzip.open(path, "rt") as fh:
            return json.load(fh)
    return json.loads((record_dir / "manifest.json").read_text())


def write_record(record_dir: Path) -> int:
    results = json.loads((record_dir / "results.json").read_text())
    mc = results["monte_carlo"]
    prov = _provenance(results["environment"], load_manifest(record_dir))
    commands = (record_dir / "commands.txt").read_text().splitlines() if (record_dir / "commands.txt").exists() else []
    notes = (record_dir / "notes.txt").read_text().splitlines() if (record_dir / "notes.txt").exists() else []
    text = record_text(record_dir, results["counts"]["mismatch_draws_back"], mc, prov, commands, notes)
    (record_dir / "record.md").write_text(text, encoding="utf-8")
    print(text.splitlines()[0], "->", record_dir / "record.md")
    return 0

def _provenance(env: dict, manifest: dict) -> dict:
    """What the record names: the spec revision, the commits, the engine and the
    worker's PDK, from the envelopes and the manifest."""
    try:
        pin = json.loads((SIM / "toolchain.json").read_text(encoding="utf-8"))["pdk_version"]
    except (OSError, ValueError, KeyError):
        pin = "not recorded"
    return {"spec_rev": g.tool_output(["git", "log", "-1", "--format=%h", "--", SPEC_FILE], cwd=g.REPO) or "unknown",
            "commit": manifest.get("git_head", "unknown")[:7], "collector": git_head()[:7],
            "klt": env.get("klt_version") or g.tool_output(["klt", "--version"]) or "not recorded",
            "engine": env.get("engine_version") or "not recorded",
            "pdk": _pdk_summary(env.get("worker_pdk")), "jobs": env.get("jobs") or [],
            "pin": pin, "osdi": ", ".join(Path(p).name for p in PDK_JSON["osdi"]),
            "max_workers": env.get("max_workers")}


def _pdk_summary(pdk: dict | None) -> dict | str:
    """The worker's PDK as the header prints it: variant, installed release and stamp."""
    if not pdk:
        return "not recorded"
    install = pdk.get("install") or {}
    return {"variant": pdk.get("variant"), "release": install.get("version"), "stamp": pdk.get("stamp_text"),
            "root": pdk.get("root")}


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
