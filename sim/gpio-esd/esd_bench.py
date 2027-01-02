#!/usr/bin/env python3
"""TB.2 ``esd_pad`` for a signal pad with ``io_clamp_vddio``.

    python3 esd_bench.py gen <gen-dir> [io_gpio|io_ana|io_ana_lc]
    python3 esd_bench.py collect <gen-dir> <record-dir> <outdir>=<report>...

Unpowered pad and clamp on shared rails (spec/io-ring.md section 8): one ESD.4
pulse into or out of ``PAD``, 1 us, only ``VSSIO`` grounded. One self-contained
ngspice deck per point, carried to the batch fleet as a ``klt sim`` deck list.
Nothing here runs ngspice itself.

Groups: ``tb2`` (3 PVT points x 9 R/C pairs x 2 polarities), ``nc3`` (clamp
width / 10) and, for GPIO only, ``diag``. The ``diag`` units alter the diode models and are a
diagnosis only: they grade no row and never stand in for a ``tb2`` point.
"""

from __future__ import annotations

import gzip
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
REPO = SIM.parent
sys.path.insert(0, str(SIM))
sys.path.insert(0, str(SIM / "clamp-vddio"))

import clamp_bench as cb  # noqa: E402
import gpio_common as gc  # noqa: E402
from measurements import parse_measurements  # noqa: E402

GPIO = "io_gpio"
ANALOG = ("io_ana", "io_ana_lc")
POINTS = (("tt", 25), ("ss", 125), ("ff", -40))
POLARITIES = ("pos", "neg")
STOP_S = 1e-6
#: About 20 s on an idle core for the whole 1 us, and 5.2 s for its first 136 ns
#: at `ss` 125 °C; one unit hit the former 48 s bound on a loaded worker (issue
#: #7). 300 s leaves room for sixteen concurrent units on one fleet worker.
UNIT_TIMEOUT_S = 300
#: the output every unit declares (`cb.Unit.request_entry`, `cb.trace_lines`).
TRACE = "out/trace.csv"
#: Whole-job wall bound (`batch.job_timeout_s`). A job runs its units concurrently,
#: covering five GPIO waves or seven analog waves of sixteen units at the
#: unit bound, with time for start-up and collection.
JOB_TIMEOUT_S = 2400
STRESS = cb.STRESS
LIMITS = cb.LIMITS
ESD11_MAX_V, ESD11_MIN_V = 5.0, -2.0          # ESD.11, provisional

#: the fixture's connections: controls tied to local VSS, DIN unloaded.
GPIO_NODES = ["pad", "din", "vss", "vss", "vss", "vss", "vdd", "vss", "vddio", "vssio"]
ANALOG_NODES = ["pad", "a", "vdd", "vss", "vddio", "vssio"]
CLAMP_NODES = ["vddio", "vssio", "vdd", "vss"]

#: the diode models of the pinned PDK's diodes.lib that the cell instantiates.
ANTENNA_MODELS = ("darea", "dperim", "dcorner", "dparea", "dpperim", "dpcorner")
ALTERATIONS = {
    "rs0": [f"altermod {m} rs=0" for m in ANTENNA_MODELS],
    "tt1p": ["altermod darea tt=1e-12", "altermod dperim tt=1e-12"],
}

CLAMP_CH = "@n.xclamp.xclamp.nsg13_hv_nmos"
#: output driver channels, recorded to say where pad current goes.
DRIVERS = {f"{kind}{s}": f"@n.xdut.xsl{s}.x{kind}_pad.nsg13_hv_{fam}mos"
           for kind, fam in (("mp", "p"), ("mn", "n")) for s in ("a", "b")}


def dut_files(cell: str) -> tuple[str, str]:
    if cell not in (GPIO, *ANALOG):
        raise ValueError(f"unknown TB.2 cell: {cell}")
    return (f"{cell}.spice", cb.DUT_FILE)


