#!/usr/bin/env python3
"""Grade the `klt sim` reports of the DC bench and write its record.

    python3 collect.py <record-dir> <klt-outdir> [--probes <dir>]

<record-dir> is `sim/gpio-dc/corners/<record-id>/`, holding the requests;
<klt-outdir>/<name>/report.json is each request's report (missing when the
fleet refused it). Writes `results.tsv` (every point's graded values) and the
append-only Markdown record `sim/gpio-dc/records/<record-id>.md`.

Grading is against the proposed limits of `spec/io-ring.md` §4, §2 and §6 at
the revision the record names. Each row reports the worst measured value over
its points, the limit, the margin and the binding corner. A missed limit is a
failure with a proposed correction; nothing here relaxes a limit. A point
that did not run is reported as such, never as a pass.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent))
import gpio_common as g  # noqa: E402
import gen_requests as gen  # noqa: E402

NODE = gen.NODE_PREFIX


def base_name(name: str) -> str:
    """A PVT.6 name without its resistor-corner suffix."""
    for suffix in ("_typ", "_bcs", "_wcs"):
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return name


def point_name(report_name: str, corner: dict) -> str | None:
    """PVT.6 name of one corner of one request; a `force_*` corner carries its
    resistor corner as the suffix `_typ`, `_bcs` or `_wcs`. None when the
    corner's rails are not one of the coded supply pairs."""
    if report_name.startswith("force_"):
        process, _, resistor = corner["process"].partition("_")
        code = report_name.split("_", 1)[1]
        return g.corner_name(process, corner["temperature_c"], code) + (f"_{resistor}" if resistor else "")
    supply = corner["supply_v"]
    code = next((c for c, v in g.SUPPLIES.items()
                if (abs(v[0] - supply["vvdd"]) < 1e-9 and abs(v[1] - supply["vvddio"]) < 1e-9)), None)
    if code is None:
        return None
    return g.corner_name(corner["process"], corner["temperature_c"], code)


class Point:
    def __init__(self, name, corner):
        self.name = name
        self.corner = corner
        self.status = corner.get("status")
        self.v = {m["name"]: m.get("value") for m in corner.get("measurements", [])}

    def get(self, key):
        return self.v.get(key)


def worst(points, key, mode):
    """The binding point of `key`: the largest (mode 'max') or smallest value."""
    rows = [(p, p.get(key)) for p in points if g.finite(p.get(key))]
    if not rows:
        return None, None
    p, v = (max if mode == "max" else min)(rows, key=lambda r: r[1])
    return p, v


def margin(mode, value, limit):
    return limit - value if mode == "max" else value - limit


def row(label, points, key, mode, limit, unit="V", scale=1.0, fmt="{:.4g}"):
    p, v = worst(points, key, mode)
    if v is None:
        return [label, "—", fmt.format(limit * scale) if limit is not None else "—", "—", "—", "not run"]
    m = margin(mode, v, limit)
    return [label, fmt.format(v * scale), fmt.format(limit * scale), fmt.format(m * scale),
            f"`{p.name}`", "pass" if m >= 0 else "FAIL"]


GE9_CURRENTS = ("vddio_lo", "vddio_hi", "vdd_lo", "vdd_hi")
RAN = ("pass", "fail")   # a point whose own klt limit failed still ran


def device_stress(points, subckts):
    """Per device, the largest |VGS|, |VGD| and |VDS| over every step of every
    point that ran, from the node potentials the `force_*` requests read. A
    device with no complete reading stays in the table with `read` 0."""
    out = {}
    for dev in g.devices(subckts, "io_gpio", "XDUT", gen.CELL_PINS):
        if not dev["model"].startswith("sg13_"):
            continue
        pins = dev["nodes"]
        best = out.setdefault((dev["model"], dev["instance"]),
                              {"vgs": (None, None), "vgd": (None, None), "vds": (None, None), "read": 0, "unread": 0})
        for p in points:
            for step in gen.FORCE_STEPS:
                d, s, gate = (p.get(f"{step}.{gen.node_name(pins[pin])}") for pin in ("d", "s", "g"))
                if p.status not in RAN or not all(g.finite(v) for v in (d, s, gate)):
                    best["unread"] += 1
                    continue
                best["read"] += 1
                for name, value in (("vgs", gate - s), ("vgd", gate - d), ("vds", d - s)):
                    if best[name][0] is None or abs(value) > best[name][0]:
                        best[name] = (abs(value), f"{p.name} {step}")
    return out


