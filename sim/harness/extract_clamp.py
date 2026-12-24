"""Path charge and in-ramp channel current for the clamp benches (TB.1, TB.4).

BLOCK-SPECIFIC MODULE for sg13g2-io-ring, added beside the pulse and
power-on-ramp extractors above. As with those, the functions are pure:
they reduce already-sampled traces and read no PDK, netlist or ngspice.
Time is in seconds, voltage in volts and current in amperes throughout.

* :func:`path_charge` integrates a signed conduction-current trace over the
  closed stress window with the trapezoidal rule and returns the charge in
  coulombs. The caller passes a conduction current only (for the discharge
  NMOS the PSP103 channel currents ``ids`` plus ``idedge``), so capacitive
  current is excluded by construction, not by the integrator. The positive
  orientation is the one the caller gives the trace.
* :func:`window_abs_max` returns the largest absolute sample of a trace in a
  closed window with its sign, time and the window's sample count. TB.4 uses
  it on the same channel trace for the in-ramp conduction check, and TB.3
  and TB.4 use it for the recovery and late supply currents, the same
  summary :func:`recovery_leakage` takes (the largest sample, never the
  mean).
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass

from ._waveform import Window, _traces, _window

__all__ = ["PathCharge", "WindowPeak", "path_charge", "window_abs_max"]


@dataclass(frozen=True)
class PathCharge:
    """Signed charge through one path over one window; see :func:`path_charge`.

    ``charge_c`` is the trapezoidal integral, ``mean_a`` the charge divided
    by the window length, ``n_samples`` the samples inside the window and
    ``window`` the closed interval.
    """

    charge_c: float
    mean_a: float
    n_samples: int
    window: Window


@dataclass(frozen=True)
class WindowPeak:
    """Largest absolute sample of one window; see :func:`window_abs_max`.

    ``peak_v`` is the signed sample (in the trace's own unit) and
    ``peak_abs`` its magnitude, ``peak_time_s`` the time it was taken,
    ``max_value`` and ``min_value`` the largest and smallest signed samples.
    """

    peak_v: float
    peak_abs: float
    peak_time_s: float
    max_value: float
    min_value: float
    n_samples: int
    window: Window


def _indices(time: tuple[float, ...], window: Window, name: str) -> list[int]:
    start, end = window
    if time[0] > start or time[-1] < end:
        raise ValueError(
            f"the trace spans {time[0]:.6g}..{time[-1]:.6g} s and does not cover "
            f"{name} {start:.6g}..{end:.6g} s"
        )
    indices = [i for i, t in enumerate(time) if start <= t <= end]
    if len(indices) < 2:
        raise ValueError(
            f"{name} {start:.6g}..{end:.6g} s holds {len(indices)} sample(s); "
            "an integral needs at least two"
        )
    return indices


def path_charge(
    time_s: Iterable[float], current_a: Iterable[float], window: Window
) -> PathCharge:
    """Signed charge through a path over ``start <= t <= end``, by trapezoids.

    ``current_a`` is the conduction current in the caller's orientation;
    a discharge from `VDDIO` to `VSSIO` through an NMOS is positive when
    the trace is the drain-to-source channel current. The window must lie
    inside the trace and hold at least two samples; anything else raises
    ``ValueError`` so an uncovered window can never read as zero charge.
    Nothing is interpolated beyond the trapezoids between adjacent samples,
    so sample the window finer than the pulse's rise.
    """
    time, current = _traces(time_s, current_a=current_a)
    start, end = _window(window, "the window")
    indices = _indices(time, (start, end), "the window")
    charge = math.fsum(
        0.5 * (current[i] + current[j]) * (time[j] - time[i])
        for i, j in zip(indices, indices[1:])
    )
    return PathCharge(
        charge_c=charge,
        mean_a=charge / (end - start),
        n_samples=len(indices),
        window=(start, end),
    )


def window_abs_max(
    time_s: Iterable[float], values: Iterable[float], window: Window
) -> WindowPeak:
    """The largest-magnitude sample with ``start <= t <= end``.

    A sample-counting companion to :func:`extract_esd.peak_voltage` for any
    trace (a channel current, a supply current): the peak is the sample with
    the largest absolute value, reported signed with its time (the first
    sample on a tie). The window must lie inside the trace and hold at least
    one sample.
    """
    time, series = _traces(time_s, values=values)
    start, end = _window(window, "the window")
    indices = _indices(time, (start, end), "the window")
    at = max(indices, key=lambda i: abs(series[i]))
    samples = [series[i] for i in indices]
    return WindowPeak(
        peak_v=series[at],
        peak_abs=abs(series[at]),
        peak_time_s=time[at],
        max_value=max(samples),
        min_value=min(samples),
        n_samples=len(indices),
        window=(start, end),
    )
