"""Hermetic tests for the native DRC data under layout/native_drc/.

The pin, the rule table, the deck listing and the controls are data, so they
are tested as data: every rule the pinned klt lists as unmodelled is in the
table exactly once, each row names a deck that declares its rule (or the proof
that stands in for a declaration), the listing was taken on the pinned build,
and the controls cover the four rule families. No klt, no KLayout and no PDK
is needed; the only inputs are the committed files and the spec rows that
name the rules.
"""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

LAYOUT_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = LAYOUT_DIR.parent
sys.path.insert(0, str(LAYOUT_DIR))

import run_native_drc
import toolchain_pin

SPEC = REPO_ROOT / "spec" / "io-ring.md"
RULE_TABLE = LAYOUT_DIR / "native_drc" / run_native_drc.TABLE_NAME

#: The rule ids spec/io-ring.md SIGN.3 names in its Bound column.
SIGN3_NAMED = (
    "LU.a",
    "LU.c",
    "LU.c1",
    "LU.d",
    "LU.d1",
    "Pad.a1",
    "Pad.aR",
    "Pad.bR",
    "Pad.d",
    "Pad.d1R",
    "Pad.dR",
    "Pad.gR",
    "Pad.jR",
    "Pad.kR",
)

#: The rule classes spec/io-ring.md SIGN.1 names, and the id prefixes that
#: carry each one in the PDK's own decks.
SIGN1_FAMILIES = {
    "Passiv": ("Pas.",),
    "seal ring": ("Seal.",),
    "metal slits": ("Slt.",),
    "antenna": ("Ant.",),
    "ThickGateOxide": ("TGO.",),
    "HV gate length": ("Gat.a3", "Gat.a4"),
    "densities": ("AFil.", "GFil.", "TM1Fil.", "TM2Fil."),
}


def spec_row(name: str) -> str:
    for line in SPEC.read_text().splitlines():
        if line.startswith(f"| {name} |"):
            return line
    raise AssertionError(f"{SPEC} has no row {name}")


