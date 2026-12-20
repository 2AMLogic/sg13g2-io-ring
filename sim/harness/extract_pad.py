"""Pad characterization: input thresholds, output levels, switching, capacitance.

BLOCK-SPECIFIC MODULE for sg13g2-io-ring. It sits beside the generic core of
this package without editing it, and it reads no PDK, netlist or ngspice: the
extractors are pure functions over already-sampled traces, so they are
verified on synthetic data alone. Time is in seconds, voltage in volts,
current in amperes, capacitance in farads and frequency in hertz throughout.

Waveform conventions
--------------------
* A trace is ``time_s`` plus one or more signal columns of equal length.
  Time must be strictly increasing and every sample finite.
* A **level crossing** lies between two adjacent samples that bracket it and
  is linearly interpolated between them. The interpolated crossing is exact
  when both traces are straight between those two samples (a linear ramp, a
  linear slew). An ideal step (the signal snaps between two samples) is
  reported at the midpoint of its bracket, so it is resolved to within half
  the sampling step; sample finer than the feature being timed. Midpoint
  crossings require a change of side, with a plateau timed at first contact
  if it continues to the opposite side. Slew endpoints include equality.
  Samples within 1e-12 times the declared swing of a crossing level count
  as contact with that level, allowing for floating-point roundoff.
* Current into the pad is positive. ``I_OL`` (the output sinking current) is
  positive and ``I_OH`` (the output sourcing current) negative.

Measurements
------------
* **Input thresholds** (:func:`extract_input_thresholds`): ``PAD`` is ramped
  up and back down and ``DIN`` is watched. ``V_IH`` is the ``PAD`` voltage
  at which ``DIN`` crosses the midpoint of its swing while ``PAD`` rises;
  ``V_IL`` is the same crossing while ``PAD`` falls. The two legs are told
  apart by the slope of ``PAD``, so the receiver may or may not invert. The
  Schmitt hysteresis is ``V_IH`` - ``V_IL``.
* **Output levels** (:func:`extract_output_level`): a current is forced into
  ``PAD`` and the voltage is read over a window after it has settled. The
  reported level is the worst sample in the window: the largest for ``V_OL``
  (current into the pad) and the smallest for ``V_OH`` (current out of it).
* **Switching** (:func:`extract_switching`): a square wave drives the source
  and every edge is timed. The propagation delay is from the source's 50 %
  crossing to the destination's 50 % crossing; the rise time is the
  destination's 10 % to 90 % crossing interval, the fall time 90 % to 10 %.
  Each destination transition must reach its endpoint in the corresponding
  stimulus half-cycle. Each check uses the slowest edge, so one bad edge
  cannot hide behind the others.
* **Capacitance** (:func:`extract_pad_capacitance`): ``C_pad = Im(Y_in) /
  omega`` with ``Y_in = I_ac / V_ac``, the small-signal current into ``PAD``
  per volt at one frequency. Nothing is de-embedded: a series resistance
  makes the reading lower than the capacitance behind it (see the function).

Limits
------
Each ``*Limits`` class carries the caller's pass/fail bounds. Every field is
required and none has a default: this module holds no limit of its own, so a
test can supply synthetic numbers before ``spec/io-ring.md`` is ratified.
Inclusive numerical limit comparisons allow a relative roundoff tolerance
of 1e-12 (including cancellation when subtracting interpolated times).
Measured values and caller-supplied limits are reported without rounding.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from numbers import Complex, Real

Window = tuple[float, float]
_Crossing = tuple[int, float]  # Left sample index and fraction of its interval.

_ROUNDOFF_REL_TOL = 1e-12

__all__ = [
    "CapacitanceLimits",
    "Check",
    "Edge",
    "InputLimits",
    "InputThresholds",
    "OutputLevel",
    "OutputLimits",
    "PadCapacitance",
    "Switching",
    "SwitchingLimits",
    "Window",
    "extract_input_thresholds",
    "extract_output_level",
    "extract_pad_capacitance",
    "extract_switching",
]


def _finite(value: object, where: str) -> float:
    """``value`` as a float, or ValueError naming ``where`` if it is not a finite number."""
    try:
        number = float(value)
        valid = (
            not isinstance(value, bool)
            and isinstance(value, Real)
            and math.isfinite(number)
        )
    except (TypeError, ValueError, OverflowError):
        valid = False
    if not valid:
        raise ValueError(f"{where} must be a finite number, got {value!r}")
    return number


def _samples(values: Iterable[float], name: str) -> tuple[float, ...]:
    out = tuple(_finite(v, f"{name}[{i}]") for i, v in enumerate(values))
    if not out:
        raise ValueError(f"{name} is empty: at least one sample is required")
    return out


def _traces(time_s: Iterable[float], **columns: Iterable[float]) -> tuple:
    """Validated ``(time, *columns)``: finite, equal length, time strictly increasing."""
    time = _samples(time_s, "time_s")
    out = []
    for name, values in columns.items():
        column = _samples(values, name)
        if len(column) != len(time):
            raise ValueError(
                f"{name} has {len(column)} samples but time_s has {len(time)}"
            )
        out.append(column)
    for i in range(1, len(time)):
        if not time[i] > time[i - 1]:
            raise ValueError(
                f"time_s must be strictly increasing: time_s[{i}]={time[i]!r} "
                f"does not follow time_s[{i - 1}]={time[i - 1]!r}"
            )
    return (time, *out)


def _window(window: object, name: str) -> Window:
    try:
        start, end = window
    except (TypeError, ValueError):
        raise ValueError(
            f"{name} must be a (start, end) pair of times in seconds, got {window!r}"
        ) from None
    start = _finite(start, f"{name}[0]")
    end = _finite(end, f"{name}[1]")
    if not start < end:
        raise ValueError(f"{name} must satisfy start < end, got ({start!r}, {end!r})")
    return start, end


def _in_window(time: tuple[float, ...], window: Window, name: str) -> list[int]:
    """Indices of the samples inside the closed ``window``; never empty."""
    start, end = window
    # Unit conversion can round nominally equal times to adjacent floats.
    # Expand the containing interval by one float for each inclusion check.
    if start < math.nextafter(time[0], -math.inf) or end > math.nextafter(
        time[-1], math.inf
    ):
        raise ValueError(
            f"the trace spans {time[0]!r}..{time[-1]!r} s and does not cover "
            f"{name} {start!r}..{end!r} s"
        )
    first = math.nextafter(start, -math.inf)
    last = math.nextafter(end, math.inf)
    indices = [i for i, t in enumerate(time) if first <= t <= last]
    if not indices:
        raise ValueError(f"no sample falls inside {name} {start:.6g}..{end:.6g} s")
    return indices


def _swing(low: object, high: object, name: str) -> tuple[float, float]:
    """Validated ``(low, high)`` swing of the ``name`` signal; ``low < high``."""
    lo = _finite(low, f"{name}_low_v")
    hi = _finite(high, f"{name}_high_v")
    if not lo < hi:
        raise ValueError(
            f"{name}_low_v must be below {name}_high_v, got {lo!r} and {hi!r}"
        )
    return lo, hi


def _at_most(value: float, limit: float, *, abs_tol: float = 0.0) -> bool:
    """Inclusive bound allowing only floating-point roundoff at the boundary."""
    return value <= limit or math.isclose(
        value, limit, rel_tol=_ROUNDOFF_REL_TOL, abs_tol=abs_tol
    )


def _at_least(value: float, limit: float) -> bool:
    return _at_most(limit, value)


def _midpoint_crossings(
    values: tuple, level: float, level_tol: float
) -> list[tuple[int, float, bool]]:
    """Chronological ``(k, f, rising)`` crossings, requiring a strict side change.

    Samples within level_tol of the midpoint form a plateau. Count it once,
    at first contact with the level, if the signal leaves on the opposite side.
    ``k`` and ``f`` identify the bracketing samples and interpolation fraction.
    """
    out = []
    previous = None
    for k, value in enumerate(values):
        if abs(value - level) <= level_tol:
            continue
        if previous is not None:
            a = values[previous]
            if (a < level) != (value < level):
                b = values[previous + 1]
                f = 1.0 if abs(b - level) <= level_tol else (level - a) / (b - a)
                out.append((previous, f, value > level))
        previous = k
    return out


def _slew_crossings(
    values: tuple, level: float, level_tol: float, rising: bool, *, arriving: bool
) -> list[tuple[int, float]]:
    """Crossings of a slew boundary, including equality at the sample.

    Start timing when the signal leaves the starting level or crosses it,
    and end timing when it first reaches or crosses the target level.
    """
    out = []
    for k in range(len(values) - 1):
        a, b = values[k], values[k + 1]
        # Snap numerical equality to the crossing level for both the
        # crossing predicate and interpolation, preserving contact time.
        if abs(a - level) <= level_tol:
            a = level
        if abs(b - level) <= level_tol:
            b = level
        if arriving:
            crossed = a < level <= b if rising else a > level >= b
        else:
            crossed = a <= level < b if rising else a >= level > b
        if crossed:
            out.append((k, (level - a) / (b - a)))
    return out


def _at(time: tuple, k: int, f: float) -> float:
    """The interpolated time of a crossing ``(k, f)``."""
    if f == 1.0:
        return time[k + 1]
    return time[k] + f * (time[k + 1] - time[k])


@dataclass(frozen=True)
class Check:
    """One limit comparison: ``value`` against ``limit``, in the limit's unit."""

    value: float
    limit: float
    passed: bool


