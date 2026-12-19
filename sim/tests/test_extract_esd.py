"""Hermetic unit tests for ``sim/harness/extract_esd.py`` (TLP/HBM extractor).

Run from the repository root::

    python3 -m unittest discover -s sim/tests -p test_extract_esd.py

Every trace is synthetic and every limit is a made-up placeholder: the tests
need neither a PDK nor ngspice, and no number here is a value from
``spec/io-ring.md`` (not ratified when this was written).

Small-magnitude results are compared with an explicit ``delta``: unittest's
default ``assertAlmostEqual`` tolerance (5e-8) is coarser than the
nanoampere leakage values under test.
"""

from __future__ import annotations

import json
import math
import sys
import unittest
from pathlib import Path

SIM_DIR = Path(__file__).resolve().parents[1]


def _load_extractor():
    """Import ``sim/harness/extract_esd.py`` as the ``harness`` package.

    The path is added here so the import works however the test was launched
    (unittest discovery, pytest, or another directory).
    """
    sys.path.insert(0, str(SIM_DIR))
    from harness import extract_esd

    return extract_esd


extract_esd = _load_extractor()

GATE_LIMIT_V = 5.05
LEAKAGE_LIMIT_A = 75e-9
LIMITS = extract_esd.EsdLimits(
    gate_voltage_max_v=GATE_LIMIT_V, leakage_max_a=LEAKAGE_LIMIT_A
)

STIM = extract_esd.EsdStimulus()
DT_S = 1e-9
VDDIO_V = 3.3
R_DYN_OHM = 0.9
I_DC_A = 20e-9
T_END_S = STIM.stress_window[1]
RECOVERY_WINDOW = (310 * DT_S, 410 * DT_S)
OVERSHOOT_V = 6.6
STUCK_ON_A = 5e-6

RAMP_END_S = 1e-6
RAMP_DT_S = 10e-9
RAMP_I_A = 3.3e-3
RAMP_RELEASE_S = 100e-9
RAMP_RECOVERY_WINDOW = (220 * RAMP_DT_S, 320 * RAMP_DT_S)


def pulse_trace(stim=STIM, n_samples=501):
    """``(time, rail voltage, clamp current)`` of a behavioural clamp under ``stim``.

    An ideal source forces ``stim``'s current into the VDDIO rail. The clamp
    sinks it plus a standby current ``I_DC_A``, holding the rail at
    ``VDDIO_V + R_DYN_OHM`` per ampere sunk. It has long released by the
    recovery window, so the clamp current there is the standby current. The
    clamp current is negative: the clamp sinks rail current to VSSIO.
    """
    time = [k * DT_S for k in range(n_samples)]
    voltage, current = [], []
    for stress in stim.sample(time):
        sunk = stress + I_DC_A
        voltage.append(VDDIO_V + R_DYN_OHM * sunk)
        current.append(-sunk)
    return time, voltage, current


def ramp_trace(release_s=None):
    """``(time, clamp current)`` of a rail clamp under a fast VDDIO power-on ramp.

    VDDIO reaches its final value at ``RAMP_END_S``. The RC trigger false-fires
    on the fast ramp: the clamp sinks ``RAMP_I_A`` at the top of the ramp, then
    decays to ``I_DC_A`` with time constant ``release_s``. ``release_s=None``
    plants a stuck-on clamp whose current never decays.
    """
    time = [k * RAMP_DT_S for k in range(351)]
    current = []
    for t in time:
        if t < RAMP_END_S:
            current.append(-RAMP_I_A * t / RAMP_END_S)
        elif release_s is None:
            current.append(-RAMP_I_A)
        else:
            decay = math.exp(-(t - RAMP_END_S) / release_s)
            current.append(-(I_DC_A + RAMP_I_A * decay))
    return time, current


def known_peak_v(stim=STIM):
    return VDDIO_V + R_DYN_OHM * (stim.peak_a + I_DC_A)


