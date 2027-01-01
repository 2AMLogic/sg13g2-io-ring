"""Tests for the filler/corner generator, composer and checker. Hermetic.

No klt, no KLayout, no PDK: the composer and the vertex reader run on small
streams written here, and the judges read reports built from the expected
geometry, broken one way at a time.
"""

from __future__ import annotations

import json
import math
import struct
import sys
import tempfile
import unittest
from pathlib import Path

LAYOUT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAYOUT))

import check_ring_cells as checker  # noqa: E402
import check_record_freshness as freshness  # noqa: E402
import gds_compose as gds  # noqa: E402
import rails  # noqa: E402
import ring_cells  # noqa: E402

RECORDS = ring_cells.DEFAULT_OUT / "records"
TRIANGLE = [(0, 0), (30, 0), (0, 20)]


def leaf(path: Path, name: str, points: list) -> Path:
    """A one-polygon stream, database unit 1 nm."""
    xy = [v for point in [*points, points[0]] for v in point]
    path.write_bytes(b"".join([
        gds._record(gds.HEADER, b"\x02\x58"), gds._record(gds.BGNLIB, bytes(24)),
        gds._record(gds.LIBNAME, b"LB"),
        gds._record(gds.UNITS, gds.real8(1e-3) + gds.real8(1e-9)),
        gds._record(gds.BGNSTR, bytes(24)), gds._record(gds.STRNAME, gds._string(name)),
        gds._record(gds.BOUNDARY), gds._record(gds.LAYER, struct.pack(">h", 126)),
        gds._record(gds.DATATYPE, bytes(2)),
        gds._record(gds.XY, struct.pack(f">{len(xy)}i", *xy)), gds._record(gds.ENDEL),
        gds._record(gds.ENDSTR), gds._record(gds.ENDLIB),
    ]))
    return path


class ComposeTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.dir = Path(scratch.name)

    def test_real8_is_the_gdsii_encoding(self):
        self.assertEqual(gds.real8(90).hex(), "425a000000000000")
        self.assertEqual(gds.real8(270).hex(), "4310e00000000000")

    def test_instances_are_rotated_not_mirrored_and_cells_copied_verbatim(self):
        cell = leaf(self.dir / "a.gds", "a", TRIANGLE)
        top = self.dir / "top.gds"
        gds.compose("top", [(cell, 0, 0, 0), (cell, 270, 100, 200)], top)
        points = [p for _, p in gds.outlines(top)]
        self.assertEqual(points[0], TRIANGLE)
        self.assertEqual(points[1], [(100, 200), (100, 170), (120, 200)])
        self.assertEqual(gds.split(top)[1]["a"], gds.split(cell)[1]["a"])

    def test_two_different_cells_of_one_name_are_refused(self):
        first = leaf(self.dir / "a.gds", "a", TRIANGLE)
        second = leaf(self.dir / "b.gds", "a", [(0, 0), (5, 0), (0, 5)])
        with self.assertRaises(ValueError):
            gds.compose("top", [(first, 0, 0, 0), (second, 0, 50, 0)], self.dir / "top.gds")


class GeneratorTests(unittest.TestCase):
    def test_corner_rails_keep_width_and_gap_on_the_diagonal(self):
        previous = None
        for rail, (y0, y1) in rails.RAIL_BANDS.items():
            hull = ring_cells.corner_hull(rail)
            for x, y in hull:
                self.assertTrue(0 <= x <= 250 and 0 <= y <= 250, (rail, x, y))
                self.assertAlmostEqual(x / rails.GRID_UM, round(x / rails.GRID_UM))
            outer, inner = (hull[1][0] + hull[1][1], hull[5][0] + hull[5][1])
            width = (inner - outer) / math.sqrt(2)
            # Slt.c: 30.00 um at most, with headroom for the deck's rounding when turned
            self.assertLess(width, y1 - y0 - 0.004)
            self.assertGreater(width, y1 - y0 - 0.01)
            if previous is not None:
                self.assertGreaterEqual((outer - previous) / math.sqrt(2), 5)
            previous = inner

    def test_the_control_differs_from_its_filler_on_vddio_only(self):
        healthy = ring_cells.filler_params(20)["shapes"]
        broken = ring_cells.gapped_filler_params()["shapes"]
        self.assertEqual([s["rect_um"] for s in healthy if s not in broken], [[0, 185, 20, 215]])
        self.assertEqual(
            [s["rect_um"] for s in broken if s not in healthy], [[0, 185, 9, 215], [11, 185, 20, 215]])

    def test_references_declare_the_four_ports(self):
        self.assertIn(".SUBCKT x VDD VSS VDDIO VSSIO\n", ring_cells.reference_netlist("x"))


