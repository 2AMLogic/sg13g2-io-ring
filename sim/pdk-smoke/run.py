#!/usr/bin/env python3
"""pdk-smoke through `klt sim`: the host check and the recorded smoke test.

    python3 sim/pdk-smoke/run.py check
    python3 sim/pdk-smoke/run.py record [--supersedes <id> --reason <why>]

`check` refuses a drifted host, then runs the comparison and its planted
faults; it writes nothing that is evidence. `record` does the same and, when
the host is accepted, writes `records/<id>.md` with `corners/<id>/`.

The two points (`tt`, `ff`) are two single-corner `klt sim` requests run with
`--backend local`: the point of this experiment is to test the host it runs on.

Exit status: 0 pass, 1 a check failed or the run could not be done, 3 the host
is drifted from `sim/pdk.json` / `sim/toolchain.json` (no record is written).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
REPO = SIM.parent
sys.path.insert(0, str(REPO / "layout"))
import toolchain_pin  # noqa: E402

BODY = HERE / "testbench" / "pdk-smoke.spice"
CORNERS = ("tt", "ff")
TEMPERATURE_C = 27
#: measurement -> (expression, the MOS family it witnesses; None: not limited)
MEASUREMENTS = {
    "id_lv_a": ("-@vdlv[i]", "mos_lv"),
    "id_hv_a": ("-@vdhv[i]", "mos_hv"),
    "i_rppd_a": ("-@vrppd[i]", None),
}
MOS_FAMILIES = ("mos_lv", "mos_hv")
#: One part in 1e5. A family left at its typical section gives exactly 0, and
#: the nearest real section difference is tens of percent.
MIN_SPREAD_PCT = 0.001
#: planted faults of the negative control: MOS families held at mos_tt in `ff`.
PLANTS = (("mos_lv",), ("mos_hv",), ("mos_lv", "mos_hv"))


class Drift(RuntimeError):
    """The host does not match the pins; nothing is recorded."""


class RunError(RuntimeError):
    """The run could not be completed or trusted."""


# --- pins ---------------------------------------------------------------------------

def _no_duplicate_keys(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate JSON object key {key!r}")
        out[key] = value
    return out


def read_json(path: Path) -> dict:
    """Strict read: a key declared twice would otherwise silently lose a value."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"),
                          object_pairs_hook=_no_duplicate_keys)
    except (OSError, ValueError) as exc:
        raise RunError(f"{path}: {exc}") from exc
    if not isinstance(data, dict):
        raise RunError(f"{path}: not a JSON object")
    return data


def load_pins(path: Path = SIM / "toolchain.json") -> dict:
    """`sim/toolchain.json`: all three pins present and well-formed, no others."""
    pins = {k: v for k, v in read_json(path).items() if not k.startswith("_")}
    expected = {"pdk_version", "ngspice_min_major", "python_min"}
    if set(pins) != expected:
        raise RunError(f"{path}: expected exactly the pins {sorted(expected)}, got {sorted(pins)}")
    release, floor, python = pins["pdk_version"], pins["ngspice_min_major"], pins["python_min"]
    if not isinstance(release, str) or not release.strip():
        raise RunError(f"{path}: pdk_version must be a nonblank string")
    if type(floor) is not int or floor < 1:
        raise RunError(f"{path}: ngspice_min_major must be a positive integer")
    if not isinstance(python, str) or not re.fullmatch(r"[0-9]+(\.[0-9]+)*", python):
        raise RunError(f"{path}: python_min must be a dotted version")
    return pins


# --- host check ---------------------------------------------------------------------

def check_engine(banner: str, floor: int) -> None:
    """`klt sim`'s `engine_version` pin is exact, so the floor is checked here."""
    match = re.search(r"(?:ngspice-)?(\d+)", banner or "")
    if not match or int(match.group(1)) < floor:
        found = match.group(1) if match else "unknown"
        raise Drift(f"ngspice: found {found}, sim/toolchain.json requires >= {floor}")


