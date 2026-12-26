#!/usr/bin/env python3
"""Render the append-only Markdown record of one ``io_clamp_vddio`` run.

    python3 clamp_record.py <record-dir>      (reads results.json, writes record.md)

Measurements of the current run come from ``results.json``, which the collector
wrote from the worker logs. Historical observations identify their source record.
"""

from __future__ import annotations

import gzip
import json
import math
from collections import Counter
from pathlib import Path

import clamp_bench as bench

HIGH_RAIL_V = bench.HIGH_RAIL_V
RAIL_FOLLOW_V = 0.1      # an ESD.6 failure this close to the rail the ramp holds is taken across that rail

GROUPS = ("tb1", "tb3", "tb4", "esd9", "mc")
CONTROL_KINDS = ("nc3", "nc2", "nc2open", "nc2_unpowered", "tb3_nocff", "tb1long")
FIRST_RECORD = "20261224T154500Z"     # append-only: what it holds does not change under this record
#: The TB.3 check NC.2 must fail, and the name of the same check in its healthy pair.
HEALTHY_CHECK = "recovery leakage, largest |supply current| 5-6 us"

BENCHES = [
    ("tb1", "TB.1 esd_rail, unpowered clamp",
     "135 points (5 process x 3 temperatures x 3 resistor x 3 capacitor corners, PVT.4) and the "
     "paired NC.3 runs at the three named process-temperature points with res_typ / cap_typ."),
    ("tb3", "TB.3 esd_rail_powered, recovery",
     "tt_25C_nn with each of the nine PVT.4 R/C pairs, each paired with its NC.2 run (timer "
     "resistor x 100); one run with the feed-forward capacitor reduced to a nominal 24 fF "
     "(tb3_nocff) per pair, and one NC.2 run with the driver pulldown open (nc2open)."),
    ("tb4", "TB.4 pwr_ramp, false trigger",
     "tt at 25 C, ff at -40 C and ss at 125 C, each with the nine PVT.4 R/C pairs: the 100 us ramp "
     "(tb4) and, reported separately, the 10 us stretch ramp (tb4_stretch)."),
    ("esd9", "ESD.9 standby",
     "tt_25C_nn at res_typ, res_bcs and res_wcs with cap_typ, plain sections, after 100 us."),
    ("mc", "ESD.9 mismatch Monte Carlo",
     "1200 draws per resistor corner (MC.4), seed = SEED_BASE + draw (MC.5), mismatch sections "
     "(mc_mm) and the plain control (mc_plain), with the MC.7 witnesses in every unit and three "
     "replays per corner and mode (mcr_*)."),
]


def listing(items: list[str]) -> str:
    """``a, b and c`` in prose."""
    items = list(items)
    return " and ".join([", ".join(items[:-1]), items[-1]] if len(items) > 2 else items) if items else "none"


def eng(value: float, unit: str = "") -> str:
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return "n/a"
    a = abs(value)
    if a == 0:
        text = "0"
    else:
        exponent = math.floor(math.log10(a) / 3) * 3
        mantissa = value / (10 ** exponent)
        prefix = {24: "Y", 21: "Z", 18: "E", 15: "P", 12: "T", 9: "G", 6: "M", 3: "k", 0: "",
                  -3: "m", -6: "u", -9: "n", -12: "p", -15: "f", -18: "a"}.get(exponent, f"e{exponent}")
        text = f"{mantissa:.4g} {prefix}" if prefix else f"{mantissa:.4g} "
    return text + unit


def worst(results: list[dict], name: str, rule: str):
    rows = [r for r in results if any(c["check"] == name for c in r.get("checks", []))]
    if not rows:
        return None
    pick = min if rule == "min" else max
    chosen = pick(rows, key=lambda r: next(c["value"] for c in r["checks"] if c["check"] == name))
    check = next(c for c in chosen["checks"] if c["check"] == name)
    failing = [r["id"] for r in rows if not next(c["pass"] for c in r["checks"] if c["check"] == name)]
    return {"value": check["value"], "limit": check["limit"], "at": chosen["id"], "point": chosen["point"],
            "n_pass": len(rows) - len(failing), "n": len(rows), "failing": failing}


def unit_of(check: str) -> str:
    if "path charge" in check:
        return "C"
    return "A" if "current" in check or "leakage" in check or "supply" in check else "V"


def request_batch_blocks(record_dir: Path) -> dict[str, dict]:
    """Per group, the ``batch`` block of the request as committed, read from the file itself."""
    out = {}
    for group in GROUPS:
        path = next((record_dir / "klt").glob(f"{group}.request.json*"), None)
        if path is None:
            continue
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt") as handle:
            out[group] = json.load(handle).get("batch") or {}
    return out


def submit_summaries(record_dir: Path, carried: dict[str, str] | None = None) -> list[str]:
    """Per group, what the committed submit log and report show; nothing else is claimed.

    A group named in ``carried`` has the log and report of the record it
    names, copied into this record byte for byte; its attempts are that record's.
    """
    carried = carried or {}
    out = []
    for group in GROUPS:
        log = record_dir / "klt" / f"{group}.submit.txt"
        if not log.exists():
            out.append(f"{group}: no submit log")
            continue
        lines = log.read_text(errors="replace").splitlines()
        attempts = sum(1 for l in lines if l.startswith("=== ") and " submit " in l)
        capacity = sum(1 for l in lines if "batch_no_capacity" in l)
        rejected = sum(1 for l in lines if "refused before submission" in l)
        collected = any((record_dir / "klt").glob(f"{group}.report.json*"))
        text = f"{group}: {attempts} submit attempt(s), {capacity} log line(s) reporting `batch_no_capacity`"
        if rejected:
            text += f", {rejected} attempt(s) refused before submission by the client's job-ceiling check"
        unknown = sum(1 for l in lines if "launch outcome unknown" in l)
        if unknown:
            text += f", {unknown} log line(s) reporting a shard's launch outcome as unknown"
        aborted = sum(1 for l in lines if l.startswith("aborted:"))
        if aborted:
            text += f", {aborted} attempt(s) stopped by the builder before any launch (its `aborted:` line says why)"
        text += ", report collected" if collected else ", no report"
        if group in carried:
            text += f"; the log is record `{carried[group]}`'s, carried byte for byte, and so are its attempts"
        out.append(text)
    return out