class StimulusTest(unittest.TestCase):
    def test_default_is_the_hbm_equivalent_pulse(self):
        stim = extract_esd.EsdStimulus()
        self.assertAlmostEqual(stim.peak_a, 1.3, delta=1e-12)
        self.assertAlmostEqual(stim.rise_s, 10e-9, delta=1e-18)
        self.assertAlmostEqual(stim.decay_s, 100e-9, delta=1e-18)

    def test_time_origin_and_stress_window(self):
        stim = extract_esd.EsdStimulus()
        self.assertEqual(stim.stress_window[0], 0.0)
        self.assertAlmostEqual(stim.stress_window[1], 110e-9, delta=1e-18)

    def test_breakpoints_give_the_pwl_source(self):
        (t0, i0), (t1, i1), (t2, i2) = extract_esd.EsdStimulus().breakpoints
        self.assertEqual((t0, i0, i2), (0.0, 0.0, 0.0))
        self.assertAlmostEqual(t1, 10e-9, delta=1e-18)
        self.assertAlmostEqual(i1, 1.3, delta=1e-12)
        self.assertAlmostEqual(t2, 110e-9, delta=1e-18)

    def test_current_profile(self):
        """Zero before the origin, linear to the peak at 10 ns, linear back to zero at 110 ns."""
        stim = extract_esd.EsdStimulus()
        profile = [
            (-1e-9, 0.0),
            (0.0, 0.0),
            (5e-9, 0.65),
            (10e-9, 1.3),
            (60e-9, 0.65),
            (110e-9, 0.0),
            (1e-6, 0.0),
        ]
        for t_s, expected in profile:
            with self.subTest(t_s=t_s):
                self.assertAlmostEqual(stim.value_at(t_s), expected, delta=1e-12)

    def test_invalid_stimulus_is_rejected(self):
        for field, value in [
            ("peak_a", 0.0),
            ("peak_a", -1.3),
            ("peak_a", float("nan")),
            ("rise_s", 0.0),
            ("rise_s", -1e-9),
            ("decay_s", 0.0),
            ("decay_s", float("inf")),
        ]:
            kwargs = {field: value}
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                extract_esd.EsdStimulus(**kwargs)


