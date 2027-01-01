"""Hermetic tests of the GPIO bench helpers (sim/gpio_common.py, sim/gpio-dc). No PDK, no ngspice."""

import importlib.util
import sys
import unittest
from pathlib import Path

SIM = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SIM))
sys.path.insert(0, str(SIM / "gpio-dc"))
import gpio_common as g  # noqa: E402
import collect  # noqa: E402

spec = importlib.util.spec_from_file_location("gen_requests", SIM / "gpio-dc" / "gen_requests.py")
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)
tran_spec = importlib.util.spec_from_file_location("gpio_tran_gen_requests", SIM / "gpio-tran" / "gen_requests.py")
tran_gen = importlib.util.module_from_spec(tran_spec)
tran_spec.loader.exec_module(tran_gen)


class Corners(unittest.TestCase):
    def test_names_follow_pvt6(self):
        self.assertEqual(g.corner_name("ss", 125.0, "ll"), "ss_125C_ll")
        self.assertEqual(g.corner_name("sf", -40.0, "hl"), "sf_m40C_hl")
        self.assertEqual(g.parse_corner_name("sf_m40C_hl"), ("sf", -40.0, "hl"))

    def test_matrices(self):
        self.assertEqual(g.SUPPLIES["hl"], (1.08, 3.63))
        self.assertEqual(g.SUPPLIES["lh"], (1.32, 2.97))

    def test_bundles_carry_both_mos_files_resistor_and_diodes(self):
        sections = g.sections("ff", "wcs")
        self.assertEqual([s["section"] for s in sections], ["mos_ff", "mos_ff", "res_wcs", "cap_typ", "dio_tt"])
        self.assertEqual({Path(s["lib"]).name for s in sections},
                         {"cornerMOSlv.lib", "cornerMOShv.lib", "cornerRES.lib", "cornerCAP.lib", "cornerDIO.lib"})

    def test_osdi_list_is_the_pins(self):
        self.assertEqual([Path(o["pdk_relative"]).name for o in g.osdi_preload()],
                         [Path(p).name for p in g.model_libs()["osdi"]])


class Devices(unittest.TestCase):
    PINS = ["pad", "din", "dout", "oe", "pd", "drv", "vdd", "vss", "vddio", "vssio"]

    def setUp(self):
        self.dev = g.design_devices(self.PINS)

    def test_every_device_has_a_model_and_its_terminals(self):
        self.assertGreater(len(self.dev), 60)
        for d in self.dev:
            self.assertIn(d["model"], g.PINS)
            self.assertEqual(set(d["nodes"]), set(g.PINS[d["model"]]))

    def test_bodies_follow_the_grounds(self):
        for d in self.dev:
            b = d["nodes"].get("b")
            if b is None or ".xds." in d["instance"]:
                continue   # io_gpio_downshift is powered from the core rails by design
            if d["model"] == "sg13_hv_nmos":
                self.assertEqual(b, "vssio")
            elif d["model"] == "sg13_hv_pmos":
                self.assertEqual(b, "vddio")
            elif d["model"] == "sg13_lv_nmos":
                self.assertEqual(b, "vss")
            else:
                self.assertEqual(b, "vdd")

    def test_hv_devices_use_the_spec_lengths(self):
        hv = [d for d in self.dev if d["model"].startswith("sg13_hv")]
        self.assertGreater(len(hv), 40)
        for d in hv:
            floor = 0.6 if d["model"] == "sg13_hv_nmos" else 0.5
            self.assertGreaterEqual(float(d["params"]["l"].rstrip("u")), floor, msg=d["instance"])

    def test_parameters_resolve_through_defaults_and_overrides(self):
        subckts = g.parse_netlist("\n".join([
            ".subckt leaf d g s b l=0.6u", "XM d g s b sg13_hv_nmos w=1u l={l}", ".ends",
            ".subckt top d g s b ls=0.3u", "XA d g s b leaf", "XB d g s b leaf l={ls}", ".ends"]))
        got = {d["instance"]: d["params"]["l"] for d in g.devices(subckts, "top", "X", ["d", "g", "s", "b"])}
        self.assertEqual(got, {"x.xa.xm": "0.6u", "x.xb.xm": "0.3u"})

    def test_diode_polarity(self):
        by = {d["instance"]: d for d in self.dev}
        self.assertEqual(by["xdut.xdpu"]["nodes"], {"anode": "pad", "cathode": "vddio"})
        self.assertEqual(by["xdut.xdpl"]["nodes"], {"anode": "vssio", "cathode": "pad"})
        self.assertEqual(by["xdut.xrx.xdsu"]["nodes"]["cathode"], "vddio")
        self.assertEqual(by["xdut.xrx.xdsl"]["nodes"]["anode"], "vssio")

    def test_hierarchical_names_are_ngspice_names(self):
        self.assertIn("xdut.xs_na.xmpd_a", {d["instance"] for d in self.dev})
        self.assertEqual(next(d for d in self.dev if d["instance"] == "xdut.xs_na.xmpd_a")["nodes"]["g"],
                         "xdut.xs_na.nli")


