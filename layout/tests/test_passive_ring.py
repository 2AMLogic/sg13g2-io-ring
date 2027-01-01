"""Tests for the passive ring assembly and its checker. Hermetic.

No klt, no KLayout, no PDK: the rings are recomposed from the committed cells,
and the judges read reports built from the expected values, broken one way at a
time.
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

LAYOUT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAYOUT))

import check_passive_ring as checker  # noqa: E402
import check_record_freshness as freshness  # noqa: E402
import passive_ring  # noqa: E402

OUT = passive_ring.DEFAULT_OUT
RECORDS = OUT / "records"
RAILS = checker.RAILS


def components() -> dict:
    """The healthy ``klt components`` report."""
    found = [
        {
            "id": f"ring:{i}", "labels": ["PAD", rail], "bbox_um": {},
            "conductors": [
                {"name": "TopMetal1", "area_um2": checker.rail_area_um2(rail)},
                {"name": "TopMetal2", "area_um2": checker.pad_area_um2(rail)},
            ],
        }
        for i, rail in enumerate(RAILS)
    ]
    probes = [
        {"name": pad, "found": True, "component_id": f"ring:{RAILS.index(rail)}"}
        for pad, rail in checker.PAD_RAILS.items()
    ]
    return {"component_count": 4, "components": found, "probes": probes}


def extracted() -> dict:
    return {"status": "extracted", "nets": [{"name": f"PAD|{rail}"} for rail in RAILS], "device_count": 0}


class AssemblyTests(unittest.TestCase):
    def test_four_corner_orientations_and_each_pad_once(self):
        placed = passive_ring.placements(passive_ring.RING)
        self.assertEqual(sorted(a for c, a, _, _ in placed if c == "io_corner"), [0, 90, 180, 270])
        for pad in checker.PAD_RAILS:
            self.assertEqual(sum(c == pad for c, *_ in placed), 1, pad)
        self.assertEqual((passive_ring.SIDE_UM, passive_ring.DIE_UM), (165, 665))

    def test_the_cut_control_replaces_two_fillers_and_the_short_adds_one_cell(self):
        healthy = passive_ring.placements(passive_ring.RING)
        cut = passive_ring.placements(passive_ring.NC_CUT)
        changed = [(a[0], b[0]) for a, b in zip(healthy, cut) if a != b]
        self.assertEqual(changed, [("io_fill_20", "io_fill_20_nc_vddio_gap")] * 2)
        short = passive_ring.placements(passive_ring.NC_SHORT)
        self.assertEqual(short[:-1], healthy)
        self.assertEqual(short[-1][0], passive_ring.BRIDGE_CELL)

    def test_the_committed_streams_are_what_the_generator_composes(self):
        with tempfile.TemporaryDirectory() as scratch:
            again = Path(scratch) / "again.gds"
            for top in passive_ring.LAYOUTS:
                passive_ring.compose(top, OUT, again)
                self.assertEqual(again.read_bytes(), passive_ring.layout_path(OUT, top).read_bytes(), top)
            for name in passive_ring.DIAGNOSTICS:
                passive_ring.compose_diagnostic(name, again)
                self.assertEqual(again.read_bytes(), passive_ring.diagnostic_path(OUT, name).read_bytes(), name)

    def test_the_committed_rings_hold_the_committed_cells_and_tile_the_square(self):
        for top in passive_ring.LAYOUTS:
            self.assertEqual(checker.judge_assembly(top, OUT)[1], [], top)


class JudgeTests(unittest.TestCase):
    def test_the_healthy_reports_pass(self):
        self.assertEqual(checker.judge_components(components())[1], [])
        self.assertEqual(checker.judge_nets(extracted())[1], [])

    def test_swapped_pads_missing_metal_and_merged_pieces_fail(self):
        swapped = components()
        first, second = swapped["probes"][0], swapped["probes"][1]
        first["component_id"], second["component_id"] = second["component_id"], first["component_id"]
        self.assertTrue(checker.judge_components(swapped)[1])
        short_of_metal = components()
        short_of_metal["components"][0]["conductors"][0]["area_um2"] -= 1
        self.assertTrue(checker.judge_components(short_of_metal)[1])
        merged = components()
        merged["components"][2]["labels"] = ["PAD", "VDD", "VSS"]
        self.assertTrue(checker.judge_components(merged)[1])

    def test_split_merged_and_unnamed_nets_fail(self):
        for nets in (
            [*(f"PAD|{rail}" for rail in RAILS), "VDDIO"],
            ["PAD|VDD|VSS", "PAD|VDDIO", "PAD|VSSIO"],
            [*RAILS],
            [*(f"PAD|{rail}" for rail in RAILS), "PAD"],
        ):
            report = {**extracted(), "nets": [{"name": name} for name in nets]}
            self.assertTrue(checker.judge_nets(report)[1], nets)

    def test_a_control_must_fail_on_its_own_rails_only(self):
        record = json.loads(freshness.newest_record(LAYOUT, "passive_ring", "passive-ring").read_text())
        for top, entry in record["negative_controls"].items():
            self.assertEqual(checker.judge_control(top, entry), [], top)
            untouched = copy.deepcopy(entry)
            untouched["component_problems"] = []
            self.assertTrue(checker.judge_control(top, untouched), top)
            collateral = copy.deepcopy(entry)
            collateral["extract_problems"].append("VSSIO: 2 nets carry this name")
            self.assertTrue(checker.judge_control(top, collateral), top)
        cut = copy.deepcopy(record["negative_controls"][passive_ring.NC_CUT])
        cut["rail2"]["lvs"] = {"ok": True, "problems": []}
        self.assertTrue(checker.judge_control(passive_ring.NC_CUT, cut))


class RecordTests(unittest.TestCase):
    def test_the_latest_record_passes_and_names_the_committed_streams(self):
        record = json.loads(freshness.newest_record(LAYOUT, "passive_ring", "passive-ring").read_text())
        self.assertEqual(record["verdict"], "pass")
        self.assertTrue(checker.passed(record))
        for entry in (record["ring"], *record["negative_controls"].values()):
            path = passive_ring.layout_path(OUT, entry["top"])
            self.assertEqual(checker._sha256(path), entry["layout_sha256"], entry["top"])
            for cell, digest in entry["assembly"]["cells_sha256"].items():
                self.assertEqual(checker._sha256(passive_ring.cell_path(cell, OUT)), digest, cell)
        for name, digest in record["source_sha256"].items():
            self.assertEqual(checker._sha256(LAYOUT / name), digest, name)

    def test_the_native_record_of_the_ring_names_the_committed_stream(self):
        record = json.loads(sorted(RECORDS.glob("*-native-drc-io_passive_ring.json"))[-1].read_text())
        digest = checker._sha256(passive_ring.layout_path(OUT, passive_ring.RING))
        self.assertEqual(record["layout"]["sha256"].removeprefix("sha256:"), digest)


if __name__ == "__main__":
    unittest.main()
