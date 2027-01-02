"""Values and helpers shared by the GPIO cell benches (sim/gpio-dc, sim/gpio-tran).

Imported by path, so each bench grades against one copy of each spec row. Every
constant names the `spec/io-ring.md` row it comes from; the values there are the
**proposed** limits at the revision each record names. A missed limit is recorded
as a failure with a proposed correction; nothing here is changed to make a
result pass.

The benches are `klt sim` requests. The model libraries, the OSDI list and the
release pin come from `sim/pdk.json` and `sim/toolchain.json`, so every record
names the same pin facts.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import json
import math
import os
import re
import subprocess
from pathlib import Path

SIM_DIR = Path(__file__).resolve().parent
REPO = SIM_DIR.parent
DESIGN = REPO / "design" / "io_gpio.spice"
SPEC = REPO / "spec" / "io-ring.md"
#: the `io_gpio` pins, in the order every bench connects the cell.
GPIO_PINS = ["pad", "din", "dout", "oe", "pd", "drv", "vdd", "vss", "vddio", "vssio"]

# --- PVT (spec/io-ring.md PVT.1-PVT.3, PVT.6) -------------------------------------------
PROCESS = ("tt", "ff", "ss", "fs", "sf")
TEMPERATURES_C = (-40.0, 25.0, 125.0)
#: supply code -> (VDD, VDDIO). Paired codes first, then the two cross codes of §7.
SUPPLIES = {
    "ll": (1.08, 2.97), "nn": (1.20, 3.30), "hh": (1.32, 3.63),
    "hl": (1.08, 3.63), "lh": (1.32, 2.97),
}
PAIRED = ("ll", "nn", "hh")
CROSS = ("hl", "lh")
RESISTOR_SECTIONS = {"typ": "res_typ", "bcs": "res_bcs", "wcs": "res_wcs"}

#: Voltage-source names a bench declares for its rails (`corners.supply_v` keys).
RAILS = ("vvdd", "vvddio")


def corner_name(process: str, temperature_c: float, code: str) -> str:
    """PVT.6: `<process>_<temperature>C_<code>`, the minus sign spelled `m`."""
    t = f"{temperature_c:g}".replace("-", "m")
    return f"{process}_{t}C_{code}"


def parse_corner_name(name: str) -> tuple[str, float, str]:
    process, temp, code = name.split("_")
    return process, float(temp.rstrip("C").replace("m", "-")), code


def model_libs() -> dict:
    return json.loads((SIM_DIR / "pdk.json").read_text(encoding="utf-8"))


def sections(process: str, resistor: str = "typ", lib: str = "libs.tech/ngspice/models/") -> list[dict]:
    """One process bundle: the same-named `mos_<p>` section of both MOS files,
    the resistor corner (PVT.4), the typical capacitor and the typical diodes
    (PVT.5: diodes have no corner section)."""
    cfg = model_libs()
    files = {k: Path(v).name for k, v in cfg["model_libs"].items()}
    out = [
        {"lib": f"{lib}{files['mos_lv']}", "section": f"mos_{process}"},
        {"lib": f"{lib}{files['mos_hv']}", "section": f"mos_{process}"},
        {"lib": f"{lib}{files['res']}", "section": RESISTOR_SECTIONS[resistor]},
        {"lib": f"{lib}{files['cap']}", "section": "cap_typ"},
        {"lib": f"{lib}cornerDIO.lib", "section": "dio_tt"},
    ]
    return out


def process_axis(resistors=("typ",)) -> list[dict]:
    axis = []
    for resistor in resistors:
        for process in PROCESS:
            name = process if resistor == "typ" and len(resistors) == 1 else f"{process}_{resistor}"
            axis.append({"name": name, "sections": sections(process, resistor)})
    return axis


def osdi_preload() -> list[dict]:
    """`options.osdi_preload` for a request: the PDK-relative OSDI files named in
    `sim/pdk.json`, which the deck loads ahead of the models."""
    cfg = model_libs()
    return [{"pdk_relative": p} for p in cfg["osdi"]]


def request(netlist: str, corners: dict, measurements: list, **extra) -> dict:
    """The `klt sim` envelope every GPIO bench uses: the pinned PDK's sections and
    OSDI files, staged with the job so the fleet runs the pinned models."""
    req = {
        "netlist": netlist,
        "engine": "ngspice",
        "models": {"pdk": "ihp-sg13g2",
                   "lib": "libs.tech/ngspice/models/cornerMOSlv.lib"},
        "corners": corners,
        "measurements": measurements,
        "options": {
            "osdi_preload": osdi_preload(),
            "stage_model_inputs": True,
            "timeout_s": 300,
        },
    }
    req.update(extra)
    return req


# --- Request generators (sim/gpio-dc, sim/gpio-tran) --------------------------------------
def write_requests(requests: dict[str, tuple], out: Path, names, *, probe: str | None = None) -> list[str]:
    """Write each named request of a bench's table as `<name>.spice` and
    `<name>.json` in `out`, and return the names written. `requests` maps a name
    to (builder, *args); the request named by `probe` is cut to one point."""
    out.mkdir(parents=True, exist_ok=True)
    include = os.path.relpath(DESIGN.resolve(), out.resolve())
    written = []
    for name in names:
        builder, *args = requests[name]
        req, body = builder(*args, include, name == probe)
        (out / f"{name}.spice").write_text(body, encoding="utf-8")
        (out / f"{name}.json").write_text(json.dumps(req, indent=1) + "\n", encoding="utf-8")
        written.append(name)
    return written


def generator_main(requests: dict[str, tuple], doc: str) -> int:
    """The command line of a bench's generator, `<outdir> [--probe NAME]`: write
    every request of the table, or only the probe, and print the names written,
    one per line (`sim/batch_launch.sh` reads them). `doc` is the `--help` text."""
    ap = argparse.ArgumentParser(description=doc, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("outdir")
    ap.add_argument("--probe", choices=sorted(requests), help="write only this request, at one point")
    args = ap.parse_args()
    names = [args.probe] if args.probe else sorted(requests)
    print("\n".join(write_requests(requests, Path(args.outdir), names, probe=args.probe)))
    return 0


# --- Proposed limits (spec/io-ring.md §4) ------------------------------------------------
VOL_MAX_V = 0.4                 # GE.1
VOH_MIN_FRAC = 0.8              # GE.2
VIH_MAX_V = 2.0                 # GE.3
VIL_MIN_V = 0.8                 # GE.3
HYST_MIN_V = 0.2                # GE.4
IOL_A = (4e-3, 8e-3)            # GE.1 / GE.2 load currents (weak, strong)
LEAK_LIMITS = {"tt_25C_nn": 100e-9, "ff_125C_hh": 1e-6}   # GE.6, per point
RPULL_MIN_OHM, RPULL_MAX_OHM = 20e3, 60e3                   # GE.7
GE9_LOW_FRAC, GE9_HIGH_FRAC, GE9_CURRENT_A = 0.1, 0.9, 1e-3  # GE.9
# Device ceilings, §2 and §6
HV_GATE_MAX_V = 3.30            # ESD.6, normal operation
HV_DRAIN_MAX_V = 5.3            # ESD.7
LV_GATE_MAX_V = 1.65            # ESD.8
TOGGLE_HZ = 50e6                # GE.5
TOGGLE_LOAD_F = 20e-12


def design_sha256() -> str:
    return hashlib.sha256(DESIGN.read_bytes()).hexdigest()


# --- Design netlist: subcircuits, devices and their terminals ---------------------------
def _logical_lines(text: str):
    """Non-blank, non-comment cards with `+` continuations joined (ngspice's own
    preprocessing order: a comment line never interrupts a continuation)."""
    out: list[str] = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("*"):
            continue
        for mark in (";", "$"):
            stripped = stripped.split(mark, 1)[0].strip()
        if not stripped:
            continue
        if stripped.startswith("+") and out:
            out[-1] += " " + stripped[1:].strip()
        else:
            out.append(stripped)
    return out


_PDK_SUBCKTS = {"sg13_lv_nmos", "sg13_lv_pmos", "sg13_hv_nmos", "sg13_hv_pmos",
                "dantenna", "dpantenna", "rppd"}
PINS = {"sg13_lv_nmos": ("d", "g", "s", "b"), "sg13_lv_pmos": ("d", "g", "s", "b"),
        "sg13_hv_nmos": ("d", "g", "s", "b"), "sg13_hv_pmos": ("d", "g", "s", "b"),
        "dantenna": ("anode", "cathode"), "dpantenna": ("anode", "cathode"),
        "rppd": ("p", "n", "bulk")}


class Subckt:
    def __init__(self, name: str, ports: list[str], defaults: dict[str, str] | None = None):
        self.name = name
        self.ports = ports
        self.defaults = defaults or {}
        self.lines: list[list[str]] = []


def parse_netlist(text: str) -> dict[str, Subckt]:
    """Every `.subckt` in a SPICE file: its ports and its instance lines (tokens)."""
    subckts: dict[str, Subckt] = {}
    current = None
    for line in _logical_lines(text):
        low = line.lower()
        if low.startswith(".subckt"):
            tokens = line.split()
            name = tokens[1].lower()
            ports = [t.lower() for t in tokens[2:] if "=" not in t]
            current = Subckt(name, ports, defaults=_assignments(tokens[2:]))
            subckts[name] = current
        elif low.startswith(".ends"):
            current = None
        elif current is not None and not low.startswith("."):
            current.lines.append(line.split())
    return subckts


def _assignments(tokens) -> dict[str, str]:
    return {k.lower(): v for k, v in (t.split("=", 1) for t in tokens if "=" in t)}


def _resolve_param(value: str, env: dict[str, str]) -> str:
    """A literal, or the `{name}` reference to a parameter of the enclosing scope.
    Expressions are not evaluated."""
    if value.startswith("{") and value.endswith("}"):
        return env[value[1:-1].lower()]
    return value


def _resolve_node(node: str, scope: dict[str, str], path: str) -> str:
    """The name ngspice gives a subcircuit-local node: a port is its parent's net,
    an internal node is `<instance path>.<node>`."""
    return scope.get(node, f"{path}{node}")


def devices(subckts: dict[str, Subckt], top: str, instance: str, connections: list[str]):
    """Flatten one instance of subckt ``top`` named ``instance`` (bench names) into
    its devices. Yields dicts with the lower-case hierarchical ``instance`` name
    ngspice expands to, the PDK ``model``, ``params`` and terminal ``nodes`` keyed
    by the PDK pin names in ``PINS``."""
    def walk(sub: str, path: str, scope: dict[str, str], env: dict[str, str]):
        for tokens in subckts[sub].lines:
            kind, name = tokens[0][0].lower(), tokens[0].lower()   # ngspice keeps the type letter
            args = tokens[1:]
            plain = [a.lower() for a in args if "=" not in a]
            if kind != "x" or not plain:
                continue
            model = plain[-1]
            ports = plain[:-1]
            params = {k: _resolve_param(v, env) for k, v in _assignments(args).items()}
            if model in _PDK_SUBCKTS:
                yield {"instance": f"{path}{name}", "model": model, "params": params,
                       "nodes": {pin: _resolve_node(n, scope, path)
                                 for pin, n in zip(PINS[model], ports)}}
            else:
                child_scope = {p: _resolve_node(n, scope, path)
                               for p, n in zip(subckts[model].ports, ports)}
                yield from walk(model, f"{path}{name}.", child_scope,
                                {**subckts[model].defaults, **params})

    scope = {p: n.lower() for p, n in zip(subckts[top].ports, connections)}
    yield from walk(top, f"{instance.lower()}.", scope, subckts[top].defaults)


def design_devices(connections: list[str], instance: str = "XDUT") -> list[dict]:
    """The devices of one `io_gpio` instance as the benches connect it."""
    return list(devices(parse_netlist(DESIGN.read_text(encoding="utf-8")), "io_gpio",
                        instance, connections))


def subckt_default(subckt: str, param: str) -> str:
    """The default the design netlist gives a subcircuit parameter (`20u`)."""
    return parse_netlist(DESIGN.read_text(encoding="utf-8"))[subckt].defaults[param]


def scaled_width(value: str, factor: float) -> str:
    """A width in µm (`20u`, `0.7u`) scaled by `factor`, spelled `<number>u`."""
    return f"{float(value.rstrip('u')) * factor:g}u"


# --- Reports and records ----------------------------------------------------------------
def load_report(path: Path) -> dict:
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def finite(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def sha256_of(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def fmt(value, digits=6) -> str:
    """Compact fixed/scientific text for a measurement."""
    if not finite(value):
        return "—"
    a = abs(value)
    if a != 0 and (a < 1e-3 or a >= 1e5):
        return f"{value:.{digits}g}"
    return f"{value:.{digits}g}"


def table(header: list[str], rows: list[list]) -> str:
    """A GFM table. A literal `|` in a cell (`|VDS|`) is escaped so it cannot
    split the cell; one the caller already escaped is left alone."""
    def line(cells):
        return "| " + " | ".join(re.sub(r"(?<!\\)\|", r"\\|", str(c)) for c in cells) + " |"

    return "\n".join([line(header), "|" + "---|" * len(header), *map(line, rows)])


# --- Grading, shared by the benches --------------------------------------------------------
RAN = ("pass", "fail")   # a point whose own klt limit failed still ran


class Point:
    """One PVT.6 point of one request: its corner record and its measurements."""

    def __init__(self, name, corner):
        self.name = name
        self.corner = corner
        self.status = corner.get("status")
        self.v = {}
        for m in corner.get("measurements", []):
            self.v[m["name"]] = m.get("value")
        self.crossings = {m["name"]: m.get("crossings") for m in corner.get("measurements", [])
                          if m.get("crossings") is not None}

    def get(self, key):
        return self.v.get(key)


def worst(points, key, mode):
    """The binding point of `key`: the largest (mode 'max') or smallest value.

    Only a point that ran can bind: what an aborted run left behind was read
    from a partial waveform."""
    rows = [(p, p.get(key)) for p in points if p.status in RAN and finite(p.get(key))]
    if not rows:
        return None, None
    p, v = (max if mode == "max" else min)(rows, key=lambda r: r[1])
    return p, v


def margin(mode, value, limit):
    return limit - value if mode == "max" else value - limit


def row(label, points, key, mode, limit):
    p, v = worst(points, key, mode)
    if v is None:
        return [label, "—", f"{limit:.4g}", "—", "—", "not run"]
    m = margin(mode, v, limit)
    return [label, f"{v:.4g}", f"{limit:.4g}", f"{m:.4g}",
            f"`{p.name}`", "pass" if m >= 0 else "FAIL"]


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
    path = Path(klt_out) / "set-report.json"
    try:
        requests = json.loads(path.read_text(encoding="utf-8")).get("requests", [])
    except (OSError, ValueError):
        return []
    return [Path(r["request"]).stem for r in requests
            if (r.get("error") or {}).get("code") == "not_launched"]


def missing_fleet_line(klt_out: Path, missing: list[str]) -> str | None:
    """The record line for missing fleet reports, in the collector's request order."""
    if not missing:
        return None

    stderr = klt_out / "klt-sim.stderr"
    if set(missing).issubset(not_launched(klt_out)):
        why = ("The batch fleet accepted the jobs but launched none of these within the capacity wait (`not_launched`; "
               "see `klt/set-report.json`), and the host rules forbid running the grid on the launching host.")
    elif stderr.is_file() and "batch_no_capacity" in stderr.read_text(encoding="utf-8", errors="replace"):
        why = ("The batch fleet refused the launch (`batch_no_capacity`; see `klt/klt-sim.stderr`) and the host rules "
               "forbid running the grid on the launching host.")
    else:
        why = "No fleet launch is recorded in this bundle, and the host rules forbid running the grid on the launching host."
    names = ", ".join(f"`{name}`" for name in missing)
    return f"- No report for: {names}. {why}"