def probe_host(pins: dict) -> None:
    """Refuse a host below the floors before anything is simulated."""
    if sys.version_info[:len(pins["python_min"].split("."))] < tuple(
            int(x) for x in pins["python_min"].split(".")):
        raise Drift(f"python: {platform.python_version()} is older than {pins['python_min']}")
    binary = os.environ.get("KLT_NGSPICE_BINARY") or "ngspice"
    try:
        out = subprocess.run([binary, "--version"], capture_output=True, text=True)
    except OSError as exc:
        raise Drift(f"ngspice: {binary} could not run ({exc})") from exc
    found = re.search(r"ngspice-\d+", out.stdout)
    check_engine(found.group(0) if found else "", pins["ngspice_min_major"])
    try:
        toolchain_pin.ensure_capabilities("klt")
    except toolchain_pin.PinError as exc:
        raise Drift(str(exc)) from exc


# --- requests -----------------------------------------------------------------------

def sections(pdk: dict, corner: str, held: tuple = ()) -> list[dict]:
    """One corner's model sections: each MOS family's own `mos_<p>` (a family in
    `held` stays at `mos_tt`), and the typical resistor and capacitor."""
    libs = pdk["model_libs"]
    out = [{"lib": libs[family], "section": f"mos_{'tt' if family in held else corner}"}
           for family in MOS_FAMILIES]
    return out + [{"lib": libs["res"], "section": "res_typ"},
                  {"lib": libs["cap"], "section": "cap_typ"}]


def build_request(pdk: dict, pins: dict, corner: str, held: tuple = ()) -> dict:
    return {
        "netlist": "pdk-smoke.spice",
        "engine": "ngspice",
        # pdk_version: klt refuses another release before simulating.
        "models": {"pdk": pdk["default_variant"], "lib": pdk["model_libs"]["mos_lv"],
                   "pdk_version": pins["pdk_version"]},
        "corners": {"process": [{"name": corner, "sections": sections(pdk, corner, held)}],
                    "temperature_c": [TEMPERATURE_C]},
        "analysis": {"kind": "op", "args": ""},
        "options": {"osdi_preload": [{"pdk_relative": p} for p in pdk["osdi"]],
                    "keep_artifacts": True},
        "measurements": [{"name": n, "unit": "A", "expr": e}
                         for n, (e, _) in MEASUREMENTS.items()],
    }


# --- running ------------------------------------------------------------------------

def klt_sim(request: Path, *extra: str) -> dict:
    cmd = ["klt", "sim", str(request), "--backend", "local", "--format", "json", *extra]
    out = subprocess.run(cmd, capture_output=True, text=True)
    try:
        # a report is printed on stdout, an error envelope on stderr
        report = json.loads(out.stdout or out.stderr[out.stderr.find("{"):])
    except ValueError as exc:
        raise RunError(f"klt sim exit {out.returncode}, no JSON report: {out.stderr.strip()}") from exc
    error = report.get("error")
    if error:
        kind = Drift if error.get("code") in ("pdk_version_unmet", "engine_version_unmet") else RunError
        raise kind(f"klt sim {error.get('code')}: {error.get('message')}")
    return report


def simulate(out: Path, request: dict, pins: dict) -> dict:
    """Run one single-corner request in `out`; return its accepted report."""
    out.mkdir(parents=True)
    shutil.copyfile(BODY, out / BODY.name)
    path = out / "request.json"
    path.write_text(json.dumps(request, indent=2) + "\n", encoding="utf-8")
    plan = klt_sim(path, "--dry-run")
    if plan.get("warnings"):
        # klt ignores an unknown request key with a warning; here that is fatal.
        raise RunError(f"{path}: {'; '.join(map(str, plan['warnings']))}")
    report = klt_sim(path, "-o", str(out), "--report-out", str(out / "report.json"))
    check_engine(str(report.get("environment", {}).get("engine_version")),
                 pins["ngspice_min_major"])
    return report


