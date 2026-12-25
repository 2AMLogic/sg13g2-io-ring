"""Hermetic tests of `sim/pdk-smoke/run.py`: pins, requests, grading, refusals.

`klt` and ngspice are replaced by synthetic results; no PDK is needed. The same
planted faults run against the real models in `run.py check`.
"""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SIM = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("pdk_smoke_run", SIM / "pdk-smoke" / "run.py")
run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)

PDK = run.read_json(SIM / "pdk.json")
PINS = run.load_pins()
CURRENTS = {"tt": (4.79e-3, 5.13e-3), "ff": (5.80e-3, 5.79e-3)}


def fake_simulate(dead=()):
    """A simulator whose currents follow the MOS section each family was given;
    a family in `dead` stays typical whatever it is given."""
    def simulate(out, request, pins):
        picked = request["corners"]["process"][0]["sections"]
        got = []
        for i, family in enumerate(run.MOS_FAMILIES):
            corner = "tt" if family in dead else picked[i]["section"].split("_")[1]
            got.append(CURRENTS[corner][i])
        names = list(run.MEASUREMENTS)
        return {"status": "pass", "corners": [{"status": "pass", "measurements": [
            {"name": n, "value": v} for n, v in zip(names, [*got, 4.09e-3])]}]}
    return simulate


class Comparison(unittest.TestCase):
    def run_with(self, dead=()):
        with mock.patch.object(run, "simulate", fake_simulate(dead)):
            return run.run_all(Path("unused"), PDK, PINS)

    def test_both_families_switching_passes_and_every_plant_is_named(self):
        result = self.run_with()
        self.assertTrue(result["passed"])
        self.assertEqual([c["named"] for c in result["controls"]],
                         [["id_lv_a"], ["id_hv_a"], ["id_lv_a", "id_hv_a"]])

    def test_each_dead_family_fails_by_name_although_the_other_switches(self):
        for family, name in (("mos_lv", "id_lv_a"), ("mos_hv", "id_hv_a")):
            with self.subTest(family=family):
                result = self.run_with((family,))
                self.assertFalse(result["passed"])
                self.assertEqual(result["failed"], [name])

    def test_a_corner_that_did_not_run_or_has_no_value_is_an_error(self):
        good = fake_simulate()(None, run.build_request(PDK, PINS, "tt"), PINS)
        run.values(good)
        for value in (None, float("nan"), 0):
            bad = json.loads(json.dumps(good))
            bad["corners"][0]["measurements"][0]["value"] = value
            with self.assertRaises(run.RunError):
                run.values(bad)
        good["corners"][0]["status"] = "error"
        with self.assertRaises(run.RunError):
            run.values(good)


class Requests(unittest.TestCase):
    def test_sections_pins_and_osdi_come_from_the_pin_files(self):
        req = run.build_request(PDK, PINS, "ff")
        self.assertEqual([s["section"] for s in req["corners"]["process"][0]["sections"]],
                         ["mos_ff", "mos_ff", "res_typ", "cap_typ"])
        self.assertEqual(req["models"]["pdk_version"], PINS["pdk_version"])
        self.assertEqual([o["pdk_relative"] for o in req["options"]["osdi_preload"]], PDK["osdi"])

    def test_an_unknown_request_key_warning_stops_the_run(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(run, "klt_sim", return_value={"warnings": ["unknown key"]}):
            with self.assertRaisesRegex(run.RunError, "unknown key"):
                run.simulate(Path(tmp) / "c", run.build_request(PDK, PINS, "tt"), PINS)


class Refusals(unittest.TestCase):
    def test_engine_floor(self):
        run.check_engine("ngspice-47", 47)
        run.check_engine("48", 47)
        for found in ("ngspice-46", "", "None"):
            with self.subTest(found=found), self.assertRaises(run.Drift):
                run.check_engine(found, 47)

    def test_klt_refusing_the_pdk_release_is_drift(self):
        out = mock.Mock(returncode=1, stdout="", stderr=json.dumps(
            {"error": {"code": "pdk_version_unmet", "message": "installed PDK is '0.2.0'"}}))
        with mock.patch.object(run.subprocess, "run", return_value=out):
            with self.assertRaisesRegex(run.Drift, "0.2.0"):
                run.klt_sim(Path("r.json"))

    def test_drift_exits_3_without_simulating(self):
        with mock.patch.object(run, "probe_host", side_effect=run.Drift("old")), \
                mock.patch.object(run, "run_all") as simulated:
            self.assertEqual(run.main(["record"]), 3)
        simulated.assert_not_called()

    def test_malformed_pins_are_refused(self):
        good = {"pdk_version": "0.3.0", "ngspice_min_major": 47, "python_min": "3.10"}
        cases = [json.dumps({**good, "extra": 1}), json.dumps({**good, "ngspice_min_major": True}),
                 json.dumps({**good, "pdk_version": " "}), json.dumps(good)[:-1] + ', "python_min": "3.0"}',
                 json.dumps({k: v for k, v in good.items() if k != "python_min"})]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "toolchain.json"
            for text in cases:
                path.write_text(text)
                with self.subTest(text=text), self.assertRaises(run.RunError):
                    run.load_pins(path)


if __name__ == "__main__":
    unittest.main()