@dataclass(frozen=True)
class InputLimits:
    """Caller-supplied input-receiver bounds. All required; all > 0."""

    vil_min_v: float
    vih_max_v: float
    hysteresis_min_v: float

    def __post_init__(self) -> None:
        for name in ("vil_min_v", "vih_max_v", "hysteresis_min_v"):
            value = _finite(getattr(self, name), f"limits.{name}")
            if value <= 0:
                raise ValueError(f"limits.{name} must be > 0, got {value!r}")


@dataclass(frozen=True)
class InputThresholds:
    """What the threshold bench measured, and how it compares with the limits.

    ``v_ih_v`` and ``v_il_v`` are the ``PAD`` voltages of the rising-leg and
    falling-leg ``DIN`` midpoint crossings, taken at ``vih_time_s`` and
    ``vil_time_s``; ``hysteresis_v`` is their difference. ``vil``, ``vih``
    and ``hysteresis`` are the checks, each reported on its own.
    """

    v_il_v: float
    v_ih_v: float
    hysteresis_v: float
    vil_time_s: float
    vih_time_s: float
    din_low_v: float
    din_high_v: float
    limits: InputLimits
    vil: Check
    vih: Check
    hysteresis: Check

    @property
    def passed(self) -> bool:
        """True when every check passed."""
        return self.vil.passed and self.vih.passed and self.hysteresis.passed

    def failures(self) -> list[str]:
        """One sentence per failed check, for a record or a log."""
        failures = []
        if not self.vih.passed:
            failures.append(
                f"VIH {self.v_ih_v:.6g} V exceeds the maximum "
                f"{self.limits.vih_max_v:.6g} V"
            )
        if not self.vil.passed:
            failures.append(
                f"VIL {self.v_il_v:.6g} V is below the minimum "
                f"{self.limits.vil_min_v:.6g} V"
            )
        if not self.hysteresis.passed:
            failures.append(
                f"hysteresis {self.hysteresis_v:.6g} V is below the minimum "
                f"{self.limits.hysteresis_min_v:.6g} V"
            )
        return failures

    def as_dict(self) -> dict:
        """A JSON-compatible record of the whole result."""
        return {"passed": self.passed, **asdict(self)}


