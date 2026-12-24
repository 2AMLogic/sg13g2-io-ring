#!/usr/bin/env python3
"""Grade the `klt sim` reports of the transient bench (TB.6 `gpio_tran`) and write its record.

    python3 collect.py <record-dir> <klt-outdir> [--supersedes <id> --reason <why>]

<record-dir> is `sim/gpio-tran/corners/<record-id>/`, holding the requests;
<klt-outdir>/<name>/report.json(.gz) is each request's report (absent when the
fleet did not run it). Writes `results.tsv` (every point's graded values) and
the append-only Markdown record `sim/gpio-tran/records/<record-id>.md`.

Grading is against the proposed limits of `spec/io-ring.md` §4, §2 and §6 at
the revision the record names. GE.3 and GE.4 report the worst value over the
45 paired corners. GE.5 applies the §4 edge-by-edge rule to each toggle run:
after 20 settling periods, 80 consecutive periods are checked, and in every
half-cycle the destination must cross through 90 % (rising) or 10 % (falling)
of its supply after the stimulus edge and before the next one; one missed
half-cycle fails the run. A missed limit is a failure with a proposed
correction; nothing here relaxes a limit. A run that did not happen is "not
run", never a pass.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import gpio_common as g  # noqa: E402

# This bench's own request generator, loaded by path: the DC bench has a module of
# the same name, and the two must not resolve to each other.
_gen = importlib.util.spec_from_file_location("gpio_tran_gen_requests", HERE / "gen_requests.py")
gen = importlib.util.module_from_spec(_gen)
_gen.loader.exec_module(gen)

H = ["| Row | Worst measured | Limit (proposed) | Margin | Binding corner | Verdict | Points |",
     "|---|---|---|---|---|---|---|"]
GE5_ROWS = (("tog_out_ll", "output path, `DOUT` -> `PAD`", "`ss_125C_ll`", "vvddio"),
            ("tog_in_ll", "input path, `PAD` -> `DIN`", "`ss_125C_ll`", "vvdd"),
            ("tog_out_hl", "output path, `DOUT` -> `PAD`", "`sf_m40C_hl`", "vvddio"),
            ("tog_in_hl", "input path, `PAD` -> `DIN`", "`sf_m40C_hl`", "vvdd"))


def times(point, name: str) -> list:
    """The crossing series of one `crossings` measurement of a point."""
    series = (point.crossings.get(name) or {}).get("times") or []
    return [t for t in series if g.finite(t)]


def first_after(series: list, t: float):
    """The first time in `series` later than `t`; None when there is none."""
    return next((u for u in series if u > t), None)


def ge5(point) -> dict:
    """Apply the GE.5 edge-by-edge rule to one toggle point.

    The stimulus edges are timed at 50 % of their rail, the destination at
    90 % (rising) and 10 % (falling) of its supply. For each of the 80 checked
    periods the destination must rise after the stimulus rise and before the
    next stimulus fall, and fall after that fall and before the next rise."""
    s_rise, s_fall = times(point, "s_rise"), times(point, "s_fall")
    up, down = times(point, "d_up"), times(point, "d_dn")
    mid_rise, mid_fall = times(point, "d_mid_rise"), times(point, "d_mid_fall")
    n = gen.CHECK_PERIODS
    out = {"periods": n, "edges": (len(s_rise), len(s_fall))}
    if point.status not in g.RAN:
        return {**out, "verdict": "not run"}
    if len(s_rise) < n + 1 or len(s_fall) < n:
        return {**out, "verdict": "not run", "note": "stimulus series incomplete"}
    missed, delays, slacks, mid = [], [], [], []
    for k in range(n):
        for start, end, series, mid_series, way in ((s_rise[k], s_fall[k], up, mid_rise, "up"),
                                                     (s_fall[k], s_rise[k + 1], down, mid_fall, "down")):
            t = first_after(series, start)
            if t is None or t > end:
                missed.append(f"{way} in period {k}")
                continue
            delays.append(t - start)
            slacks.append(end - t)
            m = first_after(mid_series, start)
            if m is not None and m < end:
                mid.append(m - start)
    out.update(verdict="pass" if not missed else "FAIL", missed=missed,
               delay_max=max(delays) if delays else None, slack_min=min(slacks) if slacks else None,
               mid_delay_max=max(mid) if mid else None)
    return out


def stress_limits() -> dict:
    """measurement name -> bound of every bounded device differential."""
    out = {}
    for dev in g.mos_devices():
        gate_max, drain_max = g.limits_of(dev["model"])
        stem = dev["instance"].replace(".", "_")
        out[f"vgs_{stem}"], out[f"vgd_{stem}"] = gate_max, gate_max
        if drain_max is not None:
            out[f"vds_{stem}"] = drain_max
    return out


def switching_stress(runs: dict[str, g.Point]) -> dict:
    """Per device, the largest |VGS|, |VGD| and |VDS| over every toggle run
    that ran, from the expressions the toggle requests evaluate. A device with
    no reading stays in the table with `read` 0."""
    out = {}
    for dev in g.mos_devices():
        stem = dev["instance"].replace(".", "_")
        best = out.setdefault((dev["model"], dev["instance"]),
                              {d: (None, None) for d, _, _ in g.DIFFERENTIALS} | {"read": 0, "unread": 0})
        for name, p in runs.items():
            values = [p.get(f"{d}_{stem}") for d, _, _ in g.DIFFERENTIALS]
            if p.status not in g.RAN or not all(g.finite(v) for v in values):
                best["unread"] += 1
                continue
            best["read"] += 1
            for d, v in zip((d for d, _, _ in g.DIFFERENTIALS), values):
                if best[d][0] is None or v > best[d][0]:
                    best[d] = (v, name)
    return out


def ns(value) -> str:
    return "—" if value is None else f"{value * 1e9:.3f} ns"


def frac_row(label, points, key, mode, fraction, rail="vvdd") -> list:
    """A row graded against `fraction` of each corner's own `rail` voltage.

    The limit moves with the rail, so the binding point is the one with the
    smallest margin to its own limit: the row passes only if every point does.
    A point whose run aborted is not graded: an expression evaluated on the
    partial waveform before an abort says nothing about the whole run."""
    rows = [(g.margin(mode, p.get(key), fraction * p.corner["supply_v"][rail]), p)
            for p in points if p.status in g.RAN and g.finite(p.get(key))]
    limit = f"{'>=' if mode == 'min' else '<='} {fraction:g} {rail.upper()}"
    if not rows:
        return [label, "—", limit, "—", "—", "not run"]
    m, p = min(rows, key=lambda r: r[0])
    return [label, f"{p.get(key):.4g} V", limit, f"{m:+.4g} V", f"`{p.name}`", "pass" if m >= 0 else "FAIL"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("record_dir")
    ap.add_argument("klt_outdir")
    ap.add_argument("--supersedes", help="id of the record this one supersedes")
    ap.add_argument("--reason", help="why it is superseded")
    ap.add_argument("--note", help="a sentence to record under Not run, for a run that did not finish and why")
    args = ap.parse_args()
    record_dir, klt_out = Path(args.record_dir).resolve(), Path(args.klt_outdir)
    record_id = record_dir.name

    names = sorted(gen.REQUESTS)
    reports, missing, stale = g.load_reports(klt_out, names)
    short = []
    for name, report in reports.items():
        request = record_dir / f"{name}.json"
        ran = sum(c.get("status") in g.RAN for c in report.get("corners", []))
        if request.is_file() and ran < g.expected_points(json.loads(request.read_text(encoding="utf-8"))):
            short.append(name)

    points, unrecognised = {}, []          # request name -> its points, in report order
    for name, report in reports.items():
        points[name] = []
        for c in report.get("corners", []):
            pvt = g.pvt_name(c)
            if pvt is None:
                unrecognised.append(f"`{name}` {json.dumps(c.get('supply_v'), sort_keys=True)}")
                continue
            points[name].append(g.Point(pvt, c))
    ramp = [p for n in sorted(points) if n.startswith("ramp_") for p in points[n]]

    # ---- GE.3 / GE.4 ----------------------------------------------------------------------
    paired = len(g.PROCESS) * len(g.TEMPERATURES_C) * len(g.PAIRED)
    vih = g.row("VIH, largest over the corners (PAD at the rising 50 % crossing of DIN)", ramp, "vih", "max", g.VIH_MAX_V)
    vil = g.row("VIL, smallest over the corners (PAD at the falling 50 % crossing of DIN)", ramp, "vil", "min", g.VIL_MIN_V)
    hyst = g.row("hysteresis VIH - VIL, smallest over the corners", ramp, "hyst", "min", g.HYST_MIN_V)
    din_max = frac_row("DIN high with PAD at VDDIO, at the corner with the least margin", ramp, "din_max", "min", g.GE9_HIGH_FRAC)
    din_min = frac_row("DIN low with PAD at 0, at the corner with the least margin", ramp, "din_min", "max", g.GE9_LOW_FRAC)
    for r, key in ((vih, "vih"), (vil, "vil"), (hyst, "hyst"), (din_max, "din_max"), (din_min, "din_min")):
        count = len([p for p in ramp if p.status in g.RAN and g.finite(p.get(key))])
        r.append(f"{count} points")
        g.need_points(r, count, paired)
    # A corner that ran but whose DIN never crossed 50 % of VDD (the receiver did
    # not switch inside the PAD range) or whose DIN did not reach its rails is a
    # measured failure of GE.3, not a missing point.
    silent = [p.name for p in ramp if p.status in g.RAN
              and (not g.finite(p.get("vih")) or not g.finite(p.get("vil")))]
    if silent:
        for r in (vih, vil, hyst):
            r[5] = "FAIL"

    # ---- GE.5 ------------------------------------------------------------------------------
    ge5s = {name: ge5(points[name][0]) if points.get(name) else {"periods": gen.CHECK_PERIODS, "verdict": "not run"}
            for name in gen.LOCAL}
    for name, _, _, _ in GE5_ROWS:
        ge5s.setdefault(name, {"periods": gen.CHECK_PERIODS, "verdict": "not run"})
    ge5_rows = []
    for name, path, point, rail in GE5_ROWS:
        r = ge5s[name]
        p = points.get(name, [None])[0]
        if r["verdict"] == "not run":
            ge5_rows.append([f"`{name}`: {path}", point, "—", "—", "—", "—", "not run"])
            continue
        high, low = p.get("dest_max"), p.get("dest_min")
        swing = (f"{low:.4g} .. {high:.4g} V" if g.finite(high) and g.finite(low) else "—")
        ge5_rows.append([f"`{name}`: {path}", point,
                         f"{len(r['missed'])} of {2 * r['periods']} half-cycles missed" if r["missed"] else f"all {2 * r['periods']} half-cycles crossed",
                         f"delay {ns(r['delay_max'])} (50 % to 50 %: {ns(r['mid_delay_max'])})",
                         f"{ns(r['slack_min'])} before the half-cycle ends", swing, r["verdict"]])
    ge5_h = ["| Run | Point | Half-cycles | Slowest crossing | Margin | Destination swing | Verdict |",
             "|---|---|---|---|---|---|---|"]

    # ---- switching extrema --------------------------------------------------------------------
    toggles = {n: p[0] for n, p in points.items() if n.startswith("tog_") and p}
    stress = switching_stress(toggles)
    stress_rows = g.stress_table(stress)

    # ---- results.tsv -------------------------------------------------------------------------
    tsv = ["request\tpoint\tstatus\tmeasurement\tvalue\tlimit\tmargin"]
    def emit(req, pts, keys_limits):
        for p in pts:
            if p.status not in g.RAN:      # nothing from an aborted run is a graded value
                continue
            for key, (mode, limit) in keys_limits.items():
                v = p.get(key)
                if v is None:
                    continue
                if callable(limit):
                    limit = limit(p)
                tsv.append("\t".join([req, p.name, p.status or "error", key, repr(v), repr(limit),
                                      repr(g.margin(mode, v, limit)) if g.finite(v) and g.finite(limit) else ""]))
    emit("ramp", ramp, {"vih": ("max", g.VIH_MAX_V), "vil": ("min", g.VIL_MIN_V), "hyst": ("min", g.HYST_MIN_V),
                        "din_max": ("min", lambda p: g.GE9_HIGH_FRAC * p.corner["supply_v"]["vvdd"]),
                        "din_min": ("max", lambda p: g.GE9_LOW_FRAC * p.corner["supply_v"]["vvdd"])})
    for name, p in toggles.items():
        r = ge5s[name]
        if r["verdict"] != "not run":
            tsv.append("\t".join(["tog", p.name, p.status, "missed_half_cycles", repr(len(r["missed"])), "0", ""]))
        if r.get("slack_min") is not None:
            tsv.append("\t".join(["tog", p.name, p.status or "error", "slack_min_s", repr(r["slack_min"]), "", ""]))
        emit(name, [p], {stem: ("max", lim) for stem, lim in stress_limits().items()})
    (record_dir / "results.tsv").write_text("\n".join(tsv) + "\n", encoding="utf-8")

    # ---- record -------------------------------------------------------------------------------
    prov = g.provenance(reports)
    refusal = klt_out / "klt-sim.stderr"
    refused = refusal.is_file() and "batch_no_capacity" in refusal.read_text(encoding="utf-8", errors="replace")
    ll = [ge5s[n]["verdict"] for n in ("tog_out_ll", "tog_in_ll")]
    hl = [ge5s[n]["verdict"] for n in ("tog_out_hl", "tog_in_hl")]
    groups = [("GE.3", [vih[5], vil[5], din_max[5], din_min[5]]), ("GE.4", [hyst[5]]),
              ("GE.5 at `ss_125C_ll`, both paths", ll), ("GE.5 at `sf_m40C_hl`, both paths", hl)]
    for row_id, family in (("ESD.6", "sg13_hv"), ("ESD.8", "sg13_lv")):
        groups.append((f"{row_id}{' / ESD.7' if family == 'sg13_hv' else ''} (switching)",
                       [r[-1] for r in stress_rows if r[1].startswith(family)]))
    # A row over too few points is already "incomplete" above; the other rows keep
    # their own verdicts, and any missing, stale or short request makes the record INCOMPLETE.
    incomplete = missing + stale + short
    status = g.record_status([v for _, verdicts in groups for v in verdicts], incomplete)
    md = g.header_lines(record_id, status, "gpio-tran (TB.6 `gpio_tran`)", prov)
    if args.supersedes:
        md += [f"**Supersedes**: `{args.supersedes}`. {args.reason or ''}".rstrip(), ""]
    md += [f"**Claim** (generated from the verdicts below, for `io_gpio` at the points graded): {g.claim(groups)}", "",
           "## Rows", "",
           "### GE.3 / GE.4 receiver thresholds, PAD ramped 0 → `VDDIO` → 0 over 1 ms (45 paired points)"] + H
    md += ["| " + " | ".join(r) + " |" for r in (vih, vil, hyst, din_max, din_min)]
    if silent:
        md += ["", f"- Ran, but DIN never crossed 50 % of `VDD` in the ramp (the receiver did not switch inside the PAD range): "
                   f"{', '.join(f'`{n}`' for n in silent)}. Recorded as a failure of GE.3."]
    md += ["", "### GE.5 toggle, 50 MHz into 20 pF: the §4 edge-by-edge rule, every half-cycle of 80 periods after 20 settling periods"] + ge5_h
    md += ["| " + " | ".join(r) + " |" for r in ge5_rows]
    md += ["", "Slowest crossing is the largest delay from a stimulus edge (50 % of its rail) to the destination's "
               "90 % or 10 % crossing in the same half-cycle; the margin is the smallest time left before that "
               "half-cycle ends. The `sf_m40C_hl` runs are reported alongside the row's `ss_125C_ll` point, not in place of it.",
           "", "## Switching extrema (ESD.6, ESD.7, ESD.8)", "",
           "Largest |VGS|, |VGD| and |VDS| of every device over each whole toggle run, the start-up included.",
           "", "| " + " | ".join(g.STRESS_HEADER) + " |", "|" + "---|" * len(g.STRESS_HEADER)]
    md += ["| " + " | ".join(r) + " |" for r in stress_rows]
    for finding in g.stress_findings(stress):
        md += ["", finding]
    md += ["", "## Not run", ""]
    fleet_missing = [m for m in missing if m in gen.FLEET]
    if fleet_missing:
        unlaunched = g.not_launched(klt_out)
        why = ("The batch fleet accepted the jobs but launched none of these within the capacity wait (`not_launched`; "
               "see `klt/set-report.json`), and the host rules forbid running the grid on the launching host."
               if set(fleet_missing) <= set(unlaunched) else
               "The batch fleet refused the launch (`batch_no_capacity`; see `klt/klt-sim.stderr`) and the host rules "
               "forbid running the grid on the launching host." if refused else
               "No fleet launch is recorded in this bundle, and the host rules forbid running the grid on the launching host.")
        md.append(f"- No report for: {', '.join(f'`{m}`' for m in fleet_missing)}. {why}")
    local_missing = [m for m in missing if m in gen.LOCAL]
    if local_missing:
        md.append(f"- No report for: {', '.join(f'`{m}`' for m in local_missing)} (single points, run on the launching host; they did not finish).")
    if stale:
        md.append(f"- Ignored, run against a different design netlist or without naming it in the report's closure: {', '.join(f'`{m}`' for m in stale)}.")
    if short:
        md.append(f"- Fewer points ran than requested: {', '.join(f'`{m}`' for m in short)}.")
    if unrecognised:
        md.append(f"- Not graded, rails are not a coded supply pair: {'; '.join(unrecognised)}.")
    if short or local_missing:
        for line in (args.note or "").split(" / "):
            md.append(f"- {line}")
    if not incomplete:
        md.append("- Every request has a complete report.")
    md += ["", "## Evidence", "",
           "- Requests and circuit bodies: this directory, `<name>.json` and `<name>.spice`, written by `sim/gpio-tran/gen_requests.py`.",
           "- Reports: `klt/<name>/report.json.gz`, gzip-compressed JSON, with each crossing series under the measurement's `crossings.times`.",
           "- `results.tsv`: every graded value with its limit and margin.",
           "- Diodes are typical-only (PVT.5, §6.1): no record says anything about diode process spread.",
           ] + g.environment_lines(prov, "batch for the multi-corner ramp requests, local for the single-point toggle requests")
    (g.SIM_DIR / "gpio-tran" / "records").mkdir(parents=True, exist_ok=True)
    (g.SIM_DIR / "gpio-tran" / "records" / f"{record_id}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
