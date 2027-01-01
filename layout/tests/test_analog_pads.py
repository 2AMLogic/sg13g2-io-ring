"""Analog pad checks using synthetic inspect reports and the committed records.

The substrate measurement also runs a model-free AC deck when ngspice is available.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LAYOUT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAYOUT))

import analog_pad_cap  # noqa: E402
import analog_pads  # noqa: E402
import check_analog_pads as check  # noqa: E402
import check_record_freshness as freshness  # noqa: E402

OUT = analog_pads.DEFAULT_OUT


def fake_inspect(cell: str, extra: list[dict] = (), drop=lambda box, layer: False) -> dict:
    """What ``klt inspect --flattened`` reports for the generator's request."""
    shapes = []
    for shape in analog_pads.draw_params(cell, extra_shapes=extra)["shapes"]:
        x0, y0, x1, y1 = shape["rect_um"]
        array = shape.get("array", {"pitch_um": [0, 0], "count": [1, 1]})
        for i in range(array["count"][0]):
            for j in range(array["count"][1]):
                dx, dy = i * array["pitch_um"][0], j * array["pitch_um"][1]
                box = {"left": round(x0 + dx, 3), "bottom": round(y0 + dy, 3),
                       "right": round(x1 + dx, 3), "top": round(y1 + dy, 3)}
                if not drop(box, tuple(shape["layer"])):
                    shapes.append({"layer": shape["layer"][0], "datatype": shape["layer"][1], "bbox_um": box})
    return {"cell": cell, "truncated": False, "shapes": shapes}


def shape(layer, *rect):
    return {"layer": list(layer), "rect_um": list(rect)}


class Design(unittest.TestCase):
    def test_sizes_come_from_the_design_netlists(self):
        full = analog_pads.placed_devices(analog_pads.read_design("io_ana"))
        lc = analog_pads.placed_devices(analog_pads.read_design("io_ana_lc"))
        self.assertEqual(len(full["primary_dpantenna"]), 2)
        self.assertEqual(len(lc["primary_dpantenna"]), 1)
        self.assertEqual((full["resistor"]["w"], full["resistor"]["l"]), (1.0, 2.0))

    def test_a_changed_connection_is_refused_not_drawn(self):
        design = analog_pads.read_design("io_ana")
        design["devices"][0]["nodes"] = ["PAD", "VDD"]
        with self.assertRaises(ValueError):
            analog_pads.placed_devices(design)

    def test_unsupported_instance_parameters_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "io_ana_lc.spice"
            for card, expected in (("XRS pad a vssio rppd w=1u l=2u B=1", "b"),
                                   ("XD pad vddio dpantenna w=1u l=2u m=2", "m")):
                with self.subTest(card=card):
                    path.write_text(f".subckt io_ana_lc pad a vddio vssio\n{card}\n.ends\n")
                    with self.assertRaisesRegex(ValueError, f"{card.split()[0]}.*'{expected}'"):
                        analog_pads.read_design("io_ana_lc", path)

    def test_reference_has_one_element_per_device_at_its_size(self):
        text = analog_pads.reference_netlist("io_ana", analog_pads.read_design("io_ana"))
        cards = [line for line in text.splitlines() if line[:1] in "DR"]
        self.assertEqual(len(cards), 7)
        self.assertIn("DDPU1 PAD VDDIO dpantenna A=35.0028P P=58.08U", cards)
        self.assertIn("RRS PAD A VSSIO 586.899 rppd W=1U L=2U", cards)

    def test_committed_references_are_the_generators(self):
        for cell in analog_pads.CELLS:
            text = analog_pads.reference_netlist(cell, analog_pads.read_design(cell))
            self.assertEqual((OUT / "reference" / f"{cell}.spice").read_text(), text)
            fixture = (OUT / "reference" / f"fix_{cell}.spice").read_text()
            self.assertEqual(fixture, check.fixture_reference(text, cell))

    def test_every_planted_reference_differs(self):
        text = analog_pads.reference_netlist("io_ana_lc", analog_pads.read_design("io_ana_lc"))
        planted = check.mismatched_references(text)
        self.assertEqual(len(planted), 4)
        self.assertNotIn(text, planted.values())


