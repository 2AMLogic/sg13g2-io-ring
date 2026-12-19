"""Transient TLP/HBM ESD extraction: peak clamping voltage and recovery leakage.

BLOCK-SPECIFIC MODULE for sg13g2-io-ring. It sits beside the generic core of
this package without editing it, and it reads no PDK, netlist or ngspice: the
extractors are pure functions over already-sampled traces (time, voltage,
current), so they are verified on synthetic data alone. Time is in seconds,
voltage in volts and current in amperes throughout.

Stimulus
--------
:class:`EsdStimulus` is the HBM-equivalent TLP/HBM stress current forced into
the clamped rail: it rises linearly to ``peak_a`` (1.3 A) over ``rise_s``
(10 ns), then decays linearly back to zero over ``decay_s`` (100 ns).

* **Time origin.** ``t = 0`` is the instant the forced current starts to rise
  from zero. The current is zero before it and zero once the pulse is over.
* **Rise interval** ``[0, rise_s]``: the current grows linearly from zero to
  ``peak_a``.
* **Decay interval** ``[rise_s, rise_s + decay_s]``: the current falls linearly
  from ``peak_a`` to zero. It measures the fall time of the forced current, not
  an RC time constant; it is neither the whole pulse (rise plus decay) nor the
  recovery window, which starts only once the pulse is over.
* **Stress window** ``[0, rise_s + decay_s]``: the interval the pulse spans,
  and the window the peak voltage is taken over.

The values are the bench definition, not a ratified specification:
``spec/io-ring.md`` owns the waveform, so a change there is a different
:class:`EsdStimulus`, not an edit to the extractors.

Measurements
------------
* **Peak voltage** (:func:`peak_voltage`): the voltage sample with the largest
  absolute value inside the stress window, on whichever node the caller
  selects (the clamped rail, or an internal gate). "Peak" is the magnitude, so
  an excursion below ground counts like an overshoot above the rail. The
  signed sample, its time (the first sample on a tie) and the window's minimum
  and maximum are reported.
* **Recovery leakage** (:func:`recovery_leakage`): the magnitude of the clamp
  current summarized by its **largest** sample in the recovery window. The
  mean and the last sample are reported as well, but the check uses the
  maximum, so a current that is still decaying (a clamp that has not released)
  cannot hide behind an average.

Windows are closed intervals ``[start, end]``: a sample counts when
``start <= t <= end``, endpoints included. A window must satisfy
``start < end``, lie inside the trace (first sample at or before ``start``,
last at or after ``end``) and contain at least one sample. Anything else
raises ``ValueError``: a window the data does not cover must never read as a
passing zero. Samples are used as they are, never interpolated, so a peak that
falls between two samples is reported low by up to the sampling step.

Limits
------
:class:`EsdLimits` carries the gate-voltage limit and the leakage bound. Both
are required on every bench and neither has a default: this module holds no
limit of its own, so a test can supply synthetic numbers before the
specification is ratified.

Benches
-------
:func:`extract_pulse` is the TLP/HBM pulse: peak voltage over the stress
window and recovery leakage in a caller-selected window after the pulse.
:func:`extract_power_on_ramp` is the fast power-on ramp, which has no stress pulse:
recovery leakage alone, in a window after the ramp has reached its final
value. Each check is reported on its own (:attr:`EsdResult.voltage`,
:attr:`EsdResult.leakage`), so one fault cannot mask another.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from numbers import Real

HBM_PEAK_A = 1.3
HBM_RISE_S = 10e-9
HBM_DECAY_S = 100e-9

Window = tuple[float, float]

__all__ = [
    "HBM_DECAY_S",
    "HBM_PEAK_A",
    "HBM_RISE_S",
    "Check",
    "EsdLimits",
    "EsdResult",
    "EsdStimulus",
    "PeakVoltage",
    "RecoveryLeakage",
    "Window",
    "extract_power_on_ramp",
    "extract_pulse",
    "peak_voltage",
    "recovery_leakage",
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


def _samples(values: Iterable[float], name: str) -> tuple[float, ...]:
    out = tuple(_finite(v, f"{name}[{i}]") for i, v in enumerate(values))
    if not out:
        raise ValueError(f"{name} is empty: at least one sample is required")
    return out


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
    if time[0] > start or time[-1] < end:
        raise ValueError(
            f"the trace spans {time[0]:.6g}..{time[-1]:.6g} s and does not cover "
            f"{name} {start:.6g}..{end:.6g} s"
        )
    indices = [i for i, t in enumerate(time) if start <= t <= end]
    if not indices:
        raise ValueError(f"no sample falls inside {name} {start:.6g}..{end:.6g} s")
    return indices


@dataclass(frozen=True)
class EsdStimulus:
    """The HBM-equivalent TLP/HBM stress current (see the module docstring).

    ``peak_a`` is in amperes, ``rise_s`` and ``decay_s`` in seconds. All three
    are finite and positive, so both edges of the pulse have a nonzero duration
    and :attr:`breakpoints` is a well-formed piecewise-linear source.
    """

    peak_a: float = HBM_PEAK_A
    rise_s: float = HBM_RISE_S
    decay_s: float = HBM_DECAY_S

    def __post_init__(self) -> None:
        for name in ("peak_a", "rise_s", "decay_s"):
            value = _finite(getattr(self, name), f"stimulus.{name}")
            if value <= 0:
                raise ValueError(f"stimulus.{name} must be > 0, got {value!r}")

    @property
    def stress_window(self) -> Window:
        """The closed interval the pulse spans: ``[0, rise_s + decay_s]``."""
        return (0.0, self.rise_s + self.decay_s)

    @property
    def breakpoints(self) -> tuple[tuple[float, float], ...]:
        """``(time, current)`` corners of the pulse: a piecewise-linear source."""
        return (
            (0.0, 0.0),
            (self.rise_s, self.peak_a),
            (self.rise_s + self.decay_s, 0.0),
        )

    def value_at(self, t_s: float) -> float:
        """The forced current at ``t_s``.

        Zero at and before the time origin, and from the end of the pulse on.
        """
        if t_s <= 0.0 or t_s >= self.rise_s + self.decay_s:
            return 0.0
        if t_s <= self.rise_s:
            return self.peak_a * (t_s / self.rise_s)
        return self.peak_a * ((self.rise_s + self.decay_s - t_s) / self.decay_s)

    def sample(self, times_s: Iterable[float]) -> tuple[float, ...]:
        """:meth:`value_at` over ``times_s``, e.g. to synthesize a stimulus trace."""
        return tuple(self.value_at(t) for t in times_s)


@dataclass(frozen=True)
class EsdLimits:
    """Caller-supplied pass/fail limits. Both are required; neither has a default."""

    gate_voltage_max_v: float
    leakage_max_a: float

    def __post_init__(self) -> None:
        for name in ("gate_voltage_max_v", "leakage_max_a"):
            value = _finite(getattr(self, name), f"limits.{name}")
            if value <= 0:
                raise ValueError(f"limits.{name} must be > 0, got {value!r}")


@dataclass(frozen=True)
class PeakVoltage:
    """Peak voltage over one window; see :func:`peak_voltage`.

    ``peak_v`` is the signed sample, ``peak_abs_v`` its magnitude and
    ``peak_time_s`` the time it was taken; ``max_v`` and ``min_v`` are the
    largest and smallest signed samples of the window; ``n_samples`` counts
    them.
    """

    peak_v: float
    peak_abs_v: float
    peak_time_s: float
    max_v: float
    min_v: float
    n_samples: int
    window: Window


@dataclass(frozen=True)
class RecoveryLeakage:
    """Clamp-current magnitudes over one window; see :func:`recovery_leakage`.

    ``max_abs_a`` is the recovery leakage the check uses; ``mean_abs_a`` and
    ``last_abs_a`` (the window's final sample) are reported for diagnosis.
    """

    max_abs_a: float
    mean_abs_a: float
    last_abs_a: float
    n_samples: int
    window: Window


@dataclass(frozen=True)
class Check:
    """One limit comparison: ``value`` against ``limit``, in the limit's unit."""

    value: float
    limit: float
    passed: bool


@dataclass(frozen=True)
class EsdResult:
    """What one bench measured, and how it compares with the caller's limits.

    ``stimulus`` and ``peak`` / ``voltage`` belong to the pulse bench,
    ``ramp_end_s`` to the power-on ramp bench; the bench that does not use a
    field leaves it ``None``. ``recovery`` and ``leakage`` are set on both.
    """

    stimulus: EsdStimulus | None
    ramp_end_s: float | None
    limits: EsdLimits
    voltage: Check | None
    leakage: Check
    peak: PeakVoltage | None
    recovery: RecoveryLeakage

    @property
    def passed(self) -> bool:
        """True when every evaluated check passed."""
        return self.leakage.passed and (self.voltage is None or self.voltage.passed)

    def failures(self) -> list[str]:
        """One sentence per failed check, for a record or a log."""
        failures = []
        if self.voltage is not None and not self.voltage.passed:
            peak = self.peak
            failures.append(
                f"peak |voltage| {peak.peak_abs_v:.6g} V at {peak.peak_time_s:.6g} s "
                f"exceeds the gate-voltage limit {self.voltage.limit:.6g} V"
            )
        if not self.leakage.passed:
            start, end = self.recovery.window
            failures.append(
                f"recovery leakage {self.recovery.max_abs_a:.6g} A (largest |i_clamp| in "
                f"{start:.6g}..{end:.6g} s) exceeds the leakage bound "
                f"{self.leakage.limit:.6g} A"
            )
        return failures

    def as_dict(self) -> dict:
        """A JSON-compatible record of the whole result."""
        return {"passed": self.passed, **asdict(self)}


def _peak_voltage(
    time: tuple, voltage: tuple, window: Window, name: str
) -> PeakVoltage:
    start, end = window
    indices = _in_window(time, window, name)
    at = max(indices, key=lambda i: abs(voltage[i]))
    samples = [voltage[i] for i in indices]
    return PeakVoltage(
        peak_v=voltage[at],
        peak_abs_v=abs(voltage[at]),
        peak_time_s=time[at],
        max_v=max(samples),
        min_v=min(samples),
        n_samples=len(indices),
        window=(start, end),
    )


def _recovery_leakage(
    time: tuple, current: tuple, window: Window, name: str
) -> RecoveryLeakage:
    start, end = window
    indices = _in_window(time, window, name)
    magnitudes = [abs(current[i]) for i in indices]
    return RecoveryLeakage(
        max_abs_a=max(magnitudes),
        mean_abs_a=math.fsum(magnitudes) / len(magnitudes),
        last_abs_a=magnitudes[-1],
        n_samples=len(indices),
        window=(start, end),
    )


def peak_voltage(
    time_s: Iterable[float], voltage_v: Iterable[float], window: Window
) -> PeakVoltage:
    """The largest-magnitude voltage sample with ``start <= t <= end``.

    ``voltage_v`` is the caller-selected trace, sampled against ``time_s``.
    The peak is the sample with the largest absolute value, reported with its
    sign and its time (the first sample on a tie); ``max_v`` and ``min_v`` are
    the largest and smallest signed samples in the window. Nothing is
    interpolated: a peak between two samples is missed by up to the sampling
    step, so sample the stress window finer than the pulse's rise.
    """
    time, voltage = _traces(time_s, voltage_v=voltage_v)
    start, end = _window(window, "the window")
    return _peak_voltage(time, voltage, (start, end), "the window")


def recovery_leakage(
    time_s: Iterable[float], current_a: Iterable[float], window: Window
) -> RecoveryLeakage:
    """The clamp-current magnitude over ``start <= t <= end``, by its largest sample.

    ``current_a`` is the clamp current, in either sign convention. The
    recovery leakage is the largest ``|i|`` among the samples in the window;
    the mean and the last sample are reported for diagnosis. The largest
    sample is the conservative summary: a bound met by the average is not
    evidence that the clamp released inside the window.
    """
    time, current = _traces(time_s, current_a=current_a)
    start, end = _window(window, "the window")
    return _recovery_leakage(time, current, (start, end), "the window")


def _require_after(window: Window, event_end_s: float, event: str) -> None:
    if window[0] < event_end_s:
        raise ValueError(
            f"the recovery window must start at or after the end of {event} "
            f"({event_end_s:.6g} s); it starts at {window[0]:.6g} s"
        )


def _result(
    *,
    stimulus: EsdStimulus | None,
    ramp_end_s: float | None,
    limits: EsdLimits,
    peak: PeakVoltage | None,
    recovery: RecoveryLeakage,
) -> EsdResult:
    voltage = None
    if peak is not None:
        voltage = Check(
            value=peak.peak_abs_v,
            limit=limits.gate_voltage_max_v,
            passed=peak.peak_abs_v <= limits.gate_voltage_max_v,
        )
    leakage = Check(
        value=recovery.max_abs_a,
        limit=limits.leakage_max_a,
        passed=recovery.max_abs_a <= limits.leakage_max_a,
    )
    return EsdResult(
        stimulus=stimulus,
        ramp_end_s=ramp_end_s,
        limits=limits,
        voltage=voltage,
        leakage=leakage,
        peak=peak,
        recovery=recovery,
    )


def extract_pulse(
    time_s: Iterable[float],
    voltage_v: Iterable[float],
    current_a: Iterable[float],
    *,
    stimulus: EsdStimulus,
    recovery_window: Window,
    limits: EsdLimits,
) -> EsdResult:
    """The TLP/HBM pulse bench: peak voltage under the pulse, leakage after it.

    ``voltage_v`` is the caller-selected node (the clamped rail, or an internal
    gate) and ``current_a`` the clamp current, both sampled against
    ``time_s``. The peak voltage is taken over ``stimulus.stress_window`` and
    must not exceed ``limits.gate_voltage_max_v``. ``recovery_window`` is a
    closed interval that starts at or after the end of the pulse; its
    recovery leakage must not exceed ``limits.leakage_max_a``. The two checks
    are reported separately, so an overshoot with clean leakage fails the
    voltage check alone.
    """
    time, voltage, current = _traces(time_s, voltage_v=voltage_v, current_a=current_a)
    window = _window(recovery_window, "recovery_window")
    peak = _peak_voltage(time, voltage, stimulus.stress_window, "the stress window")
    _require_after(window, stimulus.stress_window[1], "the pulse")
    recovery = _recovery_leakage(time, current, window, "the recovery window")
    return _result(
        stimulus=stimulus, ramp_end_s=None, limits=limits, peak=peak, recovery=recovery
    )


def extract_power_on_ramp(
    time_s: Iterable[float],
    current_a: Iterable[float],
    *,
    ramp_end_s: float,
    recovery_window: Window,
    limits: EsdLimits,
) -> EsdResult:
    """The fast power-on ramp bench: leakage after the ramp.

    A fast VDDIO ramp can false-fire the RC trigger, so the clamp is watched
    once the ramp is over. ``current_a`` is the clamp current, sampled against
    ``time_s``. ``ramp_end_s`` is when VDDIO reaches its final value;
    ``recovery_window`` is a closed interval that starts at or after it, and
    its recovery leakage must not exceed ``limits.leakage_max_a``. There is no
    stress pulse, so no voltage is checked and :attr:`EsdResult.voltage` and
    :attr:`EsdResult.peak` are ``None``.
    """
    time, current = _traces(time_s, current_a=current_a)
    end = _finite(ramp_end_s, "ramp_end_s")
    window = _window(recovery_window, "recovery_window")
    _require_after(window, end, "the ramp")
    recovery = _recovery_leakage(time, current, window, "the recovery window")
    return _result(
        stimulus=None, ramp_end_s=end, limits=limits, peak=None, recovery=recovery
    )
