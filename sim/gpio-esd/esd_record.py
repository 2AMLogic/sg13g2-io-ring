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


def control_rows(results: list[dict]) -> list[list]:
    """NC.3 per point: a check counts only where the healthy run passes it and the fault fails it."""
    rows = []
    healthy = {(r["point"]["pol"], r["point"]["proc"]): r for r in results
               if r["group"] == "tb2" and (r["point"]["res"], r["point"]["cap"]) == ("typ", "typ")}
    for r in (r for r in results if r["group"] == "nc3"):
        pair = healthy[(r["point"]["pol"], r["point"]["proc"])]
        head = [POL[r["point"]["pol"]], f"`{point_name(r['point'])}`"]
        if not (r["complete"] and pair["complete"]):
            rows.append(head + ["—", "—", "—", "not run"])
            continue
        before = {c["check"]: c for c in pair["checks"]}
        bites = [c for c in r["checks"] if not c["pass"] and before[c["check"]]["pass"]
                 and not c["check"].startswith("path charge")]
        rail = f"{pair['values']['vrail_w_max']:.3f} → {r['values']['vrail_w_max']:.3f}"
        spoiled = [c["check"] for c in pair["checks"] if not c["pass"]]
        rows.append(head + [rail, "; ".join(f"{c['check']} ({c['value']:.3f} V)" for c in bites) or "none",
                            str(len(spoiled)),
                            "bites on the check named" if bites else "no voltage check separates them"])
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
        elif r["tlast_s"]:
            ran = f"no, stops at {r['tlast_s'] * 1e9:.0f} ns"
        else:
            ran = f"no, {r['reason']}"
        rows.append(head + [cell("q_dpu" if r["point"]["pol"] == "pos" else "q_dpl"), cell("q_clamp"),
                            cell("q_driver_p" if r["point"]["pol"] == "pos" else "q_driver_n"),
                            cell("q_junction_p" if r["point"]["pol"] == "pos" else "q_junction_n"),
                            peak, ran])
    return rows


def protected_rows(results: list[dict]) -> list[list]:
    rows = []
    for pol in eb.POLARITIES:
        done = [r for r in results if r["group"] == "tb2" and r["point"]["pol"] == pol and r["complete"]]
        if not done:
            rows.append([POL[pol], "0", *["—"] * 5])
            continue
        lo = lambda k: min(r["values"][k] for r in done)
        hi = lambda k: max(r["values"][k] for r in done)
        rows.append([POL[pol], str(len(done)), f"{hi('q_src') * 1e9 if pol == 'pos' else lo('q_src') * 1e9:.2f}",
                     f"{lo('vpad_w_min'):.3f} / {hi('vpad_w_max'):.3f}",
                     f"{lo('vprot_w_min'):.3f} / {hi('vprot_w_max'):.3f}",
                     f"{lo('vrail_w_min'):.3f} / {hi('vrail_w_max'):.3f}",
                     f"{lo('vcore_w_min'):.3f} / {hi('vcore_w_max'):.3f}"])
    return rows


