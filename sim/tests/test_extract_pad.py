"""Hermetic unit tests for ``sim/harness/extract_pad.py`` (pad capacitance).

Run from the repository root::

    python3 -m unittest discover -s sim/tests -p test_extract_pad.py

Every input is synthetic and the tests need neither a PDK nor ngspice. The
limits are synthetic. The capacitance is compared with an explicit
``delta`` in farads, because ``Im(Y_in) / omega`` is evaluated in floating
point.
"""

from __future__ import annotations

import cmath
import json
import math
import sys
import unittest
from pathlib import Path

SIM_DIR = Path(__file__).resolve().parents[1]


def _load_extractor():
    """Import ``sim/harness/extract_pad.py`` as the ``harness`` package.

    The path is added here so the import works however the test was launched
    (unittest discovery, pytest, or another directory).
    """
    sys.path.insert(0, str(SIM_DIR))
    from harness import extract_pad

    return extract_pad


extract_pad = _load_extractor()


C_PAD_F = 150e-15
F_HZ = 1e6
V_AC_V = 0.010
CAP_LIMITS = extract_pad.CapacitanceLimits(c_max_f=200e-15)


def parallel_rc_i(f_hz, v, r_ohm, c_f):
    """Current into a resistor and capacitor in parallel."""
    return v * complex(1 / r_ohm, 2 * math.pi * f_hz * c_f)


class LimitsTest(unittest.TestCase):
    def test_all_limits_are_required(self):
        with self.assertRaises(TypeError):
            extract_pad.CapacitanceLimits()

    def test_limits_must_be_finite_and_positive(self):
        with self.assertRaises(ValueError):
            extract_pad.CapacitanceLimits(c_max_f=0.0)
        with self.assertRaises(ValueError):
            extract_pad.CapacitanceLimits(c_max_f=-1e-12)