def report_path(klt_out, name: str) -> Path | None:
    """Where a request's report is, the gzip form first; None when there is none."""
    for candidate in (Path(klt_out) / name / "report.json.gz", Path(klt_out) / name / "report.json"):
        if candidate.is_file():
            return candidate
    return None


def stale_design(report: dict) -> bool:
    """True unless the report's `netlist_closure` carries the sha256 of this
    `design/io_gpio.spice`: a report that ran another netlist, or whose closure
    does not name the design at all, cannot vouch for the netlist it ran."""
    closure = report.get("environment", {}).get("netlist_closure") or []
    return not any(e.get("sha256") == design_sha256() for e in closure)


def load_reports(klt_out, names: list[str]) -> tuple[dict[str, dict], list[str], list[str]]:
    """The report intake of both GPIO benches' collectors, in the order of
    `names`: (reports by request name, requests with no report, requests that
    did not run this design netlist). The provenance is read from the first
    report, and the gzip form of a report is read before the plain one."""
    reports, missing, stale = {}, [], []
    for name in names:
        path = report_path(klt_out, name)
        report = load_report(path) if path else None
        if report is None:
            missing.append(name)
        elif stale_design(report):
            stale.append(name)
        else:
            reports[name] = report
    return reports, missing, stale


def short_reports(reports: dict[str, dict], record_dir) -> list[str]:
    """The requests, in the order of `reports`, whose report ran fewer points
    than their request file in `record_dir` asks for. A corner ran whether its
    own klt limit passed or failed; a request with no request file there is not
    compared. A short report stays in `reports`: its points are graded, and the
    record names it so they cannot stand for the whole."""
    short = []
    for name, report in reports.items():
        request = Path(record_dir) / f"{name}.json"
        ran = sum(c.get("status") in RAN for c in report.get("corners", []))
        if request.is_file() and ran < expected_points(json.loads(request.read_text(encoding="utf-8"))):
            short.append(name)
    return short