def extract_input_thresholds(
    time_s: Iterable[float],
    pad_v: Iterable[float],
    din_v: Iterable[float],
    *,
    din_low_v: float,
    din_high_v: float,
    limits: InputLimits,
) -> InputThresholds:
    """The receiver threshold bench: ``V_IL``, ``V_IH`` and the hysteresis.

    ``pad_v`` is ``PAD`` ramped up and back down (``0`` to ``VDDIO`` to
    ``0``) and ``din_v`` the receiver output, both sampled against
    ``time_s``. ``DIN`` is compared with the midpoint of its swing, from
    ``din_low_v`` to ``din_high_v``. Each crossing of that midpoint is
    interpolated between its bracketing samples and the ``PAD`` voltage at
    the crossing is interpolated the same way. A crossing must change sides
    of the midpoint. A dwell on the midpoint is timed at its first contact
    if it subsequently changes sides. ``V_IH`` is the crossing on
    the rising ``PAD`` leg and ``V_IL`` the one on the falling leg; there
    must be exactly one of each, or the ramp is not a threshold measurement
    and ``ValueError`` is raised. The polarity of the receiver does not
    matter: the legs are told apart by the slope of ``PAD``, not of ``DIN``.

    The hysteresis ``V_IH`` - ``V_IL`` is reported as measured, zero or
    negative when the two thresholds coincide or cross. ``VIH`` must not
    exceed ``limits.vih_max_v``, ``VIL`` must reach ``limits.vil_min_v`` and
    the hysteresis ``limits.hysteresis_min_v``.
    """
    time, pad, din = _traces(time_s, pad_v=pad_v, din_v=din_v)
    low, high = _swing(din_low_v, din_high_v, "din")
    mid = low + (high - low) / 2
    on_rising_leg, on_falling_leg = [], []
    level_tol = _ROUNDOFF_REL_TOL * (high - low)
    for k, f, _ in _midpoint_crossings(din, mid, level_tol):
        step = pad[k + 1] - pad[k]
        if step == 0:
            raise ValueError(
                f"PAD is flat between {time[k]:.6g} s and {time[k + 1]:.6g} s "
                "where DIN crosses its midpoint: the ramp direction is undefined"
            )
        (on_rising_leg if step > 0 else on_falling_leg).append((k, f))
    if len(on_rising_leg) != 1:
        raise ValueError(
            f"expected one DIN midpoint crossing on the rising PAD leg, "
            f"found {len(on_rising_leg)}"
        )
    if len(on_falling_leg) != 1:
        raise ValueError(
            f"expected one DIN midpoint crossing on the falling PAD leg, "
            f"found {len(on_falling_leg)}"
        )
    k, f = on_rising_leg[0]
    v_ih = pad[k] + f * (pad[k + 1] - pad[k])
    vih_time = _at(time, k, f)
    k, f = on_falling_leg[0]
    v_il = pad[k] + f * (pad[k + 1] - pad[k])
    vil_time = _at(time, k, f)
    hysteresis = v_ih - v_il
    return InputThresholds(
        v_il_v=v_il,
        v_ih_v=v_ih,
        hysteresis_v=hysteresis,
        vil_time_s=vil_time,
        vih_time_s=vih_time,
        din_low_v=low,
        din_high_v=high,
        limits=limits,
        vil=Check(v_il, limits.vil_min_v, _at_least(v_il, limits.vil_min_v)),
        vih=Check(v_ih, limits.vih_max_v, _at_most(v_ih, limits.vih_max_v)),
        hysteresis=Check(
            hysteresis,
            limits.hysteresis_min_v,
            _at_least(hysteresis, limits.hysteresis_min_v),
        ),
    )