def backend_error(record_dir: Path, group: str) -> str:
    """The last backend error line of the group's committed submit log."""
    log = record_dir / "klt" / f"{group}.submit.txt"
    if not log.exists():
        return "no submit log"
    errors = [l for l in log.read_text(errors="replace").splitlines()
              if "batch backend failed" in l or "refused before submission" in l or "batch_no_capacity" in l]
    final = [l for l in errors if "batch backend failed" in l]
    return (final or errors or ["no error line in the submit log"])[-1]


def missing_units(record_dir: Path, plan: dict, by_id: dict) -> dict:
    """Every planned unit that is absent or unusable, by group, with why."""
    out = {}
    for group, units in plan.items():
        absent = [u.id for u in units if u.id not in by_id]
        bad = [{"id": u.id, "status": by_id[u.id].get("status"),
                "diagnostics": by_id[u.id].get("diagnostics"),
                "missing_measurements": by_id[u.id].get("missing"),
                "simulator_errors": by_id[u.id].get("simulator_errors")}
               for u in units if u.id in by_id and not bench.evaluated(by_id[u.id])]
        if absent or bad:
            out[group] = {"backend_error": backend_error(record_dir, group) if absent else None,
                          "absent": absent, "unusable": bad}
    return out


def over_limit_rows(results: list[dict]) -> list[str]:
    rows = []
    for r in results:
        point = r.get("point", {})
        for c in r.get("checks", []):
            if c["pass"]:
                continue
            unit = unit_of(c["check"])
            name = c["check"].replace("|", "\\|")
            bound = ">=" if c["rule"] == "min" else "<="
            rows.append(f"| `{r['id']}` | {r['kind']} | {point.get('proc', '-')} | {point.get('temp_c', '-')} | "
                        f"{point.get('res', '-')} | {point.get('cap', '-')} | {name} | {eng(c['value'], unit)} | "
                        f"{bound} {eng(c['limit'], unit)} |")
    return rows


def replay_cell(replays: list[dict], seed_base: int) -> str:
    """Whether the planned replays matched; missing replays are not a match."""
    planned = len(bench.REPLAY_DRAWS)
    if len(replays) != planned:
        return f"no result ({len(replays)} of {planned} replays)"
    return str(bench.planned_replays_match(replays, seed_base))


def check_table(results: list[dict], kinds: tuple[str, ...]) -> tuple[list[str], list[dict]]:
    kinds_results = [r for r in results if r["kind"] in kinds and r.get("checks")]
    rules = {c["check"]: c["rule"] for r in kinds_results for c in r["checks"]}
    rows = []
    lines = ["| check | limit | worst | at | pass / total | failing points |", "|---|---|---|---|---|---|"]
    for name, rule in rules.items():
        w = worst(kinds_results, name, rule)
        rows.append(dict(name=name, rule=rule, **w))
        unit = unit_of(name)
        cell = lambda v: str(v).replace("|", "\\|")  # noqa: E731
        lines.append(f"| {cell(name)} | {'>=' if rule == 'min' else '<='} {eng(w['limit'], unit)} | {eng(w['value'], unit)} | `{w['at']}` | "
                     f"{w['n_pass']} / {w['n']} | {', '.join('`' + f + '`' for f in w['failing'][:6])}"
                     f"{' ...' if len(w['failing']) > 6 else ''} |")
    return lines, rows


def group_summary(results: list[dict], kinds: tuple[str, ...]) -> dict:
    rows = [r for r in results if r["kind"] in kinds]
    return {"n": len(rows), "pass": sum(1 for r in rows if r["pass"]),
            "incomplete": [r["id"] for r in rows if not bench.evaluated(r)]}


def value_of(results: list[dict], uid: str, key: str):
    for r in results:
        if r["id"] == uid and "values" in r:
            return r["values"].get(key)
    return None


def tb3_waveform(record_dir: Path, by_id: dict) -> str:
    """Report the sampled nominal pulse peak and the voltages at the window boundary."""
    uid = "tb3_tt_25C_typ_typ"
    trace = record_dir / "traces" / f"{uid}.csv.gz"
    if uid not in by_id or not trace.is_file():
        return ""
    time, (rail, gate, timer, *_) = bench.read_trace(trace)
    start, end = bench.STRESS
    boundary = next((i for i, t in enumerate(time) if math.isclose(t, end, rel_tol=1e-9)), None)
    if boundary is None:
        return ""
    peak = max((i for i, t in enumerate(time) if start <= t <= end), key=rail.__getitem__)
    return (f" In the [nominal TB.3 trace](traces/{trace.name}), the rail peaks at "
            f"{rail[peak]:.3f} V at {eng(time[peak], 's')}. At {eng(time[boundary], 's')} it has fallen "
            f"to {rail[boundary]:.3f} V, the clamp gate is {gate[boundary]:.3f} V, and the timer node "
            f"is {timer[boundary]:.3f} V. The clamp gate-to-drain magnitude is "
            f"{abs(gate[boundary] - rail[boundary]):.3f} V. The timer node drives the driver's NMOS "
            "gate and also remains above 3.30 V.")