def stress_table(stress):
    """One row per device; the verdict is the last cell."""
    rows = []
    for (model, inst), s in sorted(stress.items(), key=lambda kv: kv[0][1]):
        if not s["read"]:
            rows.append([f"`{inst}`", model, "—", "—", "—", "—", "—", "—", "not run"])
            continue
        hv = model.startswith("sg13_hv")
        gmax, dmax = (g.HV_GATE_MAX_V, g.HV_DRAIN_MAX_V) if hv else (g.LV_GATE_MAX_V, None)
        gates, gate_at = max(s["vgs"], s["vgd"], key=lambda r: r[0])
        ok = gates <= gmax and (dmax is None or s["vds"][0] <= dmax)
        verdict = "FAIL" if not ok else "incomplete" if s["unread"] else "pass"
        rows.append([f"`{inst}`", model, f"{s['vgs'][0]:.4f}", f"{s['vgd'][0]:.4f}", f"{s['vds'][0]:.4f}",
                     f"{gmax:g} ({'ESD.6' if hv else 'ESD.8'})" + (f", {dmax:g} (ESD.7)" if dmax else ", no VDS limit"),
                     f"{gmax - gates:+.4f} V gate" + (f", {dmax - s['vds'][0]:+.4f} V drain" if dmax else ""),
                     gate_at, verdict])
    return rows


def stress_findings(stress):
    """Prose for each ESD row that a measured value exceeds; nothing otherwise."""
    checks = (("ESD.6", "sg13_hv", ("vgs", "vgd"), g.HV_GATE_MAX_V, "gate differential"),
              ("ESD.7", "sg13_hv", ("vds",), g.HV_DRAIN_MAX_V, "drain-source voltage"),
              ("ESD.8", "sg13_lv", ("vgs", "vgd"), g.LV_GATE_MAX_V, "gate differential"))
    out = []
    for row_id, family, keys, limit, what in checks:
        over = [(s[k][0], inst, s[k][1]) for (model, inst), s in stress.items()
                if model.startswith(family) and s["read"] for k in keys if s[k][0] > limit]
        if not over:
            continue
        value, inst, where = max(over)
        text = (f"**Recorded as a failure of {row_id}**: {len({i for _, i, _ in over})} device(s) exceed the proposed "
                f"{limit:.2f} V {what}; the largest is {value:.4f} V (margin {limit - value:+.4f} V) on `{inst}` at `{where}`.")
        if row_id == "ESD.6":
            text += (" Proposed correction for #17 (a spec change by decision record; analysis in `design/README.md`): "
                     "ratify the steady-state gate bound of the pad-facing and output-gate devices as VDDIO at the SUP.2 "
                     "high rail, or reduce that rail.")
        else:
            text += " Proposed correction: change the topology or sizing of the devices listed FAIL above."
        out.append(text)
    return out


def record_status(verdicts, missing):
    """The record's Status, from every graded verdict."""
    if "FAIL" in verdicts:
        return "FAIL"
    if missing or not verdicts or any(v != "pass" for v in verdicts):
        return "INCOMPLETE"
    return "pass"


def claim(groups):
    """The Claim line, generated from the verdicts. `groups` is [(label, verdicts)]."""
    buckets = {"met at every point graded": [], "FAILED": [], "not established (no or partial data)": []}
    for label, verdicts in groups:
        key = {"pass": "met at every point graded", "FAIL": "FAILED",
               "INCOMPLETE": "not established (no or partial data)"}[record_status(verdicts, [])]
        buckets[key].append(label)
    return "; ".join(f"{k}: {', '.join(v)}" for k, v in buckets.items() if v) + "."


def need_points(row_, count, expected):
    """A row passes only on its whole matrix: a pass over fewer points (a
    measurement missing from a corner that ran) becomes "incomplete"."""
    if row_[5] == "pass" and count < expected:
        row_[5] = "incomplete"
    return row_