def pvt_name(corner: dict) -> str | None:
    """PVT.6 name of a corner whose rails are one of the coded supply pairs
    (`vvdd`, `vvddio`); None otherwise."""
    supply = corner.get("supply_v") or {}
    code = next((c for c, v in SUPPLIES.items()
                 if abs(v[0] - supply.get("vvdd", 0)) < 1e-9 and abs(v[1] - supply.get("vvddio", 0)) < 1e-9), None)
    if code is None:
        return None
    return corner_name(corner["process"], corner["temperature_c"], code)


# --- Device stress (ESD.6, ESD.7, ESD.8) ----------------------------------------------------
#: the differentials of a MOS device that the ESD rows bound.
DIFFERENTIALS = (("vgs", "g", "s"), ("vgd", "g", "d"), ("vds", "d", "s"))


def mos_devices() -> list[dict]:
    """The `sg13_` MOS devices of one `io_gpio` instance connected as the benches
    connect it, each with its four terminal nodes."""
    return [d for d in design_devices(GPIO_PINS) if d["model"].startswith("sg13_")]


def limits_of(model: str) -> tuple[float, float | None]:
    """(gate bound, drain bound) of a MOS model: ESD.6 and ESD.7 for `sg13_hv`,
    ESD.8 and none for `sg13_lv`."""
    if model.startswith("sg13_hv"):
        return HV_GATE_MAX_V, HV_DRAIN_MAX_V
    return LV_GATE_MAX_V, None


