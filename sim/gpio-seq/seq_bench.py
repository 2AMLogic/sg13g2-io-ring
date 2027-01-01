#!/usr/bin/env python3
"""Power-sequencing bench of ``io_gpio`` (issue #91): VDDIO-first startup, VDD-first
startup and VDD removal with VDDIO held up.

    python3 seq_bench.py gen <gen-dir> [--netlist PATH] [--points tt_25C_ll,...]
    python3 seq_bench.py collect <gen-dir> <report> <record-dir> [--label TEXT]

``gen`` writes one self-contained ngspice deck per (case, point) and the deck-list
request ``seq.request.json`` for ``klt sim`` on the batch fleet. ``--netlist``
selects the cell netlist (default ``design/io_gpio.spice``), so the unchanged
netlist and the corrected one run the same stimuli. ``collect`` reads the report
and writes ``results.json``, ``record.md`` and the gzipped traces.

Every waveform source, bound and case is defined here; README.md states them.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
REPO = SIM.parent
sys.path.insert(0, str(SIM))

import gpio_common as g  # noqa: E402
from measurements import parse_measurements  # noqa: E402

PDK = json.loads((SIM / "pdk.json").read_text(encoding="utf-8"))
PDK_REL = f"$PDK_ROOT/{PDK['default_variant']}"
DUT = "io_gpio.spice"

# --- Bench criteria (exploratory, issue #91; not spec rows) ----------------------------
#: VDD cutoff: below it, with VDDIO up, the pad must be high impedance.
VDD_CUTOFF_V = 0.30
#: VDDIO counts as up from this fraction of the corner's VDDIO.
VDDIO_UP_FRAC = 0.9
#: pad-current bound at the settled read points (the GE.6 hot-corner limit, used at every point).
PAD_BOUND_A = 1e-6
#: an excursion above the bound may last this long in total (charge spikes of internal nodes switching).
OVER_BOUND_MAX_S = 100e-9
#: an output-device gate is "off" within this of its own source rail.
GATE_OFF_V = 0.30
#: VDDIO current above this counts as contention/crowbar time.
IVDDIO_FLAG_A = 1e-3

RAMP_S = 10e-6                 # every rail ramp, linear, 0 -> full
KICK_ON_S, KICK_OFF_S = 12e-6, 13e-6
KICK_RECOVER_S = 1e-6
PAD_SETTLE_S = 0.5e-6          # after a pad-source edge, before its charging current is graded
PROCS, TEMPS = g.PROCESS, g.TEMPERATURES_C
CODES = ("ll", "hh")
LATCHES = ("xs_na", "xs_pa", "xs_nb", "xs_pb", "xs_pl")
GATES = ("ngate_a", "pgate_a", "ngate_b", "pgate_b", "pull_h")
TRACE_VECTORS = ["v(vdd)", "v(vddio)", "v(pad)", "i(vsense)", "ivddio",
                 *(f"v(xdut.{n})" for n in GATES)]
TRACE_NAMES = ["vdd", "vddio", "vpad", "ipad", "ivddio", *GATES]
TRACE_STEP = 200e-9

#: forced driver states a seed kick writes, as the output of each shifter
#: (ngate_a, pgate_a, ngate_b, pgate_b, pull_h); 1 is VDDIO.
SEEDS = {
    "contend": (1, 0, 1, 0, 1),   # every NMOS on, every PMOS on, pull-down on
    "safe": (0, 1, 0, 1, 0),      # the complement: everything off
    "up": (0, 0, 0, 0, 0),        # PMOS on, NMOS off
    "down": (1, 1, 1, 1, 1),      # NMOS and pull-down on, PMOS off
    "cross": (0, 0, 1, 1, 0),     # slice A pulls up, slice B pulls down
}
#: core input states (dout, oe, pd, drv) as multiples of VDD: the core inputs follow VDD.
CORE = {"hiz": (0, 0, 0, 0), "drive_hi": (1, 1, 0, 1), "drive_lo": (0, 1, 0, 1), "pull": (0, 0, 1, 0)}


class Case:
    def __init__(self, name, seq, core, seed=None):
        self.name, self.seq, self.core, self.seed = name, seq, core, seed


CASES = [
    Case("vddio_first_contend", "vddio_first", "hiz", "contend"),
    Case("vddio_first_safe", "vddio_first", "hiz", "safe"),
    Case("vddio_first_up", "vddio_first", "hiz", "up"),
    Case("vddio_first_down", "vddio_first", "hiz", "down"),
    Case("vddio_first_cross", "vddio_first", "hiz", "cross"),
    Case("vddio_first_contend_core_hi", "vddio_first", "drive_hi", "contend"),
    Case("vdd_first_hiz", "vdd_first", "hiz"),
    Case("vdd_first_drive_hi", "vdd_first", "drive_hi"),
    Case("vdd_first_drive_lo", "vdd_first", "drive_lo"),
    Case("vdd_first_pull", "vdd_first", "pull"),
    Case("removal_hiz", "removal", "hiz"),
    Case("removal_drive_hi", "removal", "drive_hi"),
    Case("removal_drive_lo", "removal", "drive_lo"),
    Case("removal_pull", "removal", "pull"),
]

# --- Sequence timelines ----------------------------------------------------------------
# Each is (vdd points, vddio points, pad points, t_stop, reads). A rail point is
# (time, 0|1); a pad point (time, fraction of the instantaneous VDDIO); a read is
# (name, time) of a settled sample.
def _steps(t0, levels):
    """PAD held at each level for 10 us, 1 us transitions, starting at t0."""
    out, t = [], t0
    for prev, level in zip([levels[0], *levels[1:]], levels[1:]):
        out += [(t, prev), (t + 1e-6, level)]
        t += 10e-6
    return out


def timeline(seq):
    if seq == "vddio_first":
        vddio = [(0, 0), (1e-6, 0), (1e-6 + RAMP_S, 1)]
        vdd = [(0, 0), (60e-6, 0), (60e-6 + RAMP_S, 1)]
        pad = [(0, .5), (20e-6, .5), (21e-6, 0), (30e-6, 0), (31e-6, .5), (40e-6, .5), (41e-6, 1),
               (50e-6, 1), (51e-6, .5), (80e-6, .5), (81e-6, 0), (90e-6, 0), (91e-6, 1)]
        reads = [("off_0", 29.9e-6), ("off_mid", 39.9e-6), ("off_hi", 49.9e-6),
                 ("on_mid", 79.9e-6), ("on_0", 89.9e-6), ("on_hi", 99.9e-6)]
        return vdd, vddio, pad, 100e-6, reads
    if seq == "vdd_first":
        vdd = [(0, 0), (1e-6, 0), (1e-6 + RAMP_S, 1)]
        vddio = [(0, 0), (20e-6, 0), (20e-6 + RAMP_S, 1)]
        pad = [(0, .5), (40e-6, .5), (41e-6, 0), (50e-6, 0), (51e-6, 1)]
        reads = [("on_mid", 39.9e-6), ("on_0", 49.9e-6), ("on_hi", 59.9e-6)]
        return vdd, vddio, pad, 60e-6, reads
    # removal: both rails up from t = 0 (powered preconditioning by the core inputs).
    vdd = [(0, 1), (20e-6, 1), (20e-6 + RAMP_S, 0)]
    vddio = [(0, 1)]
    pad = [(0, .5), (10e-6, .5), (11e-6, 0), (15e-6, 0), (16e-6, 1), (19e-6, 1), (20e-6, .5),
           (40e-6, .5), (41e-6, 0), (50e-6, 0), (51e-6, .5), (60e-6, .5), (61e-6, 1)]
    reads = [("on_mid", 9.9e-6), ("on_0", 14.9e-6), ("on_hi", 18.9e-6),
             ("off_mid", 39.9e-6), ("off_0", 49.9e-6), ("off_mid2", 59.9e-6), ("off_hi", 69.9e-6)]
    return vdd, vddio, pad, 70e-6, reads


def quiet_expr(pad_pts):
    """1 outside every pad-source transition and the PAD_SETTLE_S after it."""
    terms = [f"((time lt {t0:g}) or (time ge {t1 + PAD_SETTLE_S:g}))"
             for (t0, a), (t1, b) in zip(pad_pts, pad_pts[1:]) if a != b]
    return " and ".join(terms) or "time ge 0"


def pwl(points, scale=1.0):
    return "PWL(" + " ".join(f"{t:g} {v * scale:g}" for t, v in points) + ")"


def points_all():
    return [f"{p}_{f'{t:g}'.replace('-', 'm')}C_{c}" for c in CODES for p in PROCS for t in TEMPS]


def model_lines(proc):
    files = PDK["model_libs"]
    return [f'.lib "{PDK_REL}/{files["mos_lv"]}" mos_{proc}',
            f'.lib "{PDK_REL}/{files["mos_hv"]}" mos_{proc}',
            f'.lib "{PDK_REL}/{files["res"]}" res_typ',
            f'.lib "{PDK_REL}/{files["cap"]}" cap_typ',
            f'.lib "{PDK_REL}/libs.tech/ngspice/models/cornerDIO.lib" dio_tt']


def deck(case: Case, point: str) -> str:
    proc, temp, code = g.parse_corner_name(point)
    vdd, vddio = g.SUPPLIES[code]
    vdd_pts, vddio_pts, pad_pts, t_stop, reads = timeline(case.seq)
    dout, oe, pd, drv = CORE[case.core]
    lines = [f"* gpio_seq {case.name} {point}: VDD {vdd:g} V, VDDIO {vddio:g} V (sim/gpio-seq/seq_bench.py)",
             *model_lines(proc), f".temp {temp:g}", f".include {DUT}",
             "* Gear integration: trapezoidal rings on the stiff pad source and reads as a false pad current.",
             ".options method=gear",
             f"VVDD vdd 0 {pwl(vdd_pts, vdd)}", "VVSS vss 0 0",
             f"VVDDIO vddio 0 {pwl(vddio_pts, vddio)}", "VVSSIO vssio 0 0",
             "* core inputs are core-domain signals: they follow the instantaneous VDD.",
             *(f"B{n} {n} vss V = v(vdd) * {k}" for n, k in (("dout", dout), ("oe", oe), ("pd", pd), ("drv", drv))),
             "* pad forced to a fraction of the instantaneous VDDIO; VSENSE reads the current into the pad.",
             f"VFRAC frac 0 {pwl(pad_pts)}",
             "BPAD padf vssio V = v(frac) * v(vddio)",
             "VSENSE padf pad 0",
             "XDUT pad din dout oe pd drv vdd vss vddio vssio io_gpio"]
    if case.seed:
        lines += ["* seed kick: a switch pulls one latch node of every up-shifter to VSSIO for 1 us, then opens.",
                  f"VKICK kick 0 PWL(0 0 {KICK_ON_S:g} 0 {KICK_ON_S + 10e-9:g} 1 "
                  f"{KICK_OFF_S:g} 1 {KICK_OFF_S + 10e-9:g} 0)",
                  ".model swkick SW(vt=0.5 vh=0.1 ron=200 roff=1e12)"]
        for latch, out in zip(LATCHES, SEEDS[case.seed]):
            # out = not lb: out high is lb low.
            node = "lb" if out else "la"
            lines.append(f"SK_{latch} xdut.{latch}.{node} vssio kick 0 swkick")
    lines += [".control", *(f"pre_osdi '{PDK_REL}/{p}'" for p in PDK["osdi"]),
              "set num_threads=1", "set numdgt=10",
              "save " + " ".join(["v(vdd)", "v(vddio)", "v(pad)", "i(vsense)", "i(vvddio)",
                                  *(f"v(xdut.{n})" for n in GATES),
                                  *(f"v(xdut.{latch}.{n})" for latch in LATCHES for n in ("la", "lb"))]),
              f"tran {TRACE_STEP:g} {t_stop:g} 0 20n",
              "let ivddio = -i(vvddio)",
              # `meas` is 0 during the seed kick and its recovery: preconditioning, not measurement.
              ("let meas = (time lt %g) or (time ge %g)" % (KICK_ON_S, KICK_OFF_S + KICK_RECOVER_S)
               if case.seed else "let meas = time ge 0"),
              f"let armed = meas and (v(vdd) lt {VDD_CUTOFF_V:g}) and (v(vddio) gt {VDDIO_UP_FRAC * vddio:g})",
              "let apad = meas * abs(i(vsense))",
              "let aivddio = meas * abs(ivddio)",
              "let pa = armed * (v(vddio) - v(xdut.pgate_a))",
              "let pb = armed * (v(vddio) - v(xdut.pgate_b))",
              "let na = armed * v(xdut.ngate_a)",
              "let nb = armed * v(xdut.ngate_b)",
              "let pl = armed * v(xdut.pull_h)",
              "let ai_armed = armed * apad",
              f"let quiet = {quiet_expr(pad_pts)}",
              "let ai_quiet = armed * quiet * apad",
              f"let over = ai_quiet gt {PAD_BOUND_A:g}",
              # the rail ramp below "VDDIO up" with VDD down: reported, not graded.
              f"let low = meas and (v(vdd) lt {VDD_CUTOFF_V:g}) and (v(vddio) le {VDDIO_UP_FRAC * vddio:g})",
              "let ai_low = low * apad",
              f"let over_low = ai_low gt {PAD_BOUND_A:g}",
              "let iv_armed = armed * aivddio",
              f"let cont = aivddio gt {IVDDIO_FLAG_A:g}",
              f"let drvon = ((v(vddio) - v(xdut.pgate_a)) gt 1) or ((v(vddio) - v(xdut.pgate_b)) gt 1) "
              "or (v(xdut.ngate_a) gt 1) or (v(xdut.ngate_b) gt 1) or (v(xdut.pull_h) gt 1)",
              f"let up = meas and (v(vddio) gt {VDDIO_UP_FRAC * vddio:g})",
              "let drv_armed = armed * drvon",
              # opposite devices on at once: any PMOS gate on with any NMOS or pull-down gate on.
              "let popp = meas * ((((v(vddio) - v(xdut.pgate_a)) gt 1) or ((v(vddio) - v(xdut.pgate_b)) gt 1)) "
              "and ((v(xdut.ngate_a) gt 1) or (v(xdut.ngate_b) gt 1) or (v(xdut.pull_h) gt 1)))",
              "let cont_armed = armed * cont",
              "let cont_up = up * cont"]
    measured = [("armed_s", "integ armed"), ("pa", "max pa"), ("pb", "max pb"), ("na", "max na"),
                ("nb", "max nb"), ("pl", "max pl"), ("ipad_armed_pk", "max ai_armed"),
                ("ivddio_armed_pk", "max iv_armed"), ("ivddio_pk", "max aivddio"), ("ipad_pk", "max apad"),
                ("ipad_quiet_pk", "max ai_quiet"), ("over_s", "integ over"),
                ("ipad_low_pk", "max ai_low"), ("over_low_s", "integ over_low"), ("opp_s", "integ popp"), ("cont_s", "integ cont_up"), ("cont_armed_s", "integ cont_armed"), ("drv_armed_s", "integ drv_armed")]
    for name, spec in measured:
        kind, vec = spec.split()
        lines.append(f"meas tran {name} {kind.upper()} {vec} from=0 to={t_stop:g}")
    for read, at in reads:
        for name, vec in (("ipad", "i(vsense)"), ("ivddio", "ivddio"), ("vpad", "v(pad)"),
                          ("vdd", "v(vdd)"), ("vddio", "v(vddio)"),
                          *((n, f"v(xdut.{n})") for n in GATES)):
            lines.append(f"meas tran {read}__{name} FIND {vec} AT={at:g}")
        for latch in LATCHES:
            for node in ("la", "lb"):
                lines.append(f"meas tran {read}__{latch}_{node} FIND v(xdut.{latch}.{node}) AT={at:g}")
    names = [n for n, _ in measured] + [
        f"{read}__{n}" for read, _ in reads
        for n in ("ipad", "ivddio", "vpad", "vdd", "vddio", *GATES,
                  *(f"{l}_{x}" for l in LATCHES for x in ("la", "lb")))]
    lines += [f'echo "m_{n} = $&{n}"' for n in names]
    # linearize resamples the saved vectors onto the print step of the tran card.
    lines += ["set wr_singlescale", "set wr_vecnames",
              f"linearize {' '.join(TRACE_VECTORS)}",
              f"wrdata out/trace.txt {' '.join(TRACE_VECTORS)}",
              ".endc", ".end", ""]
    return "\n".join(lines)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def units(points):
    for case in CASES:
        for point in points:
            yield f"{case.name}__{point}", case, point


def generate(outdir: Path, netlist: Path, points) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    dut = netlist.read_text(encoding="utf-8")
    (outdir / DUT).write_text(dut, encoding="utf-8")
    manifest = {"dut_sha256": sha(dut), "points": points, "cases": [c.name for c in CASES],
                "criteria": {"vdd_cutoff_v": VDD_CUTOFF_V, "vddio_up_frac": VDDIO_UP_FRAC,
                             "pad_bound_a": PAD_BOUND_A, "over_bound_max_s": OVER_BOUND_MAX_S, "gate_off_v": GATE_OFF_V,
                             "ivddio_flag_a": IVDDIO_FLAG_A}, "units": {}}
    decks = []
    for uid, case, point in units(points):
        text = deck(case, point)
        (outdir / f"{uid}.spice").write_text(text, encoding="utf-8")
        manifest["units"][uid] = {"case": case.name, "point": point, "deck_sha256": sha(text)}
        decks.append({"id": uid, "deck": f"{uid}.spice", "inputs": [DUT], "timeout_s": 300,
                      "outputs": ["out/trace.txt"]})
    request = {"backend": "batch", "models": {"pdk": PDK["default_variant"]}, "decks": decks,
               "options": {"max_workers": 16}}
    if sum(d["timeout_s"] for d in decks) + 120 > 3480:
        request["batch"] = {"job_timeout_s": 3480}
    (outdir / "seq.request.json").write_text(json.dumps(request, indent=1) + "\n", encoding="utf-8")
    (outdir / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    return manifest


# --- Collect ---------------------------------------------------------------------------
GATE_MAX_KEYS = ("pa", "pb", "na", "nb", "pl")     # pgate keys are VDDIO - v(pgate)
SEQS = ("vddio_first", "vdd_first", "removal")


def names_of(case: Case) -> list[str]:
    return ["armed_s", *GATE_MAX_KEYS, "ipad_armed_pk", "ivddio_armed_pk", "ivddio_pk", "ipad_pk",
            "ipad_quiet_pk", "over_s", "ipad_low_pk", "over_low_s", "opp_s", "cont_s", "cont_armed_s",
            "drv_armed_s"] + [
        f"{read}__{n}" for read, _ in timeline(case.seq)[4]
        for n in ("ipad", "ivddio", "vpad", "vdd", "vddio", *GATES, *(f"{l}_{x}" for l in LATCHES for x in ("la", "lb")))]


def off_reads(m: dict, case: Case, vddio: float):
    """The settled reads taken with VDD below the cutoff and VDDIO up."""
    return [r for r, _ in timeline(case.seq)[4]
            if m[f"{r}__vdd"] < VDD_CUTOFF_V and m[f"{r}__vddio"] > VDDIO_UP_FRAC * vddio]


def grade(m: dict, case: Case, vddio: float) -> list[str]:
    """The bench criteria one unit misses (empty: met)."""
    miss = []
    if m["opp_s"] > 0:
        miss.append("opposite")
    if m["armed_s"] > 0:
        if max(m[k] for k in GATE_MAX_KEYS) > GATE_OFF_V:
            miss.append("gate")
        if any(abs(m[f"{r}__ipad"]) > PAD_BOUND_A for r in off_reads(m, case, vddio)):
            miss.append("settled_pad")
        if m["over_s"] > OVER_BOUND_MAX_S:
            miss.append("pad_excursion")
    elif case.seq != "vdd_first":
        miss.append("never_armed")
    return miss


def seed_taken(m: dict, case: Case, vddio: float) -> bool | None:
    """Whether every latch read at the first VDD-off sample holds the seeded state;
    None for a case without a seed."""
    if not case.seed:
        return None
    read = timeline(case.seq)[4][0][0]
    return all((m[f"{read}__{latch}_lb"] < vddio / 2) == bool(out)
               for latch, out in zip(LATCHES, SEEDS[case.seed]))


def compact_trace(path: Path) -> bytes:
    lines = path.read_text().split("\n")
    out = ["time_s," + ",".join(TRACE_NAMES)]
    for line in lines[1:]:
        if line.strip():
            out.append(",".join(f"{float(x):.4g}" for x in line.split()))
    return gzip.compress(("\n".join(out) + "\n").encode(), mtime=0)


def collect_units(manifest: dict, report: dict, arts: Path) -> tuple[dict, dict]:
    cases = {c.name: c for c in CASES}
    ran = {u["id"]: u for u in report.get("units", [])}
    results, traces = {}, {}
    for uid, meta in manifest["units"].items():
        case = cases[meta["case"]]
        vddio = g.SUPPLIES[g.parse_corner_name(meta["point"])[2]][1]
        unit = ran.get(uid)
        entry = {"case": case.name, "point": meta["point"], "status": unit.get("status") if unit else "not run"}
        results[uid] = entry
        if not unit:
            continue
        if unit.get("deck_sha256") != meta["deck_sha256"]:
            entry["status"] = "wrong deck"
            continue
        stdout = arts / uid / "stdout.bin"
        m = parse_measurements(stdout.read_text(errors="replace")) if stdout.is_file() else {}
        missing = [n for n in names_of(case) if n not in m]
        trace = arts / uid / "out" / "trace.txt"
        if entry["status"] != "pass" or missing or not trace.is_file():
            entry["status"] = "incomplete" if entry["status"] == "pass" else entry["status"]
            entry["missing"] = missing[:5]
            entry["diagnostics"] = [d.get("code") for d in unit.get("diagnostics") or []]
            continue
        entry["m"] = m
        entry["miss"] = grade(m, case, vddio)
        entry["seed_taken"] = seed_taken(m, case, vddio)
        traces[uid] = compact_trace(trace)
    return results, traces


def ran_of(results, case=None):
    return [r for r in results.values() if "m" in r and (case is None or r["case"] == case)]


def span(values, scale=1.0):
    return "—" if not values else f"{min(values) * scale:.3g} .. {max(values) * scale:.3g}"


def top(rows, key):
    if not rows:
        return "—"
    r = max(rows, key=lambda r: r["m"][key])
    return f"{r['m'][key]:.3g} `{r['point']}`"


def case_table(results) -> str:
    rows = []
    for case in CASES:
        planned = [r for r in results.values() if r["case"] == case.name]
        ran = ran_of(results, case.name)
        armed = case.seq != "vdd_first"
        seeded = [r for r in ran if r["seed_taken"] is not None]
        rows.append([
            f"`{case.name}`", f"{len(ran)}/{len(planned)}",
            f"{sum(r['seed_taken'] for r in seeded)}/{len(seeded)}" if seeded else "—",
            sum(r["m"]["drv_armed_s"] > 0 for r in ran) if armed else "n/a",
            sum(r["m"]["opp_s"] > 0 for r in ran),
            top(ran, "ivddio_armed_pk") if armed else top(ran, "ivddio_pk"),
            top(ran, "ipad_quiet_pk") if armed else top(ran, "ipad_pk"),
            f"{max((r['m']['cont_armed_s' if armed else 'cont_s'] for r in ran), default=0) * 1e6:.3g}",
            f"{max((r['m']['over_s'] for r in ran), default=0) * 1e6:.3g}" if armed else "n/a",
            f"{sum(not r['miss'] for r in ran)}/{len(planned)}"])
    return g.table(["Case", "Ran", "Seed latched", "Points with a device on, VDD off", "Points with opposite devices on",
                    "Peak IVDDIO (A)", "Peak \\|IPAD\\| (A)", "Longest IVDDIO > 1 mA (µs)",
                    "Longest \\|IPAD\\| > 1 µA (µs)", "Meet criteria"], rows)


def settled_table(results, baseline=None) -> str:
    rows = []
    for case in CASES:
        core = dict(zip(("dout", "oe", "pd", "drv"), CORE[case.core]))
        core_s = ",".join(k for k, v in core.items() if v) or "none"
        pad_pts = timeline(case.seq)[2]
        for read, at in timeline(case.seq)[4]:
            frac = [v for t, v in pad_pts if t <= at][-1]
            row = [f"`{case.name}`", read, {0: "0", .5: "VDDIO/2", 1: "VDDIO"}[frac], core_s]
            for res in ([baseline] if baseline is not None else []) + [results]:
                ran = ran_of(res, case.name)
                row += [span([r["m"][f"{read}__ivddio"] for r in ran]),
                        span([abs(r["m"][f"{read}__ipad"]) for r in ran])]
            rows.append(row)
    head = ["Case", "Read", "PAD bias", "Core inputs high (at VDD)"]
    if baseline is not None:
        head += ["Baseline IVDDIO (A)", "Baseline \\|IPAD\\| (A)"]
    head += ["IVDDIO (A)", "\\|IPAD\\| (A)"]
    return g.table(head, rows)


def write_record(record: Path, manifest, results, traces, report, args) -> None:
    record.mkdir(parents=True, exist_ok=False)
    (record / "traces").mkdir()
    (record / "decks").mkdir()
    for uid, data in traces.items():
        (record / "traces" / f"{uid}.csv.gz").write_bytes(data)
    for case in CASES:
        uid = f"{case.name}__tt_25C_ll"
        src = args.gen / f"{uid}.spice"
        if src.is_file():
            (record / "decks" / src.name).write_bytes(src.read_bytes())
    (record / "decks" / DUT).write_bytes((args.gen / DUT).read_bytes())
    (record / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    with gzip.GzipFile(record / "report.json.gz", "wb", mtime=0) as fh:
        fh.write(json.dumps(report).encode())
    (record / "results.json.gz").write_bytes(gzip.compress(json.dumps(results, sort_keys=True).encode(), mtime=0))
    if args.receipt:
        (record / "submit.txt").write_text(args.receipt.read_text())
    baseline = None
    if args.baseline:
        baseline = json.loads(gzip.decompress((args.baseline / "results.json.gz").read_bytes()))
    ran = ran_of(results)
    bad = [(u, r) for u, r in results.items() if "m" not in r]
    failed = [(u, r) for u, r in results.items() if r.get("miss")]
    status = "INCOMPLETE" if bad else ("FAIL" if failed else "pass")
    env = report.get("environment", {})
    lines = [f"# {record.name}", "",
             f"**Status**: {status} (exploratory bench criteria of issue #91; no spec row)",
             f"**Experiment**: gpio-seq (power sequencing of `io_gpio`), {args.label}",
             f"**Design netlist**: sha256 `{manifest['dut_sha256']}` (copy in `decks/{DUT}`)",
             f"**Repo commit**: `{g.tool_output(['git', 'rev-parse', '--short', 'HEAD'], cwd=REPO)}`; "
             f"klt `{g.tool_output(['klt', '--version'])}`; engine `{env.get('engine_version', 'not recorded')}`; "
             f"PDK `{PDK['default_variant']}` pin "
             f"`{json.loads((SIM / 'toolchain.json').read_text())['pdk_version']}`",
             f"**Fleet receipt**: `{json.dumps(env.get('remote'), sort_keys=True)}`",
             f"**Criteria**: `{json.dumps(manifest['criteria'], sort_keys=True)}`", "",
             "## Commands", "", "```",
             "python3 sim/gpio-seq/seq_bench.py gen <gen> [--netlist <netlist>]",
             "klt sim <gen>/seq.request.json --backend batch --submit-only --wait-for-capacity 600 -o <out>",
             "klt sim <gen>/seq.request.json --backend batch --attach <job> -o <out> --format json --report-out <report>",
             "python3 sim/gpio-seq/seq_bench.py collect <gen> <report> <out> sim/gpio-seq/records/<id>",
             "```", "",
             "## Coverage", "",
             f"{len(ran)} of {len(results)} units ran and were measured; {len(bad)} missing; "
             f"{len(failed)} of those measured miss a criterion."]
    if bad:
        lines += ["", "Missing units:", ""] + [f"- `{u}`: {r['status']} {r.get('diagnostics', '')}" for u, r in bad]
    lines += ["", "## Cases", "",
              "VDD-off columns cover VDD below the cutoff with VDDIO up (kick window excluded). `vdd_first` never "
              "has VDD off with VDDIO up, so its current and duration columns cover the whole sequence, where a "
              "driving core state against the forced pad is expected drive, not contention.", "",
              case_table(results), ""]
    if baseline is not None:
        lines += ["## Baseline, same stimuli", "", case_table(baseline), ""]
    low = [r for r in ran if r["case"].startswith("vddio_first")]
    lines += ["## VDDIO ramp below \"up\" with VDD off (reported, not graded)", "",
              f"`vddio_first` cases, VDD off and VDDIO at or below 0.9 of its final value: peak |IPAD| "
              f"{top(low, 'ipad_low_pk')} A; longest time above 1 µA "
              f"{max((r['m']['over_low_s'] for r in low), default=0) * 1e6:.3g} µs.", "",
              "## Worst gate levels with VDD off and VDDIO up", ""]
    armed = [r for r in ran if r["m"]["armed_s"] > 0]
    lines += [g.table(["Quantity", "Worst (V), point"],
                      [[n, top(armed, k)] for n, k in (("VDDIO - pgate_a", "pa"), ("VDDIO - pgate_b", "pb"),
                                                       ("ngate_a", "na"), ("ngate_b", "nb"), ("pull_h", "pl"))]), "",
              "## Settled currents", "",
              "Each cell is the range over the points that ran. IVDDIO is the current out of the VDDIO source; with "
              "PAD at VDDIO/2 it includes the receiver's crossover current.", "",
              settled_table(results, baseline), ""]
    (record / "record.md").write_text("\n".join(lines))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    gen = sub.add_parser("gen")
    gen.add_argument("outdir", type=Path)
    gen.add_argument("--netlist", type=Path, default=g.DESIGN)
    gen.add_argument("--points", help="comma-separated PVT.6 names (default: the 30 points)")
    col = sub.add_parser("collect")
    col.add_argument("gen", type=Path)
    col.add_argument("report", type=Path)
    col.add_argument("artifacts", type=Path)
    col.add_argument("record", type=Path)
    col.add_argument("--label", default="")
    col.add_argument("--baseline", type=Path, help="an earlier record directory to set beside this one")
    col.add_argument("--receipt", type=Path, help="the submission transcript to keep with the record")
    args = ap.parse_args()
    if args.cmd == "collect":
        manifest = json.loads((args.gen / "manifest.json").read_text())
        report = g.load_report(args.report)
        results, traces = collect_units(manifest, report, args.artifacts)
        write_record(args.record, manifest, results, traces, report, args)
        print(f"{sum('m' in r for r in results.values())}/{len(results)} measured; {args.record}/record.md")
        return 0
    points = args.points.split(",") if args.points else points_all()
    m = generate(args.outdir, args.netlist, points)
    print(f"{len(m['units'])} decks; netlist sha256 {m['dut_sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