def values(report: dict) -> dict[str, float]:
    """The measurements of a one-corner report that ran; anything else is an error."""
    corners = report.get("corners") or []
    if len(corners) != 1 or corners[0].get("status") != "pass":
        raise RunError(f"klt sim status {report.get('status')!r}: the corner did not run cleanly")
    got = {m["name"]: m.get("value") for m in corners[0]["measurements"]}
    for name in MEASUREMENTS:
        value = got.get(name)
        if not isinstance(value, (int, float)) or not math.isfinite(value) or value == 0:
            raise RunError(f"{name}: no usable value ({value!r})")
    return got


def spread_pct(a: float, b: float) -> float:
    return 100 * abs(a - b) / abs((a + b) / 2)


def unmoved(tt: dict, ff: dict) -> list[str]:
    """The drain currents that did not move between `tt` and `ff`. Each MOS
    family is judged on its own, so one switching cannot hide the other."""
    return [name for name, (_, family) in MEASUREMENTS.items()
            if family and spread_pct(tt[name], ff[name]) < MIN_SPREAD_PCT]


def run_all(out: Path, pdk: dict, pins: dict) -> dict:
    """The comparison, then each planted fault, which must fail naming exactly
    the families held."""
    reports = {c: simulate(out / c, build_request(pdk, pins, c), pins) for c in CORNERS}
    got = {c: values(r) for c, r in reports.items()}
    failed = unmoved(got["tt"], got["ff"])
    controls = []
    for held in PLANTS:
        name = "ff_held_" + "_".join(held)
        report = simulate(out / "controls" / name, build_request(pdk, pins, "ff", held), pins)
        named = unmoved(got["tt"], values(report))
        want = [n for n, (_, family) in MEASUREMENTS.items() if family in held]
        controls.append({"held": held, "named": named, "ok": named == want})
    return {"values": got, "reports": reports, "failed": failed, "controls": controls,
            "passed": not failed and all(c["ok"] for c in controls)}


def summary_lines(result: dict) -> list[str]:
    tt, ff = result["values"]["tt"], result["values"]["ff"]
    lines = [f"{n}: tt {tt[n]:.6e} A, ff {ff[n]:.6e} A, spread {spread_pct(tt[n], ff[n]):.4g} %"
             for n in MEASUREMENTS]
    lines += [f"FAIL: {n} did not move between mos_tt and mos_ff" for n in result["failed"]]
    for c in result["controls"]:
        lines.append(f"planted fault, {' and '.join(c['held'])} held at mos_tt: "
                     f"fails naming {', '.join(c['named']) or 'nothing'}"
                     f" ({'as required' if c['ok'] else 'NOT AS REQUIRED'})")
    return lines


# --- record -------------------------------------------------------------------------

def git(*args: str) -> str:
    out = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True)
    return out.stdout.strip() if out.returncode == 0 else "unknown"


