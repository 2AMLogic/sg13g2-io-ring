"""Values and helpers shared by the GPIO cell benches (sim/gpio-dc, sim/gpio-tran).

Imported by path, so each bench grades against one copy of each spec row. Every
constant names the `spec/io-ring.md` row it comes from; the values there are the
**proposed** limits at the revision each record names. A missed limit is recorded
as a failure with a proposed correction; nothing here is changed to make a
result pass.

The benches are `klt sim` requests: the in-repo runner starts one ngspice per
point on the launching host, which the dispatch hosts forbid for a grid, and
`klt sim` carries the paired rails, the 25 C point and the cross-supply codes
that the harness's single supply axis lacks (issue #29 is about which runner
stays; these benches do not decide it). The model libraries, the OSDI list and
the release pin still come from `sim/pdk.json` and `sim/toolchain.json`, so a
record names the same pin facts as a harness record.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
import re
from pathlib import Path

SIM_DIR = Path(__file__).resolve().parent
REPO = SIM_DIR.parent
DESIGN = REPO / "design" / "io_gpio.spice"
SPEC = REPO / "spec" / "io-ring.md"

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


def paired_units(processes=PROCESS, resistors=("typ",)) -> list[dict]:
    """The 45-corner matrix as explicit units (or a subset of its processes)."""
    return [
        {"process": p["name"], "temperature_c": t,
         "supply_v": dict(zip(RAILS, SUPPLIES[code]))}
        for p in process_axis(resistors) for t in TEMPERATURES_C for code in PAIRED
    ]


def cross_units() -> list[dict]:
    """The 30 cross-supply points: `hl` and `lh` at every process and temperature."""
    return [
        {"process": p, "temperature_c": t, "supply_v": dict(zip(RAILS, SUPPLIES[code]))}
        for p in PROCESS for t in TEMPERATURES_C for code in CROSS
    ]


def unit_name(unit: dict) -> str:
    """PVT.6 name of a unit; the resistor corner is a suffix when it is not typ."""
    vdd, vddio = unit["supply_v"]["vvdd"], unit["supply_v"]["vvddio"]
    code = next(c for c, v in SUPPLIES.items() if v == (vdd, vddio))
    process = unit["process"]
    suffix = ""
    if "_" in process:
        process, suffix = process.split("_")
        suffix = f"_{suffix}"
    return corner_name(process, unit["temperature_c"], code) + suffix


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
class _Line:
    pass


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


_DEVICE_RE = re.compile(r"^([A-Z])([A-Z0-9_#]+)(.*)$", re.IGNORECASE)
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


# --- Reports and records ----------------------------------------------------------------
def load_report(path: Path) -> dict:
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def corner_results(report: dict) -> dict[str, dict]:
    """`corner_id` -> {measurement name: value}, the step measurements flattened
    under `<step>.<name>` and the derived top-level ones under their own names."""
    out = {}
    for corner in report.get("corners", []):
        values = {}
        for m in corner.get("measurements", []):
            name = f"{m['step']}.{m['name']}" if m.get("step") else m["name"]
            values[name] = m.get("value")
        out[corner["corner_id"]] = {"values": values, "status": corner.get("status"),
                                    "process": corner.get("process"),
                                    "temperature_c": corner.get("temperature_c"),
                                    "supply_v": corner.get("supply_v"),
                                    "diagnostics": corner.get("diagnostics", [])}
    return out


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
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)