class Grading(unittest.TestCase):
    def corner(self, name, values, status="pass"):
        supply = {"vvdd": 1.08, "vvddio": 3.63}
        return collect.Point(name, {"status": status, "supply_v": supply, "process": "sf",
                                    "temperature_c": -40.0,
                                    "measurements": [{"name": k, "value": v} for k, v in values.items()]})

    def test_not_run_is_never_a_pass(self):
        self.assertIsNone(worst := collect.worst([], "vol_w", "max")[1])
        self.assertEqual(collect.row("VOL", [], "vol_w", "max", 0.4)[5], "not run")

    def test_worst_picks_the_binding_point(self):
        pts = [self.corner("a", {"vol_w": 0.1}), self.corner("b", {"vol_w": 0.3})]
        p, v = collect.worst(pts, "vol_w", "max")
        self.assertEqual((p.name, v), ("b", 0.3))
        self.assertEqual(collect.row("VOL", pts, "vol_w", "max", 0.4)[:3], ["VOL", "0.3", "0.4"])

    def test_base_name_strips_the_resistor_corner(self):
        self.assertEqual(collect.base_name("tt_25C_nn_bcs"), "tt_25C_nn")
        self.assertEqual(collect.base_name("tt_25C_nn"), "tt_25C_nn")
        corner = {"process": "tt_wcs", "temperature_c": -40.0, "supply_v": {"vvdd": 1.08, "vvddio": 2.97}}
        self.assertEqual(collect.point_name("force_ll", corner), "tt_m40C_ll_wcs")
        self.assertEqual(collect.point_name("ge9_hl", {"process": "sf", "temperature_c": -40.0,
                                                         "supply_v": {"vvdd": 1.08, "vvddio": 3.63}}), "sf_m40C_hl")


def force_point(name, nodes, status="pass"):
    values = {f"{step}.{gen.node_name(n)}": v for step in gen.FORCE_STEPS for n, v in nodes.items()}
    return collect.Point(name, {"status": status,
                                "measurements": [{"name": k, "value": v} for k, v in values.items()]})


def spice_number(text: str) -> float:
    """A SPICE number such as `10u`, `5e-07` or `1.2`, in SI units."""
    import re
    whole, suffix = re.fullmatch(r"([0-9.]+(?:e[-+]?[0-9]+)?)([a-z]?)", text.lower()).groups()
    return float(whole) * {"": 1, "k": 1e3, "m": 1e-3, "u": 1e-6, "n": 1e-9, "p": 1e-12}[suffix]


def pwl_points(source_line: str) -> list[tuple[float, float]]:
    """(time, value) pairs of a `PWL(...)` source line, in seconds."""
    import re
    values = [spice_number(v) for v in re.search(r"PWL\((.*)\)", source_line).group(1).split()]
    return list(zip(values[::2], values[1::2]))


def gzip_compress(data: str) -> bytes:
    import gzip
    import io
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(data.encode("utf-8"))
    return buf.getvalue()