class Geometry(unittest.TestCase):
    def problems(self, cell="io_ana", **kwargs):
        return check.judge_geometry(fake_inspect(cell, **kwargs))[1]

    def test_both_cells_pass(self):
        for cell in analog_pads.CELLS:
            self.assertEqual(self.problems(cell), [])

    def test_each_broken_row_is_reported(self):
        for name, extra, expected in (
            ("keep-out", [shape(check.ACTIV, 30, 85, 31, 86)], "within 11.2"),
            ("via under pad", [shape(check.supply_pads.TOPVIA2, 40, 40, 40.9, 40.9)], "TopVia2"),
            ("rail bridge", [shape(check.rails.TOPMETAL1, 40, 214, 43, 222)], "rail band"),
            ("outline", [shape(check.analog_pads.METAL2, 78, 100, 81, 101)], "leaves the cell"),
            ("grid", [shape(check.analog_pads.METAL2, 30.001, 100, 31, 101)], "grid"),
            ("layer", [shape((99, 0), 30, 100, 31, 101)], "unexpected layer"),
        ):
            with self.subTest(name):
                self.assertTrue(any(expected in p for p in self.problems(extra=extra)), self.problems(extra=extra))

    def test_a_short_a_route_and_a_missing_rail_are_reported(self):
        def cut_a(box, layer):
            return layer == analog_pads.METAL2 and box["top"] == 250

        def no_vdd(box, layer):
            return layer == check.rails.TOPMETAL1 and box["bottom"] == 235

        self.assertTrue(any("Metal2 route" in p for p in self.problems(drop=cut_a)))
        self.assertTrue(any("VDD rail" in p for p in self.problems(drop=no_vdd)))

    def test_a_truncated_report_proves_nothing(self):
        report = fake_inspect("io_ana")
        report["truncated"] = True
        self.assertTrue(check.judge_geometry(report)[1])

    def test_only_the_four_rail_bands_can_meet_a_side_seam(self):
        for layer, rect, sides in (
            (analog_pads.METAL2, (0, 200, 80, 202), {"left", "right"}),  # both ends of A in VDDIO's band
            (analog_pads.TOPMETAL1, (0, 120, 10, 122), {"left"}),  # right layer, wrong band
            (analog_pads.TOPVIA1, (79.58, 155, 80, 155.42), {"right"}),  # no seam vias, even in band
        ):
            with self.subTest(layer=layer):
                geometry, problems = check.judge_geometry(fake_inspect("io_ana", extra=[shape(layer, *rect)]))
                hits = {side for side, violations in geometry["side_seam_violations"].items() if violations}
                self.assertEqual(hits, sides)
                for side in sides:
                    self.assertTrue(any(f"{side} seam" in p for p in problems), problems)

    def test_vias_of_one_layer_never_partly_overlap(self):
        for cell in analog_pads.CELLS:
            found = check.boxes_by_layer(fake_inspect(cell))
            for _, layer in check.VIAS:
                boxes = sorted(found.get(layer, ()))
                for i, a in enumerate(boxes):
                    for b in boxes[i + 1:]:
                        if b[0] >= a[2]:
                            break
                        self.assertFalse(check._overlap(a, b), (cell, layer, a, b))

    def test_tie_distance(self):
        rows = check.lu3(fake_inspect("io_ana"))
        self.assertEqual(check.judge_lu3(rows, 6), [])
        self.assertLess(max(r["max_distance_um"] for r in rows), 10)
        # without the p+ ties the n+ fingers have none
        bare = check.lu3(fake_inspect("io_ana", drop=lambda box, layer: layer == check.PSD
                                      and box["right"] - box["left"] > 1 and box["bottom"] < 110))
        self.assertTrue(check.judge_lu3(bare, 6))
        self.assertTrue(check.judge_lu3(rows[1:], 6))

    def test_current_path_counts_scale_with_fingers(self):
        rows = {}
        for cell in analog_pads.CELLS:
            path = check.current_path(analog_pads.read_design(cell), fake_inspect(cell))
            rows[cell] = {(r["path"], r["stage"], part["layer"]): part["drawn"]
                          for r in path for part in r.get("parallel", [r])}
            self.assertTrue(all(amount > 0 for amount in rows[cell].values()))
        key = ("PAD to VDDIO (primary dpantenna)", "finger stack", "Cont")
        self.assertEqual(rows["io_ana"][key], 2 * rows["io_ana_lc"][key])

    def test_return_bus_counts_only_cuts_that_can_bypass_the_plate_edge(self):
        design = analog_pads.read_design("io_ana")

        def transfers(report):
            return {(r["path"], r["parallel"][0]["layer"]): r for r in check.current_path(design, report)
                    if r["stage"].startswith("bus transfer")}

        left, right = "PAD to VSSIO (primary dantenna)", "PAD to VDDIO (primary dpantenna)"
        healthy = transfers(fake_inspect("io_ana"))
        for path, via, cuts, capacity in ((left, "Via2", 128, 114.16), (left, "Via3", 128, 82.68),
                                          (right, "Via2", 132, 115.76), (right, "Via3", 132, 84.28)):
            with self.subTest(path=path, via=via):
                section = healthy[path, via]
                self.assertEqual(section["parallel"][0]["drawn"], cuts)
                self.assertEqual(section["dc_capacity_ma"], capacity)

        def lose_via3(box, layer):
            return (layer == analog_pads.VIA3 and 17 <= box["left"] < 19 and box["top"] <= 110)

        damaged = transfers(fake_inspect("io_ana", drop=lose_via3))
        section = damaged[left, "Via3"]
        self.assertEqual([(p["layer"], p["drawn"]) for p in section["parallel"]], [("Via3", 0), ("Metal4", 15.74)])
        self.assertEqual(section["dc_capacity_ma"], 31.48)
        self.assertEqual(damaged[left, "Via2"], healthy[left, "Via2"])
        self.assertEqual(damaged[right, "Via3"], healthy[right, "Via3"])

        # Without the M4 connector, only the Via3 cuts contribute to this bound.
        no_metal = fake_inspect("io_ana", drop=lambda b, layer: layer == analog_pads.METAL4
                                and b["left"] == 17 and b["top"] == 110)
        self.assertEqual(transfers(no_metal)[left, "Via3"]["dc_capacity_ma"], 51.2)


