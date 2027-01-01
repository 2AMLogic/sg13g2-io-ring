"""Hermetic tests of the power-sequencing bench (sim/gpio-seq) and of the reset
wiring it checks. No PDK, no ngspice, no fleet."""

import sys
import tempfile
import unittest
from pathlib import Path

SIM = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SIM))
sys.path.insert(0, str(SIM / "gpio-seq"))
import gpio_common as g  # noqa: E402
import seq_bench as sb  # noqa: E402

SUBCKTS = g.parse_netlist(g.DESIGN.read_text(encoding="utf-8"))


class Netlist(unittest.TestCase):
    def test_every_shifter_is_forced_to_its_safe_state_by_the_detector(self):
        """With VDD down the PMOS gates go high (set) and the NMOS and pull-down
        gates low (clr)."""
        wired = {t[0].lower(): [a.lower() for a in t[3:5]]
                 for t in SUBCKTS["io_gpio"].lines if t[-1].lower() == "io_gpio_upshift"}
        self.assertEqual(sorted(wired), sorted(sb.LATCHES))
        for name, pins in wired.items():
            pmos_gate = name in ("xs_pa", "xs_pb")
            self.assertEqual(pins, ["poc", "vssio"] if pmos_gate else ["vssio", "poc"], name)

    def test_reset_devices_are_hv_and_sit_on_both_latch_nodes(self):
        devices = {d["instance"]: d for d in g.design_devices(g.GPIO_PINS)}
        for latch in sb.LATCHES:
            for dev, node, gate_pin in (("xmr_set", "lb", "set"), ("xmr_clr", "la", "clr")):
                d = devices[f"xdut.{latch}.{dev}"]
                self.assertEqual(d["model"], "sg13_hv_nmos")
                self.assertEqual(d["nodes"]["d"], f"xdut.{latch}.{node}")
                self.assertIn(d["nodes"]["g"], ("vssio", "xdut.poc"))


class Bench(unittest.TestCase):
    def test_thirty_points_per_case(self):
        self.assertEqual(len(sb.points_all()), 30)
        self.assertEqual(len(set(sb.points_all())), 30)

    def test_latch_nodes_are_only_kicked_through_a_switch_that_opens(self):
        for case in sb.CASES:
            text = sb.deck(case, "tt_25C_ll")
            touching = [l for l in text.splitlines()
                        if "xdut.xs_" in l and l[:1] not in ("s", "S") and not l.startswith(("save", "meas", "echo"))]
            self.assertEqual(touching, [], case.name)
            self.assertEqual(text.count("\nSK_"), len(sb.LATCHES) if case.seed else 0)

    def test_generate_writes_one_deck_per_case_and_point(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = sb.generate(Path(tmp), g.DESIGN, ["tt_25C_ll", "ff_125C_hh"])
            self.assertEqual(len(manifest["units"]), 2 * len(sb.CASES))
            self.assertEqual(manifest["dut_sha256"], g.design_sha256())


class Grading(unittest.TestCase):
    case = next(c for c in sb.CASES if c.name == "removal_drive_hi")

    def measurements(self):
        m = {n: 0.0 for n in sb.names_of(self.case)}
        m["armed_s"] = 40e-6
        for read, at in sb.timeline("removal")[4]:
            m[f"{read}__vddio"] = 2.97
            m[f"{read}__vdd"] = 0.0 if read.startswith("off") else 1.08
            if not read.startswith("off"):
                m[f"{read}__ipad"] = 0.03   # driving with VDD up is not graded
        return m

    def test_meets(self):
        self.assertEqual(sb.grade(self.measurements(), self.case, 2.97), [])

    def test_each_criterion_bites(self):
        for key, value, expected in (("pa", 2.97, "gate"), ("pl", 0.5, "gate"), ("off_0__ipad", -2e-6, "settled_pad"),
                                     ("over_s", 1e-6, "pad_excursion"), ("opp_s", 1e-9, "opposite"),
                                     ("armed_s", 0.0, "never_armed")):
            m = self.measurements()
            m[key] = value
            self.assertEqual(sb.grade(m, self.case, 2.97), [expected], key)


if __name__ == "__main__":
    unittest.main()
