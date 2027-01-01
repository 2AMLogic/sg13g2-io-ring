"""VDDIO clamp checks using synthetic inspect reports and the committed records."""

from __future__ import annotations

import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path

LAYOUT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAYOUT))

import check_clamp as check  # noqa: E402
import check_record_freshness as freshness  # noqa: E402
import clamp  # noqa: E402

OUT = clamp.DEFAULT_OUT
DESIGN = clamp.read_design()
WIDTH = clamp.cell_width(DESIGN)
CANVAS, PLACED = clamp.build(DESIGN)


def fake_inspect(extra: list[dict] = (), drop=lambda box, layer: False, design=None) -> dict:
    """What ``klt inspect --flattened`` reports for the generator's request."""
    shapes = []
    for shape in clamp.draw_params(design or DESIGN, extra_shapes=extra)["shapes"]:
        x0, y0, x1, y1 = shape["rect_um"]
        array = shape.get("array", {"pitch_um": [0, 0], "count": [1, 1]})
        layer = tuple(shape["layer"])
        for i in range(array["count"][0]):
            for j in range(array["count"][1]):
                dx, dy = i * array["pitch_um"][0], j * array["pitch_um"][1]
                box = {"left": round(x0 + dx, 3), "bottom": round(y0 + dy, 3),
                       "right": round(x1 + dx, 3), "top": round(y1 + dy, 3)}
                if not drop(box, layer):
                    shapes.append({"layer": layer[0], "datatype": layer[1], "bbox_um": box})
    return {"cell": clamp.CELL, "truncated": False, "shapes": shapes}


def shape(layer, *rect):
    return {"layer": list(layer), "rect_um": list(rect)}


def tie_under(x0: float, x1: float, layers):
    """Drop every shape of ``layers`` lying wholly between ``x0`` and ``x1`` in the NMOS rows."""

    def drop(box, layer):
        return (layer in layers and box["left"] >= x0 and box["right"] <= x1
                and box["bottom"] >= 150 and box["top"] <= 205)

    return drop


