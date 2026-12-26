#!/usr/bin/env python3
"""Render the append-only Markdown record of one ``io_clamp_vddio`` run.

    python3 clamp_record.py <record-dir>      (reads results.json, writes record.md)

Every number in the record is read from ``results.json``, which the
collector wrote from the fleet's own logs. The prose that names a measured
failure and its proposed correction is selected by the same data: a
statement is printed only when the measurement it cites is in the results.
"""

from __future__ import annotations

import gzip
import json
import math
from collections import Counter
from pathlib import Path

HIGH_RAIL_V = 3.63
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


def submit_summaries(record_dir: Path) -> list[str]:
    """Per group, what the committed submit log and report show; nothing else is claimed."""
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
        out.append(text + (", report collected" if collected else ", no report"))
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
               for u in units if u.id in by_id and unusable(by_id[u.id])]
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


def replay_cell(replays: list[dict]) -> str:
    """Whether the planned replays matched; missing replays are not a match."""
    planned = len(__import__("clamp_bench").REPLAY_DRAWS)
    if len(replays) != planned:
        return f"no result ({len(replays)} of {planned} replays)"
    return str(all(r["identical"] for r in replays))


def check_table(results: list[dict], kinds: tuple[str, ...]) -> tuple[list[str], list[dict]]:
    kinds_results = [r for r in results if r["kind"] in kinds]
    names = []
    for r in kinds_results:
        for c in r.get("checks", []):
            if c["check"] not in names:
                names.append(c["check"])
    rows = []
    lines = ["| check | limit | worst | at | pass / total | failing points |", "|---|---|---|---|---|---|"]
    for name in names:
        rule = next(c["rule"] for r in kinds_results for c in r["checks"] if c["check"] == name)
        w = worst(kinds_results, name, rule)
        rows.append(dict(name=name, rule=rule, **w))
        unit = unit_of(name)
        cell = lambda v: str(v).replace("|", "\\|")  # noqa: E731
        lines.append(f"| {cell(name)} | {'>=' if rule == 'min' else '<='} {eng(w['limit'], unit)} | {eng(w['value'], unit)} | `{w['at']}` | "
                     f"{w['n_pass']} / {w['n']} | {', '.join('`' + f + '`' for f in w['failing'][:6])}"
                     f"{' ...' if len(w['failing']) > 6 else ''} |")
    return lines, rows


def unusable(r: dict) -> bool:
    """A unit that is not an evaluated result of its committed deck: not a passing run, short of a
    measurement, carrying a simulator error, or run from a deck whose digest is not the manifest's."""
    return (r.get("missing") or r.get("simulator_errors") or r.get("status") != "pass"
            or "deck_sha256_mismatch" in (r.get("diagnostics") or []))


def group_summary(results: list[dict], kinds: tuple[str, ...]) -> dict:
    rows = [r for r in results if r["kind"] in kinds]
    return {"n": len(rows), "pass": sum(1 for r in rows if r["pass"]),
            "incomplete": [r["id"] for r in rows if unusable(r)]}


def value_of(results: list[dict], uid: str, key: str):
    for r in results:
        if r["id"] == uid and "values" in r:
            return r["values"].get(key)
    return None


