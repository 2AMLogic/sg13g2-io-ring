"""Render ``record.md`` of a TB.2 record from its ``results.json``."""

from __future__ import annotations

import json
from pathlib import Path

import esd_bench as eb
import gpio_common as gc

#: ngspice divides a diode model's `rs` by the instance's area factor; the primary
#: diodes are 7 um x 10 um: area factor 70, perimeter factor 34 (diodes.lib).
PRIMARY_RS_OHM = {"dantenna": 1 / (70 / 2.193e5 + 34 / 1.688e6), "dpantenna": 1 / (70 / 1.728e5 + 34 / 1.577e6)}
POL = {"pos": "positive", "neg": "negative"}


def point_name(point: dict) -> str:
    return f"{point['proc']}_{eb.cb.temp_name(point['temp_c'])}_res_{point['res']}_cap_{point['cap']}"


def graded_checks(results: list[dict], pol: str) -> list[list]:
    """One row per check of one polarity, over the 27 runs; a run that did not
    complete leaves the row incomplete unless a completed run already failed it."""
    runs = [r for r in results if r["group"] == "tb2" and r["point"]["pol"] == pol]
    done = [r for r in runs if r["complete"]]
    names = []
    for r in done:
        names += [c["check"] for c in r["checks"] if c["check"] not in names]
    rows = []
    for name in names:
        hits = [(c, r) for r in done for c in r["checks"] if c["check"] == name]
        rule = hits[0][0].get("rule", "max")
        worst, at = (min if rule == "min" else max)(hits, key=lambda h: h[0]["value"])
        failed = sum(1 for c, _ in hits if not c["pass"])
        verdict = "FAIL" if failed else "pass" if len(done) == len(runs) else "incomplete"
        charge = name.startswith("path charge")
        scale, unit = (1e9, "nC") if charge else (1.0, "V")
        margin = worst["value"] - worst["limit"] if rule == "min" else worst["limit"] - worst["value"]
        where = f"`{point_name(at['point'])}`" + (f", `{worst['where']}`" if worst.get("where") else "")
        if worst.get("over"):
            where += f" ({len(worst['over'])} devices over)"
        rows.append([name, f"{worst['value'] * scale:.4g} {unit}", f"{worst['limit'] * scale:.4g} {unit}",
                     f"{margin * scale:+.4g} {unit}", where, f"{failed} of {len(hits)}", verdict])
    return rows


def nc3_peaks(run: dict) -> dict:
    """The voltage checks NC.3 names, restricted to the pulse window."""
    values = {}
    for c in run["checks"]:
        if c["check"] in ("ESD.5 rail peak 0-110 ns", "ESD.6 sg13_hv gate, 0-110 ns"):
            values[c["check"]] = (c["value"], c["limit"])
        elif "pulse_peak" in c:  # LV gates also have a whole-run ESD.8 verdict.
            values[c["check"]] = (c["pulse_peak"], c["limit"])
    return values


def control_rows(results: list[dict]) -> list[list]:
    """NC.3 per point: a check counts only where the healthy run passes it and the fault fails it."""
    rows = []
    healthy = {(r["point"]["pol"], point_name(r["point"])): r for r in results if r["group"] == "tb2"}
    for r in (r for r in results if r["group"] == "nc3"):
        pair = healthy[(r["point"]["pol"], point_name(r["point"]))]
        head = [POL[r["point"]["pol"]], f"`{point_name(r['point'])}`"]
        if not (r["complete"] and pair["complete"]):
            rows.append(head + ["—", "—", "—", "incomplete pair"])
            continue
        before = nc3_peaks(pair)
        bites = [f"{name} ({value:.3f} V)" for name, (value, limit) in nc3_peaks(r).items()
                 if before[name][0] <= limit * (1 + eb.cb.TOLERANCE) < value]
        rail = f"{pair['values']['vrail_w_max']:.3f} → {r['values']['vrail_w_max']:.3f}"
        spoiled = [c["check"] for c in pair["checks"] if not c["pass"]]
        outcome = "detected" if bites else "no named voltage check separates them"
        if bites and spoiled:
            outcome = "detected, healthy run fails other checks"
        rows.append(head + [rail, "; ".join(bites) or "none", str(len(spoiled)), outcome])
    return rows


def path_rows(results: list[dict]) -> list[list]:
    """Where the charge went, typ/typ runs: pinned models, then each alteration."""
    rows = []
    order = {None: 0, "rs0": 1, "tt1p": 2}
    picked = [r for r in results if r["group"] in ("tb2", "diag")
              and (r["point"]["res"], r["point"]["cap"]) == ("typ", "typ")]
    for r in sorted(picked, key=lambda r: (r["point"]["pol"] != "pos", r["point"]["proc"],
                                           order[r["point"].get("alteration")])):
        head = [POL[r["point"]["pol"]], f"{r['point']['proc']} {r['point']['temp_c']} °C",
                r["point"].get("alteration") or "none (pinned)"]
        v = r.get("values") or r.get("window_only") or {}
        cell = lambda k, s=1e9: f"{v[k] * s:.3g}" if k in v else "—"
        peak = cell("vpad_w_max" if r["point"]["pol"] == "pos" else "vpad_w_min", 1.0)
        if r["complete"]:
            ran = "yes"
        elif r["status"] is None:
            ran = "not run"
        elif r["tlast_s"] and r["tlast_s"] < eb.STOP_S * (1 - 1e-9):
            ran = f"no, stops at {r['tlast_s'] * 1e9:.0f} ns"
        else:
            ran = f"no, {r['reason']}"
        rows.append(head + [cell("q_dpu" if r["point"]["pol"] == "pos" else "q_dpl"), cell("q_clamp"),
                            cell("q_driver_p" if r["point"]["pol"] == "pos" else "q_driver_n"),
                            cell("q_junction_p" if r["point"]["pol"] == "pos" else "q_junction_n"),
                            peak, ran])
    return rows