@dataclass(frozen=True)
class OutputLimits:
    """Caller-supplied output-driver bounds: ``VOL`` maximum, ``VOH`` minimum."""

    vol_max_v: float
    voh_min_v: float

    def __post_init__(self) -> None:
        for name in ("vol_max_v", "voh_min_v"):
            value = _finite(getattr(self, name), f"limits.{name}")
            if value <= 0:
                raise ValueError(f"limits.{name} must be > 0, got {value!r}")


@dataclass(frozen=True)
class OutputLevel:
    """One output level under one load; see :func:`extract_output_level`.

    ``level`` is ``"low"`` (``I_OL``, current into the pad) or ``"high"``
    (``I_OH``, current out of it) and ``i_load_a`` the load that produced
    it. ``v_worst_v`` is the level the check uses: the largest ``PAD``
    sample of the window for a low level, the smallest for a high one. The
    mean, the last sample, the minimum, the maximum and the mean pad current
    are reported for diagnosis.
    """

    level: str
    i_load_a: float
    v_worst_v: float
    v_mean_v: float
    v_last_v: float
    v_min_v: float
    v_max_v: float
    i_mean_a: float
    n_samples: int
    window: Window
    limits: OutputLimits
    check: Check

    @property
    def passed(self) -> bool:
        """True when the level check passed."""
        return self.check.passed

    def failures(self) -> list[str]:
        """One sentence when the level check failed, for a record or a log."""
        if self.check.passed:
            return []
        load = f"{abs(self.i_load_a):.6g} A"
        if self.level == "low":
            return [
                (
                    f"VOL {self.v_worst_v:.6g} V at {load} exceeds the maximum "
                    f"{self.limits.vol_max_v:.6g} V"
                )
            ]
        return [
            (
                f"VOH {self.v_worst_v:.6g} V at {load} is below the minimum "
                f"{self.limits.voh_min_v:.6g} V"
            )
        ]

    def as_dict(self) -> dict:
        """A JSON-compatible record of the whole result."""
        return {"passed": self.passed, **asdict(self)}