def voltage_vectors(cell: str) -> tuple[str, ...]:
    # VDD and VSS have no device terminals in either passive pad or the clamp.
    return ("vpad", "vprot", "vrail", "vcore") if cell == GPIO else ("vpad", "vprot", "vrail")


def devices(cell: str = GPIO) -> list[dict]:
    """Every sg13 MOS device of the two cells as the fixture connects them."""
    pad = gc.parse_netlist((REPO / "design" / dut_files(cell)[0]).read_text())
    out = gc.devices(pad, cell, "xdut", GPIO_NODES if cell == GPIO else ANALOG_NODES)
    # The shared walker only needs the MOS devices for these voltage checks.
    text = "\n".join(line for line in (REPO / "design" / cb.DUT_FILE).read_text().splitlines()
                     if "cap_cmim" not in line.split())
    clamp = gc.devices(gc.parse_netlist(text), "io_clamp_vddio", "xclamp", CLAMP_NODES)
    return [d for d in (*out, *clamp) if d["model"].startswith("sg13_")]


def v(node: str) -> str:
    return "0" if node == "0" else f"v({node})"


def differential_names(devs: list[dict]) -> list[str]:
    return [f"d{i}_{q}" for i in range(len(devs)) for q, _, _ in gc.DIFFERENTIALS]


def deck(proc: str, temp_c: int, res: str, cap: str, pol: str,
         clamp_width: str | None = None, alteration: str | None = None, cell: str = GPIO) -> str:
    devs = devices(cell)
    nodes = GPIO_NODES if cell == GPIO else ANALOG_NODES
    protected = "xdut.xrx.rxi" if cell == GPIO else "a"
    drivers = DRIVERS if cell == GPIO else {}
    fingers = ("1", "2") if cell == "io_ana" else ("",)
    primary = {side: [f"@d.xdut.x{side}{finger}.d{k}" for finger in fingers for k in (1, 2, 3)]
               for side in ("dpu", "dpl")}
    source = "Iesd 0 padf" if pol == "pos" else "Iesd padf 0"
    clamp = "Xclamp " + " ".join(CLAMP_NODES) + " io_clamp_vddio" + (f" wc={clamp_width}" if clamp_width else "")
    diodes = [f"{d}[{q}]" for parts in primary.values() for d in parts for q in ("id", "capcur")]
    channels = [f"{dev}[{q}]" for dev in (CLAMP_CH, *drivers.values()) for q in ("ids", "idedge")]
    channels += [f"{dev}[{q}]" for dev in drivers.values() for q in ("ijs", "ijd")]
    lines = [
        f"* tb2: {cell} + io_clamp_vddio unpowered, {proc} {cb.temp_name(temp_c)}, res_{res}, cap_{cap},"
        f" {pol} ESD.4 pulse at PAD, to {cb.tnum(STOP_S)}"
        + (f", clamp wc={clamp_width} (NC.3)" if clamp_width else "")
        + (f", MODEL ALTERATION {alteration} (diagnosis only)" if alteration else ""),
        *cb.model_lines(proc, res, cap),
        f'.lib "{cb.PDK_REL}/libs.tech/ngspice/models/cornerDIO.lib" dio_tt',
        f".temp {temp_c}", *(f".include {name}" for name in dut_files(cell)),
        "Vssio vssio 0 0",
        f"{source} pwl(0 0 {cb.tnum(cb.PULSE.rise_s)} {cb.PULSE.peak_a:g} {cb.tnum(STRESS[1])} 0)",
        "Vpad padf pad 0",
        "Xdut " + " ".join(nodes) + f" {cell}", clamp,
        ".save all " + " ".join(diodes + channels),
        *cb.control_head(), *ALTERATIONS.get(alteration, []),
        f"tran 1n {cb.tnum(STOP_S)} 0 50p",
        "let tlast = time[length(time)-1]", "let m_tlast = tlast", "print m_tlast",
        "let vrail = v(vddio) - v(vssio)", "let vpad = v(pad) - v(vssio)",
        f"let vprot = v({protected}) - v(vssio)",
    ]
    if cell == GPIO:
        lines.append("let vcore = v(vdd) - v(vss)")
    for name, parts in primary.items():
        total = " + ".join(f"{d}[id]" for d in parts)
        capacitive = " + ".join(f"{d}[capcur]" for d in parts)
        lines.append(f"let i_{name} = {total} - ({capacitive})")
    for name, dev in (("clamp", CLAMP_CH), *drivers.items()):
        lines.append(f"let i_{name} = {dev}[ids] + {dev}[idedge]")
    for name, dev in drivers.items():
        lines.append(f"let i_j{name} = {dev}[ijs] + {dev}[ijd]")
    lines.append("let i_src = i(vpad)")
    for name in ("dpu", "dpl", "clamp", *drivers, *(f"j{d}" for d in drivers), "src"):
        lines += [f"let q_{name} = integ(i_{name})", cb.find(f"q_{name}", STRESS[1], f"q_{name}")]
    for vec in voltage_vectors(cell):
        lines += [f"meas tran m_{vec}_w_{how.lower()} {how} {vec} FROM=0 TO={cb.tnum(STRESS[1])}"
                  for how in ("MAX", "MIN")]
    for i, d in enumerate(devs):
        lines += [f"let d{i}_{q} = {v(d['nodes'][a])} - {v(d['nodes'][b])}" for q, a, b in gc.DIFFERENTIALS]
    for label, window in (("w", STRESS), ("p", (STRESS[1], STOP_S))):
        lines += [f"meas tran m_{vec}_{label}_{how.lower()} {how} {vec} FROM={cb.tnum(window[0])}"
                  f" TO={cb.tnum(window[1])}" for vec in differential_names(devs) for how in ("MAX", "MIN")]
    return "\n".join(lines + cb.trace_lines([*voltage_vectors(cell), "i_dpu", "i_dpl", "i_clamp"]))