def write_record(record_dir: Path) -> None:
    payload = json.loads((record_dir / "results.json").read_text())
    manifest, results, mc = payload["manifest"], payload["results"], payload["monte_carlo"]
    env = payload.get("environment") or {}
    record_id = record_dir.name
    healthy = {name: group_summary(results, (name,)) for name in ("tb1", "tb3", "tb4", "esd9")}
    stretch = group_summary(results, ("tb4_stretch",))
    mc_pass = all(block["pass"] for block in mc.values()) if mc else False
    # The completeness gate covers every unit plan() emits, controls and
    # variants included: an absent one must never read as a clean one.
    units = [u for group in __import__("clamp_bench").plan().values() for u in group]
    planned = Counter(u.kind for u in units)
    by_id = {r["id"]: r for r in results}
    received = Counter(r["kind"] for r in results)
    absent = [u.id for u in units if u.id not in by_id]
    unusable = group_summary(results, tuple(planned))["incomplete"]
    mc_units = [r for r in results if r["kind"].startswith("mc")]
    complete = (not absent and not unusable and bool(mc)
                and Counter(r["id"] for r in results) == Counter(u.id for u in units))
    limited = {"tb1": [r for r in results if r["kind"] == "tb1" and not r["pass"]],
               "tb3": [r for r in results if r["kind"] == "tb3" and not r["pass"]],
               "tb4": [r for r in results if r["kind"] == "tb4" and not r["pass"]]}
    over = {k: [r["id"] for r in v] for k, v in limited.items()}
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
        shown = ", ".join(f"`{u}`" for u in unusable[:12]) or "none"
        if len(unusable) > 12:
            shown += f" and {len(unusable) - 12} more"
        w(f"**Completeness**: INCOMPLETE. Units received by kind: {json.dumps(short)}, Monte Carlo "
          f"{len(mc_units)} of {n_mc}. {len(absent)} planned unit(s) did not come back. Units that came "
          f"back without a passing status, a measurement or a trace: {shown}. Per the issue, a missing "
          f"point, trace or control fails the milestone; the tables below hold what was measured.")
    w("")
    jobs = env.get("jobs") or []
    if jobs and complete:
        w("**Evidence class**: batch-fleet grid. Every unit of this record ran in a fleet job; the job ids "
          "are under Identification.")
    elif jobs:
        w("**Evidence class**: PARTIAL batch-fleet grid. The units held here ran in the fleet jobs listed "
          "under Identification; the plan is not complete.")
    else:
        w("**Evidence class**: no fleet job is part of this record; it is not evidence for #17.")
    w("")
    w("**Fleet submits** (`klt sim --backend batch --submit-only --wait-for-capacity 600`; one attempt per "
      "`run.sh submit`, each waiting up to 600 s for capacity), counted from `klt/<group>.submit.txt`: "
      + "; ".join(submit_summaries(record_dir)) + ".")
    w("")
    if not complete:
        missing = missing_units(record_dir, __import__("clamp_bench").plan(), by_id)
        (record_dir / "missing.json").write_text(json.dumps(missing, indent=1) + "\n")
        w("Every missing or unusable unit is named, with its backend error, in `missing.json`.")
        w("")
    w("| Bench | Units | Every check met | Over a proposed limit |")
    w("|---|---|---|---|")
    for name, title, _ in BENCHES:
        if name == "mc":
            n_mc = sum(1 for r in results if r["kind"].startswith("mc"))
            n_pass = sum(1 for r in results if r["kind"].startswith("mc") and r["pass"])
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
      f"deck's sha256 is in `manifest.json`, and one deck per kind is under `decks/`.")
    differ = [r["id"] for r in results if "deck_sha256_mismatch" in (r.get("diagnostics") or [])]
    digested = sum(1 for r in results if r.get("deck_sha256") is not None)
    w(f"- **Decks as run**: the fleet worker's per-unit deck digest equals `manifest.json` for "
      f"{digested - len(differ)} unit(s); {len(results) - digested} carry no digest; {len(differ)} differ"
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
    w("- **Fleet jobs**: " + ("; ".join(
        f"`{j['job_id']}` (" + ", ".join(x for x in (
            j.get("instance_type"), j.get("lifecycle"), j.get("state"),
            f"{j['elapsed_s']} s" if j.get("elapsed_s") is not None else None,
            f"runner klt {j['runner_klt_version']}" if j.get("runner_klt_version") else None) if x) + ")"
        for j in jobs) if jobs else "none"))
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
    w("```")
    w("")
    stretch_ramp = "in-ramp |discharge-channel current| 0-100 us"
    for name, title, points in BENCHES[:4]:
        kinds = (name,) if name != "tb3" else ("tb3",)
        lines, rows = check_table(results, kinds)
        w(f"## {title}")
        w("")
        w(points)
        w("")
        w(f"{healthy[name]['pass']} of {healthy[name]['n']} healthy units meet every check.")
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
            tripped = [(r, next((c for c in r.get("checks", []) if c["check"] == stretch_ramp), None))
                       for r in results if r["kind"] == "tb4_stretch"]
            tripped = [(r, c) for r, c in tripped if c is not None and not c["pass"]]
            if tripped:
                worst_ramp, check = max(tripped, key=lambda rc: rc[1]["value"])
                w(f"The discharge channel carries more than the 100 us limit of {eng(check['limit'], 'A')} "
                  f"during the ramp in {len(tripped)} of {stretch['n']} points, up to {eng(check['value'], 'A')} "
                  f"at `{worst_ramp['id']}`: the faster ramp false-triggers the clamp there.")
                w("")
            lines, _ = check_table(results, ("tb4_stretch",))
            w("\n".join(lines[:2]))
            for line in lines[2:]:
                if "in-ramp" in line or "late |supply" in line or "late " in line:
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
                  f"{replay_cell(b['replay'])} |")
        w("")
        w("| corner | NC.5 plain, every seed identical | mm witnesses all vary | replays identical | point |")
        w("|---|---|---|---|---|")
        for res, block in mc.items():
            c = block["control"]
            planned_draws = block["mm"]["n_planned"]
            invariant = (c["plain_all_seeds_identical"] if c["plain_n_ok"] == planned_draws
                         else f"no result ({c['plain_n_ok']} of {planned_draws} draws)")
            varies = c["mm_all_witnesses_vary"] if block["mm"]["n_ok"] else "no result (0 draws)"
            w(f"| res_{res} | {invariant} | {varies} | {replay_cell(block['mm']['replay'])} | "
              f"{'met' if block['pass'] else 'NOT met'} |")
        w("")
        digest_lines = [f"- res_{res} {name}: {eng(d['mean'], 'A')} / {eng(d['sigma'], 'A')} / "
                        f"{eng(d['min'], 'A')} / {eng(d['max'], 'A')}"
                        for res, block in mc.items() for name, d in block["mm"]["witness"].items() if d]
        if digest_lines:
            w("Witness digests (mean / sigma / min / max over the draws that met the limit):")
            w("")
            w("\n".join(digest_lines))
            w("")
        n_rep = len(__import__("clamp_bench").REPLAY_DRAWS)
        replays = [r for r in results if r["kind"] == "mcr_mm" and "values" in r]
        for res in mc:
            reps = sorted((r for r in replays if r["point"]["res"] == res), key=lambda r: r["point"]["draw"])
            if not reps:
                continue
            text = (f"- res_{res}: {len(reps)} of {n_rep} planned replays came back, draws "
                    f"{', '.join(str(r['point']['draw']) for r in reps)}, with driver-NMOS witnesses "
                    f"{', '.join(eng(r['values']['w_ndrv_a'], 'A') for r in reps)}")
            distinct = []
            for r in reps:
                if all(r["values"]["w_ndrv_a"] != o["values"]["w_ndrv_a"] for o in distinct):
                    distinct.append(r)
            text += (f"; MC.7's two planned seeds with distinct values are draws "
                     f"{' and '.join(str(r['point']['draw']) for r in distinct[:2])}."
                     if len(distinct) >= 2 else
                     "; two replays with distinct values did not come back, so MC.7's seeds cannot be named.")
            w(text)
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
                healthy = (f"{eng(paired['value'], unit)}, "
                           f"{'met' if pair['pass'] else 'met, but the healthy run is over another proposed limit'}")
            outcome = "fault detected" if not named["pass"] else "fault NOT detected"
            if paired is None:
                outcome += " (no healthy pair result, so it is not accepted as evidence)"
            if pair is not None and not pair["pass"]:
                outcome += " (the healthy pair is over another proposed limit, so it is not accepted as evidence)"
            w(f"| {kind} `{r['id']}` | {fault} | {cell(name)} | {eng(named['value'], unit)} against "
              f"{eng(named['limit'], unit)} | {healthy} | {outcome} |")
        elif kind == "nc2_unpowered":
            v = r.get("values", {})
            h = next((x for x in results if x["kind"] == "tb1long"), None)
            gate = v.get("gate_at_6us_v")
            healthy_gate = (h or {}).get("values", {}).get("gate_at_6us_v")
            outcome = ("INVALID" if gate is None or healthy_gate is None
                       else "the timer does not set the hold time")
            w(f"| {kind} `{r['id']}` | {faults[kind]} | none: the gate at 6 us | {eng(gate, 'V')} | "
              f"{eng(healthy_gate, 'V')} in the healthy run | {outcome} |")
    nc5_absent = [u.id for u in units if u.kind in ("mc_plain", "mcr_plain") and u.id not in by_id]
    if nc5_absent:
        w(f"| NC.5 | mismatch sections replaced by plain | every seed identical | no result for "
          f"{len(nc5_absent)} planned unit(s) | - | INVALID |")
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
    for r in tb3_bad:
        for c in r["checks"]:
            if not c["pass"] and c["check"].endswith(" p") and "ESD.6" in c["check"]:
                tb3_post.setdefault(c["check"], []).append(c["value"])
    if tb3_post:
        runs = len([r for r in results if r["kind"] == "tb3" and "checks" in r])
        w(f"- **TB.3, ESD.6 after the pulse window**: "
          + "; ".join(f"{name.replace('|', chr(92) + '|')} up to {eng(max(values), 'V')}"
                      for name, values in tb3_post.items())
          + f", against 3.3 V, in {sum(1 for r in tb3_bad if any(not c['pass'] and c['check'].endswith(' p') for c in r['checks']))}"
          f" of {runs} runs. The window ends at 110 ns while the rail is still at its pulse peak and the "
          f"timer node, charged through the timer resistor during the pulse, sits above standby for a few "
          f"RC (about 1 us) afterwards; the driver's NMOS gate is that node. Proposed correction: let the "
          f"ESD.6 pulse allowance cover the trigger network's recovery, a few RC after the pulse, or give "
          f"the timer node a post-window limit of its own.")
    tb4_bad = [r for r in results if r["kind"] == "tb4" and "checks" in r and not r["pass"]]
    tb4_all = [r for r in results if r["kind"] == "tb4" and "checks" in r]

    def follows_rail(c: dict) -> bool:
        """An ESD.6 failure within RAIL_FOLLOW_V of the rail the ramp holds."""
        return "ESD.6" in c["check"] and max(abs(c["value"]), 1e-12) >= HIGH_RAIL_V - RAIL_FOLLOW_V

    rail_follow, other = {}, {}
    for r in tb4_bad:
        for c in r["checks"]:
            if c["pass"]:
                continue
            name = c["check"].replace("|", chr(92) + "|")
            target = rail_follow if follows_rail(c) else other
            target.setdefault(name, []).append(c["value"])
    if rail_follow:
        w(f"- **TB.4, ESD.6 on a differential that follows the rail**: "
          + "; ".join(f"{name} up to {eng(max(values), 'V')}" for name, values in rail_follow.items())
          + f", against 3.3 V, in {sum(1 for r in tb4_bad if any(follows_rail(c) for c in r['checks'] if not c['pass']))}"
          f" of {len(tb4_all)} runs. The ramp holds the rail at the {HIGH_RAIL_V} V stimulus of SUP.2, so "
          f"every gate differential taken across the rail exceeds 3.30 V by up to 0.33 V: the discharge NMOS "
          f"gate-to-drain, the driver PMOS gate-to-drain and the driver NMOS gate-to-source. During the ramp "
          f"the trigger node, which charges through its RC, sits just under the rail, so the differentials "
          f"taken there peak a little below it. No rail clamp avoids it without a cascode in the discharge "
          f"path. Proposed correction: exempt from ESD.6 a differential that equals the terminal voltage of "
          f"the device's own supply rail, or cap the SUP.2 high rail at 3.30 V for the ramp.")
    for name, values in other.items():
        w(f"- **TB.4 {name}**: {eng(max(values), chr(65) if 'current' in name else chr(86))}.")
    if findings:
        w("\n".join(findings))
    if out[-1] != "":
        w("")
    nc2 = [r for r in results if r["kind"] == "nc2" and "checks" in r]
    if nc2:
        n_detected = sum(1 for r in nc2
                         if not next(c for c in r["checks"] if c["check"] == HEALTHY_CHECK)["pass"])
        rec = [next(c for c in r["checks"] if c["check"] == HEALTHY_CHECK)["value"] for r in nc2]
        healthy_rec = [value_of(results, r["id"].replace("nc2_", "tb3_", 1), "recovery_leakage_a") for r in nc2]
        healthy_rec = [h for h in healthy_rec if h is not None]
        w(f"- **NC.2, clamp hold-on, as the plan defines it** (trigger resistor x 100; TB.3, largest "
          f"|supply current| 5-6 us; the recovery-leakage check must fail): the check fails, the fault is "
          f"detected, in {n_detected} of the {len(nc2)} faulted runs that came back with the check "
          f"({planned['nc2']} planned). The 5-6 us supply current is at most {eng(max(rec), 'A')} in the "
          f"faulted runs, "
          f"against {eng(max(healthy_rec), 'A') if healthy_rec else 'n/a'} in the healthy pairs that came "
          f"back. The first record, `20261224T154500Z`, held one NC.2 run (`nc2_tt_25C_typ_typ`) and TB.3 "
          f"did not detect the fault there.")
        if n_detected < len(nc2):
            w("  Where it is not detected: on a powered rail the clamp releases when the rail returns to "
              "its standby voltage, whatever the timer; the driver's NMOS gate is the timer node, which "
              "sits at that voltage. Proposed correction: seed the hold-on as a release failure, not a "
              "timer failure.")
        gate = value_of(results, "tb1long_nc2_tt_25C_typ_typ", "gate_at_6us_v")
        healthy_gate = value_of(results, "tb1long_tt_25C_typ_typ", "gate_at_6us_v")
        if gate is not None and healthy_gate is not None:
            w(f"  In the unpowered fixture the fault does not hold the clamp on either (tb1long_nc2: gate "
              f"{eng(gate, 'V')} at 6 us, healthy {eng(healthy_gate, 'V')}).")
        opened = value_of(results, "nc2open_tt_25C_typ_typ", "recovery_leakage_a")
        if opened is not None:
            w(f"  With the driver pulldown open (nc2open) the 5-6 us current is {eng(opened, 'A')}.")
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
      "CDM pass level, or latch-up immunity under a JESD78 test (ESD.10, LU.4). The benches show that "
      "the clamp turns on, that the current takes the intended path, that the node voltages stay "
      "inside the ceilings for one pulse, and that the clamp lets go afterwards.")
    w("- The discharge NMOS carries 1.3 A in saturation at about 3 V for 110 ns. The model has no "
      "transient safe-operating area; ESD.5 and the pulse allowance of ESD.6 are provisional budgets.")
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
    seeding = ("In this record every planned replay is bit-identical and the plain controls do not move."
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
    w("- `decks/`: one deck per kind and the DUT file as run.")
    if jobs:
        w("- `traces/`: the returned resampled trace of one representative unit per kind "
          "(columns: time, then each vector's real and imaginary part).")
    w("")
    (record_dir / "record.md").write_text("\n".join(out) + "\n")
    print(f"wrote {record_dir / 'record.md'} ({len(out)} lines)")


if __name__ == "__main__":
    import sys
    write_record(Path(sys.argv[1]))