def outlines(name: str) -> list:
    return [
        (rails.TOPMETAL1, checker._ring_nm(hull))
        for hulls in checker.expected_pieces(name).values() for hull in hulls
    ]


def inspected(name: str) -> dict:
    return {"truncated": False, "shapes": [
        {"layer": rails.BOUNDARY[0], "datatype": rails.BOUNDARY[1],
         "bbox_um": dict(zip(("left", "bottom", "right", "top"), (v / 1000 for v in box)))}
        for box in checker.expected_boundaries(name)
    ]}


def components(name: str) -> dict:
    found = []
    for rail, hulls in checker.expected_pieces(name).items():
        xs = [p[0] for hull in hulls for p in hull]
        ys = [p[1] for hull in hulls for p in hull]
        found.append({
            "labels": [rail],
            "bbox_um": {"left": min(xs), "bottom": min(ys), "right": max(xs), "top": max(ys)},
            "conductors": [{"area_um2": sum(map(checker._area_um2, hulls))}],
        })
    return {"component_count": 4, "components": found}


def extracted(*nets: str) -> dict:
    return {"status": "extracted", "device_count": 0, "merged_net_labels": [],
            "nets": [{"name": net} for net in nets]}


class JudgeTests(unittest.TestCase):
    def test_every_healthy_layout_passes(self):
        for name in checker.HEALTHY:
            self.assertEqual(checker.judge_geometry(name, outlines(name), inspected(name))[1], [], name)
            self.assertEqual(checker.judge_components(name, components(name))[1], [], name)

    def test_a_rail_short_of_a_seam_fails(self):
        drawn = outlines("fix_corner_fill_10")
        layer, points = drawn[1]  # the VSSIO x-face filler
        drawn[1] = (layer, [(x + 5 if x == 250_000 else x, y) for x, y in points])
        problems = checker.judge_geometry("fix_corner_fill_10", drawn, inspected("fix_corner_fill_10"))[1]
        self.assertTrue(any(p.startswith("VSSIO:") for p in problems), problems)

    def test_an_extra_piece_of_metal_fails(self):
        drawn = outlines("io_corner") + [(rails.TOPMETAL1, [(0, 0), (5000, 0), (0, 5000)])]
        self.assertIn("5 TopMetal1 polygons, expected 4",
                      checker.judge_geometry("io_corner", drawn, inspected("io_corner"))[1])
        report = components("io_corner")
        report["component_count"] = 5
        self.assertTrue(checker.judge_components("io_corner", report)[1])

    def test_a_corner_that_swaps_rails_fails(self):
        report = components("io_corner")
        first, second = report["components"][:2]
        first["labels"], second["labels"] = second["labels"], first["labels"]
        self.assertTrue(checker.judge_components("io_corner", report)[1])

    def test_nets(self):
        self.assertEqual(checker.judge_nets(extracted("VDD", "VSS", "VDDIO", "VSSIO"))[1], [])
        self.assertTrue(checker.judge_nets(extracted("VDD,VSS", "VDDIO", "VSSIO"))[1])
        self.assertTrue(checker.judge_nets(extracted("VDD", "VSS", "VDDIO", "VDDIO", "VSSIO"))[1])

    def test_a_control_that_was_not_detected_fails(self):
        entry = {
            "geometry_problems": [], "component_problems": [], "extract_problems": [],
            "extract": {"nets": list(rails.RAIL_BANDS)}, "drc": {"status": "clean"},
            "connectivity_check": {"lvs": {"ok": True, "problems": []}},
        }
        self.assertTrue(checker.judge_control(entry))


class RecordTests(unittest.TestCase):
    def test_the_latest_record_passes_and_names_the_committed_streams(self):
        record = json.loads(freshness.newest_record(LAYOUT, "ring_cells", "ring-cells").read_text())
        self.assertEqual(record["verdict"], "pass")
        self.assertTrue(checker.passed(record))
        entries = [*record["layouts"].values(), record["negative_control"]]
        for entry in entries:
            path = ring_cells.layout_path(ring_cells.DEFAULT_OUT, entry["top"])
            self.assertEqual(checker._sha256(path), entry["layout_sha256"], entry["top"])
        for name, digest in record["cells_sha256"].items():
            path = ring_cells.layout_path(ring_cells.DEFAULT_OUT, name)
            self.assertEqual(checker._sha256(path), digest, name)


if __name__ == "__main__":
    unittest.main()
