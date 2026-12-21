"""Hermetic tests for the ``pdk-smoke`` experiment's per-family comparison.

Run from the repository root::

    python3 -m unittest discover -s sim/tests -p test_pdk_smoke.py

``sim/pdk-smoke`` is the first experiment under ``sim/``: one sg13_lv NMOS,
one sg13_hv NMOS and one rppd at fixed bias, run at ``mos_tt`` and
``mos_ff``. Its two drain currents are each checked on their own, so a run
in which one MOS family stays at its typical section while the other
switches fails and names the family that did not move.

These tests run that check -- the manifest's own ``checks`` through the
harness's ``report.analyze_results``, which is exactly what a recorded run
evaluates -- on synthetic results. They need neither a PDK nor ngspice, and
no number here is a simulated value.

``id_lv_a`` is the LV family's current and ``id_hv_a`` the HV family's; the
mapping is the manifest's (``measure`` and ``checks``).
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SIM_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM_DIR))

from harness import report  # noqa: E402
from harness.corners import CORNERS, PvtPoint  # noqa: E402
from harness.corners import resolve_corners, supply_points  # noqa: E402
from harness.pdk import Pdk  # noqa: E402
from harness.runner import PointResult  # noqa: E402
from harness.testbench import load  # noqa: E402

EXPERIMENT = SIM_DIR / "pdk-smoke"
LV, HV, RPPD = "id_lv_a", "id_hv_a", "i_rppd_a"
NGSPICE = "ngspice-47 : Circuit level simulation program"
RELEASE = "0.3.0"
OSDI = ("libs.tech/ngspice/osdi/psp103.osdi", "libs.tech/ngspice/osdi/r3_cmc.osdi")

#: Made-up currents at the two corners. The resistor carries the same
#: current at both: its section does not switch.
TT = {LV: 4.0e-3, HV: 5.0e-3, RPPD: 4.0e-3}
FF = {LV: 4.8e-3, HV: 5.6e-3, RPPD: 4.0e-3}

tb = load(EXPERIMENT)
CORNERS_RUN = resolve_corners(tb.corners)
TEMP_C = tb.temperatures_c[0]
SUPPLY_V = supply_points(tb.nominal_supply_v, tb.supply_tolerance)[0]


def _results(**ff_override: float) -> list[PointResult]:
    """The manifest's two-point grid, with ``ff_override`` replacing the
    fast-corner current it names (a family kept at its typical value)."""
    results = []
    for corner, values in ((CORNERS["tt"], TT), (CORNERS["ff"], {**FF, **ff_override})):
        results.append(
            PointResult(
                point=PvtPoint(corner=corner, temp_c=TEMP_C, vdd=SUPPLY_V),
                status="ok",
                measurements=dict(values),
            )
        )
    return results


def _points(results: list[PointResult]):
    return [result.point for result in results]


def _failures(results: list[PointResult]) -> list[dict]:
    analysis = report.analyze_results(tb, _points(results), results)
    return analysis["failures"]


def _stuck_families(results: list[PointResult]) -> list[str]:
    """The families the check fails for, by measurement name."""
    return sorted(failure["measurement"] for failure in _failures(results))


def _record(results: list[PointResult], pdk: Pdk) -> dict:
    return report.build_record(
        tb, pdk, _points(results), results, NGSPICE, Path("/repo"),
        "20261221-000000-abcdef0", "2026-12-21T00:00:00+00:00", 1.0,
        subset_reason="PDK model-loading smoke test at fixed bias and temperature",
        git={"commit": "0" * 40, "short": "abcdef0", "branch": "feature", "dirty": False},
        toolchain={"pins": {"pdk_version": RELEASE}, "pinned": True, "conforms": True,
                   "drift_allowed": False, "drift": []},
    )


class ManifestTest(unittest.TestCase):
    def test_the_comparison_holds_bias_and_temperature_fixed(self):
        self.assertEqual(tb.temperatures_c, (27.0,))
        self.assertEqual(supply_points(tb.nominal_supply_v, tb.supply_tolerance), [1.2])

    def test_the_corners_are_tt_and_ff(self):
        self.assertEqual([corner.name for corner in CORNERS_RUN], ["tt", "ff"])

    def test_only_the_mos_sections_differ_between_the_corners(self):
        tt, ff = CORNERS_RUN

        self.assertEqual(tt.sections[:2], ("mos_tt", "mos_tt"))
        self.assertEqual(ff.sections[:2], ("mos_ff", "mos_ff"))
        self.assertEqual(tt.sections[2:], ff.sections[2:])
        self.assertEqual(tt.sections[2:], ("res_typ", "cap_typ"))

    def test_both_drain_currents_are_recorded_and_each_is_checked_alone(self):
        for name in (LV, HV):
            with self.subTest(current=name):
                self.assertIn(name, tb.measure)
                self.assertEqual(
                    tb.checks[name]["corner_pair_spread"],
                    {"corners": ["tt", "ff"], "min_pct": 0.001},
                )
        self.assertIn(RPPD, tb.measure)
        self.assertNotIn(RPPD, tb.checks)

    def test_malformed_corner_pair_check_is_refused_at_load(self):
        manifest = json.loads(tb.captured_manifest())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / tb.netlist.name).write_bytes(tb.captured_netlist())
            for check in (
                {},
                {"corners": ["tt", "tt"], "min_pct": 0.001},
                {"corners": ["tt", "ff"], "min_pct": "0.001"},
                {"corners": ["tt", "ff"], "min_pct": -1},
            ):
                with self.subTest(check=check):
                    manifest["checks"][LV]["corner_pair_spread"] = check
                    (path / "tb.json").write_text(json.dumps(manifest))
                    with self.assertRaisesRegex(ValueError, "corner_pair_spread"):
                        load(path)


class PerFamilyComparisonTest(unittest.TestCase):
    """The same check a recorded ``pdk-smoke`` run evaluates."""

    def test_passes_when_both_currents_change(self):
        results = _results()

        self.assertEqual(_failures(results), [])
        self.assertEqual(_record(results, _pdk(self, RELEASE))["status"], "pass")

    def test_fails_for_lv_when_only_lv_stays_at_its_typical_value(self):
        results = _results(**{LV: TT[LV]})

        failures = _failures(results)

        self.assertEqual(_stuck_families(results), [LV])
        self.assertEqual(
            [(f["kind"], f["axis"], f["value"]) for f in failures],
            [("corner_pair_spread", "process", 0.0)],
        )
        self.assertEqual(_record(results, _pdk(self, RELEASE))["status"], "fail")

    def test_fails_for_hv_when_only_hv_stays_at_its_typical_value(self):
        results = _results(**{HV: TT[HV]})

        failures = _failures(results)

        self.assertEqual(_stuck_families(results), [HV])
        self.assertEqual(
            [(f["kind"], f["axis"], f["value"]) for f in failures],
            [("corner_pair_spread", "process", 0.0)],
        )
        self.assertEqual(_record(results, _pdk(self, RELEASE))["status"], "fail")

    def test_fails_for_both_when_neither_current_changes(self):
        results = _results(**{LV: TT[LV], HV: TT[HV]})

        self.assertEqual(_stuck_families(results), [HV, LV])

    def test_an_extra_corner_cannot_mask_a_flat_tt_ff_pair(self):
        slow = PointResult(PvtPoint(CORNERS["ss"], TEMP_C, SUPPLY_V), "ok",
                           {LV: 3.2e-3, HV: 4.0e-3, RPPD: TT[RPPD]})
        self.assertEqual(_failures([slow, *_results()]), [])
        for name in (LV, HV):
            with self.subTest(current=name):
                results = [slow, *_results(**{name: TT[name]})]
                self.assertEqual(_stuck_families(results), [name])
                self.assertEqual(_record(results, _pdk(self, RELEASE))["status"], "fail")

    def test_missing_ff_cannot_be_replaced_with_ss(self):
        typical, fast = _results()
        slow = PointResult(PvtPoint(CORNERS["ss"], TEMP_C, SUPPLY_V), "ok", fast.measurements)
        self.assertEqual(_stuck_families([typical, slow]), [HV, LV])

    def test_comparison_requires_both_corners_at_the_same_bias_and_temperature(self):
        typical, fast = _results()
        for temp_c, vdd in ((125, SUPPLY_V), (TEMP_C, 1.08)):
            with self.subTest(temp_c=temp_c, vdd=vdd):
                other = PointResult(PvtPoint(CORNERS["ff"], temp_c, vdd), "ok", fast.measurements)
                self.assertEqual(set(_stuck_families([typical, other])), {LV, HV})

    def test_each_fault_is_independent_of_the_other(self):
        lv_only = _stuck_families(_results(**{LV: TT[LV]}))
        hv_only = _stuck_families(_results(**{HV: TT[HV]}))

        self.assertEqual(lv_only, [LV])
        self.assertEqual(hv_only, [HV])
        self.assertNotEqual(lv_only, hv_only)

    def test_a_change_below_the_floor_is_not_a_measurable_change(self):
        barely_moved = TT[LV] * (1.0 + 1e-7)

        self.assertEqual(_stuck_families(_results(**{LV: barely_moved})), [LV])

    def test_a_pair_with_zero_mean_has_no_measurable_relative_spread(self):
        self.assertEqual(_stuck_families(_results(**{LV: -TT[LV]})), [LV])

    def test_the_resistor_current_is_never_a_failure(self):
        for flat in ({}, {LV: TT[LV]}, {HV: TT[HV]}, {LV: TT[LV], HV: TT[HV]}):
            with self.subTest(flat=flat):
                self.assertNotIn(RPPD, _stuck_families(_results(**flat)))

    def test_the_summary_shows_each_current_at_both_corners(self):
        summary = report.summarize(_results(), list(tb.measure))

        for name in (LV, HV):
            with self.subTest(current=name):
                self.assertEqual(summary[name]["min"], TT[name])
                self.assertEqual(summary[name]["max"], FF[name])
                self.assertEqual(summary[name]["spread_pct"] > 0, True)
        self.assertEqual(summary[RPPD]["spread_pct"], 0.0)


def _pdk(
    case: unittest.TestCase, release: str | None, marker: str = ".fetched-version"
) -> Pdk:
    """A PDK whose install records ``release`` (``None``: no marker file)."""
    hold = tempfile.TemporaryDirectory()
    case.addCleanup(hold.cleanup)
    path = Path(hold.name) / "ihp-sg13g2"
    path.mkdir()
    if release is not None:
        (path / marker).write_text(release + "\n")
    return Pdk(
        name="sg13g2", path=path, variant="ihp-sg13g2", source="SG13G2_PDK_PATH",
        model_lib_rel="libs.tech/ngspice/models/cornerMOSlv.lib", osdi_rel=OSDI,
    )


class RecordTest(unittest.TestCase):
    """What the recorded run's Environment and corner lines say."""

    def _markdown(self, release: str | None) -> str:
        return report.render_markdown(_record(_results(), _pdk(self, release)))

    def _environment(self, markdown: str) -> list[str]:
        return markdown.split("## Environment\n", 1)[1].splitlines()

    def test_environment_names_the_pdk_release_its_marker_and_how_it_was_found(self):
        environment = self._environment(self._markdown(RELEASE))

        self.assertIn(
            f"- PDK: sg13g2 ihp-sg13g2 (release {RELEASE} from .fetched-version; "
            "via SG13G2_PDK_PATH)",
            environment,
        )

    def test_environment_names_the_ngspice_version(self):
        environment = self._environment(self._markdown(RELEASE))

        self.assertIn(f"- ngspice: {NGSPICE}", environment)

    def test_environment_identifies_a_release_marker_at_the_install_root(self):
        record = _record(_results(), _pdk(self, RELEASE, "../.fetched-version"))
        environment = self._environment(report.render_markdown(record))

        self.assertIn(
            f"- PDK: sg13g2 ihp-sg13g2 (release {RELEASE} from ../.fetched-version; "
            "via SG13G2_PDK_PATH)",
            environment,
        )

    def test_environment_names_every_osdi_file_loaded(self):
        environment = self._environment(self._markdown(RELEASE))

        self.assertIn(
            "- OSDI files loaded: " + ", ".join(f"`{rel}`" for rel in OSDI),
            environment,
        )

    def test_environment_reports_requested_osdi_files_when_a_point_errors(self):
        results = _results()
        results[0] = PointResult(point=results[0].point, status="error")
        record = _record(results, _pdk(self, RELEASE))
        environment = self._environment(report.render_markdown(record))

        self.assertEqual(record["status"], "error")
        self.assertIn(
            "- OSDI files requested: " + ", ".join(f"`{rel}`" for rel in OSDI),
            environment,
        )

    def test_environment_says_when_the_install_records_no_release(self):
        environment = self._environment(self._markdown(None))

        self.assertIn(
            "- PDK: sg13g2 ihp-sg13g2 (release unknown, no revision marker in the "
            "install; via SG13G2_PDK_PATH)",
            environment,
        )

    def test_environment_says_when_no_osdi_file_is_loaded(self):
        markdown = report.render_markdown(
            _record(_results(), Pdk(**{**_pdk(self, RELEASE).__dict__, "osdi_rel": ()}))
        )

        self.assertIn(
            "- OSDI files loaded: (none named in sim/pdk.json)",
            self._environment(markdown),
        )

    def test_the_corner_line_shows_each_family_section(self):
        markdown = self._markdown(RELEASE)

        self.assertIn(
            "  - Process: tt [mos_lv=mos_tt, mos_hv=mos_tt, res=res_typ, cap=cap_typ], "
            "ff [mos_lv=mos_ff, mos_hv=mos_ff, res=res_typ, cap=cap_typ]",
            markdown.splitlines(),
        )

    def test_the_record_states_each_bias_and_the_common_temperature(self):
        markdown = self._markdown(RELEASE)

        for stated in (
            "- **LV NMOS bias**: VGS = VDS = 1.20 V",
            "- **HV NMOS bias**: VGS = VDS = 3.30 V",
            "- **rppd bias**: 1.20 V across a 2 x 2 um poly resistor",
            "- **Temperature**: 27 C for every device",
        ):
            with self.subTest(stated=stated):
                self.assertIn(stated, markdown)


if __name__ == "__main__":
    unittest.main()