class LimitsTest(unittest.TestCase):
    def test_both_limits_are_required(self):
        with self.assertRaises(TypeError):
            extract_esd.EsdLimits(gate_voltage_max_v=GATE_LIMIT_V)
        with self.assertRaises(TypeError):
            extract_esd.EsdLimits(leakage_max_a=LEAKAGE_LIMIT_A)

    def test_limits_must_be_finite_and_positive(self):
        for field, value in [
            ("gate_voltage_max_v", 0.0),
            ("gate_voltage_max_v", -1.0),
            ("gate_voltage_max_v", float("nan")),
            ("leakage_max_a", -1e-9),
            ("leakage_max_a", float("inf")),
            ("leakage_max_a", True),
        ]:
            kwargs = {
                "gate_voltage_max_v": GATE_LIMIT_V,
                "leakage_max_a": LEAKAGE_LIMIT_A,
            }
            kwargs[field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                extract_esd.EsdLimits(**kwargs)


class PeakVoltageTest(unittest.TestCase):
    def test_largest_magnitude_sample_in_a_closed_window(self):
        """The 9.9 V sample lies outside the window and the -6 V sample is the peak."""
        time = [0.0, 1e-9, 2e-9, 3e-9, 4e-9]
        voltage = [3.3, 4.4, -6.0, 4.1, 9.9]
        peak = extract_esd.peak_voltage(time, voltage, (1e-9, 3e-9))
        self.assertEqual(peak.peak_v, -6.0)
        self.assertEqual(peak.peak_abs_v, 6.0)
        self.assertEqual(peak.peak_time_s, 2e-9)
        self.assertEqual((peak.min_v, peak.max_v), (-6.0, 4.4))
        self.assertEqual(peak.n_samples, 3, "both boundary samples count")
        self.assertEqual(peak.window, (1e-9, 3e-9))

    def test_samples_only_no_interpolation(self):
        """A 7 ns grid misses the 10 ns peak: the largest sample is reported instead."""
        stim = extract_esd.EsdStimulus()
        time = [k * 7e-9 for k in range(17)]
        voltage = [VDDIO_V + R_DYN_OHM * i for i in stim.sample(time)]
        peak = extract_esd.peak_voltage(time, voltage, stim.stress_window)
        self.assertEqual(peak.peak_time_s, 14e-9)
        expected = VDDIO_V + R_DYN_OHM * stim.value_at(14e-9)
        self.assertAlmostEqual(peak.peak_v, expected, delta=1e-9)
        self.assertLess(peak.peak_v, known_peak_v(stim), "below the true peak")


class RecoveryLeakageTest(unittest.TestCase):
    def test_largest_magnitude_sample_summarizes_the_window(self):
        """The clamp current still decays in the window: its first sample is the leakage."""
        time = [k * 1e-9 for k in range(6)]
        current = [-1e-3, -5e-6, -2e-6, -9e-7, -4e-7, -1e-3]
        leak = extract_esd.recovery_leakage(time, current, (1e-9, 4e-9))
        self.assertEqual(leak.max_abs_a, 5e-6)
        self.assertEqual(leak.last_abs_a, 4e-7)
        self.assertAlmostEqual(leak.mean_abs_a, 2.075e-6, delta=1e-18)
        self.assertEqual(leak.n_samples, 4, "both boundary samples count")
        self.assertEqual(leak.window, (1e-9, 4e-9))


class BadInputTest(unittest.TestCase):
    def test_malformed_traces_are_rejected(self):
        time = [0.0, 1e-9, 2e-9]
        voltage = [0.0, 1.0, 0.0]
        cases = {
            "length mismatch": ([0.0, 1e-9], voltage),
            "repeated time": ([0.0, 2e-9, 2e-9], voltage),
            "decreasing time": ([2e-9, 1e-9, 0.0], voltage),
            "NaN sample": (time, [0.0, float("nan"), 0.0]),
            "infinite sample": (time, [0.0, float("inf"), 0.0]),
            "None sample": (time, [0.0, None, 0.0]),
            "numeric-string sample": (time, [0.0, "1", 0.0]),
            "empty trace": ([], []),
        }
        for case, (bad_time, bad_voltage) in cases.items():
            with self.subTest(case=case), self.assertRaises(ValueError):
                extract_esd.peak_voltage(bad_time, bad_voltage, (0.0, 1e-9))

    def test_window_without_samples_is_rejected(self):
        """A window the data does not cover is an error, never a passing zero."""
        time = [0.0, 1e-9, 2e-9, 3e-9]
        voltage = [0.0, 1.0, 0.0, 0.0]
        windows = {
            "beyond the end of the trace": (3e-9, 4e-9),
            "before the start of the trace": (-1e-9, 1e-9),
            "between two samples": (1.2e-9, 1.8e-9),
        }
        for case, window in windows.items():
            with self.subTest(case=case), self.assertRaises(ValueError):
                extract_esd.peak_voltage(time, voltage, window)

    def test_degenerate_windows_are_rejected(self):
        time = [0.0, 1e-9, 2e-9]
        voltage = [0.0, 1.0, 0.0]
        for window in [
            (1e-9, 1e-9),
            (2e-9, 1e-9),
            (float("nan"), 1e-9),
            (0.0, float("inf")),
            (1e-9,),
            (1e-9, 2e-9, 3e-9),
            None,
        ]:
            with self.subTest(window=window), self.assertRaises(ValueError):
                extract_esd.recovery_leakage(time, voltage, window)


class PulseBenchTest(unittest.TestCase):
    def extract(self, time, voltage, current, **overrides):
        kwargs = {
            "stimulus": STIM,
            "recovery_window": RECOVERY_WINDOW,
            "limits": LIMITS,
        }
        kwargs.update(overrides)
        return extract_esd.extract_pulse(time, voltage, current, **kwargs)

    def test_known_answer_passes_both_caller_supplied_limits(self):
        time, voltage, current = pulse_trace()
        result = self.extract(time, voltage, current)
        self.assertAlmostEqual(result.peak.peak_v, known_peak_v(), delta=1e-9)
        self.assertEqual(result.peak.peak_time_s, 10e-9)
        self.assertAlmostEqual(result.recovery.max_abs_a, I_DC_A, delta=1e-15)
        self.assertTrue(result.voltage.passed)
        self.assertTrue(result.leakage.passed)
        self.assertTrue(result.passed)
        self.assertEqual(result.failures(), [])

    def test_known_answer_follows_the_caller_supplied_stimulus(self):
        stim = extract_esd.EsdStimulus(peak_a=1.0, rise_s=2e-9, decay_s=20e-9)
        time, voltage, current = pulse_trace(stim)
        result = self.extract(time, voltage, current, stimulus=stim)
        self.assertAlmostEqual(result.peak.peak_v, known_peak_v(stim), delta=1e-9)
        self.assertEqual(result.peak.peak_time_s, time[2])
        self.assertTrue(result.passed)

    def test_planted_overshoot_fails_voltage_while_leakage_passes(self):
        """Planted fault: the clamp loses control mid-pulse and the rail overshoots."""
        time, voltage, current = pulse_trace()
        voltage[60] = OVERSHOOT_V
        result = self.extract(time, voltage, current)
        self.assertEqual(result.peak.peak_v, OVERSHOOT_V)
        self.assertEqual(result.peak.peak_time_s, time[60])
        self.assertFalse(result.voltage.passed)
        self.assertTrue(result.leakage.passed)
        self.assertAlmostEqual(result.recovery.max_abs_a, I_DC_A, delta=1e-15)
        self.assertFalse(result.passed)
        self.assertEqual(len(result.failures()), 1)
        self.assertIn("peak", result.failures()[0])

    def test_peak_voltage_ignores_samples_outside_the_stress_window(self):
        """A rail excursion after the pulse is over is not a stress overshoot."""
        time, voltage, current = pulse_trace()
        voltage[250] = OVERSHOOT_V
        result = self.extract(time, voltage, current)
        self.assertAlmostEqual(result.peak.peak_v, known_peak_v(), delta=1e-9)
        self.assertTrue(result.passed)

    def test_stuck_on_clamp_after_the_pulse_fails_the_leakage_check(self):
        """Planted fault: the clamp never releases once the pulse is over."""
        time, voltage, current = pulse_trace()
        for k, t in enumerate(time):
            if t >= T_END_S:
                current[k] = -STUCK_ON_A
        result = self.extract(time, voltage, current)
        self.assertTrue(result.voltage.passed)
        self.assertFalse(result.leakage.passed)
        self.assertAlmostEqual(result.recovery.max_abs_a, STUCK_ON_A, delta=1e-15)
        self.assertFalse(result.passed)
        self.assertEqual(len(result.failures()), 1)
        self.assertIn("recovery leakage", result.failures()[0])

    def test_recovery_leakage_is_the_largest_sample_not_the_average(self):
        """A clamp still releasing inside the window is judged by its largest sample.

        The bound is met by the window's average and by its last sample. Only
        the largest sample exceeds it, and the check fails.
        """
        time, voltage, current = pulse_trace()
        tail_a, tail_s = 2e-6, 40e-9
        for k, t in enumerate(time):
            if t >= T_END_S:
                decay = math.exp(-(t - T_END_S) / tail_s)
                current[k] = -(I_DC_A + tail_a * decay)
        window = (time[150], time[250])
        limits = extract_esd.EsdLimits(
            gate_voltage_max_v=GATE_LIMIT_V, leakage_max_a=400e-9
        )
        result = self.extract(
            time, voltage, current, recovery_window=window, limits=limits
        )
        expected = I_DC_A + tail_a * math.exp(-(time[150] - T_END_S) / tail_s)
        self.assertAlmostEqual(result.recovery.max_abs_a, expected, delta=1e-15)
        self.assertLess(result.recovery.mean_abs_a, 400e-9)
        self.assertLess(result.recovery.last_abs_a, 400e-9)
        self.assertFalse(result.leakage.passed)

    def test_recovery_window_must_follow_the_pulse(self):
        time, voltage, current = pulse_trace()
        with self.assertRaises(ValueError):
            self.extract(time, voltage, current, recovery_window=(50e-9, 150e-9))

    def test_recovery_window_may_start_at_the_end_of_the_pulse(self):
        time, voltage, current = pulse_trace()
        result = self.extract(
            time, voltage, current, recovery_window=(T_END_S, time[400])
        )
        self.assertEqual(result.recovery.n_samples, 400 - 110 + 1)
        self.assertTrue(result.passed)

    def test_bench_arguments_are_required(self):
        time, voltage, current = pulse_trace()
        with self.assertRaises(TypeError):
            extract_esd.extract_pulse(
                time, voltage, current, stimulus=STIM, recovery_window=RECOVERY_WINDOW
            )
        with self.assertRaises(TypeError):
            extract_esd.extract_pulse(
                time, voltage, current, recovery_window=RECOVERY_WINDOW, limits=LIMITS
            )
        with self.assertRaises(TypeError):
            extract_esd.extract_pulse(
                time, voltage, current, stimulus=STIM, limits=LIMITS
            )

    def test_result_serialises_for_an_evidence_record(self):
        time, voltage, current = pulse_trace()
        result = self.extract(time, voltage, current)
        record = json.loads(json.dumps(result.as_dict()))
        self.assertTrue(record["passed"])
        self.assertEqual(record["stimulus"]["peak_a"], 1.3)
        self.assertIsNone(record["ramp_end_s"])
        self.assertEqual(record["limits"]["leakage_max_a"], LEAKAGE_LIMIT_A)
        self.assertTrue(record["voltage"]["passed"])
        self.assertTrue(record["leakage"]["passed"])
        self.assertEqual(record["peak"]["peak_time_s"], 10e-9)
        self.assertEqual(record["recovery"]["n_samples"], 101)


class PowerOnRampBenchTest(unittest.TestCase):
    def extract(self, trace, **overrides):
        time, current = trace
        kwargs = {
            "ramp_end_s": RAMP_END_S,
            "recovery_window": RAMP_RECOVERY_WINDOW,
            "limits": LIMITS,
        }
        kwargs.update(overrides)
        return extract_esd.extract_power_on_ramp(time, current, **kwargs)

    def test_stuck_on_clamp_after_a_fast_ramp_fails_the_leakage_check(self):
        """Planted fault: the clamp stays on after a fast VDDIO power-on ramp."""
        result = self.extract(ramp_trace(release_s=None))
        self.assertIsNone(result.voltage)
        self.assertIsNone(result.peak)
        self.assertIsNone(result.stimulus)
        self.assertEqual(result.ramp_end_s, RAMP_END_S)
        self.assertAlmostEqual(result.recovery.max_abs_a, RAMP_I_A, delta=1e-15)
        self.assertFalse(result.leakage.passed)
        self.assertFalse(result.passed)
        self.assertEqual(len(result.failures()), 1)
        self.assertIn("recovery leakage", result.failures()[0])

    def test_released_clamp_after_a_fast_ramp_passes(self):
        time, current = ramp_trace(release_s=RAMP_RELEASE_S)
        result = self.extract((time, current))
        expected = I_DC_A + RAMP_I_A * math.exp(
            -(time[220] - RAMP_END_S) / RAMP_RELEASE_S
        )
        self.assertAlmostEqual(result.recovery.max_abs_a, expected, delta=1e-15)
        self.assertTrue(result.leakage.passed)
        self.assertTrue(result.passed)

    def test_recovery_window_must_follow_the_ramp(self):
        time, current = ramp_trace(release_s=RAMP_RELEASE_S)
        with self.assertRaises(ValueError):
            self.extract((time, current), recovery_window=(0.5e-6, 1.5e-6))

    def test_ramp_end_must_be_a_finite_time(self):
        time, current = ramp_trace(release_s=RAMP_RELEASE_S)
        with self.assertRaises(ValueError):
            self.extract((time, current), ramp_end_s=float("nan"))

    def test_bench_arguments_are_required(self):
        time, current = ramp_trace(release_s=RAMP_RELEASE_S)
        with self.assertRaises(TypeError):
            extract_esd.extract_power_on_ramp(
                time,
                current,
                ramp_end_s=RAMP_END_S,
                recovery_window=RAMP_RECOVERY_WINDOW,
            )
        with self.assertRaises(TypeError):
            extract_esd.extract_power_on_ramp(
                time, current, recovery_window=RAMP_RECOVERY_WINDOW, limits=LIMITS
            )

    def test_result_serialises_for_an_evidence_record(self):
        time, current = ramp_trace(release_s=None)
        result = self.extract((time, current))
        record = json.loads(json.dumps(result.as_dict()))
        self.assertFalse(record["passed"])
        self.assertIsNone(record["stimulus"])
        self.assertIsNone(record["voltage"])
        self.assertEqual(record["ramp_end_s"], RAMP_END_S)
        self.assertFalse(record["leakage"]["passed"])


if __name__ == "__main__":
    unittest.main()
