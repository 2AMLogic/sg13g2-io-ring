"""Hermetic tests for the recorded native-deck evidence under
layout/native_drc/records/.

A controls record is what `layout/run_native_drc.py controls` writes after it
has run the negative controls on the pinned toolchain. These tests read what
is committed, so no klt, no KLayout and no PDK is needed: every record must be
complete, the latest must show every control passing on the pinned tools, and
no layout may call a rule clean that no deck checked.
"""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

LAYOUT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAYOUT_DIR))

import run_native_drc
import toolchain_pin

RECORDS = LAYOUT_DIR / "native_drc" / run_native_drc.RECORDS_DIRNAME
SIDES = ("fault", "clean")
SHA256 = re.compile(r"^[0-9a-f]{64}$")


def records() -> list[Path]:
    found = sorted(RECORDS.glob("*-controls.json"))
    assert found, f"no controls record under {RECORDS}"
    return found


class RecordCase(unittest.TestCase):
    def setUp(self):
        self.paths = records()
        self.documents = [json.loads(path.read_text()) for path in self.paths]
        self.latest = self.documents[-1]
        self.rules = len(run_native_drc.load_table().rows)


class EveryRecordTest(RecordCase):
    def test_every_record_is_a_complete_controls_record(self):
        for path, document in zip(self.paths, self.documents):
            with self.subTest(record=path.name):
                self.assertEqual(document["schema"], run_native_drc.RECORD_SCHEMA)
                self.assertEqual(document["kind"], "controls")
                self.assertRegex(document["generated_utc"], r"^\d{8}T\d{6}Z$")
                self.assertIn(document["status"], ("pass", "fail"))
                toolchain = document["toolchain"]
                for key in ("klt", "klayout", "pdk", "curated_deck"):
                    self.assertIn(key, toolchain)
                self.assertRegex(toolchain["klt"]["git_commit"], r"^[0-9a-f]{40}$")
                self.assertRegex(toolchain["pdk"]["commit"], r"^[0-9a-f]{40}$")
                for control in document["controls"]:
                    self.assertIn(control["verdict"], ("pass", "fail"))
                    if document["status"] == "pass":
                        self.assertEqual(control["verdict"], "pass")
                    for side in SIDES:
                        self.assertRegex(control[side]["sha256"], SHA256)
                        self.assertIn(control[side]["target_status"], ("clean", "violations", "not checked"))

    def test_every_layout_partitions_the_table(self):
        for document in self.documents:
            for control in document["controls"]:
                for side in SIDES:
                    table = control[side]["table"]
                    clean, violations, not_checked = table["clean"], table["violations"], table["not_checked"]
                    with self.subTest(control=control["name"], side=side):
                        self.assertFalse(set(violations) & set(not_checked))
                        self.assertEqual(clean + len(violations) + len(not_checked), self.rules)

    def test_no_layout_calls_the_sealring_rule_clean(self):
        # Seal.l is opened only when the layout draws EdgeSeal.boundary, and
        # no fixture does: it must be `not checked` on every one of them.
        for document in self.documents:
            for control in document["controls"]:
                for side in SIDES:
                    table = control[side]["table"]
                    self.assertIn("Seal.l", table["not_checked"])
                    self.assertNotIn("Seal.l", table["violations"])

    def test_every_deck_run_carries_its_provenance(self):
        for document in self.documents:
            for control in document["controls"]:
                for side in SIDES:
                    for name, run in control[side]["decks"].items():
                        with self.subTest(control=control["name"], side=side, deck=name):
                            self.assertRegex(run["content_hash"], r"^sha256:[0-9a-f]{64}$")
                            self.assertIn(run["status"], run_native_drc.COMPLETED_STATUSES)
                            self.assertEqual(run["violation_count"], sum(run["rule_counts"].values()))
                            self.assertTrue(run["switches"])
                            self.assertRegex(run["deck_log_sha256"], r"^sha256:[0-9a-f]{64}$")


class LatestRecordTest(RecordCase):
    def test_the_latest_record_passes_every_control(self):
        self.assertEqual(self.latest["status"], "pass")
        for control in self.latest["controls"]:
            with self.subTest(control=control["name"]):
                self.assertEqual(control["verdict"], "pass")
                self.assertEqual(control["fault"]["target_status"], "violations")
                self.assertGreaterEqual(control["fault"]["target_count"], 1)
                self.assertEqual(control["clean"]["target_status"], "clean")
                self.assertEqual(control["clean"]["target_count"], 0)
                self.assertEqual(
                    control["fault"]["decks"][control["deck"]]["rule_counts"].get(control["rule"]),
                    control["fault"]["target_count"],
                )
                self.assertNotIn(control["rule"], control["clean"]["decks"][control["deck"]]["rule_counts"])

    def test_the_latest_record_covers_the_four_families(self):
        families = {control["family"] for control in self.latest["controls"]}
        self.assertEqual(sorted(families), sorted(run_native_drc.CONTROL_FAMILIES))

    def test_the_latest_record_was_taken_on_the_pinned_tools(self):
        pin, klt_pin = run_native_drc.load_pin(), toolchain_pin.load_pin()
        toolchain = self.latest["toolchain"]
        self.assertEqual(toolchain["klt"]["git_commit"], klt_pin.last_verified_commit)
        self.assertEqual(toolchain["klayout"]["version"], pin.klayout_version)
        self.assertEqual(
            (toolchain["pdk"]["release"], toolchain["pdk"]["commit"]),
            (pin.pdk_release, pin.pdk_commit),
        )
        self.assertEqual(toolchain["pdk"]["files_verified"], len(pin.files))
        listing = run_native_drc.load_listing()
        self.assertEqual(toolchain["curated_deck"]["content_hash"], listing["curated_deck"]["content_hash"])
        self.assertEqual(
            toolchain["curated_deck"]["unmodeled_rule_count"],
            len(listing["curated_deck"]["unmodeled_rules"]),
        )
        for control in self.latest["controls"]:
            for side in SIDES:
                self.assertEqual(sorted(control[side]["decks"]), sorted(pin.decks))
                for name, deck in pin.decks.items():
                    run = control[side]["decks"][name]
                    self.assertEqual(run["content_hash"], deck.content_hash)
                    self.assertEqual(run["switches"], deck.vars)
                    # the deck opened at least every category it declares on
                    # an empty layout, so a missing one is the layout's doing
                    self.assertGreaterEqual(
                        run["declared_category_count"],
                        len(listing["decks"][name]["rule_categories"]),
                    )

    def test_the_markdown_summary_beside_it_agrees_with_the_record(self):
        text = self.paths[-1].with_suffix(".md").read_text()
        self.assertIn(self.latest["generated_utc"], text)
        self.assertIn(self.latest["toolchain"]["klt"]["git_commit"], text)
        for control in self.latest["controls"]:
            self.assertIn(f"| {control['name']} | `{control['rule']}` | {control['deck']} |", text)
            self.assertIn(f"| {control['verdict']} |", text)


if __name__ == "__main__":
    unittest.main()