def extract_output_level(
    time_s: Iterable[float],
    pad_v: Iterable[float],
    i_pad_a: Iterable[float],
    *,
    i_load_a: float,
    window: Window,
    limits: OutputLimits,
    load_tolerance: float = 0.01,
) -> OutputLevel:
    """The output-drive bench: ``V_OL`` or ``V_OH`` under one forced load.

    A current is forced into ``PAD`` and the voltage is read once it has
    settled. ``i_load_a`` is that current: positive for ``I_OL`` (sunk by
    the output, which then reads ``V_OL``), negative for ``I_OH`` (sourced
    by it, reading ``V_OH``). ``window`` is a closed interval
    ``[start, end]`` of the settled reading; it must lie inside the trace
    and hold at least one sample. For coverage and sample selection,
    timestamps one representable float apart count as equal at a boundary.
    ``i_pad_a`` is the pad current sampled against ``time_s``, positive into
    the pad. Every sample inside the window must lie within
    ``load_tolerance`` (a fraction of ``|i_load_a|``)
    of the declared load, or ``ValueError`` names the offending sample, so a
    mis-wired load source or a flipped sign convention never reads as a
    level. The reported level is the worst sample in the window: the
    largest for ``V_OL``, the smallest for ``V_OH``. ``VOL`` must not exceed
    ``limits.vol_max_v`` and ``VOH`` must reach ``limits.voh_min_v``.
    """
    time, pad, current = _traces(time_s, pad_v=pad_v, i_pad_a=i_pad_a)
    load = _finite(i_load_a, "i_load_a")
    if load == 0:
        raise ValueError(
            "i_load_a must be nonzero: positive for IOL (current into the pad), "
            "negative for IOH (current out of it)"
        )
    tolerance = _finite(load_tolerance, "load_tolerance")
    if tolerance < 0:
        raise ValueError(f"load_tolerance must be >= 0, got {tolerance!r}")
    bounds = _window(window, "window")
    indices = _in_window(time, bounds, "window")
    max_deviation = tolerance * abs(load)
    # Subtracting nearly equal currents can lose precision relative to the
    # deviation. Allow one ULP of the declared load for a nonzero tolerance.
    load_roundoff = math.ulp(load) if tolerance else 0.0
    for i in indices:
        if not _at_most(abs(current[i] - load), max_deviation, abs_tol=load_roundoff):
            raise ValueError(
                f"the pad current is {current[i]:.6g} A at {time[i]:.6g} s but the "
                f"declared load is {load:.6g} A (tolerance {tolerance:.6g}): check "
                "the load source, and that i_pad_a is the current into the pad"
            )
    samples = [pad[i] for i in indices]
    sinking = load > 0
    worst = max(samples) if sinking else min(samples)
    if sinking:
        level = "low"
        check = Check(worst, limits.vol_max_v, _at_most(worst, limits.vol_max_v))
    else:
        level = "high"
        check = Check(worst, limits.voh_min_v, _at_least(worst, limits.voh_min_v))
    return OutputLevel(
        level=level,
        i_load_a=load,
        v_worst_v=worst,
        v_mean_v=math.fsum(samples) / len(samples),
        v_last_v=samples[-1],
        v_min_v=min(samples),
        v_max_v=max(samples),
        i_mean_a=math.fsum(current[i] for i in indices) / len(indices),
        n_samples=len(indices),
        window=bounds,
        limits=limits,
        check=check,
    )


@dataclass(frozen=True)
class SwitchingLimits:
    """Caller-supplied timing bounds in seconds; all required; all > 0."""

    tp_lh_max_s: float
    tp_hl_max_s: float
    rise_max_s: float
    fall_max_s: float

    def __post_init__(self) -> None:
        for name in ("tp_lh_max_s", "tp_hl_max_s", "rise_max_s", "fall_max_s"):
            value = _finite(getattr(self, name), f"limits.{name}")
            if value <= 0:
                raise ValueError(f"limits.{name} must be > 0, got {value!r}")


@dataclass(frozen=True)
class Edge:
    """One timed destination edge; see :func:`extract_switching`.

    ``src_edge`` and ``dest_edge`` are ``"rising"`` or ``"falling"``.
    ``delay_s`` is from the source's 50 % crossing (``src_time_s``) to the
    destination's (``dest_time_s``). ``transition_s`` is the destination's
    rise time (10 % to 90 %) for a rising edge, or its fall time (90 % to
    10 %) for a falling one.
    """

    src_edge: str
    dest_edge: str
    src_time_s: float
    dest_time_s: float
    delay_s: float
    transition_s: float