def stress_table(stress):
    """One row per device; the verdict is the last cell. `stress` maps
    (model, instance) to {differential: (value, where), "read": n, "unread": n}."""
    rows = []
    for (model, inst), s in sorted(stress.items(), key=lambda kv: kv[0][1]):
        if not s["read"]:
            rows.append([f"`{inst}`", model, "—", "—", "—", "—", "—", "—", "not run"])
            continue
        gmax, dmax = limits_of(model)
        gates, gate_at = max(s["vgs"], s["vgd"], key=lambda r: r[0])
        ok = gates <= gmax and (dmax is None or s["vds"][0] <= dmax)
        verdict = "FAIL" if not ok else "incomplete" if s["unread"] else "pass"
        rows.append([f"`{inst}`", model, f"{s['vgs'][0]:.4f}", f"{s['vgd'][0]:.4f}", f"{s['vds'][0]:.4f}",
                     f"{gmax:g} ({'ESD.6' if model.startswith('sg13_hv') else 'ESD.8'})"
                     + (f", {dmax:g} (ESD.7)" if dmax else ", no VDS limit"),
                     f"{gmax - gates:+.4f} V gate" + (f", {dmax - s['vds'][0]:+.4f} V drain" if dmax else ""),
                     gate_at, verdict])
    return rows


