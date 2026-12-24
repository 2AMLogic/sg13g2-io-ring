"""Hermetic tests of ``harness/extract_clamp.py``: path charge and window peak.

Synthetic traces only: no PDK, no netlist and no ngspice. Time is in seconds,
current in amperes.
"""

import math
import unittest

from harness import extract_clamp, extract_esd


def pulse(times, peak_a=1.3, rise=10e-9, decay=100e-9):
    return tuple(peak_a * t / rise if t <= rise else peak_a * (rise + decay - t) / decay for t in times)


class TestPathCharge(unittest.TestCase):
    def test_triangle_carries_half_peak_times_width(self):
        step = 25e-12
        count = int(110e-9 / step)
        times = [i * step for i in range(count + 1)]
        result = extract_clamp.path_charge(times, pulse(times), (0.0, 110e-9))
        exact = 0.5 * 1.3 * 110e-9
        self.assertAlmostEqual(result.charge_c / exact, 1.0, places=6)
        self.assertEqual(result.n_samples, count + 1)
        self.assertAlmostEqual(result.mean_a, exact / 110e-9, delta=exact / 110e-9 * 1e-6)
        self.assertEqual(result.window, (0.0, 110e-9))

    def test_sign_follows_the_trace_orientation(self):
        times = [0.0, 1e-9, 2e-9]
        forward = extract_clamp.path_charge(times, [0.0, 1e-3, 0.0], (0.0, 2e-9))
        backward = extract_clamp.path_charge(times, [0.0, -1e-3, 0.0], (0.0, 2e-9))
        self.assertAlmostEqual(forward.charge_c, 1e-12)
        self.assertAlmostEqual(backward.charge_c, -1e-12)

    def test_window_must_lie_inside_the_trace(self):
        with self.assertRaises(ValueError):
            extract_clamp.path_charge([0.0, 1e-9, 2e-9], [0.0, 1.0, 0.0], (0.0, 3e-9))
        with self.assertRaises(ValueError):
            extract_clamp.path_charge([1e-9, 2e-9, 3e-9], [0.0, 1.0, 0.0], (0.0, 3e-9))

    def test_window_needs_two_samples(self):
        with self.assertRaises(ValueError):
            extract_clamp.path_charge([0.0, 1e-9, 2e-9], [0.0, 1.0, 0.0], (0.9e-9, 1.1e-9))
        with self.assertRaises(ValueError):
            extract_clamp.path_charge([0.0, 1e-9], [0.0, 1.0], (1e-9, 2e-9))

    def test_rejects_malformed_input(self):
        with self.assertRaises(ValueError):
            extract_clamp.path_charge([0.0, 0.0], [0.0, 1.0], (0.0, 1e-9))     # time not increasing
        with self.assertRaises(ValueError):
            extract_clamp.path_charge([0.0, 1e-9], [0.0], (0.0, 1e-9))         # length mismatch
        with self.assertRaises(ValueError):
            extract_clamp.path_charge([0.0, 1e-9], [0.0, float("nan")], (0.0, 1e-9))
        with self.assertRaises(ValueError):
            extract_clamp.path_charge([0.0, 1e-9], [0.0, 1.0], (1e-9, 1e-9))   # start == end


class TestWindowAbsMax(unittest.TestCase):
    def test_peak_is_the_larger_magnitude_reported_signed(self):
        times = [0.0, 1e-9, 2e-9, 3e-9, 4e-9]
        values = [0.0, 2.0, -5.0, 4.0, 0.0]
        result = extract_clamp.window_abs_max(times, values, (0.0, 4e-9))
        self.assertEqual(result.peak_v, -5.0)
        self.assertEqual(result.peak_abs, 5.0)
        self.assertEqual(result.peak_time_s, 2e-9)
        self.assertEqual(result.max_value, 4.0)
        self.assertEqual(result.min_value, -5.0)
        self.assertEqual(result.n_samples, 5)

    def test_first_sample_wins_a_tie(self):
        result = extract_clamp.window_abs_max([0.0, 1e-9, 2e-9], [1.0, -1.0, 1.0], (0.0, 2e-9))
        self.assertEqual(result.peak_v, 1.0)
        self.assertEqual(result.peak_time_s, 0.0)

    def test_window_bounds_are_closed(self):
        result = extract_clamp.window_abs_max([0.0, 1e-9, 2e-9, 3e-9], [9.0, 1.0, 1.0, 9.0], (1e-9, 3e-9))
        self.assertEqual(result.n_samples, 3)
        self.assertEqual(result.peak_time_s, 3e-9)
        with self.assertRaises(ValueError):
            extract_clamp.window_abs_max([0.0, 1e-9, 2e-9], [0.0, 1.0, 0.0], (0.5e-9, 0.6e-9))

    def test_agrees_with_the_esd_peak_extractor(self):
        times = [i * 50e-12 for i in range(4001)]
        stimulus = extract_esd.EsdStimulus()
        values = [stimulus.value_at(t) for t in times]
        a = extract_esd.peak_voltage(times, values, stimulus.stress_window)
        b = extract_clamp.window_abs_max(times, values, stimulus.stress_window)
        self.assertEqual(a.peak_abs_v, b.peak_abs)
        self.assertEqual(a.peak_time_s, b.peak_time_s)


class TestChargeOfTheStimulus(unittest.TestCase):
    def test_the_esd4_pulse_delivers_71_5_nc(self):
        stimulus = extract_esd.EsdStimulus()
        times = [i * 10e-12 for i in range(int(110e-9 / 10e-12) + 1)]
        charge = extract_clamp.path_charge(times, stimulus.sample(times), stimulus.stress_window)
        self.assertAlmostEqual(charge.charge_c, 71.5e-9, delta=1e-15)
        self.assertTrue(math.isclose(0.5 * charge.charge_c, 35.75e-9))


if __name__ == "__main__":
    unittest.main()