@dataclass(frozen=True)
class Switching:
    """What the switching bench measured, and how it compares with the limits.

    ``edges`` holds one :class:`Edge` per stimulus edge, in time order.
    ``tp_lh`` compares the slowest destination rise with
    ``limits.tp_lh_max_s``, ``tp_hl`` the slowest fall with
    ``limits.tp_hl_max_s``, ``rise`` the longest 10 % to 90 % rise time and
    ``fall`` the longest 90 % to 10 % fall time.
    """

    c_load_f: float
    src_low_v: float
    src_high_v: float
    dest_low_v: float
    dest_high_v: float
    inverting: bool
    edges: tuple[Edge, ...]
    limits: SwitchingLimits
    tp_lh: Check
    tp_hl: Check
    rise: Check
    fall: Check

    @property
    def passed(self) -> bool:
        """True when every check passed."""
        return (
            self.tp_lh.passed
            and self.tp_hl.passed
            and self.rise.passed
            and self.fall.passed
        )

    def failures(self) -> list[str]:
        """One sentence per failed check, for a record or a log."""
        failures = []
        if not self.tp_lh.passed:
            failures.append(
                f"tpLH {self.tp_lh.value:.6g} s exceeds the maximum "
                f"{self.limits.tp_lh_max_s:.6g} s"
            )
        if not self.tp_hl.passed:
            failures.append(
                f"tpHL {self.tp_hl.value:.6g} s exceeds the maximum "
                f"{self.limits.tp_hl_max_s:.6g} s"
            )
        if not self.rise.passed:
            failures.append(
                f"rise time {self.rise.value:.6g} s exceeds the maximum "
                f"{self.limits.rise_max_s:.6g} s"
            )
        if not self.fall.passed:
            failures.append(
                f"fall time {self.fall.value:.6g} s exceeds the maximum "
                f"{self.limits.fall_max_s:.6g} s"
            )
        return failures

    def as_dict(self) -> dict:
        """A JSON-compatible record of the whole result."""
        return {"passed": self.passed, **asdict(self)}


def _edge_name(rising: bool) -> str:
    return "rising" if rising else "falling"


def _crosses_before(a: _Crossing, b: _Crossing) -> bool:
    """Strict ordering across signals, with roundoff local to the sample interval."""
    intervals = b[0] - a[0]
    return intervals + (b[1] - a[1]) > _ROUNDOFF_REL_TOL