class Stress(unittest.TestCase):
    def setUp(self):
        self.subckts = g.parse_netlist(g.DESIGN.read_text(encoding="utf-8"))
        self.nodes = {n for d in g.design_devices(gen.CELL_PINS)
                      if d["model"].startswith("sg13_") for n in d["nodes"].values()}

    def test_force_requests_read_every_device_terminal(self):
        req, _ = gen.force("nn", "x", False)
        read = {m["name"] for m in req["analysis_steps"][0]["measurements"]}
        self.assertEqual({gen.node_name(n) for n in self.nodes} - read, set())

    def test_no_reading_follows_a_measurement_named_after_its_node(self):
        req, _ = gen.force("nn", "x", False)
        for step in req["analysis_steps"]:
            named = set()
            for m in step["measurements"]:
                self.assertNotIn(m["expr"], {f"v({n})" for n in named})
                named.add(m["name"])

    def test_every_device_is_graded_and_a_quiet_point_has_no_finding(self):
        stress = collect.device_stress([force_point("p", dict.fromkeys(self.nodes, 0.0))], self.subckts)
        self.assertEqual({r[-1] for r in collect.stress_table(stress)}, {"pass"})
        self.assertEqual(collect.stress_findings(stress), [])

    def test_finding_and_status_follow_the_measurement(self):
        nodes = dict.fromkeys(self.nodes, 0.0)
        nodes["pad"] = 3.63
        stress = collect.device_stress([force_point("tt_25C_hh_typ", nodes, "fail")], self.subckts)
        verdicts = [r[-1] for r in collect.stress_table(stress)]
        self.assertEqual(collect.record_status(verdicts, []), "FAIL")
        found = " ".join(collect.stress_findings(stress))
        self.assertIn("3.6300 V", found)
        self.assertIn("tt_25C_hh_typ", found)
        self.assertNotIn("ESD.8", found)

    def test_missing_data_is_neither_a_pass_nor_a_finding(self):
        stress = collect.device_stress([], self.subckts)
        verdicts = [r[-1] for r in collect.stress_table(stress)]
        self.assertEqual(set(verdicts), {"not run"})
        self.assertEqual(collect.record_status(verdicts, []), "INCOMPLETE")
        self.assertEqual(collect.stress_findings(stress), [])
        self.assertEqual(collect.claim([("ESD.6", verdicts)]), "not established (no or partial data): ESD.6.")


class Tables(unittest.TestCase):
    def test_a_literal_pipe_stays_in_its_cell(self):
        text = g.table(["max |VDS|", "Verdict"], [["ESD.7 |VDS|", "pass"], [r"max \|VGS\|", "FAIL"]])
        self.assertEqual(text.splitlines(), [r"| max \|VDS\| | Verdict |", "|---|---|",
                                             r"| ESD.7 \|VDS\| | pass |", r"| max \|VGS\| | FAIL |"])