class Design(unittest.TestCase):
    def test_sizes_come_from_the_design_netlist(self):
        devices = clamp.placed_devices(DESIGN)
        self.assertEqual(clamp.finger(devices["clamp"]), (50.0, 0.6, 80))
        self.assertEqual(clamp.finger(devices["pdrv"]), (50.0, 0.5, 8))
        timers = [d for d in DESIGN["devices"] if d["nodes"] == ["NTRI", "VSSIO"]]
        self.assertEqual([(d["model"], d["params"]) for d in timers],
                         [("cap_cmim", {"w": 82.0, "l": 41.0})] * 2)

    def test_the_hold_on_fault_condition_is_read(self):
        self.assertIn("XNdrv", "".join(f"X{d['name']} " for d in DESIGN["devices"]))

    def test_timer_cards_drive_both_the_drawing_and_the_references(self):
        for count in (1, 2):
            with self.subTest(count=count):
                design = copy.deepcopy(DESIGN)
                first, second = clamp.placed_devices(design)["timer_caps"]
                first["params"].update(w=80, l=40)
                if count == 1:
                    design["devices"].remove(second)
                canvas, _ = clamp.build(design)
                plates = [s["rect_um"] for s in canvas.shapes if s["layer"] == list(clamp.MIM)]
                self.assertCountEqual([(x1 - x0, y1 - y0) for x0, y0, x1, y1 in plates],
                                      [(80, 40), (82, 41)][:count] + [(58, 58)])
                for name in (clamp.CELL, clamp.FIXTURE):
                    cards = [line for line in clamp.reference_netlist(design, name).splitlines()
                             if " NTRI VSSIO cap_cmim " in line]
                    self.assertCountEqual(cards, [f"X{first['name']} NTRI VSSIO cap_cmim w=80u l=40u",
                                                  f"X{second['name']} NTRI VSSIO cap_cmim w=82u l=41u"][:count])

    def test_extraction_checks_each_timer_plate_even_when_the_totals_agree(self):
        key = ("cap_cmim", ("NTRI", "VSSIO"))
        expected = check.expected_devices(DESIGN)[key]
        for lengths, matches in (((41, 41), True), ((40, 42), False)):
            with self.subTest(lengths=lengths):
                devices = [{"class": "cap_cmim", "nets": {"a": "VSSIO", "b": "$2"},
                            "params": {"area_um2": 82 * l_um, "perimeter_um": 2 * (82 + l_um)}} for l_um in lengths]
                self.assertEqual(check.extracted_devices({"devices": devices})[key] == expected, matches)

    def test_oversized_timer_device_is_refused(self):
        design = copy.deepcopy(DESIGN)
        timer = next(d for d in design["devices"] if d["nodes"] == ["NTRI", "VSSIO"])
        timer["params"]["l"] = 82
        with self.assertRaisesRegex(ValueError, "MIM.g"):
            clamp.build(design)

    def test_the_reference_states_every_device_at_its_size(self):
        text = clamp.reference_netlist(DESIGN)
        cards = [line for line in text.splitlines() if line.startswith("X")]
        self.assertEqual(len(cards), len(DESIGN["devices"]))
        self.assertIn("XClamp VDDIO GCL VSSIO VSSIO sg13_hv_nmos w=4000u l=0.6u", cards)
        self.assertIn("XTimer VDDIO NTRI VSSIO rppd w=1u l=392.872973u b=7 ps=0.18u", cards)

    def test_committed_references_are_the_generators(self):
        for name in (clamp.CELL, clamp.FIXTURE):
            self.assertEqual(clamp.reference_path(OUT, name).read_text(), clamp.reference_netlist(DESIGN, name))

    def test_every_planted_reference_differs(self):
        planted = check.mismatched_references(DESIGN)
        self.assertNotIn(clamp.reference_netlist(DESIGN), planted.values())
        self.assertEqual(len(set(planted.values())), len(planted))

    def test_a_changed_connection_is_refused_not_drawn(self):
        design = copy.deepcopy(DESIGN)
        design["devices"][0]["nodes"] = ["VDD", "NTRI", "VSSIO"]
        with self.assertRaises(ValueError):
            clamp.placed_devices(design)

    def test_a_resize_is_a_regeneration(self):
        larger = check.resized(DESIGN, "clamp", ng=96.0, w=4800.0)
        self.assertGreater(clamp.cell_width(larger), WIDTH)
        self.assertEqual(clamp.cell_width(larger) % 5, 0)
        self.assertEqual(check.judge_geometry(fake_inspect(design=larger), clamp.cell_width(larger))[1], [])

    def test_a_size_that_cannot_be_drawn_is_refused(self):
        for place, params in (("clamp", {"w": 6400.0}), ("clamp", {"ng": 81.0, "w": 4050.0}),
                              ("resistor", {"l": 60.0})):
            with self.subTest(place=place, params=params), self.assertRaises(ValueError):
                clamp.build(check.resized(DESIGN, place, **params))


class Geometry(unittest.TestCase):
    def problems(self, **kwargs):
        return check.judge_geometry(fake_inspect(**kwargs), WIDTH)[1]

    def test_the_cell_passes(self):
        self.assertEqual(WIDTH, 200)
        self.assertEqual(self.problems(), [])

    def test_each_broken_row_is_reported(self):
        for name, extra, expected in (
            ("seam", shape(clamp.M2, 0, 100, 1, 101), "side seam"),
            ("rail band", shape(clamp.TM1, 40, 214, 43, 222), "rail band"),
            ("outline", shape(clamp.M2, 199, 100, 201, 101), "leaves the cell"),
            ("grid", shape(clamp.M2, 30.001, 100, 31, 101), "grid"),
            ("layer", shape((99, 0), 30, 100, 31, 101), "unexpected layer"),
        ):
            with self.subTest(name):
                found = self.problems(extra=[extra])
                self.assertTrue(any(expected in p for p in found), found)
        self.assertTrue(any("multiple of 5" in p for p in check.judge_geometry(fake_inspect(), 201)[1]))