def extract_switching(
    time_s: Iterable[float],
    src_v: Iterable[float],
    dest_v: Iterable[float],
    *,
    src_low_v: float,
    src_high_v: float,
    dest_low_v: float,
    dest_high_v: float,
    c_load_f: float,
    limits: SwitchingLimits,
    inverting: bool = False,
) -> Switching:
    """The switching bench: propagation delay and rise/fall time, edge by edge.

    ``src_v`` is the stimulus (``DOUT`` or ``PAD``) and ``dest_v`` the
    answer (``PAD`` or ``DIN``), sampled against ``time_s``. Each is
    compared with its own swing: the source from ``src_low_v`` to
    ``src_high_v``, the destination from ``dest_low_v`` to ``dest_high_v``.
    Every source midpoint crossing is an edge, with a strict side change
    across the midpoint. It pairs with exactly one destination midpoint
    crossing of the same direction (opposite direction when ``inverting``
    is true) at or after the source edge and before the next source edge.
    Crossing positions within 1e-12 of one sample interval are treated as
    simultaneous when comparing signals. Coincident midpoints give zero delay.
    The destination edge is timed from departure at its 10 % level to arrival
    at its 90 % level (a rise), or from 90 % to 10 % (a fall). Both slew boundaries
    must belong to the same destination transition. The endpoint must be
    reached before the next source edge, or by the end of the trace for
    the last edge. ``c_load_f`` is the load capacitance the bench attached
    from ``PAD`` to ``VSSIO`` in GE.5, on the destination for the output path
    and on the source for the input path (no external load on ``DIN``).
    It is recorded with the result and takes no part in the arithmetic.

    An unanswered or ambiguous stimulus edge, or a transition missing
    either slew boundary, raises ``ValueError`` naming the edge. At least
    one destination edge of each direction is required. Each check uses
    the slowest edge of its kind against ``limits``. ``inverting`` must be a
    bool; anything else raises ``TypeError``.
    """
    time, src, dest = _traces(time_s, src_v=src_v, dest_v=dest_v)
    s_low, s_high = _swing(src_low_v, src_high_v, "src")
    d_low, d_high = _swing(dest_low_v, dest_high_v, "dest")
    load = _finite(c_load_f, "c_load_f")
    if load <= 0:
        raise ValueError(f"c_load_f must be > 0, got {load!r}")
    if not isinstance(inverting, bool):
        raise TypeError(f"inverting must be a bool, got {inverting!r}")

    def level(low: float, high: float, fraction: float) -> float:
        return low + (high - low) * fraction

    def elapsed(start: _Crossing, end: _Crossing) -> float:
        # Measure from the bracketing samples so a large time origin cannot
        # round two distinct crossings to the same timestamp before subtraction.
        i, f = start
        j, g = end
        if i == j:
            return (g - f) * (time[i + 1] - time[i])
        return (
            (1 - f) * (time[i + 1] - time[i])
            + (time[j] - time[i + 1])
            + g * (time[j + 1] - time[j])
        )

    src_level_tol = _ROUNDOFF_REL_TOL * (s_high - s_low)
    dest_level_tol = _ROUNDOFF_REL_TOL * (d_high - d_low)
    source = [
        ((k, f), r)
        for k, f, r in _midpoint_crossings(
            src, level(s_low, s_high, 0.5), src_level_tol
        )
    ]
    destination = [
        ((k, f), r)
        for k, f, r in _midpoint_crossings(
            dest, level(d_low, d_high, 0.5), dest_level_tol
        )
    ]
    start_at = {
        r: _slew_crossings(
            dest,
            level(d_low, d_high, 0.1 if r else 0.9),
            dest_level_tol,
            r,
            arriving=False,
        )
        for r in (True, False)
    }
    end_at = {
        r: _slew_crossings(
            dest,
            level(d_low, d_high, 0.9 if r else 0.1),
            dest_level_tol,
            r,
            arriving=True,
        )
        for r in (True, False)
    }

    past_trace = (len(time), 0.0)

    def transition(j: int, next_src: _Crossing) -> float:
        mid, rising = destination[j]
        previous_mid = destination[j - 1][0] if j else (-1, 0.0)
        next_mid = destination[j + 1][0] if j + 1 < len(destination) else past_trace
        # Neighboring midpoints bound this destination transition. A start
        # may precede the source midpoint, but the end must meet its deadline.
        starts = [p for p in start_at[rising] if previous_mid < p < mid]
        ends = [
            p
            for p in end_at[rising]
            if mid < p < next_mid and _crosses_before(p, next_src)
        ]
        if not starts:
            raise ValueError(
                f"the destination {_edge_name(rising)} edge at {_at(time, *mid):.6g} s has no "
                f"{'10' if rising else '90'} % crossing in the same transition "
                "before its midpoint"
            )
        if not ends:
            raise ValueError(
                f"the destination {_edge_name(rising)} edge at {_at(time, *mid):.6g} s never "
                f"reaches the {'90' if rising else '10'} % level in the same "
                "transition before the next stimulus edge or the end of the trace"
            )
        return elapsed(starts[-1], ends[0])

    edges = []
    for i, (src_mid, src_rising) in enumerate(source):
        t_src = _at(time, *src_mid)
        next_src = source[i + 1][0] if i + 1 < len(source) else past_trace
        dest_rising = src_rising != inverting
        candidates = [
            j
            for j, (mid, r) in enumerate(destination)
            if r == dest_rising
            and not _crosses_before(mid, src_mid)
            and _crosses_before(mid, next_src)
        ]
        if len(candidates) != 1:
            raise ValueError(
                f"expected one destination {_edge_name(dest_rising)} 50 % crossing "
                f"in the half-cycle starting with the source {_edge_name(src_rising)} "
                f"edge at {t_src:.6g} s, found {len(candidates)}"
            )
        j = candidates[0]
        dest_mid, _ = destination[j]
        if not _crosses_before(src_mid, dest_mid):
            dest_mid = src_mid
        edges.append(
            Edge(
                src_edge=_edge_name(src_rising),
                dest_edge=_edge_name(dest_rising),
                src_time_s=t_src,
                dest_time_s=_at(time, *dest_mid),
                delay_s=elapsed(src_mid, dest_mid),
                transition_s=transition(j, next_src),
            )
        )
    rises = [e for e in edges if e.dest_edge == "rising"]
    falls = [e for e in edges if e.dest_edge == "falling"]
    if not rises:
        raise ValueError("the trace holds no destination rising edge")
    if not falls:
        raise ValueError("the trace holds no destination falling edge")
    tp_lh = max(e.delay_s for e in rises)
    tp_hl = max(e.delay_s for e in falls)
    rise = max(e.transition_s for e in rises)
    fall = max(e.transition_s for e in falls)
    return Switching(
        c_load_f=load,
        src_low_v=s_low,
        src_high_v=s_high,
        dest_low_v=d_low,
        dest_high_v=d_high,
        inverting=inverting,
        edges=tuple(edges),
        limits=limits,
        tp_lh=Check(tp_lh, limits.tp_lh_max_s, _at_most(tp_lh, limits.tp_lh_max_s)),
        tp_hl=Check(tp_hl, limits.tp_hl_max_s, _at_most(tp_hl, limits.tp_hl_max_s)),
        rise=Check(rise, limits.rise_max_s, _at_most(rise, limits.rise_max_s)),
        fall=Check(fall, limits.fall_max_s, _at_most(fall, limits.fall_max_s)),
    )


