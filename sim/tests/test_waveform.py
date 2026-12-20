"""Shared waveform-validation rules for the block's trace extractors.

Run from the repository root::

    python3 -m unittest discover -s sim/tests -p test_waveform.py

``extract_esd.py`` and ``extract_pad.py`` must validate their input with one
shared implementation of each waveform rule (finite reals, whole traces,
window bounds), so that a correction is made in one place and both extractors
keep the same contract. The shared helpers are private by design, so this is
the one test module that reaches for private names: that the two extractors
bind the same object cannot be seen through the public interface, where each
continues to behave exactly as before. The extractors' own test modules cover
that behaviour; these tests only pin the sharing and the public exports.

``SHARED`` names what each extractor binds from the shared module: the window
type and the helpers an extractor calls itself. ``_samples`` is deliberately
absent, because only ``_traces`` calls it.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SIM_DIR = Path(__file__).resolve().parents[1]

SHARED = ("Window", "_finite", "_traces", "_window")


def _load_extractors():
    """Import both extractors as the ``harness`` package.

    The path is added here so the import works however the test was launched
    (unittest discovery, pytest, or another directory).
    """
    sys.path.insert(0, str(SIM_DIR))
    from harness import extract_esd, extract_pad

    return extract_esd, extract_pad


extract_esd, extract_pad = _load_extractors()


class SharedValidationTest(unittest.TestCase):
    def test_both_extractors_bind_the_same_rules(self):
        """One implementation per rule, imported by both extractors."""
        for name in SHARED:
            with self.subTest(name=name):
                self.assertIs(
                    getattr(extract_esd, name),
                    getattr(extract_pad, name),
                    f"{name} is a separate definition in extract_esd and extract_pad",
                )

    def test_public_exports_survive(self):
        """Every name each extractor exports still resolves, ``Window`` included."""
        for module in (extract_esd, extract_pad):
            with self.subTest(module=module.__name__):
                self.assertIn("Window", module.__all__)
                for name in module.__all__:
                    self.assertTrue(hasattr(module, name), f"{name} is not exported")


if __name__ == "__main__":
    unittest.main()
