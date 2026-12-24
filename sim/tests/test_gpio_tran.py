"""Hermetic tests of the transient GPIO bench (sim/gpio-tran): the GE.5 edge-by-edge rule, the
requests and the collector on synthetic reports. No PDK, no ngspice."""

import gzip
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SIM = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SIM))
sys.path.insert(0, str(SIM / "gpio-tran"))
import gpio_common as g  # noqa: E402


def _load(module_name: str, file_name: str):
    """A bench module under a name of its own: both benches have a `collect.py`."""
    spec = importlib.util.spec_from_file_location(module_name, SIM / "gpio-tran" / f"{file_name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


collect = _load("tran_collect", "collect")
gen = collect.gen

PERIOD, SETTLE = gen.PERIOD_S, gen.SETTLE_PERIODS * gen.PERIOD_S
#: every device-differential expression a toggle report carries.
STRESS_NAMES = [f"{d}_{dev['instance'].replace('.', '_')}" for dev in g.mos_devices() for d, _, _ in g.DIFFERENTIALS]


def toggle_point(s_rise, s_fall, d_up, d_dn, status="pass", **extra):
    values = {"dest_max": 2.97, "dest_min": 0.0, **extra}
    measurements = [{"name": k, "value": v} for k, v in values.items()]
    for name, series in (("s_rise", s_rise), ("s_fall", s_fall), ("d_up", d_up), ("d_dn", d_dn)):
        measurements.append({"name": name, "value": len(series), "crossings": {"times": list(series), "edges": []}})
    corner = {"status": status, "process": "ss", "temperature_c": 125.0,
              "supply_v": {"vvdd": 1.08, "vvddio": 2.97}, "measurements": measurements}
    return g.Point("ss_125C_ll", corner)


def stimulus(periods=gen.CHECK_PERIODS + 1):
    rises = [SETTLE + k * PERIOD + 0.25e-9 for k in range(periods)]
    falls = [SETTLE + k * PERIOD + PERIOD / 2 + 0.25e-9 for k in range(periods)]
    return rises, falls


class Ge5Rule(unittest.TestCase):
    def test_every_half_cycle_crossed_is_a_pass_with_its_delay_and_margin(self):
        rises, falls = stimulus()
        up = [t + 3e-9 for t in rises[:-1]]
        down = [t + 2e-9 for t in falls[:-1]]
        r = collect.ge5(toggle_point(rises, falls, up, down))
        self.assertEqual((r["verdict"], r["missed"]), ("pass", []))
        self.assertAlmostEqual(r["delay_max"], 3e-9)
        self.assertAlmostEqual(r["slack_min"], PERIOD / 2 - 3e-9)

    def test_a_late_crossing_is_a_missing_half_cycle(self):
        rises, falls = stimulus()
        up = [t + 3e-9 for t in rises[:-1]]
        down = [t + 2e-9 for t in falls[:-1]]
        up[7] = falls[7] + 0.5e-9          # after the next stimulus edge: too late for its half-cycle
        r = collect.ge5(toggle_point(rises, falls, up, down))
        self.assertEqual(r["verdict"], "FAIL")
        self.assertEqual(r["missed"], ["up in period 7"])

    def test_a_missing_crossing_fails_and_the_rest_are_still_timed(self):
        rises, falls = stimulus()
        up = [t + 3e-9 for t in rises[:-1]]
        down = [t + 2e-9 for t in falls[:-1]]
        del down[3]
        r = collect.ge5(toggle_point(rises, falls, up, down))
        self.assertEqual(r["verdict"], "FAIL")
        self.assertEqual(r["missed"], ["down in period 3"])
        self.assertAlmostEqual(r["delay_max"], 3e-9)

    def test_without_a_run_or_the_stimulus_series_it_is_not_run(self):
        rises, falls = stimulus()
        self.assertEqual(collect.ge5(toggle_point(rises, falls, [], [], status="error"))["verdict"], "not run")
        short = toggle_point(rises[:-5], falls, [], [])
        self.assertEqual(collect.ge5(short)["verdict"], "not run")


class Requests(unittest.TestCase):
    def test_ramps_cover_the_45_paired_corners_and_read_pad_at_the_din_mid_crossings(self):
        points, rails = 0, set()
        for code in g.PAIRED:
            req, body = gen.ramp(code, "x", False)
            points += g.expected_points(req)
            rails.add(tuple(req["corners"]["supply_v"][k][0] for k in ("vvdd", "vvddio")))
            vdd = g.SUPPLIES[code][0]
            self.assertIn(f"WHEN v(din)={vdd / 2:g} RISE=1", req["measurements"][0]["spice"])
            self.assertIn(f"WHEN v(din)={vdd / 2:g} FALL=1", req["measurements"][1]["spice"])
            self.assertEqual(req["measurements"][2]["spice"], ".meas tran hyst PARAM='vih - vil'")
            self.assertEqual([m["limits"] for m in req["measurements"][:3]],
                             [{"max": g.VIH_MAX_V}, {"min": g.VIL_MIN_V}, {"min": g.HYST_MIN_V}])
            self.assertTrue(all(m["on_unreached"] == "null" for m in req["measurements"][:2]))
            self.assertIn(f"VPAD pad vssio PWL(0 0 {gen.RAMP_HALF_S:g} {g.SUPPLIES[code][1]:g} {2 * gen.RAMP_HALF_S:g} 0", body)
            self.assertEqual(req["analysis"]["args"], gen.RAMP_TRAN)
        self.assertEqual((points, rails), (45, set(g.SUPPLIES[c] for c in g.PAIRED)))

    def test_the_toggle_points_are_the_two_the_issue_names(self):
        for name, corner in (("tog_out_ll", "ss_125C_ll"), ("tog_in_ll", "ss_125C_ll"),
                             ("tog_out_hl", "sf_m40C_hl"), ("tog_in_hl", "sf_m40C_hl")):
            req, body = gen.REQUESTS[name][0](*gen.REQUESTS[name][1:], "x", False)
            process, temperature, code = g.parse_corner_name(corner)
            c = req["corners"]
            self.assertEqual(([p["name"] for p in c["process"]], c["temperature_c"], c["supply_v"]),
                             ([process], [temperature], {"vvdd": [g.SUPPLIES[code][0]], "vvddio": [g.SUPPLIES[code][1]]}), name)
            self.assertEqual(g.expected_points(req), 1)
            self.assertIn(corner, body.splitlines()[0])
            self.assertIn("CPAD pad vssio 20p", body)
            self.assertIn("XDUT pad din dout oe pd drv vdd vss vddio vssio io_gpio", body)

    def test_edges_meet_the_ge5_limits_and_keep_a_fifty_percent_duty_cycle(self):
        self.assertLessEqual(0.8 * gen.OUT_EDGE_S, 1e-9)
        self.assertLessEqual(0.8 * gen.IN_EDGE_S, 2e-9)
        for edge in (gen.OUT_EDGE_S, gen.IN_EDGE_S):
            words = gen.pulse(0, 1.0, edge).strip("PULSE()").split()
            self.assertEqual((words[0], words[1]), ("0", "1"))
            delay, rise, fall, width, period = (float(w) for w in words[2:])
            self.assertEqual((delay, rise, fall, period), (0, edge, edge, PERIOD))
            self.assertAlmostEqual(rise / 2 + width + fall / 2, PERIOD / 2)   # high time, timed at 50 %

    def test_the_checked_window_is_80_periods_after_20(self):
        self.assertEqual((gen.SETTLE_PERIODS, gen.CHECK_PERIODS), (20, 80))
        req, _ = gen.toggle("out", "ll", "x", False)
        x = {m["name"]: m["crossings"] for m in req["measurements"] if "crossings" in m}
        self.assertEqual((x["s_rise"]["from"], x["d_dn"]["to"]), ("%g" % gen.CHECK_FROM_S, "%g" % gen.CHECK_TO_S))
        self.assertAlmostEqual(gen.CHECK_TO_S - gen.CHECK_FROM_S, (gen.CHECK_PERIODS + 1) * PERIOD)
        self.assertGreater(float(req["analysis"]["args"].split()[1]), gen.CHECK_TO_S)

    def test_crossings_follow_the_supplies_and_the_stress_expressions_cover_every_device(self):
        req, _ = gen.toggle("in", "hl", "x", False)
        x = {m["name"]: m["crossings"] for m in req["measurements"] if "crossings" in m}
        self.assertEqual((x["s_rise"]["signal"], x["s_rise"]["level"]), ("v(pad)", {"frac_of": "vvddio", "fraction": 0.5}))
        self.assertEqual((x["d_up"]["signal"], x["d_up"]["level"]), ("v(din)", {"frac_of": "vvdd", "fraction": 0.9}))
        self.assertEqual((x["d_dn"]["signal"], x["d_dn"]["level"], x["d_dn"]["edge"]), ("v(din)", {"frac_of": "vvdd", "fraction": 0.1}, "fall"))
        stress = [m for m in req["measurements"] if m["name"].startswith(("vgs_", "vgd_", "vds_"))]
        devices = g.mos_devices()
        self.assertEqual(len(stress), 3 * len(devices))
        for m in stress:
            self.assertIn("vecmax(abs(v(", m["expr"])
            self.assertNotIn(".", m["name"])
        gates = [m for m in stress if not m["name"].startswith("vds_")]
        self.assertTrue(all(m["limits"]["max"] in (g.HV_GATE_MAX_V, g.LV_GATE_MAX_V) for m in gates))
        drains = [m for m in stress if m["name"].startswith("vds_") and "limits" in m]
        self.assertTrue(all(m["limits"]["max"] == g.HV_DRAIN_MAX_V for m in drains))
        self.assertTrue(all("lv" not in m["name"] for m in drains))
        self.assertTrue(all("limits" not in m for m in stress if m["name"].startswith("vds_") and "lv" in m["name"]))

    def test_output_and_input_paths_set_the_controls_the_row_names(self):
        _, out_body = gen.toggle("out", "ll", "x", False)
        _, in_body = gen.toggle("in", "ll", "x", False)
        words = lambda body: {l.split()[0]: l.split() for l in body.splitlines() if l[:1] in ("V", "C")}
        out_c, in_c = words(out_body), words(in_body)
        self.assertEqual((out_c["VOE"][3], out_c["VDRV"][3], out_c["VPD"][3]), ("1.08", "1.08", "0"))
        self.assertEqual(out_c["VDOUT"][3:5], ["PULSE(0", "1.08"])
        self.assertEqual((in_c["VOE"][3], in_c["VDRV"][3], in_c["VPD"][3], in_c["VDOUT"][3]), ("0", "0", "0", "0"))
        self.assertEqual(in_c["VPAD"][3:5], ["PULSE(0", "2.97"])

    def test_fleet_and_local_requests_partition_the_bench(self):
        self.assertEqual((gen.FLEET, gen.LOCAL), (("ramp_ll", "ramp_nn", "ramp_hh"),
                                                  ("tog_in_hl", "tog_in_ll", "tog_out_hl", "tog_out_ll")))
        self.assertEqual(sorted(gen.FLEET + gen.LOCAL), sorted(gen.REQUESTS))
        for name in gen.LOCAL:
            self.assertEqual(gen.REQUESTS[name][0], gen.toggle)


class FractionRow(unittest.TestCase):
    """Rows whose limit is a fraction of each corner's own rail."""

    def point(self, name, vdd, value):
        return g.Point(name, {"status": "pass", "supply_v": {"vvdd": vdd},
                              "measurements": [{"name": "din", "value": value}]})

    def row(self, mode, fraction, *points):
        points = [self.point(*p) for p in points]
        forward = collect.frac_row("DIN", points, "din", mode, fraction)
        self.assertEqual(forward, collect.frac_row("DIN", points[::-1], "din", mode, fraction))
        return forward[1], forward[4], forward[5]

    def test_an_aborted_point_is_not_graded_on_its_partial_waveform(self):
        """A corner whose transient aborted leaves expression values from before the
        abort; they are not a reading of the whole run."""
        aborted = g.Point("cut", {"status": "error", "supply_v": {"vvdd": 1.32},
                                  "measurements": [{"name": "din", "value": 0.0}]})
        good = self.point("good", 1.08, 1.08)
        row = collect.frac_row("DIN", [aborted, good], "din", "min", 0.9)
        self.assertEqual((row[1], row[4], row[5]), ("1.08 V", "`good`", "pass"))
        only = collect.frac_row("DIN", [aborted], "din", "min", 0.9)
        self.assertEqual(only[5], "not run")

    def test_an_aborted_point_cannot_bind_a_crossing_row(self):
        """The receiver thresholds go through the row shared by both benches; a
        crossing read before an abort must not become the binding corner."""
        aborted = g.Point("cut", {"status": "error", "measurements": [{"name": "vil", "value": 0.01}]})
        good = g.Point("good", {"status": "pass", "measurements": [{"name": "vil", "value": 1.0}]})
        row = g.row("VIL", [aborted, good], "vil", "min", 0.8)
        self.assertEqual((row[1], row[4], row[5]), ("1", "`good`", "pass"))
        self.assertEqual(g.row("VIL", [aborted], "vil", "min", 0.8)[5], "not run")

    def test_one_violating_corner_fails_a_max_row(self):
        self.assertEqual(self.row("max", 0.1, ("bad", 1.08, 0.5), ("good", 1.32, -0.001)),
                         ("0.5 V", "`bad`", "FAIL"))

    def test_one_violating_corner_fails_a_min_row(self):
        self.assertEqual(self.row("min", 0.9, ("good", 1.08, 1.08), ("bad", 1.32, 0.5)),
                         ("0.5 V", "`bad`", "FAIL"))

    def test_the_limit_is_taken_at_each_corners_own_rail(self):
        # 0.12 V is within 0.1 of 1.32 V; the smaller 0.11 V is over 0.1 of 1.08 V.
        self.assertEqual(self.row("max", 0.1, ("low_rail", 1.08, 0.11), ("high_rail", 1.32, 0.12)),
                         ("0.11 V", "`low_rail`", "FAIL"))


class Collector(unittest.TestCase):
    """The whole collector on synthetic reports."""

    def write_reports(self, record: Path, reports: dict[str, dict]) -> None:
        environment = {"netlist_closure": [{"path": "design/io_gpio.spice", "scope": "repo",
                                            "sha256": g.design_sha256()}]}
        for name, report in reports.items():
            (record / "klt" / name).mkdir(parents=True)
            (record / "klt" / name / "report.json.gz").write_bytes(
                gzip.compress(json.dumps(dict(report, environment=environment)).encode("utf-8"), mtime=0))

    def collect_record(self, ramp=(), toggles=None) -> str:
        reports = {}
        for code in g.PAIRED:
            points = [(p, t, point) for p, t, point in ramp if point["code"] == code]
            if not points:
                continue
            vdd, vddio = g.SUPPLIES[code]
            reports[f"ramp_{code}"] = {"corners": [
                {"status": "pass", "process": p, "temperature_c": t, "supply_v": {"vvdd": vdd, "vvddio": vddio},
                 "measurements": [{"name": k, "value": v} for k, v in
                                  dict({"vih": 1.7, "vil": 1.1, "hyst": 0.6, "din_max": vdd, "din_min": 0.0}, **point).items()
                                  if k != "code"]}
                for p, t, point in points]}
        reports.update({name: {"corners": [point.corner]} for name, point in (toggles or {}).items()})
        with tempfile.TemporaryDirectory() as tmp:
            sim = Path(tmp)
            record = sim / "corners" / "20260101-000000-abc"
            record.mkdir(parents=True)
            self.write_reports(record, reports)
            for name in gen.REQUESTS:
                (record / f"{name}.json").write_text(json.dumps(gen.REQUESTS[name][0](*gen.REQUESTS[name][1:], "x", False)[0]))
            (sim / "toolchain.json").write_text('{"pdk_version": "0.3.0"}')
            libs = g.model_libs()
            with mock.patch.object(g, "SIM_DIR", sim), mock.patch.object(g, "model_libs", lambda: libs), \
                    mock.patch.object(sys, "argv", ["collect.py", str(record), str(record / "klt")]), \
                    mock.patch("sys.stdout", new_callable=io.StringIO):
                collect.main()
            return (sim / "gpio-tran" / "records" / f"{record.name}.md").read_text()

    def ramp(self, **point):
        return [(p, t, {"code": code, **point}) for code in g.PAIRED for p in g.PROCESS for t in g.TEMPERATURES_C]

    def toggles(self, **series):
        rises, falls = stimulus()
        out = {}
        for name in gen.LOCAL:
            hl = name.endswith("hl")
            corner = {"sf_m40C_hl": ("sf", -40.0), "ss_125C_ll": ("ss", 125.0)}["sf_m40C_hl" if hl else "ss_125C_ll"]
            point = toggle_point(*series.get(name, (rises, falls, [t + 2e-9 for t in rises[:-1]], [t + 2e-9 for t in falls[:-1]])))
            point.name = "sf_m40C_hl" if hl else "ss_125C_ll"
            point.corner.update(process=corner[0], temperature_c=corner[1],
                                supply_v=dict(zip(("vvdd", "vvddio"), g.SUPPLIES[name[-2:]])))
            point.corner["measurements"] += [{"name": key, "value": 1.0} for key in STRESS_NAMES]
            out[name] = point
        return out

    def test_a_full_passing_record(self):
        text = self.collect_record(self.ramp(), self.toggles())
        self.assertIn("**Status**: pass", text)
        self.assertIn("met at every point graded: GE.3, GE.4, GE.5 at `ss_125C_ll`, both paths, GE.5 at `sf_m40C_hl`, "
                      "both paths, ESD.6 / ESD.7 (switching), ESD.8 (switching).", text)
        self.assertEqual(text.count("| pass | 45 points |"), 5)
        self.assertEqual(text.count("all 160 half-cycles crossed"), 4)
        self.assertIn("- Every request has a complete report.", text)
        rows = text.split("## Rows", 1)[1].split("## Switching extrema", 1)[0]
        for line in rows.splitlines():
            if line.startswith("| ") and "---" not in line and not line.startswith(("| Row |", "| Run |")):
                self.assertIn(" | pass |", line)

    def test_a_late_output_crossing_fails_ge5_and_the_status(self):
        rises, falls = stimulus()
        up, down = [t + 2e-9 for t in rises[:-1]], [t + 2e-9 for t in falls[:-1]]
        late = (rises, falls, [falls[0] + 1e-9] + up[1:], down)
        text = self.collect_record(self.ramp(), self.toggles(tog_out_ll=late, tog_out_hl=late))
        self.assertIn("**Status**: FAIL", text)
        self.assertIn("FAILED: GE.5 at `ss_125C_ll`, both paths, GE.5 at `sf_m40C_hl`, both paths", text)
        self.assertIn("| `tog_out_ll`: output path, `DOUT` -> `PAD` | `ss_125C_ll` | 1 of 160 half-cycles missed", text)
        self.assertIn("all 160 half-cycles crossed | delay 2.000 ns", text)
        self.assertEqual(text.count("| FAIL |"), 2)

    def test_without_reports_nothing_is_a_pass(self):
        text = self.collect_record()
        self.assertIn("**Status**: INCOMPLETE", text)
        self.assertIn("not established (no or partial data): GE.3, GE.4, GE.5", text)
        self.assertIn("No report for: `ramp_hh`, `ramp_ll`, `ramp_nn`.", text)
        self.assertIn("No report for: `tog_in_hl`, `tog_in_ll`, `tog_out_hl`, `tog_out_ll`", text)
        self.assertNotIn("| pass |", text.split("## Switching extrema", 1)[0])

    def test_a_partial_matrix_is_incomplete_not_a_pass(self):
        text = self.collect_record(self.ramp()[:40], self.toggles())
        self.assertIn("**Status**: INCOMPLETE", text)
        self.assertIn("| incomplete | 40 points |", text)
        self.assertIn("met at every point graded: GE.5 at `ss_125C_ll`, both paths", text)
        self.assertIn("Fewer points ran than requested: `ramp_hh`.", text)

    def test_a_corner_whose_receiver_never_switched_fails_ge3(self):
        text = self.collect_record(self.ramp(vih=None, vil=None))
        ge3 = [l.strip("| ").split(" | ")[5] for l in text.splitlines()
               if l.startswith(("| VIH", "| VIL", "| hysteresis"))]
        self.assertEqual(ge3, ["FAIL", "FAIL", "FAIL"])
        self.assertIn("DIN never crossed 50 % of `VDD`", text)
        self.assertIn("**Status**: FAIL", text)

    def test_the_stress_table_grades_each_family_and_names_the_binding_run(self):
        toggles = self.toggles()
        pad_n = next(d for d in g.mos_devices() if d["instance"] == "xdut.xslb.xmn_pad")
        stem = pad_n["instance"].replace(".", "_")
        toggles["tog_out_hl"].corner["measurements"] += [{"name": f"vgd_{stem}", "value": 3.63},
                                                          {"name": f"vgs_{stem}", "value": 2.97},
                                                          {"name": f"vds_{stem}", "value": 2.97}]
        text = self.collect_record(self.ramp(), toggles)
        line = next(l for l in text.splitlines() if l.startswith(f"| `{pad_n['instance']}`"))
        self.assertIn("| 2.9700 | 3.6300 | 2.9700 |", line)
        self.assertIn("3.3 (ESD.6), 5.3 (ESD.7) | -0.3300 V gate, +2.3300 V drain | tog_out_hl | FAIL |", line)
        self.assertIn("**Recorded as a failure of ESD.6**: 1 device(s) exceed", text)
        self.assertIn("FAILED: ESD.6 / ESD.7 (switching)", text)


if __name__ == "__main__":
    unittest.main()
