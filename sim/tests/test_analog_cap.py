"""Hermetic tests of the analog pad netlists and the capacitance bench: no PDK, no ngspice."""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

SIM = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SIM / "analog-cap"))
sys.path.insert(0, str(SIM))

import cap_bench as bench  # noqa: E402
import gpio_common as gc  # noqa: E402

PINS = ["pad", "a", "vdd", "vss", "vddio", "vssio"]


def synthetic(device_f: float = 100e-15, added_f: float = bench.CONTROL_F) -> dict[str, float]:
    """A complete deck's measurements for a pure capacitance ``device_f``."""
    m = {name: 0.0 for name in bench.required()}
    for label, f in bench.FREQUENCIES_HZ.items():
        for cell in bench.CELLS:
            for bias in bench.BIASES:
                for variant, c in (("dut", device_f), ("ctl", device_f + added_f)):
                    m[f"im_{label}_{bench.tag(cell, bias, variant)}"] = 2 * math.pi * f * c * bench.AC_V
    return m


class Netlists(unittest.TestCase):
    def test_connectivity_is_esd1(self):
        for cell in bench.CELLS:
            sub = gc.parse_netlist((SIM.parent / "design" / f"{cell}.spice").read_text())
            self.assertEqual(sub[cell].ports, PINS)
            devs = list(gc.devices(sub, cell, "x", PINS))
            diodes = {(d["model"], d["nodes"]["anode"], d["nodes"]["cathode"])
                      for d in devs if "antenna" in d["model"]}
            self.assertEqual(diodes, {("dpantenna", "pad", "vddio"), ("dantenna", "vssio", "pad"),
                                      ("dpantenna", "a", "vddio"), ("dantenna", "vssio", "a")})
            (r,) = [d for d in devs if d["model"] == "rppd"]
            self.assertEqual(r["nodes"], {"p": "pad", "n": "a", "bulk": "vssio"})
            self.assertEqual(len(devs), sum("antenna" in d["model"] for d in devs) + 1)

    def test_low_capacitance_primary_is_half(self):
        def primaries(cell):
            sub = gc.parse_netlist((SIM.parent / "design" / f"{cell}.spice").read_text())
            return sum(d["nodes"].get("anode") == "pad" or d["nodes"].get("cathode") == "pad"
                       for d in gc.devices(sub, cell, "x", PINS) if "antenna" in d["model"])
        self.assertEqual((primaries("io_ana"), primaries("io_ana_lc")), (4, 2))


class Grading(unittest.TestCase):
    def test_reads_capacitance_and_passes_control(self):
        out = bench.evaluate(synthetic(100e-15))
        cell = out["cells"]["io_ana"]
        self.assertAlmostEqual(cell["c_f"]["1meg"]["zero"], 100e-15, delta=1e-20)
        self.assertTrue(cell["control_pass"])

    def test_control_fails_when_the_rise_is_wrong(self):
        for added in (0.0 + 1e-18, 99e-15, 101e-15):
            self.assertFalse(bench.evaluate(synthetic(added_f=added))["cells"]["io_ana"]["control_pass"])

    def test_missing_measurement_and_flipped_sign_are_refused(self):
        m = synthetic()
        del m[f"im_1g_{bench.tag('io_ana_lc', 'full', 'ctl')}"]
        with self.assertRaises(KeyError):
            bench.evaluate(m)
        with self.assertRaises(ValueError):
            bench.evaluate(synthetic(-500e-15))

    def results(self, **kw):
        return {bench.point_id(*p): bench.evaluate(synthetic(**kw)) for p in bench.POINTS}

    def test_ge8_outcomes(self):
        out = bench.ge8(self.results(device_f=100e-15))
        self.assertEqual(out["io_ana"]["outcome"], "under the limit, provisional")
        self.assertEqual(out["io_ana_lc"]["outcome"], "over the limit")     # 100 + 56.6 > 150
        self.assertEqual(bench.ge8(self.results(added_f=90e-15))["io_ana"]["outcome"], "not established")
        partial = self.results()
        partial.popitem()
        self.assertEqual(bench.ge8(partial)["io_ana"]["outcome"], "not established")


class Deck(unittest.TestCase):
    def test_plate_estimate(self):
        self.assertAlmostEqual(bench.PLATE_F, 56.628e-15, delta=1e-20)

    def test_tb7_point_and_biases(self):
        self.assertEqual(bench.NOMINAL_ID, "tt_25C_nn_res_typ")
        text = bench.deck(*bench.POINTS[0])
        for value in ("dc 0 ac 0.01", "dc 1.65 ac 0.01", "dc 3.3 ac 0.01", "ac lin 1 1e+06 1e+06"):
            self.assertIn(value, text)
        self.assertEqual(text.count("io_ana_lc\n"), 6)


if __name__ == "__main__":
    unittest.main()
