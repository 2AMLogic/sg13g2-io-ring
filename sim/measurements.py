"""The measurement line of the deck convention, parsed by one regex for every bench.

A deck's control block prints each of its results as ``m_<name> = <value>``:
what a ``meas`` line prints, with or without the ``at=`` or ``from=``/``to=``
annotation ngspice adds, and what ``print`` gives of a control-block vector.
``clamp-vddio``, ``gpio-esd`` and ``gpio-mc`` import this by path, so a change
to what counts as a measurement is made once. A name printed twice keeps its
last value.
"""

from __future__ import annotations

import re

MEASUREMENT_RE = re.compile(
    r"^\s*m_(\w+)\s*=\s*([-+]?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?)(?:\s+at=\s*\S+|\s+from=\s*\S+\s+to=\s*\S+)?\s*$", re.M)


def parse_measurements(text: str) -> dict[str, float]:
    """Every ``m_<name>`` of one stream by name; a name printed twice keeps its last value."""
    return {m.group(1): float(m.group(2)) for m in MEASUREMENT_RE.finditer(text)}