class Intake(unittest.TestCase):
    """The report intake both GPIO collectors share: `load_reports` and `short_reports`."""

    def setUp(self):
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.record = Path(tmp.name) / "corners" / "20260101-000000-abc"
        (self.record / "klt").mkdir(parents=True)

    def report(self, name, statuses, digest="design", gz=False):
        """A report of `name` with one corner of each status, run against `digest`
        (`design`, `other` or `none`: the report omits the closure)."""
        import json
        sha = {"design": g.design_sha256(), "other": "0" * 64, "none": None}[digest]
        closure = [] if sha is None else [{"path": "design/io_gpio.spice", "scope": "repo", "sha256": sha}]
        text = json.dumps({"corners": [{"status": s} for s in statuses], "environment": {"netlist_closure": closure}})
        (self.record / "klt" / name).mkdir(exist_ok=True)
        path = self.record / "klt" / name / ("report.json.gz" if gz else "report.json")
        if gz:
            path.write_bytes(gzip_compress(text))
        else:
            path.write_text(text)

    def request(self, name, points):
        """The request file of `name`, asking for `points` corners."""
        import json
        (self.record / f"{name}.json").write_text(json.dumps(
            {"corners": {"process": ["tt"] * points, "temperature_c": [25.0], "supply_v": {"vvdd": [1.2]}}}))

    def intake(self, *names):
        reports, missing, stale = g.load_reports(self.record / "klt", list(names))
        return reports, missing, stale, g.short_reports(reports, self.record)

    def test_reports_follow_the_order_of_the_names_and_the_gzip_form_is_read_first(self):
        self.report("drive_nn", ["pass"])
        self.report("drive_ll", ["pass", "pass"], gz=True)
        self.report("drive_ll", ["pass"], digest="other")
        reports, missing, stale, short = self.intake("drive_nn", "drive_ll")
        self.assertEqual((list(reports), missing, stale, short), (["drive_nn", "drive_ll"], [], [], []))

    def test_a_missing_a_stale_and_a_closure_less_report_are_not_usable(self):
        self.report("force_nn", ["pass"], digest="other")
        self.report("ge9_nn", ["pass"], digest="none")
        reports, missing, stale, short = self.intake("drive_nn", "force_nn", "ge9_nn")
        self.assertEqual((list(reports), missing, stale, short), ([], ["drive_nn"], ["force_nn", "ge9_nn"], []))

    def test_a_partial_report_is_short_in_name_order_and_still_supplies_its_points(self):
        self.report("force_nn", ["pass", "error"])
        self.request("force_nn", 2)
        self.report("drive_ll", [])
        self.request("drive_ll", 1)
        reports, missing, stale, short = self.intake("drive_ll", "force_nn")
        self.assertEqual((list(reports), missing, stale, short), (["drive_ll", "force_nn"], [], [], ["drive_ll", "force_nn"]))

    def test_a_corner_whose_own_limit_failed_still_ran(self):
        self.report("force_nn", ["pass", "fail"])
        self.request("force_nn", 2)
        self.assertEqual(self.intake("force_nn")[3], [])

    def test_a_request_without_a_request_file_is_not_compared(self):
        self.report("force_nn", ["pass"])
        self.assertEqual(self.intake("force_nn")[3], [])


