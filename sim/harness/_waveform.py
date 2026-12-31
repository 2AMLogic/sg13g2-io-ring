"""Waveform input validation shared by this block's trace extractors.

BLOCK-SPECIFIC MODULE for sg13g2-io-ring. It sits beside the generic core of
this package without editing it, and it reads no PDK, netlist or ngspice:
the helpers are pure functions over already-sampled traces, so they are
verified on synthetic data alone. Time is in seconds throughout.

:mod:`extract_esd`, :mod:`extract_clamp` and :mod:`extract_pad` import these
helpers, so each rule below is written once: a correction lands in one place
and the extractors keep the same contract. Nothing here is public.
:mod:`extract_esd` re-exports :data:`Window` as part of its own interface.

Rules
-----
* **Finite reals.** Every sample and window bound must be a finite real
  number. A boolean is refused even though ``bool`` is an ``int``, and so is
  anything that merely converts to a float (a numeric string, ``None``).
* **Traces.** A trace is ``time_s`` plus signal columns of equal length.
  Time must be strictly increasing and every column needs at least one
  sample. ``time_s`` is validated first, then each column in the order the
  caller passed it.
* **Windows.** A window is a ``(start, end)`` pair of times in seconds that
  satisfies ``start < end``.
* **Selection.** A window must lie inside the trace and selects the samples of
  the exact closed interval ``start <= t <= end``. How many samples are enough
  is the caller's rule, not this module's.
* **Peaks.** The peak of a selection is its largest-magnitude sample, the
  first one on a tie.

Anything else raises ``ValueError`` naming the offending sample, column or
window, so malformed input can never read as a passing result.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from numbers import Real

Window = tuple[float, float]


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


def _closed_indices(time: tuple[float, ...], window: Window, name: str) -> list[int]:
    """Indices of the samples with ``start <= t <= end``; may be empty."""
    start, end = window
    if time[0] > start or time[-1] < end:
        raise ValueError(
            f"the trace spans {time[0]:.6g}..{time[-1]:.6g} s and does not cover "
            f"{name} {start:.6g}..{end:.6g} s"
        )
    return [i for i, t in enumerate(time) if start <= t <= end]


def _peak(series: tuple[float, ...], indices: list[int]) -> tuple[int, float, float]:
    """``(index of the peak, largest sample, smallest sample)`` over ``indices``.

    ``indices`` must not be empty.
    """
    at = max(indices, key=lambda i: abs(series[i]))
    samples = [series[i] for i in indices]
    return at, max(samples), min(samples)