def expected_points(request):
    corners = request["corners"]
    return (len(corners["process"]) * len(corners["temperature_c"])
            * len(next(iter(corners["supply_v"].values()))))


def not_launched(klt_out):
    """Requests the set report says were submitted but never launched."""
    path = klt_out / "set-report.json"
    try:
        requests = json.loads(path.read_text(encoding="utf-8")).get("requests", [])
    except (OSError, ValueError):
        return []
    return [Path(r["request"]).stem for r in requests
            if (r.get("error") or {}).get("code") == "not_launched"]


def stale_design(report):
    """True when the report names a `design/io_gpio.spice` other than this one."""
    closure = report.get("environment", {}).get("netlist_closure") or []
    return any((e.get("path") or "").endswith(g.DESIGN.name) and e.get("sha256") != g.design_sha256()
               for e in closure)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("record_dir")
    ap.add_argument("klt_outdir")
    ap.add_argument("--probes", help="directory of single-corner bring-up probe reports")
    ap.add_argument("--supersedes", help="id of the record this one supersedes")
    ap.add_argument("--reason", help="why it is superseded")
    args = ap.parse_args()
    record_dir, klt_out = Path(args.record_dir).resolve(), Path(args.klt_outdir)
    record_id = record_dir.name

    reports, missing, stale, short = {}, [], [], []
    for name in sorted(gen.REQUESTS):
        path = klt_out / name / "report.json"
        report = g.load_report(path) if path.is_file() else None
        if report is None:
            missing.append(name)
        elif stale_design(report):
            stale.append(name)
        else:
            reports[name] = report
            request = record_dir / f"{name}.json"
            ran = sum(c.get("status") in RAN for c in report.get("corners", []))
            if request.is_file() and ran < expected_points(json.loads(request.read_text(encoding="utf-8"))):
                short.append(name)

    unrecognised = []

    def points(prefix):
        out = []
        for n, r in reports.items():
            if not n.startswith(prefix):
                continue
            for c in r.get("corners", []):
                name = point_name(n, c)
                if name is None:
                    unrecognised.append(f"`{n}` {json.dumps(c.get('supply_v'), sort_keys=True)}")
                else:
                    out.append(Point(name, c))
        return out

    drive, force, ge9 = points("drive"), points("force_"), points("ge9_")
    ctl4 = points("ctl4_")
    nc4 = points("nc4_")

    # ---- per-row tables -----------------------------------------------------------------
    paired = len(g.PROCESS) * len(g.TEMPERATURES_C) * len(g.PAIRED)    # GE.1, GE.2
    resistors = 3                                                      # typ, bcs, wcs
    vol = [[f"VOL at {mA} mA ({setting})", *row("", drive, k, "max", g.VOL_MAX_V)[1:]]
           for mA, setting, k in ((4, "weak", "vol_w"), (8, "strong", "vol_s"))]
    for r, k in zip(vol, ("vol_w", "vol_s")):
        r[1:] = row("", drive, k, "max", g.VOL_MAX_V)[1:]
        count = len([p for p in drive if g.finite(p.get(k))])
        r.append(f"{count} points")
        need_points(r, count, paired)
    voh = []
    for mA, setting, k in ((4, "weak", "voh_w"), (8, "strong", "voh_s")):
        rows = [(p, p.get(k) / p.corner["supply_v"]["vvddio"]) for p in drive if g.finite(p.get(k))]
        if rows:
            p, frac = min(rows, key=lambda r: r[1])
            voh.append([f"VOH at -{mA} mA ({setting})", f"{p.get(k):.4g} V = {frac:.4f} VDDIO",
                        f">= {g.VOH_MIN_FRAC} VDDIO", f"{frac - g.VOH_MIN_FRAC:+.4f} VDDIO", f"`{p.name}`",
                        "pass" if frac >= g.VOH_MIN_FRAC else "FAIL", f"{len(rows)} points"])
            need_points(voh[-1], len(rows), paired)
        else:
            voh.append([f"VOH at -{mA} mA ({setting})", "—", f">= {g.VOH_MIN_FRAC} VDDIO", "—", "—", "not run", "0 points"])
    leak = []
    for cname, limit in g.LEAK_LIMITS.items():
        rows = [(p, max(abs(p.get(f"{s}.ipad")) for s in ("leak0", "leakm", "leakh"))) for p in force
                if base_name(p.name) == cname and all(g.finite(p.get(f"{s}.ipad")) for s in ("leak0", "leakm", "leakh"))]
        if rows:
            p, v = max(rows, key=lambda r: r[1])
            leak.append([f"tri-state leakage, pad at 0, VDDIO/2, VDDIO ({cname})", f"{v:.4g} A", f"<= {limit:.4g} A",
                         f"{limit - v:.4g} A", f"`{p.name}`", "pass" if v <= limit else "FAIL", f"{len(rows)} points"])
            need_points(leak[-1], len(rows), resistors)
        else:
            leak.append([f"tri-state leakage ({cname})", "—", f"<= {limit:.4g} A", "—", "—", "not run", "0 points"])
    pull_label = "pull-down resistance (kΩ)"
    pull_rows = [p for p in force if g.finite(p.get("rpull"))]
    if pull_rows:
        lo, hi = min(pull_rows, key=lambda p: p.get("rpull")), max(pull_rows, key=lambda p: p.get("rpull"))
        pull = [pull_label, f"{lo.get('rpull') / 1e3:.4g} .. {hi.get('rpull') / 1e3:.4g}", f"{g.RPULL_MIN_OHM / 1e3:g} .. {g.RPULL_MAX_OHM / 1e3:g}",
                f"{min(lo.get('rpull') - g.RPULL_MIN_OHM, g.RPULL_MAX_OHM - hi.get('rpull')) / 1e3:+.4g}",
                f"`{lo.name}` .. `{hi.name}`", "pass" if g.RPULL_MIN_OHM <= lo.get("rpull") and hi.get("rpull") <= g.RPULL_MAX_OHM else "FAIL",
                f"{len(pull_rows)} points"]
        need_points(pull, len(pull_rows), paired * resistors)
    else:
        pull = [pull_label, "—", f"{g.RPULL_MIN_OHM / 1e3:g} .. {g.RPULL_MAX_OHM / 1e3:g}", "—", "—", "not run", "0 points"]

    def ge9_table(pts, label, expected):
        out = []
        for path, out_key, rail, dut in (("output path (up-shifter)", "out", "vvddio", "iup"),
                                          ("input path (receiver)", "din", "vvdd", "irx")):
            lo_key, hi_key = (f"{out_key}_lo", f"{out_key}_hi")
            rows = []
            for p in pts:
                if not g.finite(p.get(lo_key)) or not g.finite(p.get(hi_key)):
                    continue
                currents = [p.get(f"{dut}_{k}") for k in GE9_CURRENTS]
                if not all(g.finite(i) for i in currents):
                    continue
                rail_v = p.corner["supply_v"][rail]
                rows.append((p, abs(p.get(lo_key)) / rail_v, p.get(hi_key) / rail_v, max(map(abs, currents))))
            if not rows:
                out.append([f"{label}: {path}", "—", "low <= 0.1, high >= 0.9 Vdest, |I| <= 1 mA", "—", "—", "not run", "0 points"])
                continue
            worst_lo = max(rows, key=lambda r: r[1])
            worst_hi = min(rows, key=lambda r: r[2])
            worst_i = max(rows, key=lambda r: r[3])
            ok = all(r[1] <= g.GE9_LOW_FRAC and r[2] >= g.GE9_HIGH_FRAC and r[3] <= g.GE9_CURRENT_A for r in rows)
            out.append([f"{label}: {path}",
                        f"low {worst_lo[1]:.4f} Vdest (`{worst_lo[0].name}`), high {worst_hi[2]:.4f} Vdest (`{worst_hi[0].name}`), |I| max {worst_i[3]:.4g} A (`{worst_i[0].name}`)",
                        f"low <= {g.GE9_LOW_FRAC}, high >= {g.GE9_HIGH_FRAC} Vdest, |I| <= {g.GE9_CURRENT_A:g} A",
                        f"low {g.GE9_LOW_FRAC - max(r[1] for r in rows):+.4f}, high {min(r[2] for r in rows) - g.GE9_HIGH_FRAC:+.4f} Vdest, |I| {g.GE9_CURRENT_A - worst_i[3]:+.4g} A",
                        "all points" if ok else "see results.tsv", "pass" if ok else "FAIL", f"{len(rows)} points"])
            need_points(out[-1], len(rows), expected)
        return out

    ge9_rows = ge9_table(ge9, "GE.9, 75 points", len(g.PROCESS) * len(g.TEMPERATURES_C) * len(g.SUPPLIES))
    ctl_rows = ge9_table(ctl4, "GE.9 at `sf_m40C_hl`, healthy", 1)
    fault_rows = ge9_table(nc4, "GE.9 at `sf_m40C_hl`, NC.4 fault", 1)

    def passed(rows):
        return bool(rows) and all(r[5] == "pass" for r in rows)

    healthy_ok, fault_ok = passed(ctl_rows), passed(fault_rows)
    if not all(any(r[5] != "not run" for r in rows) for rows in (ctl_rows, fault_rows)):
        nc4_verdict = "not run"
    elif healthy_ok and not fault_ok:
        nc4_verdict = ("pass: the healthy run meets GE.9 at `sf_m40C_hl` and the fault fails "
                       + "; ".join(r[0] for r in fault_rows if r[5] != "pass"))
    elif healthy_ok and fault_ok:
        nc4_verdict = ("VOID: the healthy run meets GE.9, but the seeded fault (pull-down width / 4) "
                       "also meets it. The fault escapes this sizing, so the healthy evidence at this "
                       "point is not accepted under §8.1.")
    else:
        nc4_verdict = "VOID: the healthy run does not meet GE.9 at this point"

    # ---- device stress ---------------------------------------------------------------------
    stress = device_stress(force, g.parse_netlist(g.DESIGN.read_text(encoding="utf-8")))
    stress_rows = stress_table(stress)

    # ---- results.tsv -------------------------------------------------------------------------
    tsv = ["request\tpoint\tstatus\tmeasurement\tvalue\tlimit\tmargin"]
    def emit(req, pts, keys_limits):
        for p in pts:
            for key, (mode, limit) in keys_limits.items():
                v = p.get(key)
                if v is None:
                    continue
                if callable(limit):
                    limit = limit(p)
                tsv.append("\t".join([req, p.name, p.status or "error", key, repr(v), repr(limit),
                                      repr(margin(mode, v, limit)) if g.finite(v) and g.finite(limit) else ""]))

    emit("drive", drive, {"vol_w": ("max", g.VOL_MAX_V), "vol_s": ("max", g.VOL_MAX_V),
                          "voh_w": ("min", lambda p: g.VOH_MIN_FRAC * p.corner["supply_v"]["vvddio"]),
                          "voh_s": ("min", lambda p: g.VOH_MIN_FRAC * p.corner["supply_v"]["vvddio"])})
    for s in ("leak0", "leakm", "leakh"):
        emit("force", force, {f"{s}.ipad": ("max", lambda p: g.LEAK_LIMITS.get(base_name(p.name), float("nan")))})
    emit("force", force, {"rpull": ("min", g.RPULL_MIN_OHM)})
    emit("ge9", ge9 + ctl4 + nc4, {f"{dut}_{k}": ("max", g.GE9_CURRENT_A)
                                    for dut in ("iup", "irx") for k in GE9_CURRENTS})
    for p in ge9 + ctl4 + nc4:
        for k, rail in (("out_lo", "vvddio"), ("out_hi", "vvddio"), ("din_lo", "vvdd"), ("din_hi", "vvdd")):
            if not g.finite(p.get(k)):
                continue
            tsv.append("\t".join(["ge9", p.name, p.status or "error", k + "_frac", repr(p.get(k) / p.corner["supply_v"][rail]),
                                  str(g.GE9_LOW_FRAC if k.endswith("lo") else g.GE9_HIGH_FRAC), ""]))
    (record_dir / "results.tsv").write_text("\n".join(tsv) + "\n", encoding="utf-8")

    # ---- record -------------------------------------------------------------------------------
    spec_rev = tool_output(["git", "log", "-1", "--format=%h", "--", "spec/io-ring.md"], cwd=g.REPO) or "unknown"
    commit = tool_output(["git", "rev-parse", "--short", "HEAD"], cwd=g.REPO) or "unknown"
    env = next(iter(reports.values())).get("environment", {}) if reports else {}
    prov = next(iter(reports.values())).get("provenance", {}) if reports else {}
    klt = tool_output(["klt", "--version"]) or "not recorded"
    engine = env.get("engine_version") or prov.get("engine_version") or "not recorded"
    pdk = (prov.get("pdk") or env.get("pdk") or {})
    refusal = klt_out / "klt-sim.stderr"
    refused = refusal.is_file() and "batch_no_capacity" in refusal.read_text(encoding="utf-8", errors="replace")

    H = ["| Row | Worst measured | Limit (proposed) | Margin | Binding corner | Verdict | Points |", "|---|---|---|---|---|---|---|"]
    # The NC.4 fault rows are meant to fail, so they enter through the control's verdict.
    nc4_status = "pass" if nc4_verdict.startswith("pass") else "not run" if nc4_verdict == "not run" else "void"
    if ctl_rows and any(r[5] == "FAIL" for r in ctl_rows):
        nc4_status = "FAIL"
    groups = [("GE.1", [r[5] for r in vol]), ("GE.2", [r[5] for r in voh]), ("GE.6", [r[5] for r in leak]),
              ("GE.7", [pull[5]]), ("GE.9 (75 points)", [r[5] for r in ge9_rows]), ("NC.4 control", [nc4_status])]
    for row_id, family, keys in (("ESD.6", "sg13_hv", None), ("ESD.8", "sg13_lv", None)):
        groups.append((f"{row_id}{' / ESD.7' if family == 'sg13_hv' else ''}",
                       [r[-1] for r in stress_rows if r[1].startswith(family)]))
    # A request with no usable report, or with too few points, cannot support a pass.
    incomplete = missing + stale + short
    if short:
        groups = [(label, [v if v == "FAIL" else "incomplete" for v in verdicts]) for label, verdicts in groups]
    status = record_status([v for _, verdicts in groups for v in verdicts], incomplete)
    started = dt.datetime.strptime(record_id[:15], "%Y%m%d-%H%M%S").replace(tzinfo=dt.timezone.utc)
    md = []
    md.append(f"# {record_id}")
    md += ["", f"**Status**: {status} (exploratory: limits are proposed)", "**Experiment**: gpio-dc (TB.5 `gpio_dc`)",
           f"**Started (UTC)**: {started.isoformat()}",
           f"**Spec revision**: `spec/io-ring.md` at `{spec_rev}` (limits proposed; DR-0001 partial ratification for stimuli and methods)",
           f"**Design netlist**: `design/io_gpio.spice` sha256 `{g.design_sha256()}`",
           f"**Repo commit**: `{commit}`; klt `{klt}`; engine `{engine}`; PDK `{json_dumps(pdk)}`", ""]
    if args.supersedes:
        md += [f"**Supersedes**: `{args.supersedes}`. {args.reason or ''}".rstrip(), ""]
    md += [f"**Claim** (generated from the verdicts below, for `io_gpio` at the points graded): {claim(groups)}", "",
           "## Rows", ""]
    md += ["### GE.1 / GE.2 output levels (45 paired points)"] + H + ["| " + " | ".join(r) + " |" for r in vol + voh]
    md += ["", "### GE.6 tri-state leakage"] + H + ["| " + " | ".join(r) + " |" for r in leak]
    md += ["", "### GE.7 pull resistance, PAD at VDDIO/2, OE low, PD high (45 points x three resistor corners)"] + H + ["| " + " | ".join(pull) + " |"]
    md += ["", "### GE.9 level-shifter logic and static current, 1 us after each transition"] + H + ["| " + " | ".join(r) + " |" for r in ge9_rows]
    md += ["", "### NC.4 cold-corner level-shifter contention at `sf_m40C_hl`"] + H + ["| " + " | ".join(r) + " |" for r in ctl_rows + fault_rows]
    md += ["", f"**NC.4 verdict**: {nc4_verdict}", "", "## Device stress (ESD.6, ESD.7, ESD.8)", "",
           "Largest |VGS|, |VGD| and |VDS| of every device over the seven operating points of every `force_*` point "
           "(tri-state with the pad at 0, VDDIO/2 and VDDIO; pull-down on; standby; driving high and low).", "",
           "| Device | Model | max \\|VGS\\| (V) | max \\|VGD\\| (V) | max \\|VDS\\| (V) | Limit (V) | Margin | Where | Verdict |", "|---|---|---|---|---|---|---|---|---|"]
    md += ["| " + " | ".join(r) + " |" for r in stress_rows]
    for finding in stress_findings(stress):
        md += ["", finding]
    md += ["", "## Not run", ""]
    local = [m for m in missing if m in ("ctl4_hl", "nc4_hl")]
    if local:
        md.append(f"- No report for: {', '.join(f'`{m}`' for m in local)} (single point, run on the launching host; it did not finish).")
    missing_fleet = [m for m in missing if m not in local]
    if missing_fleet:
        unlaunched = not_launched(klt_out)
        why = ("The batch fleet accepted the jobs but launched none of these within the capacity wait (`not_launched`; "
               "see `klt/set-report.json`), and the host rules forbid running the grid on the launching host."
               if set(missing_fleet) <= set(unlaunched) else
               "The batch fleet refused the launch (`batch_no_capacity`; see `klt/klt-sim.stderr`) and the host rules "
               "forbid running the grid on the launching host." if refused else
               "No fleet launch is recorded in this bundle, and the host rules forbid running the grid on the launching host.")
        md.append(f"- No report for: {', '.join(f'`{m}`' for m in missing_fleet)}. {why}")
    if stale:
        md.append(f"- Ignored, run against a different design netlist: {', '.join(f'`{m}`' for m in stale)}.")
    if short:
        md.append(f"- Fewer points ran than requested: {', '.join(f'`{m}`' for m in short)}.")
    if unrecognised:
        md.append(f"- Not graded, rails are not a coded supply pair: {'; '.join(unrecognised)}.")
    if not incomplete:
        md.append("- Every request has a complete report.")
    if args.probes:
        md.append(f"- Single-corner bring-up probes (typical, 25 C, nominal rails; allowed on the launching host; not graded) are in `{Path(args.probes).name}/`.")
        for path in sorted(Path(args.probes).glob("*/report.json")):
            match = "DIFFERS from" if stale_design(g.load_report(path)) else "matches"
            md.append(f"  - `{path.parent.name}`: design netlist {match} the sha256 above.")
    md += ["", "## Evidence", "",
           "- Requests and circuit bodies: this directory, `<name>.json` and `<name>.spice`, written by `sim/gpio-dc/gen_requests.py`.",
           "- Reports: `klt/<name>/report.json`; per-point logs and decks beside them when artifacts were kept.",
           "- `results.tsv`: every graded value with its limit and margin.",
           "- Diodes are typical-only (PVT.5, §6.1): no record says anything about diode process spread.",
           "", "## Environment", "",
           f"- klt: `{klt}`; backend: batch for multi-corner requests, local for the single-point `ctl4_hl` and `nc4_hl`",
           f"- ngspice: `{engine}`; PDK: `{json_dumps(pdk)}`",
           f"- pin: `sim/pdk.json` release `{json.loads((g.SIM_DIR / 'toolchain.json').read_text(encoding='utf-8'))['pdk_version']}`; OSDI files `{', '.join(Path(p).name for p in g.model_libs()['osdi'])}`",
           f"- repo commit `{commit}`; design sha256 `{g.design_sha256()}`"]
    (g.SIM_DIR / "gpio-dc" / "records").mkdir(parents=True, exist_ok=True)
    (g.SIM_DIR / "gpio-dc" / "records" / f"{record_id}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    return 0


def tool_output(cmd: list, cwd=None) -> str | None:
    """Stripped stdout of a provenance probe; None if the tool is absent or fails."""
    try:
        out = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    except OSError:
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def json_dumps(obj) -> str:
    return json.dumps(obj, sort_keys=True) if obj else "not recorded"


if __name__ == "__main__":
    raise SystemExit(main())