def write_record(record: Path) -> None:
    data = json.loads((record / "results.json").read_text())
    results, env, manifest = data["results"], data["environment"], data["manifest"]
    tb2 = [r for r in results if r["group"] == "tb2"]
    incomplete = [r for r in tb2 if not r["complete"]]
    tables = {pol: graded_checks(results, pol) for pol in eb.POLARITIES}
    failed = [f"{POL[pol]}: {row[0]}" for pol, rows in tables.items() for row in rows if row[6] == "FAIL"]
    status = "FAIL" if failed else "INCOMPLETE" if incomplete else "pass"
    prov = gc.provenance({})
    jobs = "; ".join(f"`{j['job_id']}` ({j['instance_type']}, {j['state']}, runner klt `{j['runner_klt_version']}`)"
                     for j in env["jobs"]) or "not recorded"
    dut = "; ".join(f"`design/{k}` sha256 `{v}`" for k, v in manifest["dut_sha256"].items())
    started = record.name[:15]

    out = [f"# {record.name}", "",
           f"**Status**: {status} (exploratory: limits are proposed)",
           "**Experiment**: TB.2 `esd_pad`, `io_gpio` with `io_clamp_vddio`, unpowered, one ESD.4 pulse at `PAD` "
           "in each polarity; NC.3",
           f"**Started (UTC)**: {started}",
           f"**Spec revision**: `spec/io-ring.md` at `{prov['spec_rev']}` (sha256 `{manifest['spec_sha256']}`; "
           "limits proposed, DR-0001 partial ratification for stimuli and methods)",
           f"**DUT**: {dut}",
           f"**Repo commit**: `{manifest['git_head'][:7]}`; klt `{env['klt_version']}`; ngspice "
           f"`{env['engine_version']}`; PDK release pin `{prov['pin']}`, worker stamp "
           f"`{json.dumps(env['worker_pdk'])}`; OSDI `{prov['osdi']}`",
           f"**Fleet jobs**: {jobs}",
           "**Claim**: " + (("FAILED: " + "; ".join(failed) + ".") if failed else status + "."),
           "**No ESD rating is claimed** (ESD.10). `io_ana` and `io_ana_lc` do not exist and are not covered.",
           "", "## Commands", "",
           "```", "sim/gpio-esd/run.sh gen && sim/gpio-esd/run.sh run && sim/gpio-esd/run.sh collect   # one batch job, --wait-for-capacity", "```",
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
    if incomplete:
        out += ["", "An incomplete transient fails the bench. Its stress-window values grade nothing:", ""]
        out += [f"- `{r['id']}`: " + (f"stops at {r['tlast_s'] * 1e9:.1f} ns " if r["tlast_s"] else "did not finish ")
                + f"({r['reason']})" for r in incomplete]
    for pol in eb.POLARITIES:
        out += ["", f"## {POL[pol].capitalize()} stress", "",
                gc.table(["Check", "Worst", "Limit", "Margin", "Worst at", "Failing runs", "Verdict"], tables[pol])]
    out += ["", "## Pulse, pad, protected node and rails (0–110 ns, min / max over completed runs)", "",
            gc.table(["Polarity", "Runs", "Delivered (nC)", "`PAD` (V)", "`rxi` (V)", "`VDDIO`−`VSSIO` (V)",
                      "`VDD`−`VSS` (V)"], protected_rows(results)),
            "", "Delivered charge is signed into `PAD`. `VDD` and `VSS` float; the last column is the core-rail "
            "charging section 8 asks to expose.",
            "", "## Negative control NC.3 (clamp width ÷ 10)", "",
            gc.table(["Polarity", "Point", "Rail peak healthy → faulted (V)",
                      "Voltage checks the healthy run passes and the fault fails", "Checks the healthy run fails",
                      "Outcome"], control_rows(results)),
            "", "Section 8.1 accepts a healthy run as evidence only if it meets its limits. Where the healthy run "
            "fails other checks, the control shows that the named check can tell the two apart, and it does not "
            "turn the healthy run into passing evidence.",
            "", "## Where the pulse goes (typ/typ; model alterations are diagnosis, not evidence for any row)", "",
            "`rs0` sets the series resistance of the six `dantenna` / `dpantenna` diode models to 0; `tt1p` sets "
            "the `dantenna` transit time to the `dpantenna` value. Charges are 0–110 ns; driver charges are "
            "magnitudes, both slices, of the PMOS (positive) or NMOS (negative).", "",
            gc.table(["Polarity", "Point", "Alteration", "Primary diode (nC)", "Clamp channel (nC)",
                      "Driver channel (nC)", "Driver junction (nC)", "`PAD` peak (V)", "Ran to 1 µs"],
                     path_rows(results)),
            "", "## Model limitations (section 6.1)", "",
            "- ESD diodes have no corner and no mismatch model.",
            "- IHP describes `dantenna` and `dpantenna` as models for reverse bias. TB.2 forward-biases them. The "
            "upper `dpantenna` model omits forward bipolar action. **Current division and pad peaks here are model "
            "estimates without high-current validation.**",
            f"- As pinned, the models' area and perimeter series resistances give about "
            f"{PRIMARY_RS_OHM['dantenna'] / 1e3:.1f} kΩ (`dantenna`) and {PRIMARY_RS_OHM['dpantenna'] / 1e3:.1f} kΩ "
            "(`dpantenna`) for a 7 µm × 10 µm primary diode, so at amperes the diode branch carries almost nothing "
            "and `PAD` rises until the output driver conducts.",
            "- The HV MOS models do not represent snapback or breakdown: a device shown here at 14 V across it "
            "would not survive as simulated. The bond pad has no model.",
            "", "## Failures and proposed correction", ""]
    if failed:
        out += ["Each FAIL row above is recorded as a failure of its proposed limit. No limit is changed.",
                "",
                "**Proposed correction for #17** (by decision record): the forward, high-current behaviour of the "
                "two antenna diodes needs a basis the pinned models do not give: measured or TLP data, or a "
                "documented forward model, with its own simulation-model decision. Until then TB.2 cannot "
                "distinguish a weak pad design from the model's series resistance. The `rs0` rows above are not "
                "that basis: they remove the resistance altogether, which no real diode does. Re-sizing the "
                "primary diodes against this model is not proposed: bringing about 2 kΩ down to the order of 1 Ω "
                "would take diodes some thousand times larger, sized to a term IHP does not offer for forward use."]
    else:
        out += ["No check failed."]
    (record / "record.md").write_text("\n".join(out) + "\n")
