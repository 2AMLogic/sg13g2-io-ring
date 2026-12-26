"""The measurement line of the deck convention, parsed by one regex for every bench.

A deck's control block prints each of its results as ``m_<name> = <value>``:
what a ``meas`` line prints, with or without the ``at=`` or ``from=``/``to=``
annotation ngspice adds, and what ``print`` gives of a control-block vector.
``clamp-vddio``, ``gpio-esd`` and ``gpio-mc`` import this by path, so a change
to what counts as a measurement is made once. A name printed twice keeps its
last value.

The Monte Carlo record's summary of one measurement over a sample of draws
(MC.6: N, mean, sample sigma, minimum and maximum) is ``digest`` here for the
same reason: ``clamp-vddio`` and ``gpio-mc`` import it by name, so the two
records summarize their samples with one arithmetic.
"""

from __future__ import annotations

import math
import re

MEASUREMENT_RE = re.compile(
    r"^\s*m_(\w+)\s*=\s*([-+]?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?)(?:\s+at=\s*\S+|\s+from=\s*\S+\s+to=\s*\S+)?\s*$", re.M)


def parse_measurements(text: str) -> dict[str, float]:
    """Every ``m_<name>`` of one stream by name; a name printed twice keeps its last value."""
    return {m.group(1): float(m.group(2)) for m in MEASUREMENT_RE.finditer(text)}


def digest(values: list[float]) -> dict | None:
    """N, mean, sample sigma, minimum and maximum; ``None`` for no values."""
    n = len(values)
    if n == 0:
        return None
    mean = math.fsum(values) / n
    var = math.fsum((v - mean) ** 2 for v in values) / (n - 1) if n > 1 else 0.0
    return {"n": n, "mean": mean, "sigma": math.sqrt(var), "min": min(values), "max": max(values)}