def stress_findings(stress):
    """Prose for each ESD row that a measured value exceeds; nothing otherwise."""
    checks = (("ESD.6", "sg13_hv", ("vgs", "vgd"), HV_GATE_MAX_V, "gate differential"),
              ("ESD.7", "sg13_hv", ("vds",), HV_DRAIN_MAX_V, "drain-source voltage"),
              ("ESD.8", "sg13_lv", ("vgs", "vgd"), LV_GATE_MAX_V, "gate differential"))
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


STRESS_HEADER = ["Device", "Model", "max \\|VGS\\| (V)", "max \\|VGD\\| (V)", "max \\|VDS\\| (V)",
                 "Limit (V)", "Margin", "Where", "Verdict"]


# --- Record header --------------------------------------------------------------------------
def tool_output(cmd: list, cwd=None) -> str | None:
    """Stripped stdout of a provenance probe; None if the tool is absent or fails."""
    try:
        out = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    except OSError:
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def json_dumps(obj) -> str:
    return json.dumps(obj, sort_keys=True) if obj else "not recorded"


def provenance(reports: dict[str, dict]) -> dict:
    """What every record names: the spec revision, the repo commit, klt, the
    engine, the PDK and the pin, read from the first report when there is one."""
    env = next(iter(reports.values())).get("environment", {}) if reports else {}
    prov = next(iter(reports.values())).get("provenance", {}) if reports else {}
    pdk = prov.get("pdk") or env.get("pdk") or {}
    try:
        pin = json.loads((SIM_DIR / "toolchain.json").read_text(encoding="utf-8"))["pdk_version"]
    except (OSError, ValueError, KeyError):
        pin = "not recorded"
    return {
        "spec_rev": tool_output(["git", "log", "-1", "--format=%h", "--", "spec/io-ring.md"], cwd=REPO) or "unknown",
        "commit": tool_output(["git", "rev-parse", "--short", "HEAD"], cwd=REPO) or "unknown",
        "klt": tool_output(["klt", "--version"]) or "not recorded",
        "engine": env.get("engine_version") or prov.get("engine_version") or "not recorded",
        "pdk": pdk,
        "klt_version": (prov.get("klt_version") or "not recorded"),
        "pin": pin,
        "osdi": ", ".join(Path(p).name for p in model_libs()["osdi"]),
    }


