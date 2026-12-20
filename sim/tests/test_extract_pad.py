"""Hermetic unit tests for ``sim/harness/extract_pad.py`` (pad extractors).

Run from the repository root::

    python3 -m unittest discover -s sim/tests -p test_extract_pad.py

Every trace is synthetic and the tests need neither a PDK nor ngspice.
Most limits are synthetic; boundary regressions also exercise the numerical
values named in ``spec/io-ring.md``.

Results are compared with an explicit ``delta``: the levels are interpolated
in floating point, so a volt-scale answer is exact to about 1e-12 and a
nanosecond-scale time to about 1e-15 s.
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

V_EPS_V = 1e-12
T_EPS_S = 1e-15

# --- input thresholds -------------------------------------------------------
VDD_V = 1.2
PAD_STEP_V = 1e-3
PAD_TOP_V = 3.3
PAD_T_STEP_S = 1e-6
DIN_SPAN_V = 0.1
VIL_V = 1.1995
VIH_V = 1.7005
INPUT_LIMITS = extract_pad.InputLimits(
    vil_min_v=1.0, vih_max_v=2.1, hysteresis_min_v=0.25
)

# --- output levels ----------------------------------------------------------
VDDIO_V = 3.3
R_DOWN_OHM = 50.0
R_UP_OHM = 70.0
READ_DT_S = 0.1e-6
SETTLE_S = 10 * READ_DT_S
END_S = 30 * READ_DT_S
WINDOW = (SETTLE_S, END_S)
LOADS_A = (4e-3, 8e-3, -4e-3, -8e-3)
OUTPUT_LIMITS = extract_pad.OutputLimits(vol_max_v=0.45, voh_min_v=2.5)

# --- switching --------------------------------------------------------------
DT_SW_S = 10e-12
SRC_LOW_V, SRC_HIGH_V = 0.0, 1.2
DEST_LOW_V, DEST_HIGH_V = 0.0, 3.3
PERIOD_S = 20e-9
N_PERIODS = 3
SRC_SLEW_S = 1e-9
DEST_SLEW_S = 3e-9
DELAY_S = 1.5e-9
SRC_FIRST_EDGE_S = 2e-9
C_LOAD_F = 20e-12
SW_LIMITS = extract_pad.SwitchingLimits(
    tp_lh_max_s=3e-9, tp_hl_max_s=3e-9, rise_max_s=3e-9, fall_max_s=3e-9
)


def schmitt_ramp(
    vil_v=VIL_V,
    vih_v=VIH_V,
    *,
    step_v=PAD_STEP_V,
    top_v=PAD_TOP_V,
    span_v=DIN_SPAN_V,
    inverting=False,
):
    """``(time, pad, din)`` of a triangle ramp into a Schmitt receiver.

    ``PAD`` ramps from 0 to ``top_v`` and back in steps of ``step_v``. The
    receiver turns on once ``PAD`` has risen through ``vih_v`` and off once
    it has fallen through ``vil_v``. Its output moves linearly across the
    swing while ``PAD`` covers ``span_v`` around the threshold, so its 50 %
    crossing sits exactly at the threshold. With ``span_v=0`` it snaps
    between two samples instead. ``inverting`` swaps the output levels
    without moving either threshold.
    """

    def receiver(v, threshold):
        half = span_v / 2
        if v <= threshold - half:
            return 0.0
        if v >= threshold + half:
            return VDD_V
        return VDD_V * (v - (threshold - half)) / span_v

    up = [k * step_v for k in range(int(top_v / step_v) + 1)]
    pad = up + up[-2::-1]
    time = [k * PAD_T_STEP_S for k in range(len(pad))]
    din = [receiver(v, vih_v if k < len(up) else vil_v) for k, v in enumerate(pad)]
    if inverting:
        din = [VDD_V - v for v in din]
    return time, pad, din


def thresholds(trace, **overrides):
    kwargs = {"din_low_v": 0.0, "din_high_v": VDD_V, "limits": INPUT_LIMITS}
    kwargs.update(overrides)
    time, pad, din = trace
    return extract_pad.extract_input_thresholds(time, pad, din, **kwargs)


def dc_load_trace(i_load_a, *, r_down=R_DOWN_OHM, r_up=R_UP_OHM, ripple_v=0.0):
    """``(time, pad, i_pad)`` of a driver under ``i_load_a``, forced from t = 0.

    The pad sits at ``r_down * |i|`` while it sinks the load and at
    ``VDDIO_V - r_up * |i|`` while it sources it. ``ripple_v`` adds a
    settling excursion that decays linearly to zero at ``SETTLE_S``.
    """
    time = [k * READ_DT_S for k in range(31)]
    if i_load_a > 0:
        level = r_down * i_load_a
    else:
        level = VDDIO_V + r_up * i_load_a
    pad = [level + ripple_v * max(0.0, 1.0 - t / SETTLE_S) for t in time]
    return time, pad, [i_load_a] * len(time)


def known_level(i_load_a, *, r_down=R_DOWN_OHM, r_up=R_UP_OHM):
    if i_load_a > 0:
        return r_down * i_load_a
    return VDDIO_V + r_up * i_load_a


def output_level(trace, i_load_a=None, **overrides):
    """Extract a level; ``i_load_a`` defaults to the current the trace itself carries."""
    kwargs = {"window": WINDOW, "limits": OUTPUT_LIMITS}
    kwargs.update(overrides)
    time, pad, current = trace
    return extract_pad.extract_output_level(
        time,
        pad,
        current,
        i_load_a=current[0] if i_load_a is None else i_load_a,
        **kwargs,
    )


def square_wave(time, *, low, high, slew_s, first_edge_s, period_s=PERIOD_S):
    """Square wave from ``low`` to ``high`` with linear edges of ``slew_s``.

    The first rising edge starts at ``first_edge_s``. Each period holds a
    rising edge, half a period high, a falling edge and half a period low.
    """
    half = period_s / 2
    out = []
    for t in time:
        if t < first_edge_s:
            out.append(low)
            continue
        phase = (t - first_edge_s) % period_s
        if phase < slew_s:
            out.append(low + (high - low) * phase / slew_s)
        elif phase < half:
            out.append(high)
        elif phase < half + slew_s:
            out.append(high - (high - low) * (phase - half) / slew_s)
        else:
            out.append(low)
    return out


def switching_trace(
    *, delay_s=DELAY_S, src_slew_s=SRC_SLEW_S, dest_slew_s=DEST_SLEW_S, inverting=False
):
    """``(time, src, dest)``: a square wave through a buffer with linear edges.

    The destination answers every source edge ``delay_s`` later with an edge
    of its own slew. The buffer may invert.
    """
    time = [
        k * DT_SW_S
        for k in range(int((SRC_FIRST_EDGE_S + N_PERIODS * PERIOD_S) / DT_SW_S) + 1)
    ]
    src = square_wave(
        time,
        low=SRC_LOW_V,
        high=SRC_HIGH_V,
        slew_s=src_slew_s,
        first_edge_s=SRC_FIRST_EDGE_S,
    )
    dest = square_wave(
        time,
        low=DEST_LOW_V if not inverting else DEST_HIGH_V,
        high=DEST_HIGH_V if not inverting else DEST_LOW_V,
        slew_s=dest_slew_s,
        first_edge_s=SRC_FIRST_EDGE_S + delay_s,
    )
    return time, src, dest


def known_delay(delay_s=DELAY_S, src_slew_s=SRC_SLEW_S, dest_slew_s=DEST_SLEW_S):
    """50 % to 50 % delay between two linear edges started ``delay_s`` apart."""
    return delay_s + (dest_slew_s - src_slew_s) / 2


def switching(trace, **overrides):
    kwargs = {
        "src_low_v": SRC_LOW_V,
        "src_high_v": SRC_HIGH_V,
        "dest_low_v": DEST_LOW_V,
        "dest_high_v": DEST_HIGH_V,
        "c_load_f": C_LOAD_F,
        "limits": SW_LIMITS,
    }
    kwargs.update(overrides)
    time, src, dest = trace
    return extract_pad.extract_switching(time, src, dest, **kwargs)


# --- capacitance ------------------------------------------------------------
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
            extract_pad.InputLimits(vil_min_v=1.0, vih_max_v=2.1)
        with self.assertRaises(TypeError):
            extract_pad.OutputLimits(vol_max_v=0.45)
        with self.assertRaises(TypeError):
            extract_pad.SwitchingLimits(
                tp_lh_max_s=3e-9, tp_hl_max_s=3e-9, rise_max_s=3e-9
            )
        with self.assertRaises(TypeError):
            extract_pad.CapacitanceLimits()

    def test_limits_must_be_finite_and_positive(self):
        cases = [
            (extract_pad.InputLimits, {"vil_min_v": 0.0}, INPUT_LIMITS),
            (extract_pad.InputLimits, {"vih_max_v": -1.0}, INPUT_LIMITS),
            (extract_pad.InputLimits, {"hysteresis_min_v": float("nan")}, INPUT_LIMITS),
            (extract_pad.OutputLimits, {"vol_max_v": 0.0}, OUTPUT_LIMITS),
            (extract_pad.OutputLimits, {"voh_min_v": float("inf")}, OUTPUT_LIMITS),
            (extract_pad.SwitchingLimits, {"rise_max_s": True}, SW_LIMITS),
            (extract_pad.SwitchingLimits, {"tp_hl_max_s": 0.0}, SW_LIMITS),
            (extract_pad.SwitchingLimits, {"fall_max_s": "1e-9"}, SW_LIMITS),
        ]
        for cls, change, base in cases:
            kwargs = dict(base.__dict__)
            kwargs.update(change)
            with (
                self.subTest(cls=cls.__name__, change=change),
                self.assertRaises(ValueError),
            ):
                cls(**kwargs)
        with self.assertRaises(ValueError):
            extract_pad.CapacitanceLimits(c_max_f=0.0)
        with self.assertRaises(ValueError):
            extract_pad.CapacitanceLimits(c_max_f=-1e-12)


class InputThresholdsTest(unittest.TestCase):
    def test_known_answer_on_both_ramp_legs(self):
        """A 0.1 V-wide linear transition puts the 50 % crossing at the threshold."""
        time, pad, din = schmitt_ramp()
        result = thresholds((time, pad, din))
        self.assertAlmostEqual(result.v_ih_v, VIH_V, delta=V_EPS_V)
        self.assertAlmostEqual(result.v_il_v, VIL_V, delta=V_EPS_V)
        self.assertAlmostEqual(result.hysteresis_v, VIH_V - VIL_V, delta=V_EPS_V)
        top = pad.index(max(pad)) + 1
        up_below = max(k for k in range(top) if pad[k] < VIH_V)
        up_above = min(k for k in range(top) if pad[k] > VIH_V)
        self.assertEqual(up_above, up_below + 1)
        self.assertAlmostEqual(
            result.vih_time_s, (time[up_below] + time[up_above]) / 2, delta=T_EPS_S
        )
        down_above = max(k for k in range(top, len(pad)) if pad[k] > VIL_V)
        down_below = min(k for k in range(top, len(pad)) if pad[k] < VIL_V)
        self.assertEqual(down_below, down_above + 1)
        self.assertAlmostEqual(
            result.vil_time_s, (time[down_above] + time[down_below]) / 2, delta=T_EPS_S
        )
        self.assertLess(result.vih_time_s, result.vil_time_s, "up first, then down")
        self.assertEqual((result.din_low_v, result.din_high_v), (0.0, VDD_V))
        self.assertTrue(result.vih.passed)
        self.assertTrue(result.vil.passed)
        self.assertTrue(result.hysteresis.passed)
        self.assertTrue(result.passed)
        self.assertEqual(result.failures(), [])

    def test_known_answer_follows_the_planted_thresholds(self):
        result = thresholds(schmitt_ramp(vil_v=0.7, vih_v=2.4))
        self.assertAlmostEqual(result.v_ih_v, 2.4, delta=V_EPS_V)
        self.assertAlmostEqual(result.v_il_v, 0.7, delta=V_EPS_V)
        self.assertAlmostEqual(result.hysteresis_v, 1.7, delta=V_EPS_V)

    def test_linear_transition_is_exact_on_a_coarse_grid(self):
        """Both bracketing samples lie on the same straight segment: no grid error."""
        result = thresholds(schmitt_ramp(step_v=7e-3))
        self.assertAlmostEqual(result.v_ih_v, VIH_V, delta=V_EPS_V)
        self.assertAlmostEqual(result.v_il_v, VIL_V, delta=V_EPS_V)

    def test_ideal_step_is_reported_at_its_bracket_midpoint(self):
        """A step between two samples is placed half a step from the truth at worst."""
        vih = 1.7008
        result = thresholds(schmitt_ramp(vih_v=vih, span_v=0.0))
        self.assertAlmostEqual(result.v_ih_v, (1.700 + 1.701) / 2, delta=V_EPS_V)
        self.assertLess(abs(result.v_ih_v - vih), PAD_STEP_V / 2)

    def test_inverting_receiver_gives_the_same_thresholds(self):
        """The legs are told apart by the PAD slope, not by the DIN polarity."""
        result = thresholds(schmitt_ramp(inverting=True))
        self.assertAlmostEqual(result.v_ih_v, VIH_V, delta=V_EPS_V)
        self.assertAlmostEqual(result.v_il_v, VIL_V, delta=V_EPS_V)
        self.assertTrue(result.passed)

    def test_din_swing_may_be_offset(self):
        time, pad, din = schmitt_ramp()
        din = [0.4 + v for v in din]
        result = thresholds((time, pad, din), din_low_v=0.4, din_high_v=0.4 + VDD_V)
        self.assertAlmostEqual(result.v_ih_v, VIH_V, delta=V_EPS_V)
        self.assertAlmostEqual(result.v_il_v, VIL_V, delta=V_EPS_V)

    def test_midpoint_plateau_crossing_uses_first_contact(self):
        pad = [0, 1, 2, 3, 4, 5, 4, 3, 2, 1, 0]
        time = list(range(len(pad)))
        for din in (
            [0, 0, 0, 0.5, 0.5, 1, 1, 1, 0.5, 0.5, 0],
            [1, 1, 1, 0.5, 0.5, 0, 0, 0, 0.5, 0.5, 1],
        ):
            with self.subTest(din=din):
                result = thresholds(
                    (time, pad, din),
                    din_high_v=1,
                    limits=extract_pad.InputLimits(1, 4, 0.5),
                )
                self.assertEqual((result.v_ih_v, result.v_il_v), (3, 2))
                self.assertEqual((result.vih_time_s, result.vil_time_s), (3, 8))
                self.assertTrue(result.passed)

    def test_offset_midpoint_plateau_requires_side_change(self):
        # The analytical 0.15 V midpoint rounds differently from the
        # computed midpoint of the offset 0.1..0.2 V swing.
        pad = [0, 1, 2, 3, 4, 5, 4, 3, 2, 1, 0]
        time = list(range(len(pad)))
        din = [0.2, 0.2, 0.2, 0.15, 0.15, 0.1, 0.1, 0.1, 0.15, 0.15, 0.2]
        kwargs = {
            "din_low_v": 0.1,
            "din_high_v": 0.2,
            "limits": extract_pad.InputLimits(1, 4, 0.5),
        }
        result = thresholds((time, pad, din), **kwargs)
        self.assertEqual((result.vih_time_s, result.vil_time_s), (3, 8))
        self.assertTrue(result.passed)
        touch = [0.2 if value == 0.1 else value for value in din]
        with self.assertRaises(ValueError):
            thresholds((time, pad, touch), **kwargs)

    def test_inclusive_threshold_and_hysteresis_limits(self):
        trace = schmitt_ramp(vil_v=1.5, vih_v=1.7)
        limits = extract_pad.InputLimits(1.5, 1.7, 0.2)
        result = thresholds(trace, limits=limits)
        self.assertTrue(result.passed, result.failures())
        self.assertEqual(result.limits, limits)
        self.assertEqual(result.hysteresis.value, result.v_ih_v - result.v_il_v)
        for bounds, expected in (
            (extract_pad.InputLimits(1.500001, 1.7, 0.2), (False, True, True)),
            (extract_pad.InputLimits(1.5, 1.699999, 0.2), (True, False, True)),
            (extract_pad.InputLimits(1.5, 1.7, 0.200001), (True, True, False)),
        ):
            with self.subTest(bounds=bounds):
                result = thresholds(trace, limits=bounds)
                self.assertEqual(
                    (result.vil.passed, result.vih.passed, result.hysteresis.passed),
                    expected,
                )

    def test_planted_missing_hysteresis_reports_zero(self):
        """Planted fault: coincident thresholds, a plain inverter instead of a Schmitt."""
        for coincident in (1.5, 1.5005):
            with self.subTest(coincident=coincident):
                result = thresholds(schmitt_ramp(vil_v=coincident, vih_v=coincident))
                self.assertAlmostEqual(result.hysteresis_v, 0.0, delta=V_EPS_V)
                self.assertAlmostEqual(result.v_ih_v, coincident, delta=V_EPS_V)
                self.assertAlmostEqual(result.v_il_v, coincident, delta=V_EPS_V)
                self.assertFalse(result.hysteresis.passed)
                self.assertTrue(result.vih.passed, "the threshold levels are fine")
                self.assertTrue(result.vil.passed)
                self.assertFalse(result.passed)
                self.assertEqual(len(result.failures()), 1)
                self.assertIn("hysteresis", result.failures()[0])

    def test_planted_high_vih_fails_the_vih_check_alone(self):
        """Planted fault: the rising threshold drifts above its maximum."""
        result = thresholds(schmitt_ramp(vih_v=2.3))
        self.assertAlmostEqual(result.v_ih_v, 2.3, delta=V_EPS_V)
        self.assertFalse(result.vih.passed)
        self.assertTrue(result.vil.passed)
        self.assertTrue(result.hysteresis.passed)
        self.assertFalse(result.passed)
        self.assertEqual(len(result.failures()), 1)
        self.assertIn("VIH", result.failures()[0])

    def test_planted_low_vil_fails_the_vil_check_alone(self):
        """Planted fault: the falling threshold drifts below its minimum."""
        result = thresholds(schmitt_ramp(vil_v=0.6))
        self.assertFalse(result.vil.passed)
        self.assertTrue(result.vih.passed)
        self.assertTrue(result.hysteresis.passed)
        self.assertEqual(len(result.failures()), 1)
        self.assertIn("VIL", result.failures()[0])

    def test_checks_follow_the_caller_supplied_limits(self):
        limits = extract_pad.InputLimits(
            vil_min_v=1.3, vih_max_v=1.6, hysteresis_min_v=0.6
        )
        result = thresholds(schmitt_ramp(), limits=limits)
        self.assertFalse(result.vil.passed)
        self.assertFalse(result.vih.passed)
        self.assertFalse(result.hysteresis.passed)
        self.assertEqual(len(result.failures()), 3)

    def test_bench_arguments_are_required(self):
        time, pad, din = schmitt_ramp()
        with self.assertRaises(TypeError):
            extract_pad.extract_input_thresholds(
                time, pad, din, din_low_v=0.0, din_high_v=VDD_V
            )
        with self.assertRaises(TypeError):
            extract_pad.extract_input_thresholds(
                time, pad, din, din_high_v=VDD_V, limits=INPUT_LIMITS
            )

    def test_result_serialises_for_an_evidence_record(self):
        result = thresholds(schmitt_ramp())
        record = json.loads(json.dumps(result.as_dict()))
        self.assertTrue(record["passed"])
        self.assertEqual(record["limits"]["vih_max_v"], 2.1)
        self.assertTrue(record["hysteresis"]["passed"])
        self.assertAlmostEqual(record["v_il_v"], VIL_V, delta=V_EPS_V)
        self.assertAlmostEqual(record["hysteresis_v"], VIH_V - VIL_V, delta=V_EPS_V)


class InputThresholdsBadInputTest(unittest.TestCase):
    def test_malformed_traces_are_rejected(self):
        time = [0.0, 1.0, 2.0]
        pad = [0.0, 1.0, 2.0]
        din = [0.0, 0.5, 1.0]
        cases = {
            "length mismatch": ([0.0, 1.0], pad, din),
            "repeated time": ([0.0, 2.0, 2.0], pad, din),
            "decreasing time": ([2.0, 1.0, 0.0], pad, din),
            "NaN sample": (time, pad, [0.0, float("nan"), 1.0]),
            "infinite sample": (time, [0.0, float("inf"), 1.0], din),
            "None sample": (time, pad, [0.0, None, 1.0]),
            "numeric-string sample": (time, pad, [0.0, "0.5", 1.0]),
            "empty trace": ([], [], []),
        }
        for case, (bad_time, bad_pad, bad_din) in cases.items():
            with self.subTest(case=case), self.assertRaises(ValueError):
                thresholds((bad_time, bad_pad, bad_din))

    def test_din_swing_must_be_ordered(self):
        time, pad, din = schmitt_ramp()
        for low, high in [(VDD_V, 0.0), (0.5, 0.5), (0.0, float("nan")), (0.0, "1")]:
            with self.subTest(low=low, high=high), self.assertRaises(ValueError):
                thresholds((time, pad, din), din_low_v=low, din_high_v=high)

    def test_receiver_that_never_switches_is_rejected(self):
        time, pad, _ = schmitt_ramp()
        for din in ([0.0] * len(time), [VDD_V] * len(time), [VDD_V / 2] * len(time)):
            with self.subTest(din=din[0]), self.assertRaises(ValueError):
                thresholds((time, pad, din))

    def test_receiver_that_only_touches_midpoint_is_rejected(self):
        pad = [0, 1, 2, 3, 2, 1, 0]
        time = list(range(len(pad)))
        for din in ([0, 0, 0.5, 0.5, 0.5, 0.5, 0], [1, 1, 0.5, 0.5, 0.5, 0.5, 1]):
            with self.subTest(din=din), self.assertRaises(ValueError):
                thresholds(
                    (time, pad, din),
                    din_high_v=1,
                    limits=extract_pad.InputLimits(0.8, 2, 0.2),
                )

    def test_one_leg_alone_is_not_a_measurement(self):
        """A ramp that only rises measures V_IH but says nothing about V_IL."""
        time, pad, din = schmitt_ramp()
        cut = pad.index(max(pad)) + 1
        with self.assertRaises(ValueError):
            thresholds((time[:cut], pad[:cut], din[:cut]))

    def test_chattering_receiver_is_rejected(self):
        """Planted fault: DIN bounces at its midpoint, crossing it twice."""
        time, pad, din = schmitt_ramp()
        k = din.index(next(v for v in din if v >= VDD_V))
        din[k] = 0.0
        with self.assertRaises(ValueError):
            thresholds((time, pad, din))

    def test_flat_pad_at_the_crossing_is_rejected(self):
        with self.assertRaises(ValueError):
            thresholds(([0.0, 1.0, 2.0], [1.0, 1.0, 1.0], [0.0, VDD_V, VDD_V]))


class OutputLevelTest(unittest.TestCase):
    def test_known_answer_both_states_at_each_drive(self):
        for i_load_a in LOADS_A:
            with self.subTest(i_load_a=i_load_a):
                result = output_level(dc_load_trace(i_load_a))
                self.assertEqual(result.level, "low" if i_load_a > 0 else "high")
                self.assertEqual(result.i_load_a, i_load_a)
                self.assertAlmostEqual(
                    result.v_worst_v, known_level(i_load_a), delta=V_EPS_V
                )
                self.assertAlmostEqual(
                    result.v_mean_v, known_level(i_load_a), delta=V_EPS_V
                )
                self.assertAlmostEqual(
                    result.v_last_v, known_level(i_load_a), delta=V_EPS_V
                )
                self.assertAlmostEqual(result.i_mean_a, i_load_a, delta=1e-18)
                self.assertEqual(result.n_samples, 21, "both boundary samples count")
                self.assertEqual(result.window, WINDOW)
                self.assertTrue(result.passed)
                self.assertEqual(result.failures(), [])

    def test_known_answer_follows_the_driver_resistance(self):
        result = output_level(dc_load_trace(8e-3, r_down=37.5))
        self.assertAlmostEqual(result.v_worst_v, 0.3, delta=V_EPS_V)
        result = output_level(dc_load_trace(-4e-3, r_up=100.0))
        self.assertAlmostEqual(result.v_worst_v, 3.3 - 0.4, delta=V_EPS_V)

    def test_unsettled_window_reports_the_worst_sample(self):
        """Planted fault: a settling excursion left inside the reading window."""
        ripple = 0.3
        whole = (0.0, END_S)
        low = output_level(dc_load_trace(4e-3, ripple_v=ripple), window=whole)
        self.assertEqual(low.v_worst_v, known_level(4e-3) + ripple)
        self.assertEqual(low.v_worst_v, low.v_max_v)
        high = output_level(dc_load_trace(-4e-3, ripple_v=ripple), window=whole)
        self.assertEqual(high.v_worst_v, known_level(-4e-3))
        self.assertEqual(high.v_worst_v, high.v_min_v)
        self.assertLess(high.v_mean_v, high.v_max_v)
        settled = output_level(dc_load_trace(4e-3, ripple_v=ripple))
        self.assertAlmostEqual(settled.v_worst_v, known_level(4e-3), delta=V_EPS_V)

    def test_planted_weak_driver_fails_only_at_the_strong_drive(self):
        """Planted fault: both halves of the driver double their resistance."""
        weak = {"r_down": 2 * R_DOWN_OHM, "r_up": 2 * R_UP_OHM}
        weak_result = output_level(dc_load_trace(8e-3, **weak))
        self.assertAlmostEqual(weak_result.v_worst_v, 0.8, delta=V_EPS_V)
        self.assertFalse(weak_result.check.passed)
        self.assertFalse(weak_result.passed)
        self.assertEqual(len(weak_result.failures()), 1)
        self.assertIn("VOL", weak_result.failures()[0])
        weak_high = output_level(dc_load_trace(-8e-3, **weak))
        self.assertAlmostEqual(weak_high.v_worst_v, 3.3 - 1.12, delta=V_EPS_V)
        self.assertFalse(weak_high.passed)
        self.assertIn("VOH", weak_high.failures()[0])
        self.assertTrue(output_level(dc_load_trace(4e-3, **weak)).passed)
        self.assertTrue(output_level(dc_load_trace(-4e-3, **weak)).passed)

    def test_checks_follow_the_caller_supplied_limits(self):
        limits = extract_pad.OutputLimits(vol_max_v=0.15, voh_min_v=3.05)
        self.assertFalse(output_level(dc_load_trace(4e-3), limits=limits).passed)
        self.assertFalse(output_level(dc_load_trace(-4e-3), limits=limits).passed)
        self.assertFalse(output_level(dc_load_trace(-8e-3), limits=limits).passed)

    def test_load_mismatch_is_rejected(self):
        """Planted fault: the bench forces another current than the one declared."""
        with self.assertRaises(ValueError):
            output_level(dc_load_trace(8e-3), i_load_a=4e-3)
        with self.assertRaises(ValueError):
            output_level(dc_load_trace(-4e-3), i_load_a=4e-3)
        with self.assertRaises(ValueError):
            output_level(dc_load_trace(4e-3), i_load_a=-4e-3)

    def test_load_within_tolerance_is_accepted_and_the_tolerance_is_caller_set(self):
        time, pad, _ = dc_load_trace(4e-3)
        trace = (time, pad, [4.004e-3] * 31)
        self.assertTrue(output_level(trace, i_load_a=4e-3).passed)
        with self.assertRaises(ValueError):
            output_level(trace, 4e-3, load_tolerance=0.0)
        with self.assertRaises(ValueError):
            output_level(trace, 4e-3, load_tolerance=-0.1)

    def test_load_tolerance_includes_both_boundaries(self):
        for load in LOADS_A:
            time, pad, _ = dc_load_trace(load)
            for factor in (0.99, 1.01):
                with self.subTest(load=load, factor=factor):
                    current = [load * factor] * len(time)
                    result = output_level((time, pad, current), load)
                    self.assertTrue(result.passed)
                    self.assertAlmostEqual(result.i_mean_a, current[0], delta=1e-18)
            for factor in (0.989999, 1.010001):
                with (
                    self.subTest(load=load, factor=factor),
                    self.assertRaises(ValueError),
                ):
                    output_level((time, pad, [load * factor] * len(time)), load)

    def test_inclusive_output_voltage_limits(self):
        limits = extract_pad.OutputLimits(0.036, 3.248)
        for load, trace in (
            (4e-3, dc_load_trace(4e-3, r_down=9)),
            (-4e-3, dc_load_trace(-4e-3, r_up=13)),
        ):
            with self.subTest(load=load):
                result = output_level(trace, limits=limits)
                self.assertTrue(result.passed, result.failures())
                self.assertEqual(result.check.value, trace[1][-1])
                self.assertEqual(result.limits, limits)
        tighter = extract_pad.OutputLimits(0.035999, 3.248001)
        self.assertFalse(
            output_level(dc_load_trace(4e-3, r_down=9), limits=tighter).passed
        )
        self.assertFalse(
            output_level(dc_load_trace(-4e-3, r_up=13), limits=tighter).passed
        )

    def test_current_outside_the_window_is_not_checked(self):
        """The load source switches on at the settling time: only the window counts."""
        time, pad, current = dc_load_trace(4e-3)
        current = [0.0 if t < SETTLE_S else 4e-3 for t in time]
        self.assertTrue(output_level((time, pad, current), 4e-3).passed)

    def test_rounded_window_endpoints_count_for_voltage_and_load(self):
        # The two unit conversions round one float outside the closed window.
        window = (1000 * 1e-9, 2e-6)
        time = [1e-6, 1.5e-6, 2000 * 1e-9]
        for endpoint in (0, 2):
            with self.subTest(endpoint=endpoint):
                pad = [0.3] * 3
                current = [4e-3] * 3
                pad[endpoint] = 0.5
                result = output_level((time, pad, current), window=window)
                self.assertEqual(result.n_samples, 3)
                self.assertEqual(result.v_worst_v, 0.5)
                self.assertFalse(result.passed)

                current[endpoint] = 0.0
                with self.assertRaisesRegex(ValueError, "declared load"):
                    output_level((time, pad, current), 4e-3, window=window)

    def test_samples_two_float_steps_outside_window_are_excluded(self):
        window = (1000 * 1e-9, 2e-6)
        time = [
            math.nextafter(1e-6, -math.inf),
            1.5e-6,
            math.nextafter(2000 * 1e-9, math.inf),
        ]
        result = output_level(
            (time, [0.5, 0.3, 0.5], [0, 4e-3, 0]), 4e-3, window=window
        )
        self.assertEqual(result.n_samples, 1)
        self.assertEqual(result.v_worst_v, 0.3)
        self.assertTrue(result.passed)

    def test_trace_covers_window_with_one_float_step_of_roundoff(self):
        window = (1e-6, 2000 * 1e-9)
        first, last = 1000 * 1e-9, 2e-6
        pad, current = [0.3, 0.3], [4e-3, 4e-3]
        result = output_level(([first, last], pad, current), window=window)
        self.assertEqual(result.n_samples, 2)
        self.assertEqual(result.window, window)
        for time in (
            [math.nextafter(first, math.inf), last],
            [first, math.nextafter(last, -math.inf)],
        ):
            with (
                self.subTest(time=time),
                self.assertRaisesRegex(ValueError, "does not cover"),
            ):
                output_level((time, pad, current), window=window)

    def test_window_without_samples_is_rejected(self):
        time, pad, current = dc_load_trace(4e-3)
        for window in [
            (4e-6, 5e-6),
            (-1e-6, 1e-6),
            (0.55e-6, 0.58e-6),
            (1e-6, 1e-6),
            (2e-6, 1e-6),
            (float("nan"), 2e-6),
            (1e-6,),
            (1e-6, 2e-6, 3e-6),
            None,
        ]:
            with self.subTest(window=window), self.assertRaises(ValueError):
                output_level((time, pad, current), window=window)

    def test_degenerate_load_is_rejected(self):
        time, pad, _ = dc_load_trace(4e-3)
        for i_load_a in (0.0, float("nan"), float("inf"), None, "4e-3"):
            with self.subTest(i_load_a=i_load_a), self.assertRaises(ValueError):
                extract_pad.extract_output_level(
                    time,
                    pad,
                    [4e-3] * len(time),
                    i_load_a=i_load_a,
                    window=WINDOW,
                    limits=OUTPUT_LIMITS,
                )

    def test_bench_arguments_are_required(self):
        time, pad, current = dc_load_trace(4e-3)
        with self.assertRaises(TypeError):
            extract_pad.extract_output_level(
                time, pad, current, i_load_a=4e-3, limits=OUTPUT_LIMITS
            )
        with self.assertRaises(TypeError):
            extract_pad.extract_output_level(
                time, pad, current, i_load_a=4e-3, window=WINDOW
            )

    def test_result_serialises_for_an_evidence_record(self):
        result = output_level(dc_load_trace(-8e-3))
        record = json.loads(json.dumps(result.as_dict()))
        self.assertTrue(record["passed"])
        self.assertEqual(record["level"], "high")
        self.assertEqual(record["i_load_a"], -8e-3)
        self.assertEqual(record["window"], list(WINDOW))
        self.assertEqual(record["n_samples"], 21)
        self.assertAlmostEqual(record["v_worst_v"], 3.3 - 0.56, delta=V_EPS_V)


class SwitchingTest(unittest.TestCase):
    def test_hand_computed_edges(self):
        time = [k * 1e-9 for k in range(7)]
        src = [0.0, 0.0, 1.2, 1.2, 1.2, 0.0, 0.0]
        dest = [0.0, 0.0, 0.0, 3.3, 3.3, 3.3, 0.0]
        result = switching((time, src, dest))
        self.assertEqual(len(result.edges), 2)
        rise, fall = result.edges
        self.assertEqual((rise.src_edge, rise.dest_edge), ("rising", "rising"))
        self.assertAlmostEqual(rise.src_time_s, 1.5e-9, delta=T_EPS_S)
        self.assertAlmostEqual(rise.dest_time_s, 2.5e-9, delta=T_EPS_S)
        self.assertAlmostEqual(rise.delay_s, 1.0e-9, delta=T_EPS_S)
        self.assertAlmostEqual(rise.transition_s, 0.8e-9, delta=T_EPS_S)
        self.assertEqual((fall.src_edge, fall.dest_edge), ("falling", "falling"))
        self.assertAlmostEqual(fall.delay_s, 1.0e-9, delta=T_EPS_S)
        self.assertAlmostEqual(fall.transition_s, 0.8e-9, delta=T_EPS_S)
        self.assertAlmostEqual(result.tp_lh.value, 1.0e-9, delta=T_EPS_S)
        self.assertAlmostEqual(result.tp_hl.value, 1.0e-9, delta=T_EPS_S)
        self.assertAlmostEqual(result.rise.value, 0.8e-9, delta=T_EPS_S)
        self.assertAlmostEqual(result.fall.value, 0.8e-9, delta=T_EPS_S)

    def test_known_answer_every_edge_in_both_directions(self):
        result = switching(switching_trace())
        self.assertEqual(len(result.edges), 2 * N_PERIODS)
        self.assertEqual(
            [e.dest_edge for e in result.edges],
            ["rising", "falling"] * N_PERIODS,
        )
        delay, transition = known_delay(), 0.8 * DEST_SLEW_S
        for edge in result.edges:
            with self.subTest(edge=edge.src_edge, at=edge.src_time_s):
                self.assertAlmostEqual(edge.delay_s, delay, delta=T_EPS_S)
                self.assertAlmostEqual(edge.transition_s, transition, delta=T_EPS_S)
        self.assertAlmostEqual(result.tp_lh.value, delay, delta=T_EPS_S)
        self.assertAlmostEqual(result.tp_hl.value, delay, delta=T_EPS_S)
        self.assertAlmostEqual(result.rise.value, transition, delta=T_EPS_S)
        self.assertAlmostEqual(result.fall.value, transition, delta=T_EPS_S)
        self.assertEqual(result.c_load_f, C_LOAD_F)
        self.assertAlmostEqual(
            result.edges[0].src_time_s, SRC_FIRST_EDGE_S + SRC_SLEW_S / 2, delta=T_EPS_S
        )
        self.assertTrue(result.passed)
        self.assertEqual(result.failures(), [])

    def test_known_answer_follows_delay_and_slews(self):
        result = switching(
            switching_trace(delay_s=4e-9, dest_slew_s=1e-9, src_slew_s=2e-9)
        )
        delay = known_delay(4e-9, 2e-9, 1e-9)
        self.assertAlmostEqual(delay, 3.5e-9, delta=T_EPS_S)
        self.assertAlmostEqual(result.tp_lh.value, delay, delta=T_EPS_S)
        self.assertAlmostEqual(result.rise.value, 0.8e-9, delta=T_EPS_S)

    def test_asymmetric_slews_are_reported_per_direction(self):
        """Planted fault: every fall takes five times longer than every rise."""
        time, src, _ = switching_trace()
        start = SRC_FIRST_EDGE_S + DELAY_S
        half = PERIOD_S / 2
        dest = square_wave(time, low=0.0, high=3.3, slew_s=1e-9, first_edge_s=start)
        for k, t in enumerate(time):
            phase = (t - start) % PERIOD_S
            if t >= start and half <= phase < half + 5e-9:
                dest[k] = 3.3 * (1 - (phase - half) / 5e-9)
        limits = extract_pad.SwitchingLimits(
            tp_lh_max_s=3e-9, tp_hl_max_s=4e-9, rise_max_s=3e-9, fall_max_s=3e-9
        )
        result = switching((time, src, dest), limits=limits)
        self.assertAlmostEqual(result.tp_lh.value, 1.5e-9, delta=T_EPS_S)
        self.assertAlmostEqual(result.tp_hl.value, 3.5e-9, delta=T_EPS_S)
        self.assertAlmostEqual(result.rise.value, 0.8e-9, delta=T_EPS_S)
        self.assertAlmostEqual(result.fall.value, 4.0e-9, delta=T_EPS_S)
        self.assertTrue(result.rise.passed)
        self.assertFalse(result.fall.passed)
        self.assertEqual(len(result.failures()), 1)
        self.assertIn("fall time", result.failures()[0])

    def inverting_trace(self):
        time = [k * 1e-9 for k in range(15)]
        src = [0, 0, 1.2, 1.2, 1.2, 1.2, 0, 0, 0, 0, 0, 0, 0, 0, 0]
        dest = [3.3, 3.3, 3.3, 1.65, 0, 0, 0, 1.65, 3.3, 3.3, 3.3, 1.65, 0, 0, 0]
        return time, src, dest

    def test_hand_computed_inverting_edges(self):
        result = switching(self.inverting_trace(), inverting=True)
        self.assertEqual(
            [(e.src_edge, e.dest_edge) for e in result.edges],
            [("rising", "falling"), ("falling", "rising")],
        )
        for edge in result.edges:
            with self.subTest(edge=edge.src_edge):
                self.assertAlmostEqual(edge.delay_s, 1.5e-9, delta=T_EPS_S)
                self.assertAlmostEqual(edge.transition_s, 1.6e-9, delta=T_EPS_S)
        self.assertTrue(result.passed)

    def test_inverting_path_without_the_flag_is_rejected(self):
        """The opposite-polarity response cannot borrow an edge from the next half-cycle."""
        with self.assertRaises(ValueError):
            switching(self.inverting_trace())

    def test_inverting_path_pairs_opposite_edges(self):
        result = switching(switching_trace(inverting=True), inverting=True)
        self.assertTrue(result.inverting)
        self.assertEqual(
            [(e.src_edge, e.dest_edge) for e in result.edges],
            [("rising", "falling"), ("falling", "rising")] * N_PERIODS,
        )
        for edge in result.edges:
            with self.subTest(edge=edge.src_edge):
                self.assertAlmostEqual(edge.delay_s, known_delay(), delta=T_EPS_S)
                self.assertAlmostEqual(
                    edge.transition_s, 0.8 * DEST_SLEW_S, delta=T_EPS_S
                )
        self.assertTrue(result.passed)

    def test_slowest_edge_sets_the_checks(self):
        time = [k * 1e-9 for k in range(17)]
        src = [0, 0, 1.2, 1.2, 1.2, 1.2, 0, 0, 0, 0, 1.2, 1.2, 1.2, 1.2, 1.2, 1.2, 1.2]
        dest = [
            0,
            0,
            0,
            1.65,
            3.3,
            3.3,
            3.3,
            1.65,
            0,
            0,
            0,
            0.55,
            1.1,
            1.65,
            2.2,
            2.75,
            3.3,
        ]
        result = switching((time, src, dest))
        self.assertEqual(len(result.edges), 3)
        self.assertAlmostEqual(result.edges[2].delay_s, 3.5e-9, delta=T_EPS_S)
        self.assertAlmostEqual(result.tp_lh.value, 3.5e-9, delta=T_EPS_S)
        self.assertAlmostEqual(result.tp_hl.value, 1.5e-9, delta=T_EPS_S)
        self.assertAlmostEqual(result.rise.value, 4.8e-9, delta=T_EPS_S)
        self.assertAlmostEqual(result.fall.value, 1.6e-9, delta=T_EPS_S)
        self.assertFalse(result.tp_lh.passed)
        self.assertTrue(result.tp_hl.passed)
        self.assertFalse(result.rise.passed)
        self.assertTrue(result.fall.passed)
        self.assertFalse(result.passed)
        self.assertEqual(len(result.failures()), 2)

    def test_planted_slow_buffer_fails_every_timing_check(self):
        """Planted fault: the buffer answers late and slews slowly, but completes."""
        result = switching(switching_trace(delay_s=3e-9, dest_slew_s=6e-9))
        self.assertEqual(len(result.edges), 2 * N_PERIODS)
        self.assertAlmostEqual(result.tp_lh.value, 5.5e-9, delta=T_EPS_S)
        self.assertAlmostEqual(result.rise.value, 4.8e-9, delta=T_EPS_S)
        self.assertFalse(result.passed)
        self.assertEqual(len(result.failures()), 4)

    def test_planted_dead_output_is_rejected(self):
        """Planted fault: the destination never moves."""
        time, src, _ = switching_trace()
        with self.assertRaises(ValueError):
            switching((time, src, [0.0] * len(time)))

    def test_planted_output_that_never_reaches_90_percent_is_rejected(self):
        """Planted fault: the edge stalls at 80 % of the swing, so it has no rise time."""
        time, src, _ = switching_trace()
        start = SRC_FIRST_EDGE_S + DELAY_S
        dest = [
            0.8 * DEST_HIGH_V * (1 - math.exp(-(t - start) / 1e-9))
            if t >= start
            else 0.0
            for t in time
        ]
        with self.assertRaises(ValueError):
            switching((time, src, dest))

    def test_incomplete_pulse_cannot_borrow_a_later_slew_endpoint(self):
        src = [1, 0, 0, 0, 1, 1, 1, 0, 0, 0, 1, 1, 1]
        dest = [1, 1, 0, 0, 0, 0.8, 0.8, 0.8, 0, 0, 0, 1, 1]
        time = [k * 1e-9 for k in range(len(src))]
        limits = extract_pad.SwitchingLimits(10e-9, 10e-9, 10e-9, 10e-9)
        for inverting in (False, True):
            answer = [1 - v for v in dest] if inverting else dest
            with self.subTest(inverting=inverting), self.assertRaises(ValueError):
                switching(
                    (time, src, answer),
                    src_high_v=1,
                    dest_high_v=1,
                    inverting=inverting,
                    limits=limits,
                )

    def test_slew_start_cannot_be_borrowed_from_an_earlier_pulse(self):
        src = [0, 0, 0, 0, 1, 1, 1, 0, 0, 0]
        dest = [0, 1, 1, 0.2, 0.2, 1, 1, 1, 0, 0]
        time = [k * 1e-9 for k in range(len(src))]
        with self.assertRaises(ValueError):
            switching((time, src, dest), src_high_v=1, dest_high_v=1)

    def test_responses_must_fit_their_stimulus_half_cycles(self):
        limits = extract_pad.SwitchingLimits(10e-9, 10e-9, 10e-9, 10e-9)
        cases = {
            "out of order": (
                [0, 0, 0, 1, 1, 1, 0, 0, 0, 0],
                [0, 1, 1, 1, 1, 1, 1, 0, 0, 1],
            ),
            "midpoint on time but endpoint late": (
                [0, 1, 1, 1, 0, 0, 0, 0],
                [0, 0, 0.6, 0.8, 0.9, 1, 0, 0],
            ),
            "endpoint at next source midpoint": (
                [0, 1, 1, 1, 0.5, 0, 0, 0],
                [0, 0, 0.6, 0.8, 0.9, 1, 0, 0],
            ),
            "multiple answers": (
                [0, 1, 1, 1, 1, 1, 1, 0, 0, 0],
                [0, 0, 1, 0, 1, 1, 1, 1, 0, 0],
            ),
        }
        for case, (src, dest) in cases.items():
            time = [k * 1e-9 for k in range(len(src))]
            with self.subTest(case=case), self.assertRaises(ValueError):
                switching((time, src, dest), src_high_v=1, dest_high_v=1, limits=limits)

    def test_ge5_slew_endpoint_must_precede_next_stimulus_midpoint(self):
        pad = [2.97] + [0] * 10 + [2.97] * 4
        time = [k * 1e-9 for k in range(len(pad))]
        limits = extract_pad.SwitchingLimits(10e-9, 10e-9, 10e-9, 10e-9)

        def measure(scale):
            # At scale 1, DIN reaches 0.108 V as PAD reaches 1.485 V at 10.5 ns.
            din = [1.08] * 10 + [0.1188 * scale, 0.0972 * scale, 0, 1.08, 1.08]
            return switching(
                (time, pad, din), src_high_v=2.97, dest_high_v=1.08, limits=limits
            )

        self.assertTrue(measure(0.999).passed)
        for scale in (1.0, 1.001):
            with (
                self.subTest(scale=scale),
                self.assertRaisesRegex(ValueError, "never reaches the 10 % level"),
            ):
                measure(scale)

    def test_ge5_coincident_midpoints_have_zero_delay(self):
        pad = [0, 2.376, 2.97, 2.97, 0, 0]
        din = [0, 0.864, 1.08, 1.08, 0, 0]

        def measure(time, src, dest, scale):
            response = dest.copy()
            response[1] *= scale
            return switching(
                (time, src, response), src_high_v=max(src), dest_high_v=max(dest)
            )

        # Check both signs of interpolation roundoff by exchanging the rails.
        for src, dest in ((pad, din), (din, pad)):
            # At the later origin the distinct control delay is below one time ULP.
            for origin in (0.0, 1e4):
                time = [origin + k * 1e-9 for k in range(len(pad))]
                with self.subTest(src_high=max(src), origin=origin):
                    result = measure(time, src, dest, 1.0)
                    self.assertTrue(result.passed)
                    self.assertEqual(
                        result.edges[0].src_time_s, result.edges[0].dest_time_s
                    )
                    self.assertEqual(result.edges[0].delay_s, 0.0)
                    self.assertEqual(result.tp_lh.value, 0.0)
                    # Lowering the first response sample postpones the midpoint.
                    late = measure(time, src, dest, 0.999).edges[0]
                    expected_delay = 0.625 * (1 / 0.999 - 1) * (time[1] - time[0])
                    self.assertAlmostEqual(late.delay_s, expected_delay, delta=1e-21)
                    with self.assertRaisesRegex(ValueError, "found 0"):
                        measure(time, src, dest, 1.001)

    def test_slew_endpoint_is_inclusive_in_both_directions(self):
        src = [0, 1, 1, 1, 0, 0, 0]
        for inverting, dest in (
            (False, [0, 0, 1, 1, 1, 0.1, 0.1]),
            (True, [1, 1, 0, 0, 0, 0.9, 0.9]),
        ):
            for count in (6, 7):
                time = [k * 1e-9 for k in range(count)]
                with self.subTest(inverting=inverting, count=count):
                    result = switching(
                        (time, src[:count], dest[:count]),
                        src_high_v=1,
                        dest_high_v=1,
                        inverting=inverting,
                    )
                    self.assertAlmostEqual(
                        result.edges[-1].transition_s, 8e-9 / 9, delta=T_EPS_S
                    )
                    self.assertTrue(result.passed)

    def test_slew_can_start_from_a_previous_inclusive_endpoint(self):
        src = [0, 1, 1, 1, 0, 0, 0, 1, 1, 1]
        dest = [0.1, 0.1, 0.9, 0.9, 0.9, 0.1, 0.1, 0.1, 0.9, 0.9]
        time = [k * 1e-9 for k in range(len(src))]
        result = switching((time, src, dest), src_high_v=1, dest_high_v=1)
        self.assertTrue(result.passed)
        self.assertEqual(len(result.edges), 3)
        for edge in result.edges:
            self.assertAlmostEqual(edge.transition_s, 1e-9, delta=T_EPS_S)

    def test_ge5_input_slew_endpoint_uses_first_contact(self):
        src = [0, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0]
        time = [k * 1e-9 for k in range(len(src))]
        limits = extract_pad.SwitchingLimits(3e-9, 3e-9, 2e-9, 3e-9)
        for high_hold in (0.972, 1.08):
            with self.subTest(high_hold=high_hold):
                dest = [
                    0,
                    0,
                    0.972,
                    0.972,
                    0.972,
                    0.972,
                    high_hold,
                    high_hold,
                    high_hold,
                    0,
                    0,
                    0,
                    0,
                ]
                result = switching(
                    (time, src, dest), src_high_v=1, dest_high_v=1.08, limits=limits
                )
                self.assertTrue(result.passed, result.failures())
                self.assertAlmostEqual(result.rise.value, 8e-9 / 9, delta=1e-21)

        undershoot = [0, 0] + [0.971999] * 7 + [0] * 4
        with self.assertRaisesRegex(ValueError, "never reaches the 90 % level"):
            switching((time, src, undershoot), src_high_v=1, dest_high_v=1.08)

        too_high = [0, 0] + [1.08] * 7 + [0.108001] * 4
        with self.assertRaisesRegex(ValueError, "never reaches the 10 % level"):
            switching((time, src, too_high), src_high_v=1, dest_high_v=1.08)

    def test_ge5_slew_departures_from_endpoint_plateaus(self):
        src = [0, 1, 1, 1, 0, 0, 0, 1, 1, 1]
        time = [k * 1e-9 for k in range(len(src))]
        for high, low_endpoint, high_endpoint in (
            (1.08, 0.108, 0.972),
            (2.97, 0.297, 2.673),
        ):
            dest = [
                low_endpoint,
                low_endpoint,
                high_endpoint,
                high_endpoint,
                high_endpoint,
                low_endpoint,
                low_endpoint,
                low_endpoint,
                high_endpoint,
                high_endpoint,
            ]
            with self.subTest(high=high):
                result = switching((time, src, dest), src_high_v=1, dest_high_v=high)
                self.assertTrue(result.passed)
                for edge in result.edges:
                    self.assertAlmostEqual(edge.transition_s, 1e-9, delta=1e-21)

    def test_inclusive_timing_limits(self):
        trace = switching_trace()
        limits = extract_pad.SwitchingLimits(2.5e-9, 2.5e-9, 2.4e-9, 2.4e-9)
        result = switching(trace, limits=limits)
        self.assertTrue(result.passed, result.failures())
        self.assertEqual(result.limits, limits)
        self.assertEqual(result.rise.value, switching(trace).rise.value)
        tighter = extract_pad.SwitchingLimits(
            2.499999e-9, 2.499999e-9, 2.399999e-9, 2.399999e-9
        )
        result = switching(trace, limits=tighter)
        self.assertEqual(len(result.failures()), 4)

    def test_truncated_trace_is_rejected(self):
        """The trace ends inside an answer: no crossing, or no 90 % level."""
        time, src, dest = switching_trace()
        cases = {
            "before the destination crosses": SRC_FIRST_EDGE_S + 1.0e-9,
            "after it crosses, before 90 %": SRC_FIRST_EDGE_S + 3.5e-9,
        }
        for case, end in cases.items():
            cut = next(k for k, t in enumerate(time) if t > end)
            with self.subTest(case=case), self.assertRaises(ValueError):
                switching((time[:cut], src[:cut], dest[:cut]))

    def test_trace_starting_inside_an_edge_is_rejected(self):
        time = [k * 1e-9 for k in range(4)]
        src = [0.0, 1.2, 1.2, 1.2]
        dest = [1.0, 1.2, 3.3, 3.3]
        with self.assertRaises(ValueError):
            switching((time, src, dest))

    def test_one_direction_alone_is_not_a_measurement(self):
        time, src, _ = switching_trace()
        dest = square_wave(
            time,
            low=0.0,
            high=3.3,
            slew_s=DEST_SLEW_S,
            first_edge_s=SRC_FIRST_EDGE_S + DELAY_S,
            period_s=1e-3,
        )
        with self.assertRaises(ValueError):
            switching((time, src, dest))

    def test_checks_follow_the_caller_supplied_limits(self):
        limits = extract_pad.SwitchingLimits(
            tp_lh_max_s=2.4e-9, tp_hl_max_s=3e-9, rise_max_s=2e-9, fall_max_s=2e-9
        )
        result = switching(switching_trace(), limits=limits)
        self.assertFalse(result.tp_lh.passed)
        self.assertTrue(result.tp_hl.passed)
        self.assertFalse(result.rise.passed)
        self.assertFalse(result.fall.passed)

    def test_load_capacitance_is_recorded_and_validated(self):
        result = switching(switching_trace(), c_load_f=1e-12)
        self.assertEqual(result.c_load_f, 1e-12)
        for c_load_f in (0.0, -1e-12, float("nan"), None, "20p"):
            with self.subTest(c_load_f=c_load_f), self.assertRaises(ValueError):
                switching(switching_trace(), c_load_f=c_load_f)

    def test_bad_swings_and_flags_are_rejected(self):
        trace = switching_trace()
        for change in [
            {"src_low_v": 1.2, "src_high_v": 0.0},
            {"dest_low_v": 1.0, "dest_high_v": 1.0},
            {"dest_high_v": float("inf")},
            {"src_low_v": None},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                switching(trace, **change)
        for inverting in ("yes", 1, None):
            with self.subTest(inverting=inverting), self.assertRaises(TypeError):
                switching(trace, inverting=inverting)

    def test_malformed_traces_are_rejected(self):
        time, src, dest = switching_trace()
        with self.assertRaises(ValueError):
            switching((time[:-1], src, dest))
        with self.assertRaises(ValueError):
            switching((time[::-1], src, dest))

    def test_bench_arguments_are_required(self):
        trace = switching_trace()
        time, src, dest = trace
        with self.assertRaises(TypeError):
            extract_pad.extract_switching(
                time,
                src,
                dest,
                src_low_v=0.0,
                src_high_v=1.2,
                dest_low_v=0.0,
                dest_high_v=3.3,
                c_load_f=C_LOAD_F,
            )
        with self.assertRaises(TypeError):
            extract_pad.extract_switching(
                time,
                src,
                dest,
                src_low_v=0.0,
                src_high_v=1.2,
                dest_low_v=0.0,
                dest_high_v=3.3,
                limits=SW_LIMITS,
            )

    def test_result_serialises_for_an_evidence_record(self):
        result = switching(switching_trace())
        record = json.loads(json.dumps(result.as_dict()))
        self.assertTrue(record["passed"])
        self.assertEqual(record["c_load_f"], C_LOAD_F)
        self.assertFalse(record["inverting"])
        self.assertEqual(len(record["edges"]), 2 * N_PERIODS)
        self.assertAlmostEqual(
            record["edges"][0]["delay_s"], known_delay(), delta=T_EPS_S
        )
        self.assertEqual(record["edges"][0]["src_edge"], "rising")
        self.assertTrue(record["rise"]["passed"])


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