def extracted(cell="io_ana_lc"):
    devices = []
    for d in analog_pads.read_design(cell)["devices"]:
        n = d["nodes"]
        if d["model"] == "rppd":
            nets, params = {"a": n[0], "b": n[1], "w": n[2]}, {"w_um": d["w"], "l_um": d["l"]}
        else:
            nets = {"a": n[0], "c": n[1]}
            params = {"area_um2": d["w"] * d["l"], "perimeter_um": 2 * (d["w"] + d["l"])}
        devices.append({"class": d["model"], "nets": nets, "params": params})
    return {"status": "extracted", "nets": [{"name": n} for n in check.NETS], "merged_net_labels": [],
            "devices": devices, "device_count": len(devices)}


class Nets(unittest.TestCase):
    def test_nets_and_devices(self):
        design = analog_pads.read_design("io_ana_lc")
        good = extracted()
        self.assertEqual(check.judge_nets(design, good)[1], [])
        for name, edit in (
            ("size", lambda r: r["devices"][0]["params"].update(area_um2=17.5)),
            ("net", lambda r: r["devices"][0]["nets"].update(a="A")),
            ("missing", lambda r: r["devices"].pop()),
            ("merged", lambda r: r.update(merged_net_labels=[{"net": "VDD|VSS"}])),
            ("lost net", lambda r: r["nets"].pop()),
        ):
            with self.subTest(name):
                bad = copy.deepcopy(good)
                edit(bad)
                self.assertTrue(check.judge_nets(design, bad)[1])

    def test_components(self):
        good = {"component_count": 6, "components": [{"labels": [n]} for n in check.NETS]}
        self.assertEqual(check.judge_components(good)[1], [])
        merged = {"component_count": 5, "components": [{"labels": ["VDD", "VSS"]}, *good["components"][:4]]}
        split = {"component_count": 7, "components": [*good["components"], {"labels": ["VDDIO"]}]}
        self.assertTrue(check.judge_components(merged)[1])
        self.assertTrue(check.judge_components(split)[1])


NETLIST = """* header
.GLOBAL vsubs
.SUBCKT io_ana_lc A PAD VDDIO VSSIO VSS VDD
D$1 VSSIO__t0 PAD__t0 dantenna A=35.0028P P=58.08U
X$5 PAD__t2 A__t2 VSSIO__t2 rppd r=586.89 L=2U W=1U
RPAD_t0 PAD__t0 PAD 9.99
CPAD PAD vsubs 6.4e-14
.ENDS io_ana_lc
"""