def protected_rows(results: list[dict], cell: str = eb.GPIO) -> list[list]:
    rows = []
    for pol in eb.POLARITIES:
        done = [r for r in results if r["group"] == "tb2" and r["point"]["pol"] == pol and r["complete"]]
        if not done:
            rows.append([POL[pol], "0", *["—"] * (5 if cell == eb.GPIO else 4)])
            continue
        lo = lambda k: min(r["values"][k] for r in done)
        hi = lambda k: max(r["values"][k] for r in done)
        rows.append([POL[pol], str(len(done)), f"{hi('q_src') * 1e9 if pol == 'pos' else lo('q_src') * 1e9:.2f}",
                     f"{lo('vpad_w_min'):.3f} / {hi('vpad_w_max'):.3f}",
                     f"{lo('vprot_w_min'):.3f} / {hi('vprot_w_max'):.3f}",
                     f"{lo('vrail_w_min'):.3f} / {hi('vrail_w_max'):.3f}"])
        if cell == eb.GPIO:
            rows[-1].append(f"{lo('vcore_w_min'):.3f} / {hi('vcore_w_max'):.3f}")
    return rows


def write_record(record: Path) -> None:
    data = json.loads((record / "results.json").read_text())
    results, env, manifest = data["results"], data["environment"], data["manifest"]
    cell = manifest.get("cell", eb.GPIO)
    controls = control_rows(results)
    accepted = sum(row[-1] == "detected" for row in controls)
    tb2 = [r for r in results if r["group"] == "tb2"]
    incomplete = [r for r in tb2 if not r["complete"]]
    tables = {pol: graded_checks(results, pol) for pol in eb.POLARITIES}
    failed = [f"{POL[pol]}: {row[0]}" for pol, rows in tables.items() for row in rows if row[6] == "FAIL"]
    any_ran = any(r["status"] is not None for r in tb2)
    status = "FAIL" if failed or incomplete or accepted < len(controls) else "pass"
    if not any_ran:
        status = "NOT RUN"
    prov = gc.provenance({})
    jobs = "; ".join(f"`{j['job_id']}` ({j['instance_type']}, {j['state']}, runner klt `{j['runner_klt_version']}`)"
                     for j in env["jobs"]) or "not recorded"
    dut = "; ".join(f"`design/{k}` sha256 `{v}`" for k, v in manifest["dut_sha256"].items())
    started = record.name[:15]

    out = [f"# {record.name}", "",
           f"**Status**: {status} (exploratory: limits are proposed)",
           f"**Experiment**: TB.2 `esd_pad`, `{cell}` with `io_clamp_vddio`, unpowered, one ESD.4 pulse at `PAD` "
           "in each polarity; NC.3",
           f"**Record time (UTC)**: {started}",
           f"**Spec revision**: `spec/io-ring.md` at `{prov['spec_rev']}` (sha256 `{manifest['spec_sha256']}`; "
           "limits proposed, DR-0001 partial ratification for stimuli and methods)",
           f"**DUT**: {dut}",
           f"**Repo commit**: `{manifest['git_head'][:7]}`; klt `{env['klt_version']}`; ngspice "
           f"`{env['engine_version']}`; PDK release pin `{prov['pin']}`, worker stamp "
           f"`{json.dumps(env['worker_pdk'])}`; OSDI `{prov['osdi']}`",
           f"**Fleet jobs**: {jobs}",
           "**Claim**: " + (("FAILED: " + "; ".join(failed) + ".") if failed else status + "."),
           "**No ESD rating is claimed** (ESD.10).",
           "", "## Commands", "",
           "```", f"export ESD_CELL={cell}", "sim/gpio-esd/run.sh gen", "sim/gpio-esd/run.sh run [WAIT_S]",
           "sim/gpio-esd/run.sh collect", "```",
           "",
           "Corners: (`tt`, 25 °C), (`ss`, 125 °C), (`ff`, −40 °C), each at the nine `res_*` × `cap_*` pairs, "
           "both polarities (54 runs); diodes `dio_tt` (PVT.5). Representative decks are under `decks/`, every "
           "deck's SHA-256 is in `manifest.json`, `results.json` holds each run's checks and "
           "`measurements.json.gz` every `m_` value of every run, the terminal extrema of each device among them.",
           "",
           f"Runs complete to 1 µs: {len(tb2) - len(incomplete)} of {len(tb2)}.",
           "",
           f"Each unit's engine timeout is {eb.UNIT_TIMEOUT_S} s and the job's stated wall bound is "
           f"{eb.JOB_TIMEOUT_S} s (`batch.job_timeout_s`); the units of a job run concurrently, sixteen at a time."]
    unfinished = [r for r in results if not r["complete"] and r["group"] in ("tb2", "nc3")]
    if unfinished:
        out += ["", "An incomplete transient fails the bench. Its stress-window values grade nothing:", ""]
        for r in unfinished:
            tlast = r["tlast_s"]
            how = ("did not finish " if not tlast else f"stops at {tlast * 1e9:.1f} ns "
                   if tlast < eb.STOP_S * (1 - 1e-9) else "is not accepted ")
            out.append(f"- `{r['id']}`: {how}({r['reason']})")
    for pol in eb.POLARITIES:
        out += ["", f"## {POL[pol].capitalize()} stress", "",
                gc.table(["Check", "Worst", "Limit", "Margin", "Worst at", "Failing runs", "Verdict"], tables[pol])]
    core_columns = ["`VDD`−`VSS` (V)"] if cell == eb.GPIO else []
    circuit = ("The last column gives the floating core-rail differential." if cell == eb.GPIO else
               "The passive pad has no MOS or output drivers. Only the three clamp HV MOS devices contribute "
               "to ESD.6 and ESD.7. ESD.8 (LV gates) is inapplicable. The unconnected core rails have no "
               "device terminals and no simulated differential. Pin `A` is unloaded.")
    out += ["", "## Pulse, pad, protected node and rails (0–110 ns, min / max over completed runs)", "",
            gc.table(["Polarity", "Runs", "Delivered (nC)", "`PAD` (V)", "`rxi` (V)" if cell == eb.GPIO else "`A` (V)",
                      "`VDDIO`−`VSSIO` (V)", *core_columns], protected_rows(results, cell)),
            "", "Delivered charge is signed into `PAD`. " + circuit,
            "", "## Negative control NC.3 (clamp width ÷ 10)", "",
            gc.table(["Polarity", "Point", "Rail peak healthy → faulted (V)",
                      "Voltage checks the healthy run passes and the fault fails", "Checks the healthy run fails",
                      "Outcome"], controls),
            "", f"NC.3: {accepted} of {len(controls)} pairs have a passing healthy run and a detected fault. "
            + ("Met." if accepted == len(controls) else "Not met across the planned pairs."),
            "", "Section 8.1 accepts a healthy run as evidence only if it meets its limits. Where the healthy run "
            "fails other checks, the control shows that the named check can tell the two apart, and it does not "
            "turn the healthy run into passing evidence."]
    if cell == eb.GPIO:
        out += ["", "## Where the pulse goes (typ/typ; model alterations are diagnosis, not evidence for any row)", "",
            "`rs0` sets the series resistance of the six `dantenna` / `dpantenna` diode models to 0; `tt1p` sets "
            "the `dantenna` transit time to the `dpantenna` value. Charges are 0–110 ns; driver charges are "
            "magnitudes, both slices, of the PMOS (positive) or NMOS (negative).", "",
            gc.table(["Polarity", "Point", "Alteration", "Primary diode (nC)", "Clamp channel (nC)",
                      "Driver channel (nC)", "Driver junction (nC)", "`PAD` peak (V)", "Ran to 1 µs"],
                     path_rows(results))]
    out += ["", "## Model limitations (section 6.1)", "",
            "- ESD diodes have no corner and no mismatch model.",
            "- IHP describes `dantenna` and `dpantenna` as models for reverse bias. TB.2 forward-biases them. The "
            "upper `dpantenna` model omits forward bipolar action. **Current division and pad peaks here are model "
            "estimates without high-current validation.**",
            "- The HV MOS models omit snapback and breakdown. The bond pad has no model."]
    if cell == eb.GPIO:
        out += [f"- As pinned, the models' area and perimeter series resistances give about "
            f"{PRIMARY_RS_OHM['dantenna'] / 1e3:.1f} kΩ (`dantenna`) and {PRIMARY_RS_OHM['dpantenna'] / 1e3:.1f} kΩ "
            "(`dpantenna`) for a 7 µm × 10 µm primary diode, so at amperes the diode branch carries almost nothing "
            "and `PAD` rises until the output driver conducts."]
    out += ["", "## Findings", ""]
    if failed:
        out += ["Each FAIL row above is recorded as a failure of its proposed limit. No limit is changed.",
                "",
                "**Proposed correction for #17** (by decision record): the forward, high-current behaviour of the "
                "two antenna diodes needs a basis the pinned models do not give: measured or TLP data, or a "
                "documented forward model, with its own simulation-model decision. Until then TB.2 cannot "
                "distinguish a weak pad design from the model's series resistance."]
    else:
        out += ["No completed TB.2 run failed an electrical limit." if len(incomplete) < len(tb2) else
                "No full TB.2 transient was available to grade."]
    (record / "record.md").write_text("\n".join(out) + "\n")