@dataclass(frozen=True)
class CapacitanceLimits:
    """Caller-supplied pad-capacitance bound in farads; required; > 0."""

    c_max_f: float

    def __post_init__(self) -> None:
        value = _finite(self.c_max_f, "limits.c_max_f")
        if value <= 0:
            raise ValueError(f"limits.c_max_f must be > 0, got {value!r}")


@dataclass(frozen=True)
class PadCapacitance:
    """The small-signal input capacitance at one frequency.

    ``c_pad_f`` is ``Im(Y_in) / omega``; ``y_real_s`` and ``y_imag_s`` are
    the input admittance ``I_ac / V_ac`` and the voltage and current
    phasors are kept as real and imaginary parts.
    """

    frequency_hz: float
    v_real_v: float
    v_imag_v: float
    i_real_a: float
    i_imag_a: float
    y_real_s: float
    y_imag_s: float
    c_pad_f: float
    limits: CapacitanceLimits
    check: Check

    @property
    def passed(self) -> bool:
        """True when the capacitance check passed."""
        return self.check.passed

    def failures(self) -> list[str]:
        """One sentence when the check failed, for a record or a log."""
        if self.check.passed:
            return []
        return [
            (
                f"C_pad {self.c_pad_f:.6g} F at {self.frequency_hz:.6g} Hz exceeds "
                f"the maximum {self.limits.c_max_f:.6g} F"
            )
        ]

    def as_dict(self) -> dict:
        """A JSON-compatible record of the whole result."""
        return {"passed": self.passed, **asdict(self)}


def _complex(value: object, where: str) -> complex:
    try:
        valid = (
            not isinstance(value, bool)
            and isinstance(value, Complex)
            and math.isfinite(value.real)
            and math.isfinite(value.imag)
        )
    except (TypeError, ValueError, OverflowError, AttributeError):
        valid = False
    if not valid:
        raise ValueError(f"{where} must be a finite complex number, got {value!r}")
    return complex(value)


def extract_pad_capacitance(
    frequency_hz: float,
    v_ac: complex,
    i_ac: complex,
    *,
    limits: CapacitanceLimits,
) -> PadCapacitance:
    """The AC bench: ``C_pad = Im(Y_in) / omega`` with ``Y_in = I_ac / V_ac``.

    ``v_ac`` and ``i_ac`` are the small-signal voltage and current phasors
    at ``PAD`` at ``frequency_hz``; ``i_ac`` is the current *into* the pad.
    The imaginary part of the admittance divided by ``omega`` is the
    capacitance seen at the terminals. A pure capacitor reads its own value
    exactly; a parallel conductance does not disturb it; a series resistance
    (the analog pad's ``PAD``-``A`` resistor) makes the reading lower than
    the capacitance behind it, by ``1 / (1 + (omega R C)^2)``, and nothing
    here removes it. A reading that is not positive raises ``ValueError``:
    with this sign convention a passive capacitance reads positive, so a
    negative one is a flipped current convention, and it must never pass a
    ``<=`` limit by being below zero. ``c_pad_f`` must not exceed
    ``limits.c_max_f``.
    """
    f = _finite(frequency_hz, "frequency_hz")
    if f <= 0:
        raise ValueError(f"frequency_hz must be > 0, got {f!r}")
    v = _complex(v_ac, "v_ac")
    i = _complex(i_ac, "i_ac")
    if v == 0:
        raise ValueError("v_ac is zero: the input admittance I_ac / V_ac is undefined")
    y = i / v
    c_pad = y.imag / (2 * math.pi * f)
    if not c_pad > 0:
        raise ValueError(
            f"Im(Y_in) / omega is {c_pad:.6g} F, not positive: with i_ac the current "
            "into the pad a capacitance reads positive, so the current sign "
            "convention is flipped or the network is not capacitive"
        )
    return PadCapacitance(
        frequency_hz=f,
        v_real_v=v.real,
        v_imag_v=v.imag,
        i_real_a=i.real,
        i_imag_a=i.imag,
        y_real_s=y.real,
        y_imag_s=y.imag,
        c_pad_f=c_pad,
        limits=limits,
        check=Check(c_pad, limits.c_max_f, _at_most(c_pad, limits.c_max_f)),
    )
