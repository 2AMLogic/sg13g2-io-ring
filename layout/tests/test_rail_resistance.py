"""GDS-to-drop checks on the drawn ring and altered copies. No EDA tools."""

import json
import math
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LAYOUT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAYOUT))

import gds_compose as gds
import rail_resistance as rail


# The two 45-degree edges of the committed VDDIO corner in database units.
CORNER = [(222630, 185000), (185000, 222630), (185000, 250000), (215000, 250000),
          (215000, 235050), (235050, 215000), (250000, 215000), (250000, 185000)]


def xy_record(points):
    return gds._record(gds.XY, b"".join(struct.pack(">ii", *p) for p in [*points, points[0]]))


def rectangle(length_nm, width_nm):
    low, high = 200_000 - width_nm // 2, 200_000 + width_nm // 2
    return [(0, low), (0, high), (length_nm, high), (length_nm, low)]


class RailResistanceTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.path = Path(scratch.name) / "control.gds"

    def change_polygon(self, cell, before, after):
        original = rail.DEFAULT_GDS.read_bytes()
        body = gds.split(rail.DEFAULT_GDS)[1][cell]
        old = xy_record(before)
        self.assertEqual(body.count(old), 1)
        self.path.write_bytes(original.replace(body, body.replace(old, xy_record(after))))

    def test_record_reproduces_from_cli_and_agrees_with_hand_calculation(self):
        output = subprocess.check_output([sys.executable, str(LAYOUT / "rail_resistance.py")])
        record = json.loads(output)
        latest = sorted((rail.DEFAULT_GDS.parent / "records").glob("*-rail-resistance.json"))[-1]
        self.assertEqual(record, json.loads(latest.read_text()))
        cells = record["cells"]
        self.assertAlmostEqual(cells["io_fill_50"]["ohm"], 0.035)  # 21 mΩ/sq × 50/30
        self.assertAlmostEqual(cells["io_pad_vddio"]["ohm"], 0.056)
        # Diagonal edges at x+y = 407.630 and 450.050 µm. Centre-line bends
        # at (228.840, 200) and (200, 228.840) between two 21.160 µm legs.
        diagonal = math.hypot(28.840, 28.840)
        squares = 2 * 21.160 / 30 + diagonal / (42.420 / math.sqrt(2))
        self.assertAlmostEqual(cells["io_corner"]["ohm"], 0.021 * squares)
        self.assertAlmostEqual(record["loop_length_um"], 4 * (165 + 2 * 21.160 + diagonal))
        for name, divisor in (("single_arm", 2), ("two_way_split", 4)):
            case = record[name]
            self.assertEqual(case["minimum_ideal_clamps_on_drawn_ring"], 1)
            self.assertAlmostEqual(case["worst_one_clamp_drop_v"], 1.3 * record["loop_ohm"] / divisor)
            self.assertAlmostEqual(case["max_midpoint_to_clamp_um_uniform_rail"],
                                   (divisor / 2) * 0.5 / (1.3 * 0.0007))

    def test_narrowing_all_four_50_um_fillers_in_the_ring_stream(self):
        self.change_polygon("io_fill_50", rectangle(50_000, 30_000), rectangle(50_000, 15_000))
        original = rail.measure(rail.DEFAULT_GDS)
        narrow = rail.measure(self.path)
        added = 0.021 * 50 * (1 / 15 - 1 / 30)
        self.assertAlmostEqual(narrow["cells"]["io_fill_50"]["ohm"], 0.070)
        self.assertAlmostEqual(narrow["loop_ohm"] - original["loop_ohm"], 4 * added)
        for key, n, delta in (("single_arm", 2, 1.3 * 2 * added), ("two_way_split", 1, 1.3 * added)):
            self.assertAlmostEqual(narrow[key]["worst_one_clamp_drop_v"] - original[key]["worst_one_clamp_drop_v"],
                                   delta)
            self.assertEqual(narrow[key]["minimum_ideal_clamps_on_drawn_ring"], n)

    def test_mitre_uses_drawn_diagonal_width(self):
        # Move each x+y edge in by 4 µm, keeping the centre line and legs.
        narrowed = [(226630, 185000), (185000, 226630), *CORNER[2:4],
                    (215000, 231050), (231050, 215000), *CORNER[6:]]
        self.change_polygon("io_corner", CORNER, narrowed)
        corner = rail.measure(self.path)["cells"]["io_corner"]
        width = 34.420 / math.sqrt(2)
        self.assertAlmostEqual(corner["strips_um"][1]["width"], width)
        self.assertAlmostEqual(corner["ohm"], 0.021 * (2 * 21.160 / 30 + math.hypot(28.840, 28.840) / width))

    def test_unequal_arms_split_in_parallel(self):
        self.change_polygon("io_pad_vss", rectangle(80_000, 30_000), rectangle(80_000, 15_000))
        original = rail.measure(rail.DEFAULT_GDS)["placement"]
        placed = rail.measure(self.path)["placement"]
        a, b = original["arms_ohm"]
        a += 0.056  # only the right side changed
        self.assertAlmostEqual(placed["arms_ohm"][0], a)
        self.assertAlmostEqual(placed["arms_ohm"][1], b)
        self.assertAlmostEqual(placed["split_parallel_drop_v"], 1.3 / (1 / a + 1 / b))

    def test_notch_with_unchanged_bounding_box_fails_at_cli(self):
        rect = rectangle(50_000, 30_000)
        notch = [*rect[:2], (20_000, 215_000), (20_000, 210_000),
                 (25_000, 210_000), (25_000, 215_000), *rect[2:]]
        self.change_polygon("io_fill_50", rect, notch)
        result = subprocess.run([sys.executable, str(LAYOUT / "rail_resistance.py"), self.path],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("rectangular VDDIO rail", result.stderr)

    def test_a_skew_diagonal_and_a_broken_ring_are_refused(self):
        self.change_polygon("io_corner", CORNER, [(222635, 185000), *CORNER[1:]])
        with self.assertRaisesRegex(ValueError, "parallel 45-degree edges"):
            rail.measure(self.path)
        broken = rail.DEFAULT_GDS.with_name("io_passive_ring_nc_vddio_cut2.gds")
        with self.assertRaisesRegex(ValueError, "abutted placements"):
            rail.measure(broken)


if __name__ == "__main__":
    unittest.main()
