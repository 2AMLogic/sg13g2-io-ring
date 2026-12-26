"""Pad characterization: AC capacitance.

BLOCK-SPECIFIC MODULE for sg13g2-io-ring. It sits beside the generic core of
this package without editing it, and it reads no PDK, netlist or ngspice: the
extractor is a pure function over already-sampled phasors, so it is verified
on synthetic data alone. Voltage is in volts, current in amperes,
capacitance in farads and frequency in hertz throughout, and current into
the pad is positive.

Measurements
------------
* **Capacitance** (:func:`extract_pad_capacitance`): ``C_pad = Im(Y_in) /
  omega`` with ``Y_in = I_ac / V_ac``, the small-signal current into ``PAD``
  per volt at one frequency. Nothing is de-embedded: a series resistance
  makes the reading lower than the capacitance behind it (see the function).

Limits
------
``CapacitanceLimits`` carries the caller's pass/fail bound. Its field is
required and has no default: this module holds no limit of its own, so a
test can supply a synthetic number before ``spec/io-ring.md`` is ratified.
The inclusive limit comparison allows a relative roundoff tolerance of
1e-12. The measured value and the caller-supplied limit are reported
without rounding.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from numbers import Complex

from ._waveform import _finite

_ROUNDOFF_REL_TOL = 1e-12

__all__ = [
    "CapacitanceLimits",
    "Check",
    "PadCapacitance",
    "extract_pad_capacitance",
]


def _at_most(value: float, limit: float) -> bool:
    """Inclusive bound allowing only floating-point roundoff at the boundary."""
    return value <= limit or math.isclose(value, limit, rel_tol=_ROUNDOFF_REL_TOL)


@dataclass(frozen=True)
class Check:
    """One limit comparison: ``value`` against ``limit``, in the limit's unit."""

    value: float
    limit: float
    passed: bool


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
