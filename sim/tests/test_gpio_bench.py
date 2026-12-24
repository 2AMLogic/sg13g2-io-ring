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


class Corners(unittest.TestCase):
    def test_names_follow_pvt6(self):
        self.assertEqual(g.corner_name("ss", 125.0, "ll"), "ss_125C_ll")
        self.assertEqual(g.corner_name("sf", -40.0, "hl"), "sf_m40C_hl")
        self.assertEqual(g.parse_corner_name("sf_m40C_hl"), ("sf", -40.0, "hl"))

    def test_matrices(self):
        self.assertEqual(len(g.paired_units()), 45)
        self.assertEqual(len(g.cross_units()), 30)
        self.assertEqual({g.unit_name(u) for u in g.paired_units() + g.cross_units()},
                         {g.corner_name(p, t, c) for p in g.PROCESS for t in g.TEMPERATURES_C
                          for c in g.PAIRED + g.CROSS})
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
        text = g.DESIGN.read_text(encoding="utf-8")
        subckts = g.parse_netlist(text)
        for sub in subckts.values():
            for tokens in sub.lines:
                if tokens[0][0].lower() != "x" or tokens[-1].lower() not in ("sg13_hv_nmos", "sg13_hv_pmos"):
                    continue
                model = tokens[-1].lower()
                length = next(a.split("=", 1)[1] for a in tokens if a.lower().startswith("l=") or a.lower().startswith("lh") or a.lower().startswith("lo"))
                length = next(a.split("=", 1)[1] for a in tokens if "=" in a and a.split("=", 1)[0].lower() in ("l", "lns", "lhn", "lons", "lsw", "lp", "lhp", "lop", "lpf"))
                floor = 0.6 if model == "sg13_hv_nmos" else 0.5
                self.assertGreaterEqual(float(length.rstrip("u")), floor, msg=f"{sub.name} {tokens[1]}")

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
        supply = {"vls": 1.08, "vlsio": 3.63, "vvdd": 1.08, "vvddio": 3.63}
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


class Requests(unittest.TestCase):
    def test_every_request_has_a_single_unit_twin_for_a_probe(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            for name in sorted(gen.REQUESTS):
                out = Path(tmp) / name
                gen.build(out, [name]) if False else None
            gen.PROBE = (None, False)
            gen.build(Path(tmp), sorted(gen.REQUESTS))
            for name in sorted(gen.REQUESTS):
                req = json.loads((Path(tmp) / f"{name}.json").read_text())
                self.assertTrue((Path(tmp) / f"{name}.spice").is_file())
                self.assertIn(".include", (Path(tmp) / f"{name}.spice").read_text())
                self.assertIn("io_gpio.spice", (Path(tmp) / f"{name}.spice").read_text())
                corners = req["corners"]
                if "units" in corners:
                    continue
                if name.startswith("nc4") or name.startswith("ctl4"):
                    self.assertEqual(len(corners["process"]), 1)
                    self.assertEqual(corners["temperature_c"], [-40.0])
                self.assertIn("stage_model_inputs", req["options"])

    def test_nc4_divides_the_pull_down_by_four(self):
        self.assertEqual(float(gen.NC4_PULLDOWN_W.rstrip("u")) * 4, 10.0)


if __name__ == "__main__":
    unittest.main()