class Collector(unittest.TestCase):
    """The whole collector on a synthetic force report."""

    def collect_record(self, extra_reports=None, closure=True, requests=None) -> str:
        import json
        import tempfile
        from unittest import mock
        corner = {"status": "pass", "process": "tt_typ", "temperature_c": 25.0,
                  "supply_v": {"vvdd": 1.2, "vvddio": 3.3},
                  "measurements": [{"name": f"{s}.ipad", "value": 2e-9} for s in ("leak0", "leakm", "leakh")]}
        environment = {"netlist_closure": [{"path": "design/io_gpio.spice", "scope": "repo",
                                            "sha256": g.design_sha256()}]} if closure else {}
        with tempfile.TemporaryDirectory() as tmp:
            sim = Path(tmp)
            record = sim / "corners" / "20260101-000000-abc"
            record.mkdir(parents=True)
            for name, points in (requests or {}).items():
                (record / f"{name}.json").write_text(json.dumps(
                    {"corners": {"process": ["tt"] * points, "temperature_c": [25.0], "supply_v": {"vvdd": [1.2]}}}))
            (record / "klt" / "force_nn").mkdir(parents=True)
            (record / "klt" / "force_nn" / "report.json.gz").write_bytes(gzip_compress(json.dumps(
                {"corners": [corner], "environment": environment})))
            for name, extra in (extra_reports or {}).items():
                (record / "klt" / name).mkdir()
                (record / "klt" / name / "report.json").write_text(json.dumps(
                    {"corners": [extra], "environment": environment}))
            (sim / "toolchain.json").write_text('{"pdk_version": "0.3.0"}')
            libs = g.model_libs()
            with mock.patch.object(g, "SIM_DIR", sim), mock.patch.object(g, "model_libs", lambda: libs), \
                    mock.patch.object(sys, "argv", ["collect.py", str(record), str(record / "klt")]), \
                    mock.patch("builtins.print"):
                collect.main()
            return (sim / "gpio-dc" / "records" / f"{record.name}.md").read_text()

    def test_nc4_verdict_names_only_the_paths_the_fault_fails(self):
        def point(out_lo):
            values = {"out_lo": out_lo, "out_hi": 3.63, "din_lo": 0.0, "din_hi": 1.08}
            values.update({f"{d}_{k}": 1e-9 for d in ("iup", "irx") for k in collect.GE9_CURRENTS})
            return {"status": "pass", "process": "sf", "temperature_c": -40.0,
                    "supply_v": {"vvdd": 1.08, "vvddio": 3.63},
                    "measurements": [{"name": k, "value": v} for k, v in values.items()]}
        text = self.collect_record({"ctl4_hl": point(0.0), "nc4_hl": point(3.0)})
        verdict = next(line for line in text.splitlines() if line.startswith("**NC.4 verdict**"))
        self.assertIn("output path (up-shifter)", verdict)
        self.assertNotIn("input path", verdict)

    def test_nc4_without_the_fault_point_is_not_run(self):
        values = {"out_lo": 0.0, "out_hi": 3.63, "din_lo": 0.0, "din_hi": 1.08}
        values.update({f"{d}_{k}": 1e-9 for d in ("iup", "irx") for k in collect.GE9_CURRENTS})
        healthy = {"status": "pass", "process": "sf", "temperature_c": -40.0,
                   "supply_v": {"vvdd": 1.08, "vvddio": 3.63},
                   "measurements": [{"name": k, "value": v} for k, v in values.items()]}
        self.assertIn("**NC.4 verdict**: not run", self.collect_record({"ctl4_hl": healthy}))

    def test_leakage_is_graded_by_the_base_corner_name(self):
        text = self.collect_record()
        row = next(line for line in text.splitlines() if "VDDIO (tt_25C_nn)" in line)
        self.assertIn("2e-09 A", row)
        self.assertIn("| incomplete | 1 points |", row)     # one of the three resistor corners
        self.assertIn("**Status**: INCOMPLETE", text)
        self.assertNotIn("Recorded as a failure", text)

    def test_every_row_table_line_fills_the_header_columns(self):
        pulled = {"status": "pass", "process": "tt_typ", "temperature_c": 25.0,
                  "supply_v": {"vvdd": 1.08, "vvddio": 2.97},
                  "measurements": [{"name": "rpull", "value": 35e3}]}
        for extra, verdict in ((None, "not run"), ({"force_ll": pulled}, "incomplete")):
            rows = self.collect_record(extra).split("## Rows", 1)[1].split("**NC.4 verdict**", 1)[0]
            lines = [line for line in rows.splitlines() if line.startswith("| ")]
            self.assertEqual({len(line.strip("|").split(" | ")) for line in lines}, {7})
            ge7 = next(line for line in lines if line.startswith("| pull-down resistance"))
            self.assertEqual(ge7.strip("| ").split(" | ")[5], verdict)

    def test_a_pass_needs_the_whole_matrix(self):
        self.assertEqual(collect.need_points(["r", "", "", "", "", "pass"], 2, 3)[5], "incomplete")
        self.assertEqual(collect.need_points(["r", "", "", "", "", "pass"], 3, 3)[5], "pass")
        self.assertEqual(collect.need_points(["r", "", "", "", "", "FAIL"], 2, 3)[5], "FAIL")

    def test_an_uncoded_supply_pair_is_reported_not_raised(self):
        odd = {"status": "pass", "process": "tt_typ", "temperature_c": 25.0,
               "supply_v": {"vvdd": 1.0, "vvddio": 3.0}, "measurements": []}
        self.assertIn("Not graded, rails are not a coded supply pair: `drive_nn`",
                      self.collect_record({"drive_nn": odd}))

    def test_unlaunched_requests_are_read_from_the_set_report(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(collect.not_launched(Path(tmp)), [])
            (Path(tmp) / "set-report.json").write_text(json.dumps({"requests": [
                {"request": "/x/drive_nn.json", "error": {"code": "not_launched"}},
                {"request": "/x/ge9_nn.json", "error": None}]}))
            self.assertEqual(collect.not_launched(Path(tmp)), ["drive_nn"])

    def test_partial_not_launched_coverage_uses_the_remaining_evidence(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            klt_out = Path(tmp)
            (klt_out / "set-report.json").write_text(json.dumps({"requests": [
                {"request": "drive_nn.json", "error": {"code": "not_launched"}}]}))
            missing = ["ge9_nn", "drive_nn"]
            prefix = "- No report for: `ge9_nn`, `drive_nn`. "
            self.assertEqual(g.missing_fleet_line(klt_out, missing), prefix +
                             "No fleet launch is recorded in this bundle, and the host rules forbid running the grid "
                             "on the launching host.")
            (klt_out / "klt-sim.stderr").write_text("launch refused [batch_no_capacity]")
            self.assertEqual(g.missing_fleet_line(klt_out, missing), prefix +
                             "The batch fleet refused the launch (`batch_no_capacity`; see `klt/klt-sim.stderr`) and "
                             "the host rules forbid running the grid on the launching host.")
            self.assertIsNone(g.missing_fleet_line(klt_out, []))

    def test_record_is_written_without_klt_or_git(self):
        import os
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as empty, mock.patch.dict(os.environ, {"PATH": empty}):
            text = self.collect_record()
        self.assertIn("**Repo commit**: `unknown`; klt `not recorded`", text)
        self.assertIn("**Spec revision**: `spec/io-ring.md` at `unknown`", text)

    def test_the_gzipped_report_is_read_and_the_closure_binds_the_design(self):
        text = self.collect_record()
        self.assertIn("2e-09 A", text)
        self.assertNotIn("Ignored, run against", text)

    def test_a_report_that_does_not_name_the_design_is_not_read(self):
        text = self.collect_record(closure=False)
        self.assertIn("Ignored, run against a different design netlist or without naming it in the "
                      "report's closure: `force_nn`.", text)
        self.assertIn("**Status**: INCOMPLETE", text)
        self.assertNotIn("2e-09 A", text)

    def test_a_partial_report_is_named_and_still_supplies_its_points(self):
        """One `force_nn` corner of the two its request asks for: the record names
        the shortfall, so the point cannot stand for the whole."""
        text = self.collect_record(requests={"force_nn": 2})
        self.assertIn("Fewer points ran than requested: `force_nn`.", text)
        self.assertIn("2e-09 A", text)
        self.assertIn("**Status**: INCOMPLETE", text)
        self.assertNotIn("Every request has a complete report", text)

    def test_report_path_prefers_the_gzip_form(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertIsNone(g.report_path(root, "drive_nn"))
            (root / "drive_nn").mkdir()
            (root / "drive_nn" / "report.json").write_text("{}")
            (root / "drive_nn" / "report.json.gz").write_bytes(gzip_compress("{}"))
            self.assertEqual(g.report_path(root, "drive_nn").name, "report.json.gz")
            self.assertTrue(g.stale_design({"environment": {"netlist_closure": []}}))
            self.assertTrue(g.stale_design({"environment": {"netlist_closure": [
                {"path": "design/io_gpio.spice", "scope": "repo", "sha256": "0" * 64}]}}))
            self.assertFalse(g.stale_design({"environment": {"netlist_closure": [
                {"path": None, "scope": "external", "sha256": g.design_sha256()}]}}))


class Requests(unittest.TestCase):
    def test_every_request_is_written_with_its_body(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            gen.build(Path(tmp), sorted(gen.REQUESTS))
            for name in sorted(gen.REQUESTS):
                req = json.loads((Path(tmp) / f"{name}.json").read_text())
                self.assertTrue((Path(tmp) / f"{name}.spice").is_file())
                self.assertIn(".include", (Path(tmp) / f"{name}.spice").read_text())
                self.assertIn("io_gpio.spice", (Path(tmp) / f"{name}.spice").read_text())
                corners = req["corners"]
                if name.startswith("nc4") or name.startswith("ctl4"):
                    self.assertEqual(len(corners["process"]), 1)
                    self.assertEqual(corners["temperature_c"], [-40.0])
                self.assertIn("stage_model_inputs", req["options"])

    def test_ge9_load_is_on_vddio_and_each_shifter_has_its_own_sense(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            gen.build(Path(tmp), ["ge9_nn"])
            lines = [l.split() for l in (Path(tmp) / "ge9_nn.spice").read_text().splitlines()]
        inst = {t[0]: t for t in lines if t and t[0].startswith("X")}
        self.assertEqual(inst["XLOAD"][4:6], ["vddio", "vssio"])
        # XUP's `set` and `clr` come before its rails; VDD is up here, so both are tied off.
        self.assertEqual(inst["XUP"][3:5], ["vssio", "vssio"])
        up, rx = set(inst["XUP"][5:8:2]), set(inst["XRX"][3:6:2])
        self.assertEqual((up, rx), ({"vup", "vupio"}, {"vrx", "vrxio"}))

    def test_drive_core_inputs_follow_the_corner_vdd(self):
        points = 0
        for code in g.PAIRED:
            req, _ = gen.drive(code, "x", False)
            corners = req["corners"]
            points += g.expected_points(req)
            for step in req["analysis_steps"]:
                for vdd in corners["supply_v"]["vvdd"]:
                    for source in ("VDOUT", "VOE", "VDRV"):
                        self.assertIn(step["alter"][source], (0, vdd), msg=f"{code} {step['name']} {source}")
                self.assertEqual(step["alter"]["VOE"], g.SUPPLIES[code][0])
        self.assertEqual(points, 45)

    def test_nc4_divides_the_pull_down_by_four(self):
        wpd = float(g.subckt_default("io_gpio_upshift", "wpd").rstrip("u"))
        self.assertEqual(float(gen.NC4_PULLDOWN_W.rstrip("u")) * 4, wpd)

    def test_ge9_inputs_have_finite_edges_and_are_read_a_microsecond_after_each(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            gen.build(Path(tmp), ["ge9_nn"])
            req = json.loads((Path(tmp) / "ge9_nn.json").read_text())
            lines = (Path(tmp) / "ge9_nn.spice").read_text().splitlines()
        reads = {m["name"]: spice_number(m["spice"].split("AT=")[1].split()[0])
                 for m in req["measurements"] if " AT=" in m["spice"]}
        for source, state in (("VIN", "out"), ("VPAD", "din")):
            points = pwl_points(next(l for l in lines if l.startswith(source)))
            times = [t for t, _ in points]
            self.assertEqual(times, sorted(set(times)), msg=f"{source} has a zero-width edge")
            high, low = points[1][1], 0.0
            rise_end = next(t for t, v in points if v == high)
            fall_at = max(t for t, v in points if v == high)
            fall_end = next(t for t, v in points if t > fall_at and v == low)
            self.assertGreaterEqual(reads[f"{state}_hi"] - rise_end, gen.GE9_READ_S)
            self.assertGreaterEqual(reads[f"{state}_lo"] - fall_end, gen.GE9_READ_S)
        stop = spice_number(req["analysis"]["args"].split()[1])
        self.assertGreater(stop, max(reads.values()))

    def test_a_probe_does_not_carry_into_the_next_default_run(self):
        import contextlib
        import io
        import json
        import tempfile
        from unittest import mock

        for module, name in ((gen, "force_nn"), (tran_gen, "ramp_nn")):
            with self.subTest(request=name), tempfile.TemporaryDirectory() as tmp:
                points = {}
                for run, extra in (("probe", ["--probe", name]), ("default", [])):
                    out = Path(tmp) / run
                    with mock.patch.object(sys, "argv", ["gen_requests.py", str(out), *extra]), \
                            contextlib.redirect_stdout(io.StringIO()):
                        self.assertEqual(module.main(), 0)
                    corners = json.loads((out / f"{name}.json").read_text())["corners"]
                    points[run] = (len(corners["process"]), len(corners["temperature_c"]))
                self.assertEqual(points["probe"], (1, 1))
                self.assertGreater(min(points["default"]), 1)


if __name__ == "__main__":
    unittest.main()
