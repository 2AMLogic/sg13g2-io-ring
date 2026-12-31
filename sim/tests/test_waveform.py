"""Shared waveform-validation rules for the block's trace extractors.

Run from the repository root::

    python3 -m unittest discover -s sim/tests -p test_waveform.py

``extract_esd.py``, ``extract_clamp.py`` and ``extract_pad.py`` must share one
implementation of each waveform rule (finite reals, whole traces, window
bounds, closed-window selection, peak), so that a correction is made in one
place and the extractors keep the same contract. The shared helpers are private by design, so this is
the one test module that reaches for private names: that the extractors
bind the same object cannot be seen through the public interface, where each
continues to behave exactly as before. The extractors' own test modules cover
that behaviour; these tests only pin the sharing and the public exports.

``SHARED`` names what each extractor binds from the shared module: the window
type and the helpers an extractor calls itself. ``extract_pad`` keeps the
capacitance extractor alone, which takes phasors and no trace or window, so
it binds ``_finite`` only; ``EXPORTS_WINDOW`` names the extractors whose
public interface carries ``Window``. ``_samples`` is deliberately absent,
because only ``_traces`` calls it.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SIM_DIR = Path(__file__).resolve().parents[1]

SHARED = {
    "extract_clamp": ("Window", "_closed_indices", "_peak", "_traces", "_window"),
    "extract_esd": (
        "Window",
        "_closed_indices",
        "_finite",
        "_peak",
        "_traces",
        "_window",
    ),
    "extract_pad": ("_finite",),
}
EXPORTS_WINDOW = ("extract_esd",)


def _load_extractors():
    """Import the shared module and the extractors as the ``harness`` package.

    The path is added here so the import works however the test was launched
    (unittest discovery, pytest, or another directory).
    """
    sys.path.insert(0, str(SIM_DIR))
    from harness import _waveform, extract_clamp, extract_esd, extract_pad

    extractors = {
        "extract_clamp": extract_clamp,
        "extract_esd": extract_esd,
        "extract_pad": extract_pad,
    }
    return extractors, _waveform


EXTRACTORS, _waveform = _load_extractors()


class SharedValidationTest(unittest.TestCase):
    def test_extractors_bind_the_same_rules(self):
        """One implementation per rule, bound by every extractor that uses it."""
        for name, module in EXTRACTORS.items():
            for rule in SHARED[name]:
                with self.subTest(extractor=name, rule=rule):
                    self.assertIs(
                        getattr(module, rule),
                        getattr(_waveform, rule),
                        f"{rule} is a separate definition in {name}",
                    )

    def test_public_exports_survive(self):
        """Every name each extractor exports still resolves."""
        for name, module in EXTRACTORS.items():
            with self.subTest(module=module.__name__):
                if name in EXPORTS_WINDOW:
                    self.assertIn("Window", module.__all__)
                else:
                    self.assertNotIn("Window", module.__all__)
                for exported in module.__all__:
                    self.assertTrue(
                        hasattr(module, exported), f"{exported} is not exported"
                    )


if __name__ == "__main__":
    unittest.main()