def header_lines(record_id: str, status: str, experiment: str, prov: dict) -> list[str]:
    """The first lines of a record, the same in every GPIO bench."""
    started = dt.datetime.strptime(record_id[:15], "%Y%m%d-%H%M%S").replace(tzinfo=dt.timezone.utc)
    return [f"# {record_id}", "",
            f"**Status**: {status} (exploratory: limits are proposed)", f"**Experiment**: {experiment}",
            f"**Started (UTC)**: {started.isoformat()}",
            f"**Spec revision**: `spec/io-ring.md` at `{prov['spec_rev']}` (limits proposed; DR-0001 partial "
            f"ratification for stimuli and methods)",
            f"**Design netlist**: `design/io_gpio.spice` sha256 `{design_sha256()}`",
            f"**Repo commit**: `{prov['commit']}`; klt `{prov['klt']}`; engine `{prov['engine']}`; "
            f"PDK `{json_dumps(prov['pdk'])}`", ""]


def environment_lines(prov: dict, backend: str) -> list[str]:
    return ["", "## Environment", "",
            f"- klt: `{prov['klt']}`; backend: {backend}",
            f"- ngspice: `{prov['engine']}`; PDK: `{json_dumps(prov['pdk'])}`",
            f"- pin: `sim/pdk.json` release `{prov['pin']}`; OSDI files `{prov['osdi']}`",
            f"- repo commit `{prov['commit']}`; design sha256 `{design_sha256()}`"]