def plan(cell: str = GPIO) -> dict[str, list]:
    groups: dict[str, list] = {"tb2": [], "nc3": []}
    if cell == GPIO:
        groups["diag"] = []

    def add(group, uid, text, point):
        unit = cb.Unit(uid if cell == GPIO else f"{cell}_{uid}", group, text, UNIT_TIMEOUT_S, point)
        groups[group].append(unit)

    for pol in POLARITIES:
        for proc, temp in POINTS:
            tag = f"{proc}_{cb.temp_name(temp)}"
            base = {"proc": proc, "temp_c": temp, "pol": pol}
            narrow = cb._scale(cb.DUT["wc"], 0.1)
            for res, cap in cb.RC_PAIRS:
                point = {**base, "res": res, "cap": cap}
                suffix = f"{pol}_{tag}_{res}_{cap}"
                add("tb2", f"tb2_{suffix}", deck(proc, temp, res, cap, pol, cell=cell), point)
                if cell != GPIO or (res, cap) == ("typ", "typ"):
                    add("nc3", f"nc3_{suffix}", deck(proc, temp, res, cap, pol, clamp_width=narrow, cell=cell), point)
            if cell != GPIO:
                continue
            for alteration in ALTERATIONS:
                add("diag", f"diag_{alteration}_{pol}_{tag}",
                    deck(proc, temp, "typ", "typ", pol, alteration=alteration),
                    {**base, "res": "typ", "cap": "typ", "alteration": alteration})
    return groups


def request_for(units: list, cell: str = GPIO) -> dict:
    entries = []
    for unit in units:
        entry = unit.request_entry()
        entry["inputs"] = list(dut_files(cell))
        entries.append(entry)
    return {"backend": "batch", "models": {"pdk": cb.PDK_VARIANT, "pdk_version": cb.PDK_VERSION}, "decks": entries,
            "options": {"max_workers": 16}, "batch": {"job_timeout_s": JOB_TIMEOUT_S}}