class CommittedDataTest(unittest.TestCase):
    def setUp(self):
        self.klt_pin = toolchain_pin.load_pin()
        self.pin = run_native_drc.load_pin()
        self.table = run_native_drc.load_table(pin=self.pin)
        self.listing = run_native_drc.load_listing()
        self.controls = run_native_drc.load_controls()
        self.rows = {row.id: row for row in self.table.rows}

    def test_every_unmodelled_rule_is_in_the_table_exactly_once(self):
        unmodelled = self.listing["curated_deck"]["unmodeled_rules"]
        self.assertEqual(len(unmodelled), len(set(unmodelled)))
        self.assertEqual(sorted(self.table.ids), sorted(unmodelled))
        self.assertEqual(len(self.rows), len(self.table.rows))

    def test_sign3_rows_are_the_rules_the_previous_pin_listed(self):
        sign3 = set(self.table.sign3)
        self.assertEqual(len(sign3), 46)
        self.assertTrue(sign3 <= set(self.rows))
        self.assertEqual(
            {rule for rule, row in self.rows.items() if row.spec == run_native_drc.SIGN3},
            sign3,
        )
        self.assertEqual(
            {rule for rule, row in self.rows.items() if row.spec == run_native_drc.SIGN1},
            set(self.rows) - sign3,
        )

    def test_the_rules_the_spec_names_are_all_in_the_table(self):
        named = re.findall(r"`([A-Z][A-Za-z]+\.[A-Za-z0-9.]+)`", spec_row("SIGN.3"))
        self.assertEqual(tuple(named), SIGN3_NAMED)
        for rule in named:
            self.assertEqual(self.rows[rule].spec, run_native_drc.SIGN3, rule)
            self.assertEqual(self.rows[rule].deck, "maximal", rule)

    def test_every_class_the_spec_names_is_in_the_table(self):
        row = spec_row("SIGN.1")
        for family, prefixes in SIGN1_FAMILIES.items():
            with self.subTest(family=family):
                self.assertIn(family, row)
                held = [
                    rule
                    for rule in self.rows
                    if rule.startswith(prefixes)
                    and self.rows[rule].spec == run_native_drc.SIGN1
                ]
                self.assertTrue(held, f"no table row carries a {family} rule")

    def test_every_declared_row_is_declared_by_its_deck_in_the_listing(self):
        for rule, row in self.rows.items():
            if row.manual:
                continue
            declared = [
                name
                for name, entry in self.listing["decks"].items()
                if rule in entry["rule_categories"]
            ]
            if row.proof == run_native_drc.DECLARED:
                self.assertEqual(declared, [row.deck], rule)
            else:
                # Opened only on a finding or on a geometry the empty layout
                # lacks: no listing declares it, and its proof is named.
                self.assertEqual(declared, [], rule)
                self.assertIn(row.deck, self.listing["decks"], rule)

    def test_the_geometry_gated_rule_is_the_sealring_one(self):
        gated = [rule for rule, row in self.rows.items() if row.proof == run_native_drc.GEOMETRY]
        self.assertEqual(gated, ["Seal.l"])
        self.assertEqual(
            [rule for rule, row in self.rows.items() if row.manual],
            [],
            "every unmodelled rule is held by a deck; a manual row means the table grew",
        )

    def test_the_runner_commands_are_all_pinned(self):
        for command in ("drc", "deck", "version", "draw"):
            self.assertIn(command, self.klt_pin.required_commands)

    def test_the_listing_was_taken_on_the_pinned_build(self):
        self.assertEqual(self.listing["klt_git_commit"], self.klt_pin.last_verified_commit)
        self.assertEqual(self.listing["klayout_version"], self.pin.klayout_version)
        table = json.loads(RULE_TABLE.read_text())
        # The curated deck is the same bytes at both pins; only its
        # disclosure changed, which is why SIGN.3 is a subset of the table.
        self.assertEqual(
            self.listing["curated_deck"]["content_hash"],
            table["sign3"]["curated_deck_content_hash"],
        )
        for name, deck in self.pin.decks.items():
            self.assertEqual(self.listing["decks"][name]["content_hash"], deck.content_hash)
            self.assertEqual(
                self.listing["decks"][name]["rule_category_count"],
                len(self.listing["decks"][name]["rule_categories"]),
            )

    def test_the_pdk_pin_covers_every_deck_and_the_rule_values(self):
        files = set(self.pin.files)
        for deck in self.pin.decks.values():
            self.assertIn(deck.file, files)
        self.assertIn(f"{self.pin.drc_dir}/rule_decks/sg13g2_tech_default.json", files)
        self.assertIn(
            "libs.tech/klayout/python/sg13g2_pycell_lib/sg13g2_tech_mod.json", files
        )
        self.assertTrue(all(rel.endswith((".drc", ".json")) for rel in files))
        self.assertEqual(self.pin.pdk_name, "ihp-sg13g2")
        self.assertRegex(self.pin.pdk_commit, r"^[0-9a-f]{40}$")

    def test_the_pdk_pin_is_the_pinned_simulation_pdk(self):
        history = "\n".join(json.loads((REPO_ROOT / "sim" / "pdk.json").read_text())["_comment"])
        self.assertIn(self.pin.pdk_commit, history)
        self.assertIn(f'"{self.pin.pdk_release}"', history)

    def test_the_controls_cover_the_four_families_and_target_table_rules(self):
        families = sorted({control["family"] for control in self.controls})
        self.assertEqual(families, sorted(run_native_drc.CONTROL_FAMILIES))
        for control in self.controls:
            with self.subTest(control=control["name"]):
                row = self.rows[control["rule"]]
                self.assertFalse(row.manual)
                self.assertTrue(control["rule"].startswith(control["family"] + "."))
                self.assertNotEqual(control["fault"], control["clean"])
                self.assertTrue(control["planted_fault"].strip())


if __name__ == "__main__":
    unittest.main()
