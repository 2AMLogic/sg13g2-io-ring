"""Tests for the supply pad generator and checker. Hermetic: no klt, no PDK.

The reports the judges read are built here from the generator's own draw
requests, in the shape ``klt inspect`` and ``klt extract`` report, then broken
one way at a time.
"""

from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

LAYOUT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAYOUT))

import check_supply_pads as checker  # noqa: E402
import check_record_freshness as freshness  # noqa: E402
import rails  # noqa: E402
import supply_pads  # noqa: E402

RECORDS = LAYOUT / "supply_pads" / "records"


def inspected(rail: str) -> dict:
    """A ``klt inspect --flattened`` report of what the draw request asks for."""
    params = supply_pads.draw_params(rail)
    shapes = []
    for shape in params["shapes"]:
        x0, y0, x1, y1 = shape["rect_um"]
        array = shape.get("array", {"pitch_um": [0, 0], "count": [1, 1]})
        for i in range(array["count"][0]):
            for j in range(array["count"][1]):
                dx, dy = i * array["pitch_um"][0], j * array["pitch_um"][1]
                shapes.append({
                    "layer": shape["layer"][0], "datatype": shape["layer"][1],
                    "bbox_um": {"left": x0 + dx, "bottom": y0 + dy, "right": x1 + dx, "top": y1 + dy},
                })
    labels = [
        {"layer": label["layer"][0], "datatype": label["layer"][1], "text": label["text"],
         "x_um": label["at_um"][0], "y_um": label["at_um"][1]}
        for label in params["labels"]
    ]
    return {"truncated": False, "shapes": shapes, "labels": labels}


def extracted(*groups: str) -> dict:
    return {
        "status": "extracted",
        "device_count": 0,
        "nets": [{"name": name} for name in groups],
        "merged_net_labels": [
            {"net": name, "labels": name.split("|")} for name in groups if "|" in name
        ],
    }


def add(report: dict, layer: tuple[int, int], box: list[float]) -> None:
    report["shapes"].append({
        "layer": layer[0], "datatype": layer[1],
        "bbox_um": dict(zip(("left", "bottom", "right", "top"), box)),
    })


class GeometryTests(unittest.TestCase):
    def test_every_cell_meets_the_rail_capacity_at_every_stage(self):
        for cell, rail in supply_pads.CELLS.items():
            with self.subTest(cell=cell):
                measured, problems = checker.judge_geometry(rail, inspected(rail))
                self.assertEqual(problems, [])
                need = 450 if rail in ("VDDIO", "VSSIO") else 150
                self.assertEqual({stage["required_ma"] for stage in measured["em"]}, {need})
                self.assertTrue(all(stage["capacity_ma"] >= need for stage in measured["em"]))

    def test_broken_geometry_is_refused(self):
        faults = {
            "Activ near the opening": lambda r: add(r, checker.ACTIV, [0, 17.5, 1, 18.5]),
            "via under the opening": lambda r: add(r, supply_pads.TOPVIA2, [40, 40, 40.9, 40.9]),
            "off grid": lambda r: add(r, supply_pads.TOPVIA2, [30.001, 237, 30.901, 237.9]),
            "extra rail metal": lambda r: add(r, rails.TOPMETAL1, [0, 100, 80, 110]),
        }
        for name, fault in faults.items():
            with self.subTest(fault=name):
                report = inspected("VDD")
                fault(report)
                self.assertNotEqual(checker.judge_geometry("VDD", report)[1], [])

    def test_too_few_vias_fail_the_em_arithmetic(self):
        report = inspected("VDDIO")
        vias = [s for s in report["shapes"] if checker._key(s) == supply_pads.TOPVIA2]
        for shape in vias[44:]:
            report["shapes"].remove(shape)
        problems = checker.judge_geometry("VDDIO", report)[1]
        self.assertIn("TopVia2 array: 440.0 mA is below the VDDIO rail's 450.0 mA", problems)

    def test_a_truncated_report_is_refused(self):
        report = inspected("VDD")
        report["truncated"] = True
        self.assertNotEqual(checker.judge_geometry("VDD", report)[1], [])


class IdentityTests(unittest.TestCase):
    def test_cells_share_everything_but_the_path(self):
        parts = [checker.common_part(inspected(rail)) for rail in supply_pads.CELLS.values()]
        self.assertTrue(all(part == parts[0] for part in parts))
        other = inspected("VSS")
        add(other, rails.TOPMETAL1, [0, 100, 80, 110])
        self.assertNotEqual(checker.common_part(other), parts[0])

    def test_a_difference_outside_the_path_layers_is_refused(self):
        report = {"layers": [{"layer": 133, "datatype": 0, "equivalent": False}], "labels": {"equal": True}}
        self.assertEqual(checker.judge_diff(report), [])
        report["layers"].append({"layer": 126, "datatype": 0, "equivalent": False})
        self.assertNotEqual(checker.judge_diff(report), [])


class NetTests(unittest.TestCase):
    def test_pad_on_its_rail_only(self):
        report = extracted("PAD|VDD", "VDDIO", "VSS", "VSSIO")
        self.assertEqual(checker.judge_nets("VDD", report)[1], [])

    def test_wrong_rail_shorts_and_floating_pad_are_refused(self):
        for groups in (
            ("PAD|VSS", "VDD", "VDDIO", "VSSIO"),
            ("PAD|VDD|VSS", "VDDIO", "VSSIO"),
            ("PAD|VDD", "VDDIO|VSS", "VSSIO"),
            ("PAD", "VDD", "VDDIO", "VSS", "VSSIO"),
        ):
            with self.subTest(groups=groups):
                self.assertNotEqual(checker.judge_nets("VDD", extracted(*groups))[1], [])

    def test_the_verdict_needs_every_negative_variant_to_fail(self):
        record = {"cells": {}, "comparison": {}, "negative_variants": {"x": {"check_failed": False}}}
        self.assertFalse(checker.passed(record))
        broken = copy.deepcopy(record)
        broken["negative_variants"]["x"]["check_failed"] = True
        self.assertTrue(checker.passed(broken))


class RecordTests(unittest.TestCase):
    def test_the_latest_record_passes_and_names_the_committed_layouts(self):
        record = json.loads(freshness.newest_record(LAYOUT, "supply_pads", "supply-pads").read_text())
        self.assertEqual(record["verdict"], "pass")
        self.assertTrue(checker.passed(record))
        for cell, entry in record["cells"].items():
            path = supply_pads.DEFAULT_OUT / f"{cell}.gds"
            self.assertEqual(checker._sha256(path), entry["layout_sha256"], cell)


if __name__ == "__main__":
    unittest.main()