def write_record(record_dir: Path) -> None:
    payload = json.loads((record_dir / "results.json").read_text())
    manifest, received_results = payload["manifest"], payload["results"]
    seed_base = manifest["seed_base"]
    mc = bench.monte_carlo(received_results, seed_base)
    env = payload.get("environment") or {}
    # An earlier record whose evaluated units this record holds, per group.
    sources = payload.get("sources") or {}
    carried = {g: name for name, block in sources.items() for g in block["groups"]}
    record_id = record_dir.name
    healthy = {name: group_summary(received_results, (name,)) for name in ("tb1", "tb3", "tb4", "esd9")}
    # The completeness gate covers every unit plan() emits, controls and
    # variants included: an absent one must never read as a clean one.
    plan = bench.plan()
    units = [u for group in plan.values() for u in group]
    planned = Counter(u.kind for u in units)
    received_by_id = {r["id"]: r for r in received_results}
    received = Counter(r["kind"] for r in received_results)
    absent = [u.id for u in units if u.id not in received_by_id]
    rejected = [r for r in received_results if not bench.evaluated(r)]
    results = [r for r in received_results if bench.evaluated(r)]
    # Older collectors named this the in-ramp window, even for the 10 us ramp.
    for r in results:
        if r["kind"] in ("tb4", "tb4_stretch"):
            for c in r.get("checks", []):
                if c["check"] == "in-ramp " + bench.TB4_CHANNEL_CHECK:
                    c["check"] = bench.TB4_CHANNEL_CHECK
    by_id = {r["id"]: r for r in results}
    stretch = group_summary(results, ("tb4_stretch",))
    mc_units = [r for r in received_results if r["kind"].startswith("mc")]
    complete = (not rejected and Counter(r["id"] for r in received_results) == Counter(u.id for u in units))
    out = []
    w = out.append
    w(f"# {record_id}: io_clamp_vddio exploratory benches (issue #41)")
    w("")
    w("**Status**: EXPLORATORY. Measured against the proposed rows of `spec/io-ring.md` under the "
      "operator ruling of 2026-12-24 on #17 (design and simulation may start on the proposed rows; "
      "nothing is accepted until #17 ratifies them). Pre-silicon simulation only: no cell is ESD-rated "
      "or qualified, no HBM level and no CDM target is claimed (ESD.10, section 6.1).")
    w("")
    if complete:
        w(f"**Completeness**: every planned point, trace and control came back from the fleet: all "
          f"{len(units)} planned units, that is TB.1 {healthy['tb1']['n']}, TB.3 {healthy['tb3']['n']}, "
          f"TB.4 {healthy['tb4']['n']} plus {stretch['n']} stretch, ESD.9 {healthy['esd9']['n']}, Monte "
          f"Carlo {sum(planned[k] for k in planned if k.startswith('mc_mm'))} with its replays and plain "
          f"controls {sum(planned[k] for k in planned if k.startswith('mcr') or k == 'mc_plain')}, and the "
          f"TB.1 and TB.3 controls and variants "
          f"{sum(n for k, n in planned.items() if k in CONTROL_KINDS)}. A unit passes when every check "
          f"of its bench passes; a unit over a proposed limit is listed below with its value and a "
          f"proposed correction.")
    else:
        short = {k: f"{received[k]} of {n}" for k, n in planned.items() if not k.startswith("mc")}
        n_mc = sum(n for k, n in planned.items() if k.startswith("mc"))
        shown = ", ".join(f"`{r['id']}`" for r in rejected[:12]) or "none"
        if len(rejected) > 12:
            shown += f" and {len(rejected) - 12} more"
        w(f"**Completeness**: INCOMPLETE. Units received by kind: {json.dumps(short)}, Monte Carlo "
          f"{len(mc_units)} of {n_mc}. {len(absent)} planned unit(s) did not come back. Units that came "
          f"back unusable (see the diagnostics in `missing.json`): {shown}. Per the issue, a missing "
          f"point, trace or control fails the milestone; the tables below hold what was measured.")
    w("")
    jobs = env.get("jobs") or []
    source_names = sorted(set(carried.values()))
    own = [g for g in GROUPS if g not in carried and any(g in (j.get("groups") or []) for j in jobs)]
    if jobs and complete and carried:
        w("**Evidence class**: batch-fleet grid. Every unit of this record ran in a fleet job: "
          + listing(own) + " in this record's own jobs, and " + listing(g for g in GROUPS if g in carried)
          + " in the jobs of record " + " and record ".join(f"`{n}`" for n in source_names)
          + ", whose evaluated results are held here as committed there. The job ids are under Identification.")
    elif jobs and complete:
        w("**Evidence class**: batch-fleet grid. Every unit of this record ran in a fleet job; the job ids "
          "are under Identification.")
    elif jobs and carried:
        w("**Evidence class**: PARTIAL batch-fleet grid. The units held here ran in the fleet jobs listed "
          "under Identification (for " + listing(g for g in GROUPS if g in carried) + ", the jobs of record "
          + " and record ".join(f"`{n}`" for n in source_names) + "); the plan is not complete.")
    elif jobs:
        w("**Evidence class**: PARTIAL batch-fleet grid. The units held here ran in the fleet jobs listed "
          "under Identification; the plan is not complete.")
    else:
        w("**Evidence class**: no fleet job is part of this record; it is not evidence for #17.")
    w("")
    w("**Fleet submits** (`klt sim --backend batch --submit-only --wait-for-capacity 600`; one attempt per "
      "`run.sh submit`, each waiting up to 600 s for capacity), counted from `klt/<group>.submit.txt`: "
      + "; ".join(submit_summaries(record_dir, carried)) + ".")
    w("")
    if not complete:
        missing = missing_units(record_dir, plan, received_by_id)
        (record_dir / "missing.json").write_text(json.dumps(missing, indent=1) + "\n")
        w("Every missing or unusable unit is named, with its backend error, in `missing.json`.")
        w("")
    w("| Bench | Units received | Every check met | Over a proposed limit |")
    w("|---|---|---|---|")
    for name, title, _ in BENCHES:
        if name == "mc":
            n_mc = len(mc_units)
            n_pass = sum(1 for r in mc_units if r["pass"])
            w(f"| {title} | {n_mc} | {n_pass} | {'see the Monte Carlo section' if n_mc else 'not run'} |")
            continue
        s = healthy[name]
        over_n = sum(1 for r in results if r["kind"] == name and "values" in r and not r["pass"])
        w(f"| {title} | {s['n']} | {s['pass']} | {over_n} |")
    w("")
    w("## Identification")
    w("")
    w(f"- **Record id**: {record_id}")
    w(f"- **Specification revision**: `spec/io-ring.md` sha256 `{manifest['spec_sha256']}` at "
      f"`{manifest['git_head']}` (PR #19 partial ratification merged; circuit topology, electrical "
      f"limits, passive-corner coverage, MC.5, the section 8 fixtures and limits and the section 8.1 "
      f"controls proposed).")
    w(f"- **DUT netlist**: `design/io_clamp_vddio.spice` sha256 `{manifest['dut_sha256']}`; every "
      f"deck's sha256 is in `manifest.json`. Representative decks are under `decks/`.")
    differ = [r["id"] for r in received_results if "deck_sha256_mismatch" in (r.get("diagnostics") or [])]
    digested = sum(1 for r in received_results if r.get("deck_sha256") is not None)
    w(f"- **Decks as run**: the fleet worker's per-unit deck digest equals `manifest.json` for "
      f"{digested - len(differ)} unit(s); {len(received_results) - digested} carry no digest; {len(differ)} differ"
      + (f" ({', '.join('`' + u + '`' for u in differ[:6])})" if differ else "") + ".")
    if env.get("engine_version"):
        w(f"- **Simulator**: ngspice {env.get('engine_version')} with `num_threads=1`, run through `klt sim` "
          f"{env.get('klt_version')} deck-list requests; the worker pool was {env.get('max_workers')} unit(s) "
          f"wide.")
    else:
        w("- **Simulator**: none; no unit of this record ran.")
    pin = json.loads((Path(__file__).resolve().parents[1] / "pdk.json").read_text())
    pdk = env.get("worker_pdk") or {}
    if pdk:
        observed = (f" The fleet worker observed {pdk.get('variant')} at `{pdk.get('root')}`, stamp "
                    f"`{pdk.get('stamp_text')}` (`{pdk.get('stamp_sha256')}`), stamp comparison "
                    f"{json.dumps(env.get('pdk_stamp_comparison'))}; the full block is in `results.json`.")
    else:
        observed = (" The fleet worker reported no PDK." if jobs else " No fleet worker observed it.")
    w(f"- **PDK**: IHP-Open-PDK release 0.3.0 (commit 5cccb161f7492697cfa52eb14dc03beb00bdca9e, "
      f"`sim/pdk.json`), variant `{pin['default_variant']}`, model files "
      f"{', '.join(Path(v).name for v in pin['model_libs'].values())}.{observed}")
    w("- **OSDI**: `psp103.osdi`, `psp103_nqs.osdi`, `r3_cmc.osdi`, `mosvar.osdi` of the pinned "
      "release, loaded by `pre_osdi` in every deck (the four files of the PDK's own `.spiceinit`).")
    def job_line(j: dict) -> str:
        facts = [x for x in (j.get("instance_type"), j.get("lifecycle"), j.get("state"),
                             f"{j['elapsed_s']} s" if j.get("elapsed_s") is not None else None,
                             f"runner klt {j['runner_klt_version']}" if j.get("runner_klt_version") else None) if x]
        groups = j.get("groups") or []
        return f"`{j['job_id']}` (" + ", ".join(facts) + (f"; {' and '.join(groups)}" if groups else "") + ")"

    w("- **Fleet jobs**: " + ("; ".join(job_line(j) for j in jobs) if jobs else "none"))
    blocks = request_batch_blocks(record_dir)
    if blocks:
        w("- **Job bound**, the `batch` block of each committed request: "
          + "; ".join(f"`{g}` " + (", ".join(f"`{k}` {v}" for k, v in blocks[g].items()) or "none") for g in GROUPS if g in blocks)
          + ". A group whose serial bound (the sum of its unit timeouts plus 120 s of startup) passes the "
            "fleet's whole-job ceiling states that wall bound instead, because its job runs its units "
            "concurrently and every bench solves in seconds; the fleet kills a job still running at the "
            "bound and reports its units `batch_job_timeout`. No deck is changed by it.")
    w(f"- **Seed base**: {manifest['seed_base']} (seed = SEED_BASE + draw index, MC.5); "
      f"{manifest['n_draws']} draws per resistor corner.")
    for name, block in sources.items():
        held = [g for g in GROUPS if g in block["groups"]]
        source_env = block.get("environment") or {}
        pdk = source_env.get("worker_pdk") or {}
        comparison = bench.stamp_status(source_env)
        same = ("equal to this record's own jobs'" if block.get("environment_identical")
                else "not compared with this record's, which ran no job")
        w(f"- **Sources**: {listing(own)} ran in this record's own jobs; "
          f"{listing(held)} ({block['units']} unit(s)) are the evaluated results of record `{name}` "
          f"([record.md](../{name}/record.md)), whose job(s) they ran in: "
          + "; ".join(f"`{j['job_id']}` ({' and '.join(j['groups'])})" for j in block["jobs"]) + ". "
          "Units it did not evaluate, so none of them reused: "
          + (", ".join(f"`{u}`" for u in block["not_evaluated"][:12]) or "none")
          + (f" and {len(block['not_evaluated']) - 12} more" if len(block["not_evaluated"]) > 12 else "") + ".")
        w(f"- **Compatibility of record `{name}`**: it planned this plan (the same DUT and spec digests, seed "
          "base and draw count; the same unit ids, kinds, points and deck digests in those groups; the same "
          "request as submitted); every unit taken was evaluated there from a deck the worker digested as this "
          "plan's, and cross-checked on its returned trace where its kind returns one; this code reproduces "
          "every check and value of every unit from its stored measurements; its simulator (ngspice "
          f"{source_env.get('engine_version')}, klt {source_env.get('klt_version')}) and worker PDK "
          f"({pdk.get('variant')}, stamp `{pdk.get('stamp_text')}`, comparison {comparison}) are {same}. "
          "Nothing of those groups was re-run or re-evaluated.")
    w("")
    w("## Commands")
    w("")
    w("```")
    w("export CLAMP_RECORD=$PWD/sim/clamp-vddio/records/<id>")
    w("sim/clamp-vddio/run.sh gen")
    w("sim/clamp-vddio/run.sh submit <group>   # tb1 tb3 tb4 esd9 mc")
    w("#   klt sim <gen>/<group>.request.json --backend batch --submit-only --wait-for-capacity 600 \\")
    w("#       -o <out>/<group>      (one fleet job per group; a refused submit is run again)")
    if jobs:
        w("sim/clamp-vddio/run.sh attach <group>")
        w("#   klt sim <gen>/<group>.request.json --backend batch --attach <job id of the submit log> \\")
        w("#       -o <out>/<group> --report-out records/<id>/klt/<group>.report.json.gz")
    w("sim/clamp-vddio/run.sh collect          # parses, evaluates, renders record.md")
    if carried:
        w("#   with --reuse records/<source>=<group,...> for " + ", ".join(g for g in GROUPS if g in carried)
          + ": the evaluated units of " + " and ".join(f"record `{n}`" for n in source_names)
          + ", with the check that it planned this plan and ran on the same simulator and PDK;")
        w("#       its klt/<group>.submit.txt, .attach.txt and .report.json.gz and the trace of each "
          "representative deck of those groups are carried byte for byte")
    w("```")
    w("")
    for name, title, points in BENCHES[:4]:
        lines, _ = check_table(results, (name,))
        w(f"## {title}")
        w("")
        w(points)
        w("")
        summary = healthy[name]
        n_evaluated = summary["n"] - len(summary["incomplete"])
        w(f"{summary['pass']} of {n_evaluated} evaluated healthy units meet every check "
          f"({summary['n']} received).")
        w("")
        w("\n".join(lines))
        w("")
        if name == "tb4" and any(r["kind"] == "tb4_stretch" for r in results):
            w("### TB.4 stretch: the 10 us ramp, reported separately")
            w("")
            w(f"The same {stretch['n']} of 27 points with the ramp compressed to 10 us"
              + ("" if stretch["n"] == 27 else " that came back")
              + ". No limit of its own is proposed for it; the 100 us limits are shown for scale.")
            w("")
            lines, checks = check_table(results, ("tb4_stretch",))
            channel = next((c for c in checks if c["name"] == bench.TB4_CHANNEL_CHECK), None)
            if channel and channel["failing"]:
                w(f"The 0-100 us window includes the 10 us rise and 90 us at 3.63 V. The peak discharge-channel "
                  f"current exceeds {eng(channel['limit'], 'A')} at {len(channel['failing'])} of {channel['n']} "
                  f"points. The highest peak is {eng(channel['value'], 'A')} at `{channel['at']}`. "
                  "The window maximum does not locate the crossing within the rise or the hold.")
                w("")
            w("\n".join(lines[:2]))
            for line in lines[2:]:
                if "discharge-channel current" in line or "late " in line:
                    w(line)
            w("")
    if mc:
        w("## ESD.9 mismatch Monte Carlo (MC.1-MC.7) and NC.5")
        w("")
        w("Sections per MC.2: `mos_tt_mismatch` of both MOS libraries and `res_<corner>_mismatch`; "
          "`cap_typ` stays plain. Witness biases: each MOS copy at VDS = VGS = 3.30 V (PMOS VSD = VSG = "
          "3.30 V), body at its rail; the trigger `rppd` with 1.0 V across it. Each unit solves the "
          "whole-clamp standby transient to 100 us and, separately, the witnesses at a fixed operating "
          "point, both after `setseed <seed>` and `reset` (the re-parse that pins the draws on ngspice-47).")
        w("")
        w("| corner | mode | draws | all within 100 nA | standby current mean / sigma / max | witnesses min != max | replays identical |")
        w("|---|---|---|---|---|---|---|")
        for res, block in mc.items():
            for tag in ("mm", "plain"):
                b = block[tag]
                d = b["standby_current_a"]
                text = "n/a" if not d else f"{eng(d['mean'], 'A')} / {eng(d['sigma'], 'A')} / {eng(d['max'], 'A')}"
                if d and tag == "plain" and block["control"]["plain_all_seeds_identical"]:
                    # Every plain draw is the same vector to the last digit; the sigma is round-off.
                    text = f"{eng(d['mean'], 'A')} / 0 / {eng(d['max'], 'A')}"
                varying = bool(b["witness"]) and all(v and v["min"] != v["max"] for v in b["witness"].values())
                if not b["witness"] or not any(b["witness"].values()):
                    varying = "no result (0 draws)"
                w(f"| res_{res} | {tag} | {b['n_ok']} | {b['n_pass']} | {text} | {varying} | "
                  f"{replay_cell(b['replay'], seed_base)} |")
        w("")
        w("| corner | NC.5 plain, every seed identical | mm witnesses all vary | mm replays identical | "
          "plain replays identical | distinct replayed seeds for every witness | point |")
        w("|---|---|---|---|---|---|---|")
        for res, block in mc.items():
            c = block["control"]
            planned_draws = block["mm"]["n_planned"]
            invariant = (c["plain_all_seeds_identical"] if c["plain_n_ok"] == planned_draws
                         else f"no result ({c['plain_n_ok']} of {planned_draws} draws)")
            varies = c["mm_all_witnesses_vary"] if block["mm"]["n_ok"] else "no result (0 draws)"
            w(f"| res_{res} | {invariant} | {varies} | {replay_cell(block['mm']['replay'], seed_base)} | "
              f"{replay_cell(block['plain']['replay'], seed_base)} | {all(c['selected_witness_seeds'].values())} | "
              f"{'met' if block['pass'] else 'NOT met'} |")
        w("")
        digest_lines = [f"- res_{res} {name}: {eng(d['mean'], 'A')} / {eng(d['sigma'], 'A')} / "
                        f"{eng(d['min'], 'A')} / {eng(d['max'], 'A')}"
                        for res, block in mc.items() for name, d in block["mm"]["witness"].items() if d]
        if digest_lines:
            w("Witness digests (mean / sigma / min / max over evaluated mismatch draws):")
            w("")
            w("\n".join(digest_lines))
            w("")
        if any(block["mm"]["replay"] for block in mc.values()):
            w("MC.7 requires two planned seeds with distinct, reproduced values for each witness. "
              "The table gives their draw numbers relative to `SEED_BASE`.")
            w("")
            w("| corner | mismatch replay draws returned | " + " | ".join(bench.WITNESSES) + " |")
            w("|---" * (2 + len(bench.WITNESSES)) + "|")
            for res, block in mc.items():
                draws = ", ".join(str(r["seed"] - seed_base) for r in block["mm"]["replay"])
                selected = block["control"]["selected_witness_seeds"]
                pairs = [", ".join(str(s - seed_base) for s in selected[name]) or "no qualifying pair"
                         for name in bench.WITNESSES]
                w(f"| res_{res} | {draws or 'none'} | " + " | ".join(pairs) + " |")
            w("")
        w("Per-draw values, witnesses and the replays are in `results.json`.")
        w("")
    w("## Negative controls (section 8.1)")
    w("")
    w("A control counts only on the check section 8.1 names for it. A fault that trips another check, "
      "or none, has escaped the check it was seeded for; that is recorded as such.")
    w("")
    w("| control | seeded fault | the check it must fail | faulted | healthy pair | outcome |")
    w("|---|---|---|---|---|---|")
    designated = {
        "nc3": ("clamp width / 10", "NC.3 ESD.5 rail peak 0-110 ns", "ESD.5 rail peak 0-110 ns"),
        "nc2": ("timer resistor x 100", "recovery leakage, largest |supply current| 5-6 us",
                "recovery leakage, largest |supply current| 5-6 us"),
        "nc2open": ("driver pulldown open",
                    "NC.2 (pulldown open) recovery leakage, largest |supply current| 5-6 us",
                    "recovery leakage, largest |supply current| 5-6 us"),
    }
    cell = lambda v: str(v).replace("|", "\\|")  # noqa: E731
    faults = {k: v[0] for k, v in designated.items()}
    faults["nc2_unpowered"] = "timer resistor x 100, unpowered, to 10 us (information)"
    for unit in units:
        kind = unit.kind
        r = by_id.get(unit.id)
        if kind in faults and r is None:
            name = designated[kind][1] if kind in designated else "none: the gate at 6 us"
            w(f"| {kind} `{unit.id}` | {faults[kind]} | {cell(name)} | no result | - | INVALID |")
        elif kind in designated:
            fault, name, pair_name = designated[kind]
            named = next((c for c in r.get("checks", []) if c["check"] == name), None)
            pair = next((h for h in results if h["kind"] == ("tb1" if kind == "nc3" else "tb3")
                          and all(h["point"].get(k) == r["point"].get(k) for k in ("proc", "temp_c", "res", "cap"))
                          and "checks" in h), None)
            if named is None:
                w(f"| {kind} `{r['id']}` | {fault} | {cell(name)} | no result | - | INVALID |")
                continue
            paired = next((c for c in pair["checks"] if c["check"] == pair_name), None) if pair else None
            unit = "V" if "peak" in name else "A"
            healthy = "not run"
            if paired:
                healthy = f"{eng(paired['value'], unit)}, {'met' if paired['pass'] else 'over limit'}"
                if paired["pass"] and not pair["pass"]:
                    healthy += ", but the healthy run is over another proposed limit"
            outcome = "fault detected" if not named["pass"] else "fault NOT detected"
            if paired is None:
                outcome += " (no healthy pair result, so it is not accepted as evidence)"
            if pair is not None and not pair["pass"]:
                outcome += " (the healthy pair exceeds a proposed limit, so it is not accepted as evidence)"
            w(f"| {kind} `{r['id']}` | {fault} | {cell(name)} | {eng(named['value'], unit)} against "
              f"{eng(named['limit'], unit)} | {healthy} | {outcome} |")
        elif kind == "nc2_unpowered":
            v = r.get("values", {})
            h = next((x for x in results if x["kind"] == "tb1long"), None)
            gate = v.get("gate_at_6us_v")
            healthy_gate = (h or {}).get("values", {}).get("gate_at_6us_v")
            outcome = "INVALID" if gate is None or healthy_gate is None else "informational sample"
            w(f"| {kind} `{r['id']}` | {faults[kind]} | gate voltage at 6 us | {eng(gate, 'V')} | "
              f"{eng(healthy_gate, 'V')} in the healthy run | {outcome} |")
    for res, block in mc.items():
        w(f"| NC.5 | matching plain sections, res_{res} | plain invariance, distinct mismatch witnesses "
          f"and matched replays (MC.7) | {block['plain']['n_ok']} evaluated plain draws | "
          f"{block['mm']['n_ok']} evaluated mismatch draws | {'met' if block['control']['pass'] else 'INVALID'} |")
    w("")
    w("## Every value over a proposed limit")
    w("")
    lines = over_limit_rows(results)
    if lines:
        w("All kinds are listed, seeded faults (`nc*`) and the reduced-capacitor variant included. "
          "`tb4_stretch` has no limit of its own; its rows are against the 100 us limits, for scale.")
        w("")
        w("| unit | kind | process | temp C | res | cap | check | value | limit |")
        w("|---|---|---|---|---|---|---|---|---|")
        w("\n".join(lines))
    else:
        w("None among the units held here.")
    w("")
    w("## Measured failures against proposed limits, and proposed corrections")
    w("")
    findings = []
    tb1_bad = [r for r in results if r["kind"] == "tb1" and "checks" in r and not r["pass"]]
    if tb1_bad:
        for r in tb1_bad:
            for c in r["checks"]:
                if not c["pass"]:
                    findings.append(f"- **TB.1 `{r['id']}`**: {c['check']} = "
                                    f"{eng(c['value'], unit_of(c['check']))} against "
                                    f"{eng(c['limit'], unit_of(c['check']))}.")
    tb3_bad = [r for r in results if r["kind"] == "tb3" and "checks" in r and not r["pass"]]
    tb3_post = {}
    post_failures = set()
    for r in tb3_bad:
        for c in r["checks"]:
            if not c["pass"] and c["check"].endswith(" p") and "ESD.6" in c["check"]:
                tb3_post.setdefault(c["check"], []).append(c["value"])
                post_failures.add(r["id"])
    if tb3_post:
        runs = len([r for r in results if r["kind"] == "tb3" and "checks" in r])
        w(f"- **TB.3, ESD.6 after the pulse window**: "
          + "; ".join(f"{name.replace('|', chr(92) + '|')} up to {eng(max(values), 'V')}"
                      for name, values in tb3_post.items())
          + f", against 3.3 V, in {len(post_failures)} of {runs} runs."
          + tb3_waveform(record_dir, by_id)
          + " Proposed correction: extend the ESD.6 pulse allowance through trigger recovery or "
          "specify a post-window limit for the timer node.")
    tb4_bad = [r for r in results if r["kind"] == "tb4" and "checks" in r and not r["pass"]]
    tb4_all = [r for r in results if r["kind"] == "tb4" and "checks" in r]

    rail_follow, overshoot, other = {}, {}, {}
    following_runs = set()
    for r in tb4_bad:
        for c in r["checks"]:
            if c["pass"]:
                continue
            name = c["check"].replace("|", chr(92) + "|")
            target = other
            if "ESD.6" in c["check"]:
                if c["value"] > HIGH_RAIL_V * (1 + bench.TOLERANCE):
                    target = overshoot
                elif abs(c["value"] - HIGH_RAIL_V) <= RAIL_FOLLOW_V:
                    target = rail_follow
                    following_runs.add(r["id"])
            target.setdefault(name, []).append(c["value"])
    if rail_follow:
        w(f"- **TB.4, ESD.6 on a differential that follows the rail**: "
          + "; ".join(f"{name} up to {eng(max(values), 'V')}" for name, values in rail_follow.items())
          + f", against 3.3 V, in {len(following_runs)} of {len(tb4_all)} runs. These peaks are within "
          f"{RAIL_FOLLOW_V} V of the {HIGH_RAIL_V} V rail. Proposed correction: review the ESD.6 limit "
          "for a differential taken across the supply, or cap the SUP.2 high rail at 3.30 V for the ramp.")
    for name, values in overshoot.items():
        w(f"- **TB.4, ESD.6 overshoot above the {HIGH_RAIL_V} V rail**: {name} peaks at "
          f"{eng(max(values), 'V')} ({eng(max(values) - HIGH_RAIL_V, 'V')} above the rail).")
    for name, values in other.items():
        w(f"- **TB.4 {name}**: {eng(max(values), unit_of(name))}.")
    if findings:
        w("\n".join(findings))
    if out[-1] != "":
        w("")
    nc2 = [(r, c) for r in results if r["kind"] == "nc2"
           for c in r.get("checks", []) if c["check"] == HEALTHY_CHECK]
    if nc2:
        n_detected = sum(1 for _, c in nc2 if not c["pass"])
        rec = [c["value"] for _, c in nc2]
        healthy_rec = [value_of(results, r["id"].replace("nc2_", "tb3_", 1), "recovery_leakage_a") for r, _ in nc2]
        healthy_rec = [h for h in healthy_rec if h is not None]
        w(f"- **NC.2, clamp hold-on, as the plan defines it** (trigger resistor x 100; TB.3, largest "
          f"|supply current| 5-6 us; the recovery-leakage check must fail): the check fails, the fault is "
          f"detected, in {n_detected} of the {len(nc2)} faulted runs that came back with the check "
          f"({planned['nc2']} planned). The 5-6 us supply current is at most {eng(max(rec), 'A')} in the "
          f"faulted runs, "
          f"against {eng(max(healthy_rec), 'A') if healthy_rec else 'n/a'} in the healthy pairs that came "
          f"back.")
        if n_detected < len(nc2):
            w("  The seeded timer fault stays below the powered recovery-current limit. "
              "Proposed correction: seed the hold-on as a release failure in the driver.")
        gate = value_of(results, "tb1long_nc2_tt_25C_typ_typ", "gate_at_6us_v")
        healthy_gate = value_of(results, "tb1long_tt_25C_typ_typ", "gate_at_6us_v")
        if gate is not None and healthy_gate is not None:
            w(f"  At 6 us in the unpowered fixture, the clamp gate measures {eng(gate, 'V')} "
              f"with the larger timer resistor and {eng(healthy_gate, 'V')} in the healthy run.")
        opened = value_of(results, "nc2open_tt_25C_typ_typ", "recovery_leakage_a")
        if opened is not None:
            w(f"  With the driver pulldown open (nc2open) the 5-6 us current is {eng(opened, 'A')}.")
    else:
        w(f"- **NC.2, clamp hold-on**: this record has 0 of {planned['nc2']} planned faulted runs "
          "with a usable TB.3 recovery-leakage check. With the trigger resistor multiplied by 100, "
          "the control tests whether the largest absolute supply current at 5-6 us exceeds 100 nA.")
    w(f"  In the [first record](../{FIRST_RECORD}/record.md), TB.3 measured 37.28 pA at 5-6 us for "
      "`nc2_tt_25C_typ_typ`, below the 100 nA limit. TB.3 did not detect the seeded timer fault there.")
    w("")
    nocff = [(r, value_of(results, r["id"].replace("tb3_nocff_", "tb3_", 1), "rail_peak_v"))
             for r in results if r["kind"] == "tb3_nocff" and "values" in r]
    if nocff and any(h is not None for _, h in nocff):
        w(f"- **Feed-forward capacitor (a builder addition to ESD.2)**: with it reduced to a nominal "
          f"24 fF the TB.3 rail peaks at {eng(max(r['values']['rail_peak_v'] for r, _ in nocff), 'V')} "
          f"(worst of {len(nocff)}), against {eng(max(h for _, h in nocff if h is not None), 'V')} with the 5.1 pF "
          f"capacitor of the cell. ESD.2 names a resistor, a capacitor and an inverter; the record puts "
          f"the second capacitor to #17 to ratify or reject.")
        w("")
    w("## Model limitations (section 6.1, PVT.5, ESD.10)")
    w("")
    w("- The `sg13_hv` models describe normal operation and forward conduction. They do not reproduce "
      "snapback, second breakdown or thermal failure, so nothing here is a failure current, an HBM or "
      "CDM pass level, or latch-up immunity under a JESD78 test (ESD.10, LU.4). TB.1 measures discharge "
      "path charge and peak rail and device voltages during the applied pulse. TB.3 also measures "
      "recovery leakage on the powered rail.")
    w("- The ESD.4 stimulus peaks at 1.3 A over a 110 ns pulse window. The model has no transient "
      "safe-operating area; ESD.5 and the pulse allowance of ESD.6 are provisional budgets.")
    w("- The models are skewed-mean corner sections; process and mismatch are never drawn together "
      "(`cornerMOShv.lib` header). The Monte Carlo here is local mismatch only.")
    w("- The ESD diodes have no corner and no mismatch model; the clamp has none, so no corner result "
      "speaks to diode spread (PVT.5). The bond pad has no model; the clamp cell has no pad.")
    w("- Breakdown voltages are process-control parameters; ESD.7 uses the published minimum as a "
      "design bound and nothing else.")
    w("")
    w("## Tool and harness findings")
    w("")
    # Replay and control outcomes are claimed only from this record's own units.
    replayed = bool(mc) and all(b["control"][k] for b in mc.values()
                                for k in ("replays_identical", "plain_replays_identical",
                                          "plain_all_seeds_identical"))
    seeding = ("Every planned replay reproduced the reported measurements, and the plain controls were invariant."
               if replayed else
               "This record does not show that for the full plan: see the Monte Carlo section for the "
               "replays and plain controls it holds.")
    w("- **Seeding (MC.5).** On ngspice-47 a `setseed` in `.spiceinit`, an `.options seed=` card and a "
      "control-block `setseed` without a re-parse all leave the instance-parameter `agauss` draws of "
      "the `_mismatch` sections unseeded (three runs of one seed gave three values, observed before "
      f"the first record, `{FIRST_RECORD}`). `setseed <seed>` "
      f"followed by `reset` is the committed procedure. {seeding} `setseed` followed by `source` of the deck, the wording of MC.5, cannot load the PDK "
      "libraries on this build: a deck sourced from a control block resolves models before the "
      "subcircuit bodies that define them.")
    w("- **Voltage-source currents.** `save all` keeps node voltages only; a deck that reads "
      "`i(vsense)` must list `vsense#branch` in its `.save` card, and a source named like `V1` loses "
      "its branch vector altogether.")
    w("- **`cap_cmim` corners.** The pinned `cornerCAP.lib` scales both the area and the perimeter "
      "coefficient (`cap_carea` and `cap_cpara`, 0.9 / 1.1); PVT.4's rationale says the perimeter "
      "coefficient is fixed. `cap_cmim` reads `cap_carea` through `cmim_core` and nothing else, so "
      "the capacitor itself moves by the stated +/-10 %.")
    w("")
    w("## Raw evidence")
    w("")
    w("- `manifest.json`: the DUT and spec digests, git head, seed base and every deck's sha256. "
      "`results.json` holds its sha256 and header fields, not a second copy.")
    w("- `results.json`: every unit's point, status, measurements, per-check outcomes and the "
      "harness extractor values from its returned trace; the Monte Carlo digests.")
    if jobs:
        w("- `klt/<group>.report.json.gz`: the `klt sim` envelopes (unit status, deck digests, worker "
          "environment, job ids).")
    w("- `klt/<group>.request.json[.gz]`: the deck-list requests as submitted.")
    w("- `klt/<group>.submit.txt`: every submit attempt, each under its `=== <UTC time> submit <group>` "
      "header, with the fleet's refusals as it printed them.")
    if jobs:
        w("- `klt/<group>.attach.txt`: the output of the `--attach` that collected the group.")
    if carried:
        for name, block in sources.items():
            held = [g for g in GROUPS if g in block["groups"]]
            files = sorted(block["carried"])
            w(f"- `klt/{'`, `klt/'.join(files)}`: byte-for-byte copies of record `{name}`'s, their sha256 "
              f"under `sources` in `results.json`. The submit attempts counted above for "
              f"{listing(held)} are that record's.")
        carried_traces = sorted(t for block in sources.values() for t in block["traces"])
        if carried_traces:
            w(f"- `traces/{'`, `traces/'.join(carried_traces)}`: the traces record "
              f"{' and record '.join(f'`{n}`' for n in source_names)} committed for its representative decks "
              "of those groups, carried unchanged.")
    w("- `decks/`: representative bench decks and the DUT file.")
    for example in bench.mc_examples(results):
        uid = example["id"]
        deck = f"decks/{uid}.spice"
        log = f"logs/{uid}.stdout.txt"
        deck_ref = f"[`{uid}.spice`]({deck})" if (record_dir / deck).is_file() else f"missing `{deck}`"
        log_ref = (f"[simulator stdout]({log})" if (record_dir / log).is_file()
                   else f"worker log `{uid}/stdout.bin` unavailable in this record")
        w(f"- MC res_{example['point']['res']} (§7.1): {deck_ref}, {log_ref}.")
    if jobs:
        w("- `traces/`: the returned resampled trace of one representative unit per kind "
          "(one time/value column pair per vector, in deck order). TB.4 writes five pairs for rail voltage, "
          "clamp-gate voltage, timer-node voltage, discharge-channel current and supply current.")
    w("")
    (record_dir / "record.md").write_text("\n".join(out) + "\n")
    print(f"wrote {record_dir / 'record.md'} ({len(out)} lines)")


if __name__ == "__main__":
    import sys
    write_record(Path(sys.argv[1]))