def record_text(record_id: str, started: dt.datetime, result: dict, pins: dict, pdk: dict,
                commit: str, supersedes: str | None, reason: str | None) -> str:
    report = result["reports"]["tt"]
    env, prov = report["environment"], report["provenance"]
    banner = re.search(r"ngspice-\d+[^\n]*", env["engine_build"]["version_banner"]).group(0)
    bundle = f"corners/{record_id}"
    lines = [f"# {record_id}", "",
             f"**Status**: {'pass' if result['passed'] else 'fail'}",
             "**Experiment**: pdk-smoke",
             f"**Started (UTC)**: {started.isoformat()}"]
    if supersedes:
        lines += [f"**Supersedes**: `{supersedes}` (kept, not edited) -- {reason}"]
    lines += [
        "", "**Claim**: The SG13G2 corner sections are selected per device family. Between mos_tt "
        "and mos_ff, at fixed bias and 27 C, the drain current of the LV NMOS and that of the HV "
        "NMOS each change measurably, while the resistor and capacitor sections stay typical.",
        "", "## Matrix",
        f"- tt and ff, {TEMPERATURE_C} C, fixed bias: two points by design. This is not the PVT "
        "matrix, which belongs to the cell benches. `run.py` offers no corner selection.",
        "- Sections: " + "; ".join(
            f"{c} " + ", ".join(f"{s['section']} ({Path(s['lib']).name})" for s in sections(pdk, c))
            for c in CORNERS),
        "", "## Results",
        f"Floor on each drain current's tt/ff spread: {MIN_SPREAD_PCT} %. `i_rppd_a` is the "
        "control that the passive section did not move and is not limited.", ""]
    lines += [f"- {line}" for line in summary_lines(result)]
    lines += [
        "", "## Environment",
        f"- PDK: `{prov['pdk']['name']}`, release `{prov['pdk']['version']}` "
        f"(pinned `{pins['pdk_version']}`, enforced by `models.pdk_version`)",
        f"- ngspice: `{banner}`; major {env['engine_version']} "
        f"(floor {pins['ngspice_min_major']}); binary sha256 `{env['engine_build']['binary_sha256']}`",
        f"- klt: `{prov['klt_version']}`, commit `{prov['klt_git_commit']}`; backend `local`",
        "- OSDI files: " + ", ".join(f"`{o['name']}` sha256 `{o['sha256']}`"
                                     for o in env["osdi_preload"]),
        f"- Python {platform.python_version()} on {platform.platform()}",
        f"- Repo commit: `{commit}`",
        f"- Netlist body sha256 `{hashlib.sha256(BODY.read_bytes()).hexdigest()}`",
        "", "## Raw evidence",
        f"Relative to `sim/pdk-smoke/`: `{bundle}/<tt|ff>/` holds the request, the frozen "
        "netlist body, the `klt sim` report and, per corner, the composed deck and ngspice log. "
        f"The planted-fault runs are in `{bundle}/controls/`.", ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mode", choices=("check", "record"))
    ap.add_argument("--supersedes", help="record id this record supersedes")
    ap.add_argument("--reason", help="why it supersedes it")
    args = ap.parse_args(argv)
    if bool(args.supersedes) != bool(args.reason):
        ap.error("--supersedes and --reason go together")
    if args.supersedes and not (HERE / "records" / f"{args.supersedes}.md").is_file():
        ap.error(f"no record {args.supersedes}")
    try:
        pins, pdk = load_pins(), read_json(SIM / "pdk.json")
        probe_host(pins)
        started = dt.datetime.now(dt.timezone.utc)
        commit = git("rev-parse", "--short", "HEAD")
        record_id = f"{started:%Y%m%d-%H%M%S}-{commit}"
        work = HERE / "_build" / f"{record_id}-{uuid.uuid4().hex[:8]}"
        result = run_all(work, pdk, pins)
        for line in summary_lines(result):
            print(line)
        if args.mode == "record":
            if git("status", "--porcelain", "--", "sim/pdk-smoke", "sim/pdk.json",
                   "sim/toolchain.json", "layout"):
                raise RunError("uncommitted changes: commit first, so the record names what ran")
            bundle = HERE / "corners" / record_id
            record = HERE / "records" / f"{record_id}.md"
            if bundle.exists() or record.exists():
                raise RunError(f"{record_id} already exists; records are append-only")
            # Re-run in place, so each deck includes the netlist kept beside it.
            result = run_all(bundle, pdk, pins)
            record.write_text(record_text(record_id, started, result, pins, pdk, commit,
                                          args.supersedes, args.reason), encoding="utf-8")
            print(f"record: {record.relative_to(REPO)}")
    except Drift as exc:
        print(f"host drift, nothing recorded: {exc}", file=sys.stderr)
        return 3
    except RunError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print("PASS" if result["passed"] else "FAIL")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
