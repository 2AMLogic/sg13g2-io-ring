"""Analog TB.2 fixtures, per-run measurements and paired NC.3 decisions."""

import gzip
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gpio-esd"))
import esd_bench as eb
import esd_record as er


class AnalogPads(unittest.TestCase):
    def test_planned_fixtures_and_charge_paths(self):
        for cell, suffixes in (("io_ana", ("1", "2")), ("io_ana_lc", ("",))):
            with self.subTest(cell=cell):
                groups = eb.plan(cell)
                healthy = groups["tb2"]
                faults = groups["nc3"]
                self.assertEqual(len(healthy), 54)
                self.assertEqual([r.point for r in healthy], [r.point for r in faults])
                self.assertEqual({(p["proc"], p["temp_c"], p["res"], p["cap"], p["pol"])
                                  for p in (r.point for r in healthy)},
                                 {(proc, temp, res, cap, pol) for proc, temp in eb.POINTS
                                  for res, cap in eb.cb.RC_PAIRS for pol in eb.POLARITIES})
                for unit, fault in zip(healthy, faults):
                    deck = unit.deck
                    self.assertIn(f"Xdut pad a vdd vss vddio vssio {cell}\n", deck)
                    self.assertIn("Xclamp vddio vssio vdd vss io_clamp_vddio\n", deck)
                    self.assertIn("Xclamp vddio vssio vdd vss io_clamp_vddio wc=400u\n", fault.deck)
                    self.assertEqual(deck.splitlines()[1:], fault.deck.replace(" wc=400u", "").splitlines()[1:])
                    self.assertNotIn("altermod", deck + fault.deck)
                    self.assertIn("let vprot = v(a) - v(vssio)", deck)
                    self.assertNotIn("xdut.xrx", deck)
                    self.assertNotIn("v(vdd) - v(vss)", deck)
                    self.assertNotIn("i_mpa", deck)
                    sources = [line.split()[:3] for line in deck.splitlines() if line[:1] in ("I", "V")]
                    pads = ["0", "padf"] if unit.point["pol"] == "pos" else ["padf", "0"]
                    self.assertEqual(sources, [["Vssio", "vssio", "0"], ["Iesd", *pads], ["Vpad", "padf", "pad"]])
                    for side in ("dpu", "dpl"):
                        line = next(s for s in deck.splitlines() if s.startswith(f"let i_{side} ="))
                        terms = [f"@d.xdut.x{side}{suffix}.d{k}" for suffix in suffixes for k in (1, 2, 3)]
                        expected = " + ".join(t + "[id]" for t in terms)
                        capcur = " + ".join(t + "[capcur]" for t in terms)
                        self.assertEqual(line, f"let i_{side} = {expected} - ({capcur})")

    def test_collect_analog_fixture_and_pair_controls(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scratch, record = root / "scratch", root / "record"
            env = dict(os.environ, ESD_CELL="io_ana", GPIO_ESD_SCRATCH=str(scratch), GPIO_ESD_RECORD=str(record))
            script = eb.HERE / "run.sh"
            subprocess.run([script, "gen"], env=env, check=True, capture_output=True)
            gen = scratch / "gen"
            manifest = json.loads((gen / "manifest.json").read_text())
            self.assertEqual(set(manifest["dut_sha256"]), {"io_ana.spice", "io_clamp_vddio.spice"})
            self.assertEqual({d["instance"] for d in manifest["devices"]},
                             {"xclamp.xclamp", "xclamp.xpdrv", "xclamp.xndrv"})
            request = json.loads((gen / "all.request.json").read_text())
            self.assertTrue(all(set(u["inputs"]) == set(manifest["dut_sha256"]) for u in request["decks"]))
            out = scratch / "out"
            txn = {"units": []}
            for group, planned in manifest["groups"].items():
                for r in planned:
                    p = r["point"]
                    if (p["proc"], p["res"]) != ("tt", "typ"):
                        continue
                    m = {key: 0.0 for key in eb.required(3, "io_ana")}
                    m.update(tlast=eb.STOP_S, q_dpu=65e-9, q_dpl=50e-9, q_clamp=69e-9,
                             vprot_w_min=-0.7, vprot_w_max=2.3)
                    if group == "nc3":
                        if p["cap"] == "typ" and p["pol"] == "pos":
                            m["vrail_w_max"] = 4.2
                        else:
                            # Neither a drain, a post-pulse gate, nor PAD is an NC.3 trigger.
                            m.update(vpad_w_max=6.0, vpad_w_min=-3.0, d0_vds_w_max=5.9, d0_vgd_p_min=-3.5)
                    if p["cap"] == "bcs" and p["pol"] == "pos":
                        m["d0_vgs_w_max"] = 4.2  # fails on both healthy and fault
                    if p["cap"] == "wcs" and p["pol"] == "neg":
                        m["tlast"] = 136e-9
                    path = out / "all" / r["id"]
                    path.mkdir(parents=True)
                    (path / "stdout.bin").write_text("".join(f"m_{k} = {v:.10e}\n" for k, v in m.items()))
                    (path / "stderr.bin").write_text("timestep too small; time = 1.36e-07\n"
                                                     if m["tlast"] < eb.STOP_S else "")
                    txn["units"].append({"id": r["id"], "status": "pass"})
            with gzip.open(out / "all.report.json.gz", "wt") as stream:
                json.dump(txn, stream)
            (out / "all.log").write_text("fixture\n")
            subprocess.run([script, "collect"], env=env, check=True, capture_output=True)
            results = json.loads((record / "results.json").read_text())["results"]
            self.assertEqual(len(results), 108)
            healthy = next(r for r in results if r["group"] == "tb2" and r.get("pass"))
            self.assertEqual(healthy["values"]["vprot_w_max"], 2.3)
            self.assertEqual(healthy["values"]["vprot_w_min"], -0.7)
            self.assertFalse(any("driver" in k or "vcore" in k for k in healthy["values"]))
            rows = er.control_rows(results)
            detected = [r for r in rows if "ESD.5" in r[3]]
            self.assertEqual(len(detected), 1)
            self.assertTrue(all("ESD.7" not in r[3] and "ESD.11" not in r[3] and "110 ns-1 us" not in r[3]
                                for r in rows))
            self.assertFalse(any("ESD.6" in r[3] for r in rows))
            summary = (record / "record.md").read_text()
            for part in ("io_ana", "ESD.8", "inapplicable", "reverse bias", "136.0 ns"):
                self.assertIn(part, summary)
            self.assertEqual((record / "klt" / "all.report.json.gz").read_bytes(),
                             (out / "all.report.json.gz").read_bytes())
            with gzip.open(record / "klt" / "all.request.json.gz", "rt") as handle:
                self.assertEqual(json.load(handle), request)
            second = subprocess.run([script, "collect"], env=env, capture_output=True)
            self.assertNotEqual(second.returncode, 0)


if __name__ == "__main__":
    unittest.main()