class PadCapacitanceTest(unittest.TestCase):
    def extract(self, f_hz, v_ac, i_ac, **overrides):
        kwargs = {"limits": CAP_LIMITS}
        kwargs.update(overrides)
        return extract_pad.extract_pad_capacitance(f_hz, v_ac, i_ac, **kwargs)

    def test_known_answer_for_a_parallel_rc(self):
        """Im(Y) of R || C is omega C, whatever the parallel conductance."""
        i_ac = parallel_rc_i(F_HZ, V_AC_V, 10e3, C_PAD_F)
        result = self.extract(F_HZ, complex(V_AC_V), i_ac)
        self.assertAlmostEqual(result.c_pad_f, C_PAD_F, delta=1e-24)
        self.assertAlmostEqual(
            result.y_imag_s, 2 * math.pi * F_HZ * C_PAD_F, delta=1e-18
        )
        self.assertAlmostEqual(result.y_real_s, 1 / 10e3, delta=1e-15)
        self.assertEqual(result.frequency_hz, F_HZ)
        self.assertTrue(result.check.passed)
        self.assertTrue(result.passed)
        self.assertEqual(result.failures(), [])

    def test_known_answer_for_a_pure_capacitor_at_a_known_frequency(self):
        for f_hz in (1e6, 13.56e6, 2.45e9):
            with self.subTest(f_hz=f_hz):
                c_f = 350e-15
                i_ac = complex(0.0, 2 * math.pi * f_hz * c_f * V_AC_V)
                result = self.extract(f_hz, V_AC_V, i_ac)
                self.assertAlmostEqual(result.c_pad_f, c_f, delta=1e-24)
                self.assertEqual(result.y_real_s, 0.0)

    def test_polar_phasors_give_the_same_answer(self):
        y = complex(1 / 10e3, 2 * math.pi * F_HZ * C_PAD_F)
        i_ac = cmath.rect(abs(y) * V_AC_V, cmath.phase(y))
        result = self.extract(F_HZ, complex(V_AC_V), i_ac)
        self.assertAlmostEqual(result.c_pad_f, C_PAD_F, delta=1e-24)

    def test_known_answer_through_a_series_resistor_reads_low(self):
        """Im(Y) / omega of R + C is C / (1 + (omega R C)^2); nothing is de-embedded."""
        f_hz, r_ohm, c_f = 100e6, 1e3, 1e-12
        z = complex(r_ohm, -1 / (2 * math.pi * f_hz * c_f))
        result = self.extract(f_hz, complex(V_AC_V), V_AC_V / z)
        x = 2 * math.pi * f_hz * r_ohm * c_f
        expected = c_f / (1 + x * x)
        self.assertLess(expected, 0.75 * c_f)
        self.assertAlmostEqual(result.c_pad_f, expected, delta=1e-24)

    def test_planted_flipped_current_convention_is_rejected(self):
        """Planted fault: the current source is read out of the pad, not into it."""
        i_ac = parallel_rc_i(F_HZ, V_AC_V, 10e3, C_PAD_F)
        with self.assertRaises(ValueError):
            self.extract(F_HZ, complex(V_AC_V), -i_ac)
        with self.assertRaises(ValueError):
            self.extract(F_HZ, complex(V_AC_V), 0j)

    def test_checks_follow_the_caller_supplied_limits(self):
        i_ac = parallel_rc_i(F_HZ, V_AC_V, 10e3, C_PAD_F)
        result = self.extract(
            F_HZ,
            complex(V_AC_V),
            i_ac,
            limits=extract_pad.CapacitanceLimits(c_max_f=100e-15),
        )
        self.assertFalse(result.check.passed)
        self.assertFalse(result.passed)
        self.assertEqual(len(result.failures()), 1)
        self.assertIn("C_pad", result.failures()[0])

    def test_inclusive_capacitance_limit(self):
        f_hz = 13.56e6
        i_ac = parallel_rc_i(f_hz, V_AC_V, 10e3, C_PAD_F)
        limits = extract_pad.CapacitanceLimits(c_max_f=C_PAD_F)
        result = self.extract(f_hz, V_AC_V, i_ac, limits=limits)
        self.assertTrue(result.passed, result.failures())
        self.assertEqual(result.limits, limits)
        self.assertEqual(result.c_pad_f, self.extract(f_hz, V_AC_V, i_ac).c_pad_f)
        excessive_i_ac = parallel_rc_i(f_hz, V_AC_V, 10e3, 150.0001e-15)
        self.assertFalse(
            self.extract(f_hz, V_AC_V, excessive_i_ac, limits=limits).passed
        )

    def test_bad_frequency_and_phasors_are_rejected(self):
        i_ac = parallel_rc_i(F_HZ, V_AC_V, 10e3, C_PAD_F)
        for f_hz in (0.0, -1e6, float("nan"), float("inf"), None, "1e6", True):
            with self.subTest(f_hz=f_hz), self.assertRaises(ValueError):
                self.extract(f_hz, complex(V_AC_V), i_ac)
        for bad in (
            0j,
            0.0,
            complex(float("nan"), 0),
            complex(0, float("inf")),
            "1+2j",
            None,
            True,
        ):
            with self.subTest(v_ac=bad), self.assertRaises(ValueError):
                self.extract(F_HZ, bad, i_ac)
        for bad in ("1e-6", None, complex(1, float("nan")), True):
            with self.subTest(i_ac=bad), self.assertRaises(ValueError):
                self.extract(F_HZ, complex(V_AC_V), bad)

    def test_limit_argument_is_required(self):
        with self.assertRaises(TypeError):
            extract_pad.extract_pad_capacitance(F_HZ, complex(V_AC_V), 1e-9j)

    def test_result_serialises_for_an_evidence_record(self):
        y = complex(1 / 10e3, 2 * math.pi * F_HZ * C_PAD_F)
        record = json.loads(
            json.dumps(self.extract(F_HZ, 1 + 2j, (1 + 2j) * y).as_dict())
        )
        self.assertTrue(record["passed"])
        self.assertEqual(record["frequency_hz"], F_HZ)
        self.assertEqual((record["v_real_v"], record["v_imag_v"]), (1.0, 2.0))
        self.assertAlmostEqual(record["c_pad_f"], C_PAD_F, delta=1e-24)
        self.assertTrue(record["check"]["passed"])


if __name__ == "__main__":
    unittest.main()
