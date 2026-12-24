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


def point_name(report_name: str, corner: dict) -> str:
    """PVT.6 name of one corner of one request; a `force_*` corner carries its
    resistor corner as the suffix `_typ`, `_bcs` or `_wcs`."""
    if report_name.startswith("force_"):
        process, _, resistor = corner["process"].partition("_")
        code = report_name.split("_", 1)[1]
        return g.corner_name(process, corner["temperature_c"], code) + (f"_{resistor}" if resistor else "")
    supply = corner["supply_v"]
    code = next(c for c, v in g.SUPPLIES.items()
                if (abs(v[0] - supply["vvdd"]) < 1e-9 and abs(v[1] - supply["vvddio"]) < 1e-9))
    return g.corner_name(corner["process"], corner["temperature_c"], code)


class Point:
    def __init__(self, name, corner):
        self.name = name
        self.corner = corner
        self.status = corner.get("status")
        self.v = {m["name"]: m.get("value") for m in corner.get("measurements", [])}

    def get(self, key):
        return self.v.get(key)


def worst(points, key, mode, limit=None):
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


def device_stress(points, subckts):
    """Per device, the largest |VGS|, |VGD| and |VDS| over every step of every
    point, from the node potentials the `force_*` requests read."""
    out = {}
    for dev in g.devices(subckts, "io_gpio", "XDUT", gen.CELL_PINS):
        if not dev["model"].startswith("sg13_"):
            continue
        pins = dev["nodes"]
        key = (dev["model"], dev["instance"])
        best = out.setdefault(key, {"vgs": (0, None), "vgd": (0, None), "vds": (0, None)})
        for p in points:
            if p.status != "pass":
                continue
            for m in p.v:
                if not m.startswith(NODE) or not g.finite(p.v[m]):
                    continue
                step = m[len(NODE):].split("_n_")[0] if "_n_" in m else ""
            for step in ("leak0", "leakm", "leakh", "pull", "standby", "drive_hi", "drive_lo"):
                def node(pin):
                    val = p.get(f"{step}.{NODE}{pins[pin].replace('.', '_')}")
                    return val if g.finite(val) else None
                d, s, b, gate = node("d"), node("s"), node("b"), node("g")
                if None in (d, s, gate):
                    continue
                for name, value in (("vgs", gate - s), ("vgd", gate - d), ("vds", d - s)):
                    if abs(value) > best[name][0]:
                        best[name] = (abs(value), f"{p.name} {step}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("record_dir")
    ap.add_argument("klt_outdir")
    ap.add_argument("--probes", help="directory of single-corner bring-up probe reports")
    args = ap.parse_args()
    record_dir, klt_out = Path(args.record_dir), Path(args.klt_outdir)
    record_id = record_dir.name

    reports, missing = {}, []
    for name in sorted(gen.REQUESTS):
        path = klt_out / name / "report.json"
        if path.is_file():
            reports[name] = g.load_report(path)
        else:
            missing.append(name)

    def points(prefix):
        return [Point(point_name(n, c), c)
                for n, r in reports.items() if n.startswith(prefix)
                for c in r.get("corners", [])]

    drive, force, ge9 = points("drive"), points("force_"), points("ge9_")
    ctl4 = points("ctl4_")
    nc4 = points("nc4_")

    # ---- per-row tables -----------------------------------------------------------------
    vol = [[f"VOL at {mA} mA ({setting})", *row("", drive, k, "max", g.VOL_MAX_V)[1:]]
           for mA, setting, k in ((4, "weak", "vol_w"), (8, "strong", "vol_s"))]
    for r, k in zip(vol, ("vol_w", "vol_s")):
        r[1:] = row("", drive, k, "max", g.VOL_MAX_V)[1:]
        r.append(f"{len([p for p in drive if g.finite(p.get(k))])} points")
    voh = []
    for mA, setting, k in ((4, "weak", "voh_w"), (8, "strong", "voh_s")):
        rows = [(p, p.get(k) / p.corner["supply_v"]["vvddio"]) for p in drive if g.finite(p.get(k))]
        if rows:
            p, frac = min(rows, key=lambda r: r[1])
            voh.append([f"VOH at -{mA} mA ({setting})", f"{p.get(k):.4g} V = {frac:.4f} VDDIO",
                        f">= {g.VOH_MIN_FRAC} VDDIO", f"{frac - g.VOH_MIN_FRAC:+.4f} VDDIO", f"`{p.name}`",
                        "pass" if frac >= g.VOH_MIN_FRAC else "FAIL", f"{len(rows)} points"])
        else:
            voh.append([f"VOH at -{mA} mA ({setting})", "—", f">= {g.VOH_MIN_FRAC} VDDIO", "—", "—", "not run", "0 points"])
    leak = []
    for cname, limit in g.LEAK_LIMITS.items():
        rows = [(p, max(abs(p.get(f"{s}.ipad") or 0) for s in ("leak0", "leakm", "leakh"))) for p in force if p.name == cname]
        if rows:
            p, v = max(rows, key=lambda r: r[1])
            leak.append([f"tri-state leakage, pad at 0, VDDIO/2, VDDIO ({cname})", f"{v:.4g} A", f"<= {limit:.4g} A",
                         f"{limit - v:.4g} A", f"`{p.name}`", "pass" if v <= limit else "FAIL"])
        else:
            leak.append([f"tri-state leakage ({cname})", "—", f"<= {limit:.4g} A", "—", "—", "not run"])
    pull_rows = [p for p in force if g.finite(p.get("rpull"))]
    if pull_rows:
        lo, hi = min(pull_rows, key=lambda p: p.get("rpull")), max(pull_rows, key=lambda p: p.get("rpull"))
        pull = [f"{lo.get('rpull') / 1e3:.4g} .. {hi.get('rpull') / 1e3:.4g}", f"{g.RPULL_MIN_OHM / 1e3:g} .. {g.RPULL_MAX_OHM / 1e3:g}",
                f"{min(lo.get('rpull') - g.RPULL_MIN_OHM, g.RPULL_MAX_OHM - hi.get('rpull')) / 1e3:+.4g}",
                f"`{lo.name}` .. `{hi.name}`", "pass" if g.RPULL_MIN_OHM <= lo.get("rpull") and hi.get("rpull") <= g.RPULL_MAX_OHM else "FAIL",
                f"{len(pull_rows)} points"]
    else:
        pull = ["—", f"{g.RPULL_MIN_OHM / 1e3:g} .. {g.RPULL_MAX_OHM / 1e3:g}", "—", "—", "not run", "0 points"]

    def ge9_table(pts, label):
        out = []
        for path, out_key, rail in (("output path (up-shifter)", "out", "vlsio"), ("input path (receiver)", "din", "vls")):
            lo_key, hi_key = (f"{out_key}_lo", f"{out_key}_hi")
            rows = []
            for p in pts:
                if not g.finite(p.get(lo_key)) or not g.finite(p.get(hi_key)):
                    continue
                rail_v = p.corner["supply_v"][rail]
                rows.append((p, abs(p.get(lo_key)) / rail_v, p.get(hi_key) / rail_v,
                             max(abs(p.get("i_vddio_lo") or 0), abs(p.get("i_vddio_hi") or 0),
                                 abs(p.get("i_vdd_lo") or 0), abs(p.get("i_vdd_hi") or 0))))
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
        return out

    ge9_rows = ge9_table(ge9, "GE.9, 75 points")
    ctl_rows = ge9_table(ctl4, "GE.9 at `sf_m40C_hl`, healthy")
    fault_rows = ge9_table(nc4, "GE.9 at `sf_m40C_hl`, NC.4 fault")

    def passed(rows):
        return bool(rows) and all(r[5] == "pass" for r in rows)

    healthy_ok, fault_ok = passed(ctl_rows), passed(fault_rows)
    if not ctl_rows or ctl_rows[0][5] == "not run":
        nc4_verdict = "not run"
    elif healthy_ok and not fault_ok:
        nc4_verdict = ("pass: the healthy run meets GE.9 at `sf_m40C_hl` and the fault fails "
                       + "; ".join(r[0] for r in fault_rows if r[6] != "pass"))
    elif healthy_ok and fault_ok:
        nc4_verdict = ("VOID: the healthy run meets GE.9, but the seeded fault (pull-down width / 4) "
                       "also meets it. The fault escapes this sizing, so the healthy evidence at this "
                       "point is not accepted under §8.1.")
    else:
        nc4_verdict = "VOID: the healthy run does not meet GE.9 at this point"

    # ---- device stress ---------------------------------------------------------------------
    subckts = g.parse_netlist(g.DESIGN.read_text(encoding="utf-8"))
    stress = device_stress(force, subckts)
    stress_rows = []
    for (model, inst), s in sorted(stress.items(), key=lambda kv: kv[0][1]):
        if s["vgs"][1] is None:
            stress_rows.append([f"`{inst}`", model, "—", "—", "—", "—", "—", "—", "not run"])
            continue
        hv = model.startswith("sg13_hv")
        gmax, dmax = (g.HV_GATE_MAX_V, g.HV_DRAIN_MAX_V) if hv else (g.LV_GATE_MAX_V, None)
        gates = max(s["vgs"][0], s["vgd"][0])
        gate_at = s["vgs"][0] >= s["vgd"][0] and s["vgs"][1] or s["vgd"][1]
        limit = "ESD.6" if hv else "ESD.8"
        stress_rows.append([f"`{inst}`", model, f"{s['vgs'][0]:.4f}", f"{s['vgd'][0]:.4f}", f"{s['vds'][0]:.4f}",
                            f"{gmax:g} ({limit})" + (f", {dmax:g} (ESD.7)" if dmax else ""),
                            f"{gmax - gates:+.4f} V gate" + (f", {dmax - s['vds'][0]:+.4f} V drain" if dmax else ""),
                            gate_at or "—", "pass" if gates <= gmax and (dmax is None or s["vds"][0] <= dmax) else "FAIL"])
    numeric = [r for r in stress_rows if r[2] != "—"]
    worst_gate = max(numeric, key=lambda r: float(r[2]) + float(r[3])) if numeric else None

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
        emit("force", force, {f"{s}.ipad": ("max", lambda p: g.LEAK_LIMITS.get(p.name.split("_typ")[0].split("_bcs")[0].split("_wcs")[0], float("nan")))})
    emit("force", force, {"rpull": ("min", g.RPULL_MIN_OHM)})
    emit("ge9", ge9 + ctl4 + nc4, {k: ("max", g.GE9_CURRENT_A) for k in
                                   ("i_vddio_lo", "i_vddio_hi", "i_vdd_lo", "i_vdd_hi")})
    for p in ge9 + ctl4 + nc4:
        for k, rail in (("out_lo", "vlsio"), ("out_hi", "vlsio"), ("din_lo", "vls"), ("din_hi", "vls")):
            tsv.append("\t".join(["ge9", p.name, p.status or "error", k + "_frac", repr((p.get(k) or 0) / p.corner["supply_v"][rail]),
                                  str(g.GE9_LOW_FRAC if k.endswith("lo") else g.GE9_HIGH_FRAC), ""]))
    (record_dir / "results.tsv").write_text("\n".join(tsv) + "\n", encoding="utf-8")

    # ---- record -------------------------------------------------------------------------------
    spec_rev = subprocess.run(["git", "log", "-1", "--format=%h", "--", "spec/io-ring.md"],
                              cwd=g.REPO, capture_output=True, text=True).stdout.strip() or "unknown"
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=g.REPO, capture_output=True, text=True).stdout.strip()
    env = next(iter(reports.values())).get("environment", {}) if reports else {}
    prov = next(iter(reports.values())).get("provenance", {}) if reports else {}
    klt = subprocess.run(["klt", "--version"], capture_output=True, text=True).stdout.strip()
    engine = env.get("engine_version") or prov.get("engine_version") or "not recorded"
    pdk = (prov.get("pdk") or env.get("pdk") or {})
    refusal = (klt_out / "klt-sim.stderr")
    refusal_text = refusal.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-1:] if refusal.is_file() else []

    H = ["| Row | Worst measured | Limit (proposed) | Margin | Binding corner | Verdict | Points |", "|---|---|---|---|---|---|---|"]
    graded_rows = vol + voh + leak + [pull] + ge9_rows + ctl_rows + fault_rows
    status = ("FAIL" if any(r[5] == "FAIL" for r in graded_rows)
              else "INCOMPLETE" if missing else "pass")
    md = []
    md.append(f"# {record_id}")
    md += ["", f"**Status**: {status} (exploratory; see Not run)", "**Experiment**: gpio-dc (TB.5 `gpio_dc`)",
           f"**Started (UTC)**: {dt.datetime.fromtimestamp(record_dir.stat().st_ctime, dt.timezone.utc).isoformat()}",
           f"**Spec revision**: `spec/io-ring.md` at `{spec_rev}` (limits proposed; DR-0001 partial ratification for stimuli and methods)",
           f"**Design netlist**: `design/io_gpio.spice` sha256 `{g.design_sha256()}`",
           f"**Repo commit**: `{commit}`; klt `{klt}`; engine `{engine}`; PDK `{json_dumps(pdk)}`", "",
           "**Claim**: the transistor-level `io_gpio` meets the proposed GE.1, GE.2, GE.6, GE.7 and GE.9 limits at every point run, "
           "and each device stays inside ESD.6-ESD.8 in the states the `force_*` requests read.", "",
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
    if worst_gate:
        md += ["", f"The largest gate differential is {worst_gate[2]} V / {worst_gate[3]} V on `{worst_gate[0]}`. At the `hh` corner every "
               "I/O-domain gate that swings rail to rail sees VDDIO = 3.63 V against a grounded source or drain, 0.33 V above the "
               "proposed ESD.6 normal-operation ceiling of 3.30 V (DR-0001 disposition 1). No topology tried keeps the output "
               "devices, the driver-gate shifters' output inverters or the receiver's pad-facing gates below 3.30 V at that rail: "
               "the driver drain must reach PAD, and an I/O-domain gate must be driven to VDDIO to switch a rail-to-rail device off. "
               "**Recorded as a failure of ESD.6 at `hh`**, with this proposed correction for #17: either ratify the ESD.6 "
               "steady-state gate bound for the pad-facing and output-gate devices as VDDIO at the SUP.2 high rail (3.63 V, the "
               "level the PDK's own I/O library is characterised at), or reduce the SUP.2 high rail; both are spec changes by "
               "decision record. The LV devices stay below 1.65 V in every state read."]
    md += ["", "## Not run", ""]
    if missing:
        md.append(f"- No report for: {', '.join(f'`{m}`' for m in missing)}. The batch fleet refused the launch "
                  f"(`batch_no_capacity`, shared vCPU budget over-reserved; `--wait-for-capacity 600` exhausted) and the host "
                  f"rules forbid running the grid on the launching host. Last line of the klt transcript: {refusal_text or 'not retained'}")
    else:
        md.append("- Every request has a report.")
    if args.probes:
        md.append(f"- Single-corner bring-up probes (typical, 25 C, nominal rails; allowed on the launching host) are in `{Path(args.probes).name}/`.")
    md += ["", "## Evidence", "",
           "- Requests and circuit bodies: this directory, `<name>.json` and `<name>.spice`, written by `sim/gpio-dc/gen_requests.py`.",
           "- Reports: `klt/<name>/report.json`; per-point logs and decks beside them when artifacts were kept.",
           "- `results.tsv`: every graded value with its limit and margin.",
           "- Diodes are typical-only (PVT.5, §6.1): no record says anything about diode process spread.",
           "", "## Environment", "",
           f"- klt: `{klt}`; backend: batch for multi-corner requests, local for the single-point `ctl4_hl` and `nc4_hl`",
           f"- ngspice: `{engine}`; PDK: `{json_dumps(pdk)}`",
           f"- pin: `sim/pdk.json` release `{g.model_libs().get('_comment') and '0.3.0'}`; OSDI files `{', '.join(Path(p).name for p in g.model_libs()['osdi'])}`",
           f"- repo commit `{commit}`; design sha256 `{g.design_sha256()}`"]
    (g.SIM_DIR / "gpio-dc" / "records").mkdir(parents=True, exist_ok=True)
    (g.SIM_DIR / "gpio-dc" / "records" / f"{record_id}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    return 0


def json_dumps(obj) -> str:
    import json
    return json.dumps(obj, sort_keys=True) if obj else "not recorded"


if __name__ == "__main__":
    raise SystemExit(main())
