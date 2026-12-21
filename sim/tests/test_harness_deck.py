"""Hermetic tests for deck composition and the corner table.

Run from the repository root::

    python3 -m unittest discover -s sim/tests -p test_harness_deck.py

A composed deck is a string: these tests build one from a hand-made
:class:`harness.pdk.Pdk` and :class:`harness.testbench.Testbench` whose
paths point into a PDK that does not exist, so no PDK and no ngspice are
needed. What is under test is what the deck says -- which OSDI files it
loads and where, which file each device family's corner section comes
from, and that the corner table gives every family a section.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SIM_DIR = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(SIM_DIR))
from harness import report  # noqa: E402
from harness.corners import CORNERS, FAMILIES, PvtPoint  # noqa: E402
from harness.corners import register_corner, resolve_corners, sabotage  # noqa: E402
from harness.pdk import Pdk  # noqa: E402
from harness.runner import compose_deck, run_point  # noqa: E402
from harness.testbench import Testbench  # noqa: E402

VARIANT = Path("/nonexistent/pdk/ihp-sg13g2")
MODELS = "libs.tech/ngspice/models/"
OSDI = "libs.tech/ngspice/osdi/"
MODEL_LIBS = {
    "mos_lv": MODELS + "cornerMOSlv.lib",
    "mos_hv": MODELS + "cornerMOShv.lib",
    "res": MODELS + "cornerRES.lib",
    "cap": MODELS + "cornerCAP.lib",
}
OSDI_FILES = (OSDI + "psp103.osdi", OSDI + "r3_cmc.osdi")

POINT = PvtPoint(corner=CORNERS["ff"], temp_c=27.0, vdd=1.2)


def _pdk(
    model_libs=MODEL_LIBS, osdi=OSDI_FILES, path=VARIANT, design_include=None
) -> Pdk:
    return Pdk(
        name="sg13g2",
        path=path,
        variant="ihp-sg13g2",
        source="test",
        model_lib_rel=MODEL_LIBS["mos_lv"],
        design_include_rel=design_include,
        model_libs_rel=dict(model_libs),
        osdi_rel=tuple(osdi),
    )


def _testbench() -> Testbench:
    return Testbench(
        directory=Path("/nonexistent/sim/pdk-smoke/testbench"),
        name="pdk-smoke",
        netlist=Path("/nonexistent/sim/pdk-smoke/testbench/pdk-smoke.spice"),
        netlist_bytes=b"* empty fragment\n",
        params={"vddio_v": 3.3},
        measure={"id_a": "-@vd[i]"},
    )


def _lib_lines(deck: str) -> list[str]:
    return [line for line in deck.splitlines() if line.startswith(".lib ")]


def _osdi_lines(deck: str) -> list[str]:
    return [line for line in deck.splitlines() if line.startswith("pre_osdi")]


class OsdiLoadTest(unittest.TestCase):
    def test_batch_invocation_skips_user_spiceinit(self):
        with (tempfile.TemporaryDirectory() as directory,
              mock.patch("harness.runner.subprocess.run") as run):
            run.return_value = mock.Mock(stdout="m_id_a = 0.004", stderr="", returncode=0)
            result = run_point(_testbench(), _pdk(), POINT, Path(directory))

        self.assertEqual(result.status, "ok")
        self.assertEqual(run.call_args.args[0], ["ngspice", "-n", "-b", str(result.deck_path)])

    def test_every_osdi_file_loads_by_absolute_path(self):
        deck = compose_deck(_testbench(), _pdk(), POINT)

        self.assertEqual(
            _osdi_lines(deck),
            [f"pre_osdi '{VARIANT / rel}'" for rel in OSDI_FILES],
        )

    def test_osdi_loads_sit_inside_the_control_block_ahead_of_everything_else(self):
        deck = compose_deck(_testbench(), _pdk(), POINT)
        lines = deck.splitlines()
        control = lines.index(".control")
        osdi = _osdi_lines(deck)

        self.assertEqual(osdi, lines[control + 1 : control + 1 + len(OSDI_FILES)])
        self.assertNotIn("pre_osdi", "\n".join(lines[:control]))
        self.assertLess(control + len(osdi), lines.index("set numdgt=10"))
        self.assertLess(lines.index("set noaskquit"), lines.index("  op"))
        self.assertEqual(lines[-2:], [".endc", ".end"])

    def test_the_path_is_single_quoted_and_verbatim(self):
        deck = compose_deck(_testbench(), _pdk(), POINT)

        for line in _osdi_lines(deck):
            with self.subTest(line=line):
                self.assertTrue(line.startswith("pre_osdi '"), line)
                self.assertTrue(line.endswith("'"), line)
                self.assertNotIn('"', line)

    def test_a_path_with_a_space_stays_one_argument(self):
        spaced = Path("/nonexistent/PDK with space/ihp-sg13g2")
        deck = compose_deck(_testbench(), _pdk(path=spaced), POINT)

        self.assertEqual(
            _osdi_lines(deck),
            [f"pre_osdi '{spaced / rel}'" for rel in OSDI_FILES],
        )

    def test_no_osdi_configured_loads_none(self):
        deck = compose_deck(_testbench(), _pdk(osdi=()), POINT)

        self.assertEqual(_osdi_lines(deck), [])
        self.assertIn("\n.control\nset numdgt=10\n", deck)


class FamilyFileTest(unittest.TestCase):
    def test_each_family_reads_its_section_from_its_own_file(self):
        for corner_name, mos in (("tt", "mos_tt"), ("ff", "mos_ff"), ("ss", "mos_ss"),
                                 ("fs", "mos_fs"), ("sf", "mos_sf")):
            with self.subTest(corner=corner_name):
                point = PvtPoint(corner=CORNERS[corner_name], temp_c=27.0, vdd=1.2)
                deck = compose_deck(_testbench(), _pdk(), point)
                self.assertEqual(
                    _lib_lines(deck),
                    [
                        f'.lib "{VARIANT / (MODELS + name)}" {section}'
                        for name, section in (
                            ("cornerMOSlv.lib", mos),
                            ("cornerMOShv.lib", mos),
                            ("cornerRES.lib", "res_typ"),
                            ("cornerCAP.lib", "cap_typ"),
                        )
                    ],
                )

    def test_a_family_without_its_own_file_reads_model_lib(self):
        deck = compose_deck(_testbench(), _pdk(model_libs={}), POINT)

        self.assertEqual(
            _lib_lines(deck),
            [f'.lib "{VARIANT / MODEL_LIBS["mos_lv"]}" {section}'
             for section in CORNERS["ff"].sections],
        )

    def test_the_design_include_precedes_the_sections(self):
        deck = compose_deck(
            _testbench(), _pdk(design_include="libs.tech/x.spice"), POINT
        )
        lines = deck.splitlines()

        include = lines.index(f'.include "{VARIANT / "libs.tech/x.spice"}"')
        self.assertTrue(all(include < lines.index(line) for line in _lib_lines(deck)))

    def test_extra_subckts_follow_the_models(self):
        def extra(pdk: Pdk) -> list[str]:
            return [".subckt wrapper a b", "X1 a b 0 0 sg13_lv_nmos", ".ends"]

        deck = compose_deck(_testbench(), _pdk(), POINT, extra_subckts=extra)
        lines = deck.splitlines()

        self.assertLess(lines.index(_lib_lines(deck)[-1]), lines.index(".subckt wrapper a b"))
        self.assertLess(lines.index(".ends"), lines.index(".temp 27.0"))


class CornerTableTest(unittest.TestCase):
    def test_every_corner_gives_every_family_a_section(self):
        for name, corner in CORNERS.items():
            with self.subTest(corner=name):
                self.assertEqual(len(corner.sections), len(FAMILIES))

    def test_the_mos_families_share_a_section_name_and_the_passives_stay_typical(self):
        for name, corner in CORNERS.items():
            with self.subTest(corner=name):
                lv, hv, res, cap = corner.sections
                self.assertEqual((lv, hv), (f"mos_{name}", f"mos_{name}"))
                self.assertEqual((res, cap), ("res_typ", "cap_typ"))

    def test_sabotage_forces_every_family_to_typical(self):
        sabotaged = sabotage(resolve_corners(["mos"]))

        self.assertEqual([corner.name for corner in sabotaged],
                         [corner.name for corner in resolve_corners(["mos"])])
        for corner in sabotaged:
            with self.subTest(corner=corner.name):
                self.assertEqual(corner.sections, CORNERS["tt"].sections)

    def test_register_corner_needs_one_section_per_family(self):
        with self.assertRaises(ValueError):
            register_corner("short", ("mos_tt",))
        with mock.patch.dict(CORNERS):
            register_corner("paired", ("mos_fs", "mos_fs", "res_typ", "cap_typ"))
            self.assertEqual(
                resolve_corners(["paired"])[0].sections,
                ("mos_fs", "mos_fs", "res_typ", "cap_typ"),
            )


class RecordSectionsTest(unittest.TestCase):
    """What the record says about the corners it ran."""

    def test_the_process_line_names_each_family_section(self):
        corner = {"name": "ff", "sections": list(CORNERS["ff"].sections)}
        self.assertEqual(
            report._sections(corner["sections"]),
            "mos_lv=mos_ff, mos_hv=mos_ff, res=res_typ, cap=cap_typ",
        )

    def test_a_section_beyond_the_families_is_shown_bare(self):
        self.assertEqual(report._sections(("a", "b", "c", "d", "e")),
                         "mos_lv=a, mos_hv=b, res=c, cap=d, e")


if __name__ == "__main__":
    unittest.main()