class Capacitance(unittest.TestCase):
    def test_netlist_translation_keeps_extracted_sizes_and_parasitics(self):
        pins, text = analog_pad_cap.simulation_netlist(NETLIST, "dut")
        self.assertEqual(pins, ["A", "PAD", "VDDIO", "VSSIO", "VSS", "VDD"])
        self.assertIn("XD1 VSSIO__t0 PAD__t0 dantenna w=1.26u l=27.78u", text)
        self.assertIn("XR5 PAD__t2 A__t2 VSSIO__t2 rppd w=1u l=2u", text)
        self.assertIn("CPAD PAD vsubs 6.4e-14", text)
        _, devices = analog_pad_cap.simulation_netlist(NETLIST, "dut", "devices")
        self.assertNotIn("CPAD", devices)
        self.assertIn("RPAD_t0", devices)
        with self.assertRaises(ValueError):
            analog_pad_cap.simulation_netlist(NETLIST.replace("CPAD PAD vsubs 6.4e-14", "LPAD a b"), "dut")

    def test_substrate_and_control_are_wired_through_the_generated_deck(self):
        text = analog_pad_cap.deck({"io_ana_lc": NETLIST}, Path("/pdk"))
        self.assertEqual(text.lower().splitlines().count(".global vsubs"), 1)
        self.assertIn("Vvsubs vsubs 0 0", text)
        control = text.split(".subckt io_ana_lc_control ")[1].split(".ends io_ana_lc_control")[0]
        self.assertIn("Ctb7_control PAD vsubs 1e-13", control)
        with self.assertRaisesRegex(ValueError, "missing .global vsubs"):
            analog_pad_cap.deck({"io_ana_lc": NETLIST.replace(".GLOBAL vsubs", "")}, Path("/pdk"))

    @unittest.skipUnless(shutil.which("ngspice"), "model-free AC measurement needs ngspice")
    def test_ngspice_measures_an_internal_pad_to_substrate_capacitor(self):
        cell = "io_ana_lc"
        rc = ".GLOBAL vsubs\n.SUBCKT io_ana_lc PAD\nCPAD PAD vsubs 64f\nRtie vsubs 0 1e12\n.ENDS\n"
        deck = analog_pad_cap.deck({cell: rc}, Path("/pdk"))
        # This fixture has only R and C. Exercise the actual sources, subcircuits,
        # control and measurement commands without loading any PDK models.
        deck = "\n".join(line for line in deck.splitlines() if not line.startswith((".lib", "pre_osdi"))) + "\n"
        with tempfile.TemporaryDirectory() as tmp:
            for floating in (False, True):
                with self.subTest(floating=floating):
                    text = deck.replace(".global vsubs\n", "") if floating else deck
                    run = subprocess.run(["ngspice", "-n", "-b"], input=text, cwd=tmp, text=True,
                                         capture_output=True, check=True, timeout=20)
                    measured = analog_pad_cap.parse_measurements(run.stdout)
                    # Im(I) for 1 fF at this frequency and drive amplitude.
                    amps_per_ff = math.tau * analog_pad_cap.FREQUENCY_HZ * analog_pad_cap.AC_V * 1e-15
                    for i in range(len(analog_pad_cap.BIASES)):
                        extracted = measured[f"im_{cell}_{i}_extracted"] / amps_per_ff
                        control = measured[f"im_{cell}_{i}_control"] / amps_per_ff
                        self.assertAlmostEqual(extracted, 0.0 if floating else 64.0, delta=0.001)
                        self.assertAlmostEqual(control - extracted, 0.0 if floating else 100.0, delta=0.001)

    def evaluate(self, extracted_f, control_extra=100e-15):
        measured = {}
        omega = 2 * 3.141592653589793 * analog_pad_cap.FREQUENCY_HZ
        for i in range(3):
            for variant, value in (("extracted", extracted_f), ("control", extracted_f + control_extra),
                                   ("devices", 50e-15)):
                measured[f"re_io_ana_lc_{i}_{variant}"] = 0.0
                measured[f"im_io_ana_lc_{i}_{variant}"] = omega * value * analog_pad_cap.AC_V
        return analog_pad_cap.evaluate(measured, ["io_ana_lc"])["io_ana_lc"]

    def test_ge8_verdict(self):
        self.assertEqual(self.evaluate(114e-15)["ge8"], "pass")
        self.assertEqual(self.evaluate(151e-15)["ge8"], "fail")
        self.assertEqual(self.evaluate(114e-15, control_extra=90e-15)["ge8"], "not established")


def latest(kind: str) -> dict:
    return json.loads(freshness.newest_record(LAYOUT, "analog_pads", kind).read_text())


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Records(unittest.TestCase):
    def test_latest_records_match_the_committed_streams_and_sources(self):
        cells, cap = latest("analog-pads"), latest("capacitance")
        self.assertEqual(cells["verdict"], "pass")
        self.assertTrue(check.passed(cells))
        for record in (cells, cap):
            self.assertIn("claims no spec row", record["exploratory"])
            for name, digest in record["source_sha256"].items():
                self.assertEqual(digest, sha(LAYOUT / name), name)
        for cell in analog_pads.CELLS:
            stream = sha(OUT / "cells" / f"{cell}.gds")
            self.assertEqual(cells["cells"][cell]["design_sha256"], sha(analog_pads.DESIGN_DIR / f"{cell}.spice"))
            self.assertEqual(cells["cells"][cell]["layout_sha256"], stream)
            self.assertEqual(cap["cells"][cell]["layout_sha256"], stream)
            self.assertEqual(cells["cells"][cell]["abutment"]["layout_sha256"], sha(check.fixture_path(OUT, cell)))
            result = cap["cells"][cell]
            self.assertTrue(result["control_pass"])
            for bias, extracted_ff in result["capacitance_ff"]["extracted"].items():
                self.assertAlmostEqual(result["capacitance_ff"]["control"][bias] - extracted_ff,
                                       100.0, delta=0.1)
            self.assertEqual(result["ge8"] == "pass", result["largest_ff"] <= result["limit_ff"])


if __name__ == "__main__":
    unittest.main()
