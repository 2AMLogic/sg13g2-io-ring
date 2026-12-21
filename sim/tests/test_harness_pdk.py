"""Hermetic tests for ``sim/harness/pdk.py`` and the PDK half of the pin.

Run from the repository root::

    python3 -m unittest discover -s sim/tests -p test_harness_pdk.py

Every install is a temporary directory of empty placeholder files, so these
tests need neither a PDK nor ngspice. What is under test is how the harness
reads ``sim/pdk.json`` (per-family model files, OSDI files), which install
it accepts, which release it reports, and that an install recording another
release -- or none -- is toolchain drift.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SIM_DIR = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(SIM_DIR))
from harness import pdk as pdk_mod  # noqa: E402
from harness import toolchain  # noqa: E402

RELEASE = "0.3.0"
MODELS = "libs.tech/ngspice/models/"
OSDI = "libs.tech/ngspice/osdi/"

CONFIG = {
    "name": "sg13g2",
    "default_variant": "ihp-sg13g2",
    "model_lib": MODELS + "cornerMOSlv.lib",
    "model_libs": {
        "mos_lv": MODELS + "cornerMOSlv.lib",
        "mos_hv": MODELS + "cornerMOShv.lib",
        "res": MODELS + "cornerRES.lib",
    },
    "osdi": [OSDI + "psp103.osdi", OSDI + "r3_cmc.osdi"],
}
#: Every file ``CONFIG`` names, relative to the variant directory.
CONFIG_FILES = (
    MODELS + "cornerMOSlv.lib",
    MODELS + "cornerMOShv.lib",
    MODELS + "cornerRES.lib",
    OSDI + "psp103.osdi",
    OSDI + "r3_cmc.osdi",
)
NGSPICE_47 = "ngspice-47 : Circuit level simulation program"


def _scratch(case: unittest.TestCase) -> Path:
    """A per-test temporary directory, removed when the test ends."""
    hold = tempfile.TemporaryDirectory()
    case.addCleanup(hold.cleanup)
    return Path(hold.name)


def _variant(case, files=CONFIG_FILES, **markers: str) -> Path:
    """A variant directory holding ``files`` and ``markers`` (name -> text)."""
    root = _scratch(case) / "ihp-open-pdk" / "ihp-sg13g2"
    for relative in files:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("placeholder\n")
    for name, text in markers.items():
        (root / name).write_text(text)
    return root


def _sim_dir(case, config) -> Path:
    """A ``sim/`` directory holding ``config`` as its ``pdk.json``."""
    sim = _scratch(case)
    (sim / "pdk.json").write_text(json.dumps(config))
    return sim


def _find(case, config, variant: Path, *, via_root: bool = False) -> pdk_mod.Pdk:
    """``find_pdk`` on a temporary ``sim/`` holding ``config``, pointed at
    ``variant`` the way a host points the harness at its install."""
    env = {"SG13G2_PDK_PATH": "", "PDK_ROOT": "", "PDK": ""}
    if via_root:
        env["PDK_ROOT"] = str(variant.parent)
    else:
        env["SG13G2_PDK_PATH"] = str(variant)
    with mock.patch.dict(os.environ, env):
        return pdk_mod.find_pdk(_sim_dir(case, config))


class ConfigTest(unittest.TestCase):
    def test_each_family_gets_its_own_file_and_every_osdi_file_is_named(self):
        variant = _variant(self)
        pdk = _find(self, CONFIG, variant)

        self.assertEqual(pdk.name, "sg13g2")
        self.assertEqual(pdk.variant, "ihp-sg13g2")
        self.assertEqual(pdk.source, "SG13G2_PDK_PATH")
        self.assertEqual(pdk.path, Path(os.path.abspath(str(variant))))
        self.assertEqual(
            {family: pdk.model_lib_for(family).name for family in CONFIG["model_libs"]},
            {
                "mos_lv": "cornerMOSlv.lib",
                "mos_hv": "cornerMOShv.lib",
                "res": "cornerRES.lib",
            },
        )
        self.assertEqual(
            pdk.osdi_files,
            (
                pdk.path / OSDI / "psp103.osdi",
                pdk.path / OSDI / "r3_cmc.osdi",
            ),
        )

    def test_a_family_the_config_does_not_list_reads_model_lib(self):
        pdk = _find(self, CONFIG, _variant(self))

        self.assertEqual(pdk.model_lib_for("cap"), pdk.model_lib)
        self.assertEqual(pdk.model_lib_for(None), pdk.model_lib)

    def test_optional_keys_may_be_absent(self):
        minimal = {key: CONFIG[key] for key in ("name", "default_variant", "model_lib")}
        pdk = _find(self, minimal, _variant(self, [CONFIG["model_lib"]]))

        self.assertEqual(pdk.model_libs_rel, {})
        self.assertEqual(pdk.osdi_files, ())
        self.assertEqual(pdk.model_lib_for("mos_lv"), pdk.model_lib)

    def test_empty_model_libs_and_osdi_mean_none(self):
        config = {**CONFIG, "model_libs": {}, "osdi": []}
        pdk = _find(self, config, _variant(self))

        self.assertEqual(pdk.model_libs_rel, {})
        self.assertEqual(pdk.osdi_rel, ())

    def test_bad_model_libs_is_a_config_error(self):
        bad = {
            "a list": [MODELS + "cornerMOSlv.lib"],
            "a blank family": {" ": MODELS + "cornerMOSlv.lib"},
            "a blank path": {"mos_hv": "  "},
            "a non-string path": {"mos_hv": 7},
        }
        for label, value in bad.items():
            with self.subTest(label=label):
                with self.assertRaises(pdk_mod.PdkConfigError) as caught:
                    _find(self, {**CONFIG, "model_libs": value}, _variant(self))
                self.assertIn("model_libs", str(caught.exception))

    def test_bad_osdi_is_a_config_error(self):
        bad = {
            "a bare string": OSDI + "psp103.osdi",
            "a blank entry": [OSDI + "psp103.osdi", ""],
            "a non-string entry": [None],
        }
        for label, value in bad.items():
            with self.subTest(label=label):
                with self.assertRaises(pdk_mod.PdkConfigError) as caught:
                    _find(self, {**CONFIG, "osdi": value}, _variant(self))
                self.assertIn("osdi", str(caught.exception))

    def test_osdi_duplicates_are_loaded_once_in_order(self):
        config = {**CONFIG, "osdi": ["b.osdi", "a.osdi", "b.osdi"]}
        pdk = _find(self, config, _variant(self, CONFIG_FILES + ("b.osdi", "a.osdi")))

        self.assertEqual(pdk.osdi_rel, ("b.osdi", "a.osdi"))


class UsableInstallTest(unittest.TestCase):
    def test_an_install_lacking_a_named_file_is_refused_by_name(self):
        for missing in CONFIG_FILES[1:]:
            with self.subTest(missing=missing):
                files = [f for f in CONFIG_FILES if f != missing]
                with self.assertRaises(pdk_mod.PdkNotFound) as caught:
                    _find(self, CONFIG, _variant(self, files))
                self.assertIn(missing, str(caught.exception))

    def test_an_install_lacking_the_primary_model_lib_is_not_the_variant(self):
        files = [f for f in CONFIG_FILES if f != CONFIG["model_lib"]]
        with self.assertRaises(pdk_mod.PdkNotFound) as caught:
            _find(self, CONFIG, _variant(self, files))
        self.assertIn("does not look like", str(caught.exception))


class VersionTest(unittest.TestCase):
    def test_fetched_version_names_the_release(self):
        pdk = _find(self, CONFIG, _variant(self, **{".fetched-version": RELEASE + "\n"}))

        self.assertEqual(pdk.version, RELEASE)
        self.assertEqual(pdk.version_source, ".fetched-version")

    def test_the_first_nonblank_line_is_the_release(self):
        pdk = _find(self, CONFIG, _variant(self, **{".fetched-version": "\n  0.3.0  \n"}))

        self.assertEqual(pdk.version, RELEASE)

    def test_sources_is_read_ahead_of_fetched_version(self):
        pdk = _find(
            self, CONFIG,
            _variant(self, SOURCES="abc123 open_pdks\n", **{".fetched-version": RELEASE}),
        )

        self.assertEqual(pdk.version, "abc123 open_pdks")
        self.assertEqual(pdk.version_source, "SOURCES")

    def test_an_install_recording_nothing_reports_unknown(self):
        pdk = _find(self, CONFIG, _variant(self))

        self.assertEqual(pdk.version, "unknown")
        self.assertIsNone(pdk.version_source)

    def test_a_marker_above_the_install_root_is_ignored(self):
        variant = _variant(self)
        (variant.parent.parent / ".fetched-version").write_text(RELEASE)

        pdk = _find(self, CONFIG, variant)

        self.assertEqual(pdk.version, "unknown")
        self.assertIsNone(pdk.version_source)

    def test_a_variant_marker_takes_precedence_over_the_install_root(self):
        variant = _variant(self, **{".fetched-version": "0.2.0"})
        (variant.parent / ".fetched-version").write_text(RELEASE)

        pdk = _find(self, CONFIG, variant)

        self.assertEqual(pdk.version, "0.2.0")
        self.assertEqual(pdk.version_source, ".fetched-version")

    def test_an_empty_marker_file_reports_unknown(self):
        pdk = _find(self, CONFIG, _variant(self, **{".fetched-version": "  \n"}))

        self.assertEqual(pdk.version, "unknown")

    def test_provenance_names_the_release_its_marker_and_the_osdi_files(self):
        pdk = _find(self, CONFIG, _variant(self, **{".fetched-version": RELEASE}))

        provenance = pdk.provenance()

        self.assertEqual(provenance["version"], RELEASE)
        self.assertEqual(provenance["version_source"], ".fetched-version")
        self.assertEqual(provenance["osdi"], CONFIG["osdi"])
        self.assertEqual(provenance["discovered_via"], "SG13G2_PDK_PATH")


class DriftTest(unittest.TestCase):
    """The pin check the preflight runs, against installs' release markers."""

    @classmethod
    def setUpClass(cls):
        cls.pins = toolchain.load_pins(SIM_DIR)

    def drifts(self, pdk: pdk_mod.Pdk) -> list[toolchain.Drift]:
        return toolchain.check(pdk.version, NGSPICE_47, "3.12.3", self.pins)

    def test_the_committed_pin_names_a_release(self):
        self.assertIn("pdk_version", self.pins)
        self.assertIn("ngspice_min_major", self.pins)
        self.assertIn("python_min", self.pins)

    def test_an_install_on_the_pinned_release_is_not_drift(self):
        self.assertEqual(self.pins["pdk_version"], RELEASE)
        pdk = _find(self, CONFIG, _variant(self, **{".fetched-version": RELEASE}))

        self.assertEqual(self.drifts(pdk), [])

    def test_the_install_root_marker_satisfies_the_pin_via_either_discovery_path(self):
        variant = _variant(self)
        (variant.parent / ".fetched-version").write_text(RELEASE + "\n")
        for via_root, source in ((False, "SG13G2_PDK_PATH"), (True, "PDK_ROOT")):
            with self.subTest(source=source):
                pdk = _find(self, CONFIG, variant, via_root=via_root)

                self.assertEqual(pdk.source, source)
                self.assertEqual(pdk.provenance()["version_source"], "../.fetched-version")
                self.assertEqual(self.drifts(pdk), [])

    def test_an_install_recording_another_release_is_drift(self):
        for marker in (".fetched-version", "../.fetched-version"):
            with self.subTest(marker=marker):
                variant = _variant(self)
                (variant / marker).write_text("0.2.0\n")
                pdk = _find(self, CONFIG, variant)

                self.assertEqual(pdk.version_source, marker)
                drifts = self.drifts(pdk)
                self.assertEqual([d.tool for d in drifts], ["pdk"])
                self.assertEqual(drifts[0].pinned, RELEASE)
                self.assertEqual(drifts[0].found, "0.2.0")

    def test_an_install_recording_no_release_is_drift(self):
        pdk = _find(self, CONFIG, _variant(self))

        drifts = self.drifts(pdk)

        self.assertEqual([d.tool for d in drifts], ["pdk"])
        self.assertEqual(drifts[0].found, "unknown")

    def test_the_drift_is_reported_as_not_conforming(self):
        pdk = _find(self, CONFIG, _variant(self, **{".fetched-version": "0.2.0"}))

        summary = toolchain.summary(self.drifts(pdk), self.pins)

        self.assertTrue(summary["pinned"])
        self.assertFalse(summary["conforms"])


class CommittedConfigTest(unittest.TestCase):
    """``sim/pdk.json`` as committed, read through the config's own readers."""

    @classmethod
    def setUpClass(cls):
        cls.config = json.loads((SIM_DIR / "pdk.json").read_text())

    def test_every_corner_family_has_a_model_file(self):
        from harness import corners

        for family in corners.FAMILIES:
            with self.subTest(family=family):
                self.assertIn(family, self.config["model_libs"])

    def test_the_committed_shape_passes_the_config_readers(self):
        model_libs = pdk_mod._config_model_libs(self.config, SIM_DIR)
        osdi_rel = pdk_mod._config_osdi(self.config, SIM_DIR)

        self.assertEqual(set(model_libs), set(self.config["model_libs"]))
        self.assertEqual(osdi_rel, tuple(self.config["osdi"]))
        self.assertEqual(self.config["name"], "sg13g2")
        self.assertEqual(self.config["default_variant"], "ihp-sg13g2")
        self.assertEqual(
            pdk_mod._require_config(self.config, "model_lib", SIM_DIR),
            self.config["model_lib"],
        )


if __name__ == "__main__":
    unittest.main()
