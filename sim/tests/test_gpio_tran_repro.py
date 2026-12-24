"""Hermetic tests of the TB.6 stall reproducer (sim/gpio-tran/repro): the deck it
writes and the variants it names. No PDK, no ngspice."""

import importlib.util
import unittest
from pathlib import Path

SIM = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("tran_repro", SIM / "gpio-tran" / "repro" / "repro.py")
repro = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(repro)
_spec2 = importlib.util.spec_from_file_location("tran_toggle_tt", SIM / "gpio-tran" / "repro" / "toggle_tt.py")
toggle_tt = importlib.util.module_from_spec(_spec2)
_spec2.loader.exec_module(toggle_tt)


class ReproDeck(unittest.TestCase):
    def test_names_the_culprit_variants_and_the_controls(self):
        self.assertEqual(sorted(repro.VARIANTS), ["baseline", "bv", "ik", "rs", "tt", "xti"])
        self.assertEqual(repro.VARIANTS["baseline"], [])
        # the three variants that clear the stall each touch only dantenna models
        for variant in ("tt", "rs", "bv"):
            for line in repro.VARIANTS[variant]:
                self.assertEqual(line.split()[0], "altermod", line)
                self.assertIn(line.split()[1], ("darea", "dperim", "dcorner"), line)

    def test_deck_is_the_receiver_gate_node_with_its_dantenna_and_one_temperature(self):
        text = repro.deck(Path("/pdk"), "../../../design/io_gpio.spice", 125.0, "tt")
        lines = text.splitlines()
        self.assertIn(".temp 125", lines)
        self.assertEqual(sum(l.startswith(".lib ") for l in lines), len(repro.MODELS))
        self.assertEqual(sum(l.startswith("pre_osdi ") for l in lines), len(repro.OSDI))
        self.assertIn("RRIN pad rxi 565", lines)
        self.assertIn("XDSL 0 rxi dantenna l=2u w=5u", lines)
        self.assertIn('.include "../../../design/io_gpio.spice"', lines)
        self.assertIn("XHY rxi rxh vddio 0 io_gpio_hyst", lines)
        # no dpantenna, no driver, no level shifter: the deck is the smallest that stalls
        self.assertFalse([l for l in lines if "dpantenna" in l or "io_gpio_upshift" in l or "driver_slice" in l])
        # the stimulus is the bench's own input-path edge
        self.assertIn("VPAD pad 0 PULSE(0 2.97 0 2.4n 2.4n 7.6n 20n)", lines)
        self.assertIn("tran 50p 1.2e-08 0 50p", lines)

    def test_variants_alter_models_only_inside_the_control_block_before_the_run(self):
        for variant in repro.VARIANTS:
            lines = repro.deck(Path("/pdk"), "x.spice", 125.0, variant).splitlines()
            control = lines[lines.index(".control") + 1:lines.index(".endc")]
            alters = [l for l in control if l.startswith("altermod")]
            self.assertEqual(alters, repro.VARIANTS[variant])
            if alters:
                self.assertLess(max(control.index(a) for a in alters), control.index("tran 50p 1.2e-08 0 50p"))
            # the netlist carries no altermod: a variant is a diagnostic, never a deck
            self.assertFalse([l for l in lines[:lines.index(".control")] if l.startswith("altermod")])

    def test_run_reports_a_timeout_as_stalled(self):
        import subprocess
        import tempfile
        from unittest import mock
        expired = subprocess.TimeoutExpired("ngspice", 1, output=b" Reference value :  1\n Reference value :  2\n")
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(subprocess, "run", side_effect=expired):
            outcome, rows = repro.run("* deck", Path(tmp), 0.01)
            self.assertEqual((outcome, rows), ("stalled", 2))
            self.assertEqual((Path(tmp) / "repro.spice").read_text(encoding="utf-8"), "* deck")

    def test_run_counts_the_rows_of_a_completed_run(self):
        import subprocess
        import tempfile
        from unittest import mock
        done = subprocess.CompletedProcess("ngspice", 0, stdout="No. of Data Rows : 254\nngspice-47 done\n", stderr="")
        aborted = subprocess.CompletedProcess("ngspice", 1, stdout="No. of Data Rows : 334\ndoAnalyses: TRAN:  Timestep too small\n", stderr="")
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(subprocess, "run", side_effect=[done, aborted]):
            self.assertEqual(repro.run("* deck", Path(tmp), 1), ("runs", 254))
            self.assertEqual(repro.run("* deck", Path(tmp), 1), ("aborted", 334))


class ExploratoryToggle(unittest.TestCase):
    def test_deck_is_the_bench_body_with_the_alteration_before_the_run(self):
        _, body = toggle_tt.gen.toggle("out", "ll", "design/io_gpio.spice", False)
        text = toggle_tt.deck(Path("/pdk"), body, "ss_125C_ll", "out", Path("/w"))
        lines = text.splitlines()
        self.assertIn("XDUT pad din dout oe pd drv vdd vss vddio vssio io_gpio", lines)
        self.assertIn(".temp 125", lines)
        self.assertFalse([l for l in lines[:lines.index(".control")] if l.startswith("altermod")])
        control = lines[lines.index(".control") + 1:lines.index(".endc")]
        self.assertEqual([l for l in control if l.startswith("altermod")], toggle_tt.ALTERS)
        self.assertLess(control.index(toggle_tt.ALTERS[-1]), control.index(f"tran 50p {toggle_tt.gen.T_STOP_S:g} 0 50p"))
        self.assertIn("wrdata /w/toggle_tt.dat v(dout) v(pad) v(dout) v(dout)", control)
        # the input path watches PAD and DIN
        self.assertIn("wrdata /w/toggle_tt.dat v(pad) v(din) v(pad) v(pad)",
                      toggle_tt.deck(Path("/pdk"), body, "ss_125C_ll", "in", Path("/w")).splitlines())

    def _waveforms(self, delay_out, delay_in):
        import math
        period = toggle_tt.gen.PERIOD_S
        steps = 2000
        t = [i * toggle_tt.gen.T_STOP_S / steps for i in range(steps + 1)]

        def square(rail, delay):
            return [rail * (1 if math.floor((x - delay) / (period / 2)) % 2 == 0 else 0) for x in t]
        return t, square(1.08, 0), square(2.97, delay_out), square(2.97, 0), square(1.08, delay_in)

    def test_grade_applies_the_ge5_rule(self):
        t, dout, pad, pad_in, din = self._waveforms(4e-9, 0.9e-9)
        out = toggle_tt.grade("out", "ll", t, dout, pad)
        self.assertIn("0 of 160 half-cycles missed", out)
        # a square wave sampled at 1 ns: the crossing is found within a sample
        self.assertRegex(out, r"crossing 4\.\d{3} ns after its stimulus edge, [45]\.\d{3} ns before the half-cycle ends")
        self.assertTrue(out.endswith("pass"))
        self.assertTrue(toggle_tt.grade("in", "ll", t, pad_in, din).endswith("pass"))
        # a destination that never moves misses every half-cycle
        stuck = toggle_tt.grade("out", "ll", t, dout, [0.0] * len(t))
        self.assertIn("160 of 160 half-cycles missed", stuck)
        self.assertTrue(stuck.endswith("FAIL"))


if __name__ == "__main__":
    unittest.main()