class GuardRings(unittest.TestCase):
    """LU.2 and LU.3, and that removing a tie fails them."""

    def judge(self, **kwargs):
        rows = check.guard_rings(fake_inspect(**kwargs))
        return rows, check.judge_guard_rings(rows, check.mos_islands(DESIGN))

    def test_every_diffusion_is_ringed_and_tied(self):
        rows, problems = self.judge()
        self.assertEqual(problems, [])
        self.assertEqual(len(rows), 12)  # ten NMOS groups and the two drivers
        self.assertEqual({r["ring_to"] for r in rows if r["type"] == "p+ in NWell"}, {"VDDIO"})
        self.assertLess(max(r["max_distance_um"] for r in rows), check.LU3_TARGET_UM)

    def test_removing_a_tie_strip_leaves_the_middle_of_two_groups_untied(self):
        x0, x1 = PLACED["nmos"]["ties"][3]
        _, problems = self.judge(drop=tie_under(x0 - 0.25, x1 + 0.25, {clamp.ACTIV}))
        self.assertTrue(any("LU.3" in p for p in problems), problems)

    def test_removing_an_end_tie_strip_opens_the_ring(self):
        x0, x1 = PLACED["nmos"]["ties"][0]
        _, problems = self.judge(drop=tie_under(x0 - 0.25, x1 + 0.25, {clamp.ACTIV}))
        self.assertTrue(any("LU.2" in p for p in problems), problems)
        self.assertTrue(any("LU.3" in p for p in problems), problems)

    def test_a_tie_without_contacts_does_not_count(self):
        x0, x1 = PLACED["nmos"]["ties"][3]
        _, problems = self.judge(drop=tie_under(x0, x1, {clamp.CONT}))
        self.assertTrue(problems)

    def test_a_tie_off_its_rail_does_not_count(self):
        def no_tap(box, layer):  # the well ties keep their contacts but lose the route to VDDIO
            return layer == clamp.TOPVIA2 and box["left"] < 30 and box["bottom"] > 184

        _, problems = self.judge(drop=no_tap)
        self.assertTrue(any("VDDIO" in p for p in problems), problems)

    def test_a_missing_pmos_ring_bar_is_reported(self):
        x0, y0, x1, _ = PLACED["pdrv"]["ring"]

        def no_bottom(box, layer):
            return layer == clamp.ACTIV and box["bottom"] == y0 and box["left"] == x0 and box["right"] == x1

        _, problems = self.judge(drop=no_bottom)
        self.assertTrue(any("LU.2" in p for p in problems), problems)


class Records(unittest.TestCase):
    """The newest committed records describe the committed streams."""

    def latest(self, pattern):
        found = sorted((OUT / "records").glob(pattern))
        self.assertTrue(found, f"no record matching {pattern}")
        return json.loads(found[-1].read_text())

    def sha(self, path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def test_the_check_record_passes_on_the_committed_streams(self):
        record = json.loads(freshness.newest_record(LAYOUT, "clamp", "clamp").read_text())
        self.assertEqual(record["verdict"], "pass")
        self.assertTrue(check.passed(record))
        for key, name in (("cell", clamp.CELL), ("abutment", clamp.FIXTURE)):
            self.assertEqual(record[key]["layout_sha256"], self.sha(clamp.layout_path(OUT, name)))
            self.assertEqual(record[key]["reference_sha256"], self.sha(clamp.reference_path(OUT, name)))
        self.assertEqual(record["design_sha256"], self.sha(clamp.DESIGN))
        for name, digest in record["source_sha256"].items():
            self.assertEqual(digest, self.sha(LAYOUT / name), name)

    def test_the_native_records_have_only_chip_level_findings(self):
        for name in (clamp.CELL, clamp.FIXTURE):
            record = self.latest(f"*-native-drc-{name}.json")["layout"]
            self.assertEqual(record["sha256"], self.sha(clamp.layout_path(OUT, name)))
            density = record["decks"]["density"]["rule_counts"]
            self.assertEqual(record["findings"], density)
            for rule in density:
                self.assertRegex(rule, r"^(AFil\.g\d?|GFil\.g|M\d\.j|TM\d\.c)$")
            self.assertEqual(record["table"]["not_checked"], ["Seal.l"])


if __name__ == "__main__":
    unittest.main()