def generate(outdir: Path, cell: str = GPIO) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    hashes = {}
    for name in dut_files(cell):
        text = (REPO / "design" / name).read_text()
        (outdir / name).write_text(text)
        hashes[name] = cb.sha256_text(text)
    everything = []
    manifest = {"cell": cell, "dut_sha256": hashes, "spec_sha256": cb.sha256_file(REPO / cb.SPEC_FILE),
                "git_head": cb.git_head(),
                "devices": [{"instance": d["instance"], "model": d["model"]} for d in devices(cell)], "groups": {}}
    for name, units in plan(cell).items():
        for unit in units:
            (outdir / f"{unit.id}.spice").write_text(unit.deck)
        everything += units
        manifest["groups"][name] = [{"id": u.id, "point": u.point, "deck_sha256": cb.sha256_text(u.deck)}
                                    for u in units]
    # One request, so one admission to the shared fleet covers every group.
    (outdir / "all.request.json").write_text(json.dumps(request_for(everything, cell), indent=1) + "\n")
    (outdir / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    return manifest


# ----------------------------------------------------------------- evaluate

def required(n_devices: int, cell: str = GPIO) -> list[str]:
    names = ["tlast", "q_dpu", "q_dpl", "q_clamp", "q_src"]
    if cell == GPIO:
        names += [f"q_{prefix}{d}" for d in DRIVERS for prefix in ("", "j")]
    names += [f"{vec}_w_{h}" for vec in voltage_vectors(cell) for h in ("max", "min")]
    names += [f"d{i}_{q}_{w}_{h}" for i in range(n_devices) for q, _, _ in gc.DIFFERENTIALS
              for w in ("w", "p") for h in ("max", "min")]
    return names


def stress(m: dict, devs: list[dict]) -> list[dict]:
    """ESD.6 (window and after), ESD.7 and ESD.8: the worst device of each."""
    rows = {}

    def take(key, limit, value, where):
        if key not in rows or value > rows[key]["value"]:
            rows[key] = {"check": key, "value": value, "limit": limit, "where": where, "over": []}

    over: dict[str, set] = {}
    lv_pulse_peak = 0.0
    for i, d in enumerate(devs):
        hv = d["model"].startswith("sg13_hv")
        for q in ("vgs", "vgd", "vds"):
            for label in ("w", "p"):
                value = cb.peak(m, f"d{i}_{q}_{label}")
                if q == "vds":
                    if not hv:
                        continue
                    key, limit = "ESD.7 sg13_hv |VDS|", LIMITS["hv_drain_max_v"]
                elif not hv:
                    key, limit = "ESD.8 sg13_lv gate", LIMITS["lv_gate_max_v"]
                elif label == "w":
                    key, limit = "ESD.6 sg13_hv gate, 0-110 ns", LIMITS["hv_gate_pulse_max_v"]
                else:
                    key, limit = "ESD.6 sg13_hv gate, 110 ns-1 us", LIMITS["hv_gate_max_v"]
                take(key, limit, value, f"{d['instance']} {q}")
                if key == "ESD.8 sg13_lv gate" and label == "w":
                    lv_pulse_peak = max(lv_pulse_peak, value)
                if value > limit * (1 + cb.TOLERANCE):
                    over.setdefault(key, set()).add(d["instance"])
    if "ESD.8 sg13_lv gate" in rows:
        rows["ESD.8 sg13_lv gate"]["pulse_peak"] = lv_pulse_peak
    for key, r in rows.items():
        r["over"] = sorted(over.get(key, ()))
        r["pass"] = not r["over"]
    return [rows[k] for k in sorted(rows)]


def evaluate(m: dict, pol: str, devs: list[dict], cell: str = GPIO) -> dict:
    """Every TB.2 check of one complete run."""
    floor = LIMITS["path_charge_min_c"]
    if pol == "pos":
        checks = [cb.check("path charge, upper primary diode", m["q_dpu"], floor, "min"),
                  cb.check("path charge, clamp channel", m["q_clamp"], floor, "min"),
                  cb.check("ESD.5 rail peak 0-110 ns", cb.peak(m, "vrail_w"), LIMITS["rail_peak_max_v"]),
                  cb.check("ESD.11 PAD maximum 0-110 ns", m["vpad_w_max"], ESD11_MAX_V)]
    else:
        # ESD.11's negative bound is a floor: the value must stay at or above -2.0 V.
        checks = [cb.check("path charge, lower primary diode", m["q_dpl"], floor, "min"),
                  {"check": "ESD.11 PAD minimum 0-110 ns", "value": m["vpad_w_min"], "limit": ESD11_MIN_V,
                   "rule": "min", "pass": m["vpad_w_min"] >= ESD11_MIN_V * (1 + cb.TOLERANCE)}]
    checks += stress(m, devs)
    values = {k: m[k] for k in ("q_src", "q_dpu", "q_dpl", "q_clamp")}
    for vec in voltage_vectors(cell):
        for how in ("min", "max"):
            key = f"{vec}_w_{how}"
            values[key] = m[key]
    if cell == GPIO:
        for fam in ("p", "n"):
            values[f"q_driver_{fam}"] = abs(m[f"q_m{fam}a"] + m[f"q_m{fam}b"])
            values[f"q_junction_{fam}"] = abs(m[f"q_jm{fam}a"] + m[f"q_jm{fam}b"])
    return {"values": values, "checks": checks}


_TRANSIENT_ERROR_RE = re.compile(
    r"Timestep too small|simulation\(s\) aborted|is not available or has zero length"
    r"|^\s*meas(?:ure)?\s+.*\bfailed!", re.I)
_STOP_RE = re.compile(r"Timestep too small;\s*time\s*=\s*([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[-+]?\d+)?)"
                      r"(?:.*?trouble with node\s*\"?([^\s\";]+)\"?)?", re.I)


def stop_reason(status: str | None, timed_out: bool, errors: list[str], diagnostics: list[dict]) -> str:
    """Why an incomplete run stopped, as the record states it. What the unit's
    own streams say comes first, then the report's error diagnostic."""
    if timed_out:
        return f"killed at the {UNIT_TIMEOUT_S} s unit timeout"
    for line in errors:
        found = _STOP_RE.search(line)
        if found:
            node = f" on `{found.group(2)}`" if found.group(2) else ""
            return f"`timestep too small` at {float(found.group(1)) * 1e9:.1f} ns{node}"
    if errors:
        return errors[0]
    for d in diagnostics:
        if d.get("severity") != "warning":
            # `batch_job_timeout` is the whole job's bound, not this unit's timeout.
            return f"`{d.get('code')}`: " + " ".join(str(d.get("message") or "no message").split())
    return "no result returned" if status is None else f"status `{status}`, no reason reported"


def grade(unit_status: str | None, m: dict[str, float], pol: str, devs: list[dict],
          stdout: str = "", stderr: str = "", timed_out: bool = False, diagnostics: list[dict] = (),
          absent: list[str] = (), cell: str = GPIO, rejected: str = "") -> dict:
    """One unit, graded on the ``m`` its stdout parsed into; both streams are
    scanned for error lines. Complete only if every trace ran to 1 us and every
    expected stream and the declared trace (none of them ``absent``) came back.
    A ``rejected`` unit did not run the planned deck, so nothing it measured is
    kept. An incomplete run fails."""
    # ngspice also writes recoverable convergence messages to stderr.
    errors = [" ".join(line.split()) for stream in (stdout, stderr) for line in stream.splitlines()
              if cb._ERROR_RE.match(line) or _TRANSIENT_ERROR_RE.search(line)]
    missing = sorted(name for name in required(len(devs), cell) if name not in m)
    complete = (unit_status == "pass" and not rejected and not timed_out and not errors and not missing and not absent
                and m.get("tlast", 0.0) >= STOP_S * (1 - 1e-9))
    entry = {"complete": complete, "tlast_s": m.get("tlast"), "errors": errors[:4], "n_missing": len(missing),
             "reason": ""}
    if not complete:
        reason = stop_reason(unit_status, timed_out, errors, diagnostics)
        if not (timed_out or errors or diagnostics or absent) and unit_status == "pass":
            if "tlast" in m and m["tlast"] < STOP_S * (1 - 1e-9):
                reason = "transient ended early without a simulator diagnostic"
            elif missing:
                reason = "missing measurements: " + ", ".join(missing)
        if absent:
            files = "missing " + ", ".join(f"`{name}`" for name in absent)
            explained = timed_out or errors or any(d.get("severity") != "warning" for d in diagnostics)
            reason = f"{reason}; {files}" if explained else files
        entry["reason"] = f"{rejected}; {reason}" if rejected and (absent or unit_status != "pass") else rejected or reason
    if complete:
        entry.update(evaluate(m, pol, devs, cell))
        entry["pass"] = all(c["pass"] for c in entry["checks"])
    else:
        # The stress window is over at 110 ns; what a run that got past it
        # measured there is kept for information and grades nothing.
        past = m.get("tlast", 0.0) > STRESS[1]
        entry["window_only"] = ({k: m[k] for k in ("q_dpu", "q_dpl", "q_clamp", "vpad_w_max", "vpad_w_min",
                                                   "vrail_w_max", "vprot_w_min", "vprot_w_max") if k in m} if past and not rejected else {})
        entry["pass"] = False
    return entry


def deck_rejection(uid: str, planned: str, returned: str | None) -> str:
    """Why the worker's deck digest does not show it ran the planned deck."""
    if returned == planned:
        return ""
    got = f"returned {returned}" if returned else "returned no digest"
    return f"deck_sha256 mismatch on `{uid}`: planned {planned}, {got}"


def collect(gen_dir: Path, pairs: list) -> dict:
    manifest = json.loads((gen_dir / "manifest.json").read_text())
    meta = {u["id"]: (group, u["point"]) for group, units in manifest["groups"].items() for u in units}
    digests = {u["id"]: u["deck_sha256"] for units in manifest["groups"].values() for u in units}
    cell = manifest.get("cell", GPIO)
    devs = manifest["devices"]
    results, reports, measurements = {}, [], {}
    for outdir, report_path in pairs:
        opener = gzip.open if report_path.suffix == ".gz" else open
        with opener(report_path, "rt") as handle:
            report = json.load(handle)
        reports.append(report)
        for unit in report.get("units", []):
            group, point = meta[unit["id"]]
            base = outdir / unit["id"]
            # An empty stream is evidence; an absent one leaves the run unchecked.
            streams = {name: (base / name).read_text(errors="replace")
                       for name in ("stdout.bin", "stderr.bin") if (base / name).exists()}
            text = streams.get("stdout.bin", "")
            diagnostics = unit.get("diagnostics") or []
            timed_out = bool(unit.get("timed_out"))
            m = parse_measurements(text)
            measurements[unit["id"]] = m
            absent = [name for name in ("stdout.bin", "stderr.bin") if name not in streams]
            trace = base / TRACE
            if TRACE in (unit.get("missing_outputs") or []) or not (trace.is_file() and trace.stat().st_size):
                absent.append(TRACE)
            results[unit["id"]] = {
                "id": unit["id"], "group": group, "point": point, "status": unit.get("status"),
                "exit_code": unit.get("exit_code"), "timed_out": timed_out, "duration_s": unit.get("duration_s"),
                "diagnostics": [d.get("code") for d in diagnostics],
                **grade(unit.get("status"), m, point["pol"], devs, stdout=text,
                        stderr=streams.get("stderr.bin", ""), timed_out=timed_out, diagnostics=diagnostics, cell=cell,
                        absent=absent,
                        rejected=deck_rejection(unit["id"], digests[unit["id"]], unit.get("deck_sha256")))}
    for uid, (group, point) in meta.items():          # a unit no report returned is "not run"
        results.setdefault(uid, {"id": uid, "group": group, "point": point, "status": None,
                                 "complete": False, "pass": False, "tlast_s": None, "errors": [],
                                 "reason": "no result returned", "window_only": {}})
    header = {k: val for k, val in manifest.items() if k not in ("groups", "devices")}
    header["manifest_sha256"] = cb.sha256_file(gen_dir / "manifest.json")
    return {"manifest": header, "environment": cb.environment(reports),
            "results": [results[uid] for uid in meta], "measurements": measurements}


def archive_representative_decks(gen_dir: Path, decks_dir: Path, results: list[dict]) -> None:
    """Archive nominal decks using the manifest IDs carried by the planned results."""
    decks_dir.mkdir(parents=True, exist_ok=True)
    for run in results:
        point = run["point"]
        nominal = (point["proc"], point["temp_c"], point["res"], point["cap"]) == ("tt", 25, "typ", "typ")
        if nominal and (run["group"] == "tb2" or point["pol"] == "pos"):
            deck_path = gen_dir / f"{run['id']}.spice"
            shutil.copyfile(deck_path, decks_dir / deck_path.name)


def archive_new(source: Path, target: Path) -> None:
    """Copy ``source`` into the record; two inputs may not share one archived name."""
    if target.exists():
        raise FileExistsError(f"{source} would overwrite the archived {target.name}")
    shutil.copyfile(source, target)


def publish_record(gen_dir: Path, destination: Path, pairs: list) -> None:
    """Publish a complete record once. The manifest and reports are archived
    first and graded from those copies, so the results match the archived bytes."""
    if destination.exists():
        raise FileExistsError(f"records are append-only: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as staging:
        record_dir = Path(staging) / destination.name
        archive = record_dir / "klt"
        archive.mkdir(parents=True)
        with gzip.open(archive / "all.request.json.gz", "wb") as handle:
            handle.write((gen_dir / "all.request.json").read_bytes())
        shutil.copyfile(gen_dir / "manifest.json", record_dir / "manifest.json")
        staged = []
        for index, (outdir, report) in enumerate(pairs):
            source_dir = archive if len(pairs) == 1 else archive / str(index + 1)
            source_dir.mkdir(exist_ok=True)
            archive_new(report, source_dir / report.name)
            staged.append((outdir, source_dir / report.name))
            log = outdir.with_suffix(".log")
            if log.is_file():
                archive_new(log, source_dir / log.name)
        payload = collect(record_dir, staged)
        archive_representative_decks(gen_dir, record_dir / "decks", payload["results"])
        # Every measurement of every unit, the per-device terminal extrema among
        # them; `results.json` keeps each run's checks and what they were graded on.
        with gzip.open(record_dir / "measurements.json.gz", "wt") as handle:
            json.dump(payload.pop("measurements"), handle, sort_keys=True)
        (record_dir / "results.json").write_text(json.dumps(payload, indent=1) + "\n")
        from esd_record import write_record
        write_record(record_dir)
        record_dir.rename(destination)


def main(argv: list[str]) -> int:
    if len(argv) in (3, 4) and argv[1] == "gen":
        manifest = generate(Path(argv[2]), argv[3] if len(argv) == 4 else GPIO)
        print({k: len(val) for k, val in manifest["groups"].items()})
        return 0
    if len(argv) >= 5 and argv[1] == "collect":
        gen_dir, record_dir = Path(argv[2]), Path(argv[3])
        pairs = [(Path(a), Path(b)) for a, b in (item.split("=", 1) for item in argv[4:])]
        publish_record(gen_dir, record_dir, pairs)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
