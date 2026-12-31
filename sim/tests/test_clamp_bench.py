"""Hermetic tests of ``clamp-vddio/clamp_bench.py``: decks, plan, parser, checks.

No PDK, no ngspice and no fleet: decks are inspected as text, evaluators are
fed synthetic measurement dictionaries, the Monte Carlo control is fed
synthetic per-draw results, and a trace is a synthetic ``wrdata`` file.
"""

import contextlib
import copy
import gzip
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

SIM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM))
sys.path.insert(0, str(SIM / "clamp-vddio"))

import clamp_bench as cb  # noqa: E402
import clamp_record  # noqa: E402
import measurements  # noqa: E402


def synthetic(kind, **overrides):
    """A measurement dictionary of one kind with every check passing."""
    m = {name: 0.0 for name in cb.required_measurements(kind)}
    if kind in cb.KINDS_PULSE:
        for name in m:
            if name.endswith("_max"):
                m[name] = 0.5
            elif name.endswith("_min"):
                m[name] = -0.5
        m.update(qch=71e-9, qpulse=71.5e-9, vrail_max=2.8, vrail_min=0.0, vrail_end=0.05,
                 gcl_end=0.3, ntri_end=0.1)
        for device in cb.DEVICES:
            for q in cb.DIFFERENTIALS[device]:
                m[f"{device}_{q}_p_max"] = 0.5
        if kind in ("tb3", "nc2", "tb3_nocff", "nc2open"):
            m.update(irec=1e-11, irec_last=5e-12, irec_mean=8e-12, isup_1u=-4e-7, isup_2u=-1e-7,
                     isup_4u=-2e-8)
        else:
            m.update(gcl_6u=0.3, ids_6u=4e-8)
    elif kind in ("tb4", "tb4_stretch"):
        for name in m:
            if name.endswith("_min"):
                m[name] = -3.3
        m.update({name: 3.3 for name in m if name.endswith("_max")})
        m.update(iramp=3e-7, iramp_post=4e-11, ileak=2e-10, ileak_last=2e-10, ileak_mean=2e-10,
                 vrail_end=3.63, ntri_end=3.63)
        m.update({name: -3.3 for name in m if re.match(r"(clamp_vgd|pdrv_vgd)_[rh]_min", name)})
    else:
        for name in m:
            if name.endswith("_max"):
                m[name] = 3.3
            elif name.endswith("_min"):
                m[name] = -3.3
        m.update(isup=1.15e-10, isup_90u=1.15e-10, isup_0u=1.15e-10, vgcl=3e-8, vntri=3.3, vrail=3.3,
                 w_ndrv=2.28e-3, w_clamp=1.84, w_pdrv=7.1e-2, w_rppd=9.9e-6, clamp_vgs=3e-8,
                 clamp_vgd=-3.3, clamp_vds=3.3, pdrv_vgs=0.0, pdrv_vgd=3.3, pdrv_vds=-3.3,
                 ndrv_vgs=3.3, ndrv_vgd=3.3, ndrv_vds=3e-8)
    m.update(overrides)
    return m


def passing_checks(kind):
    return all(c["pass"] for c in cb.evaluate(kind, synthetic(kind))["checks"])


def failing(kind, m):
    return sorted(c["check"] for c in cb.evaluate(kind, m)["checks"] if not c["pass"])


class TestDut(unittest.TestCase):
    def test_dut_dict_is_the_design_file_sizing(self):
        text = (SIM.parent / "design" / cb.DUT_FILE).read_text()
        header = text.splitlines()
        start = next(i for i, line in enumerate(header) if line.startswith("+ params:"))
        params = [header[start].split(":", 1)[1]]
        for line in header[start + 1:]:
            if not line.startswith("+"):
                break
            params.append(line[1:])
        drawn = dict(pair.split("=") for pair in " ".join(params).split())
        self.assertEqual({k: drawn[k] for k in cb.DUT}, cb.DUT)
        self.assertEqual(drawn["open_pulldown"], "0")

    def test_discharge_device_meets_sup4(self):
        self.assertGreaterEqual(float(cb.DUT["wc"][:-1]), 1000.0)
        text = (SIM.parent / "design" / cb.DUT_FILE).read_text()
        self.assertRegex(text, r"XClamp VDDIO GCL VSSIO VSSIO sg13_hv_nmos w=\{wc\} l=0\.6u")


class TestPlan(unittest.TestCase):
    def test_counts(self):
        groups = cb.plan()
        self.assertEqual({k: len(v) for k, v in groups.items()},
                         {"tb1": 140, "tb3": 28, "tb4": 54, "esd9": 3, "mc": 7218})
        ids = [u.id for units in groups.values() for u in units]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(re.fullmatch(r"[A-Za-z0-9_]+", uid) for uid in ids))

    def test_tb1_is_the_full_135_with_named_controls(self):
        units = cb.plan({"tb1"})["tb1"]
        points = [u.point for u in units if u.kind == "tb1"]
        self.assertEqual(len(points), 135)
        self.assertEqual(len({(p["proc"], p["temp_c"], p["res"], p["cap"]) for p in points}), 135)
        self.assertEqual({(u.point["proc"], u.point["temp_c"]) for u in units if u.kind == "nc3"},
                         {("tt", 25), ("ff", -40), ("ss", 125)})

    def test_mc_seeds_are_base_plus_draw(self):
        units = cb.plan({"mc"})["mc"]
        for res in cb.RESISTORS:
            for tag in ("mm", "plain"):
                seeds = sorted(u.point["seed"] for u in units if u.kind == f"mc_{tag}" and u.point["res"] == res)
                self.assertEqual(seeds, [cb.SEED_BASE + i for i in range(cb.N_DRAWS)])
        replays = [u for u in units if u.kind.startswith("mcr_")]
        self.assertEqual(len(replays), 2 * len(cb.RESISTORS) * len(cb.REPLAY_DRAWS))
        self.assertTrue(all(u.point["seed"] - cb.SEED_BASE in cb.REPLAY_DRAWS for u in replays))

    def test_only_selects_groups(self):
        self.assertEqual(list(cb.plan({"esd9"})), ["esd9"])


class TestDecks(unittest.TestCase):
    def setUp(self):
        self.units = {u.id: u for g in cb.plan().values() for u in g}

    def assert_common(self, deck):
        for osdi in cb.PDK_JSON["osdi"]:
            self.assertIn(f"pre_osdi '$PDK_ROOT/{cb.PDK_VARIANT}/{osdi}'", deck)
        self.assertIn("set num_threads=1", deck)
        self.assertIn("set numdgt=10", deck)
        self.assertIn(".include io_clamp_vddio.spice", deck)
        self.assertNotRegex(deck, r"/home/|/tmp/|/usr/")
        self.assertTrue(deck.rstrip().endswith(".endc\n.end"))
        self.assertEqual(deck.count(".control"), 1)

    def test_every_deck_honours_the_convention(self):
        for unit in self.units.values():
            self.assert_common(unit.deck)

    def test_tb1_fixture(self):
        deck = self.units["tb1_ss_125C_wcs_wcs"].deck
        self.assertIn(".temp 125", deck)
        self.assertIn("mos_ss", deck)
        self.assertIn("res_wcs", deck)
        self.assertIn("cap_wcs", deck)
        self.assertIn("Iesd VSSIO VDDIO pwl(0 0 10n 1.3 110n 0)", deck)
        self.assertIn("Vssio VSSIO 0 0", deck)
        self.assertIn("tran 1n 1u 0 50p", deck)
        self.assertIn(".save all @n.xdut.xclamp.nsg13_hv_nmos[ids] @n.xdut.xclamp.nsg13_hv_nmos[idedge]",
                      deck)
        self.assertIn("let ids = @n.xdut.xclamp.nsg13_hv_nmos[ids] + @n.xdut.xclamp.nsg13_hv_nmos[idedge]",
                      deck)
        self.assertIn("meas tran m_qch FIND qch AT=110n", deck)
        self.assertIn("FROM=0 TO=110n", deck)
        self.assertIn("FROM=110n TO=1u", deck)
        self.assertNotIn("Vsense", deck)
        self.assertNotRegex(deck, r"Vddio|Vrail VDDIO")

    def test_tb3_fixture(self):
        deck = self.units["tb3_tt_25C_typ_typ"].deck
        self.assertIn("Vsup VSUP 0 3.3", deck)
        self.assertIn("Rsup VSUP VSENSE 50", deck)
        self.assertIn("let isup = i(vsense)", deck)
        self.assertIn("meas tran m_irec MAX iabs FROM=5u TO=6u", deck)
        self.assertIn("tran 2n 10u 0 100p", deck)

    def test_tb4_fixture(self):
        deck = self.units["tb4_ff_m40C_bcs_typ_100u"].deck
        self.assertIn(".temp -40", deck)
        self.assertIn("Vrail VDDIO 0 pwl(0 0 100u 3.63 130u 3.63)", deck)
        self.assertIn("tran 50n 130u 0 1n", deck)
        self.assertIn("meas tran m_iramp MAX ich FROM=0 TO=100u", deck)
        self.assertIn("meas tran m_ileak MAX iabs FROM=120u TO=130u", deck)
        stretch = self.units["tb4_ff_m40C_bcs_typ_10u"].deck
        self.assertIn("pwl(0 0 10u 3.63 130u 3.63)", stretch)

    def test_controls_are_the_specified_faults(self):
        self.assertIn("wc=400u", self.units["nc3_ss_125C_typ_typ"].deck)
        self.assertIn("wc=4000u", self.units["tb1_ss_125C_typ_typ"].deck)
        self.assertIn("rt_l=4800u", self.units["nc2_tt_25C_typ_typ"].deck)
        self.assertIn("rt_l=48u", self.units["tb3_tt_25C_typ_typ"].deck)
        self.assertIn("cff=4u", self.units["tb3_nocff_tt_25C_typ_typ"].deck)
        self.assertIn("open_pulldown=1", self.units["nc2open_tt_25C_typ_typ"].deck)

    def test_mc_seeding(self):
        mm = self.units["mc_mm_bcs_s0005"].deck
        self.assertIn("mos_tt_mismatch", mm)
        self.assertIn("res_bcs_mismatch", mm)
        self.assertIn("cap_typ\n", mm)
        self.assertIn("setseed 20261229\nreset\n", mm)
        self.assertEqual(mm.count("setseed 20261229"), 2)
        plain = self.units["mc_plain_bcs_s0005"].deck
        self.assertNotIn("_mismatch", plain)
        self.assertIn("setseed 20261229\nreset\n", plain)
        replay = self.units["mcr_mm_bcs_s0007"].deck
        self.assertEqual(replay, self.units["mc_mm_bcs_s0007"].deck)
        self.assertNotEqual(self.units["mcr_plain_bcs_s0007"].deck, replay)
        self.assertNotEqual(self.units["mc_mm_typ_s0000"].deck, self.units["mc_mm_typ_s0001"].deck)

    def test_witness_biases(self):
        deck = self.units["esd9_tt_25C_wcs"].deck
        self.assertIn("Vwnd wnd 0 3.30", deck)
        self.assertIn("Vwng wng 0 3.30", deck)
        self.assertIn("XWn wnd wng 0 0 sg13_hv_nmos w=5u l=0.6u ng=1 m=1", deck)
        self.assertIn("XWp 0 wpg wps wps sg13_hv_pmos w=400u l=0.5u ng=8 m=1", deck)
        self.assertIn("Vwra wra 0 1.0", deck)
        self.assertIn("XWr wra 0 0 rppd w=1u l=48u b=7 m=1", deck)

    def test_request_entries(self):
        unit = self.units["tb1_tt_25C_typ_typ"]
        request = cb.request_for([unit])
        self.assertEqual(request["backend"], "batch")
        self.assertEqual(request["models"], {"pdk": "ihp-sg13g2"})
        entry = request["decks"][0]
        self.assertEqual(entry["id"], unit.id)
        self.assertEqual(entry["inputs"], ["io_clamp_vddio.spice"])
        self.assertEqual(entry["outputs"], ["out/trace.csv"])
        self.assertNotIn("outputs", cb.request_for([self.units["mc_mm_typ_s0000"]])["decks"][0])


class TestParser(unittest.TestCase):
    def test_meAS_and_print_lines_last_wins(self):
        text = ("m_qch                 =  7.14950e-08\n"
                "m_vrail_max = 2.77716e+00 at= 1.00000e-08\n"
                "m_isup              =  1.15334e-10\n"
                "m_isup = 1.1533410000e-10\n"
                "Reference value :  6.49260e-06 m_not = 1\n")
        m = cb.parse_measurements(text)
        self.assertEqual(m, {"qch": 7.1495e-08, "vrail_max": 2.77716, "isup": 1.153341e-10})
        self.assertEqual(cb._ERROR_RE.findall("x = 1\nError: no such vector q.\n"), ["Error"])
        self.assertEqual(cb._ERROR_RE.findall("m_q = 1\n"), [])

    def test_digest_is_the_shared_sample_summary(self):
        d = cb.digest([1.0, 2.0, 3.0])
        self.assertEqual(list(d), ["n", "mean", "sigma", "min", "max"])
        self.assertEqual((d["n"], d["mean"], d["sigma"], d["min"], d["max"]), (3, 2.0, 1.0, 1.0, 3.0))
        self.assertEqual(cb.digest([2.0])["sigma"], 0.0)
        self.assertIsNone(cb.digest([]))
        self.assertIs(cb.digest, measurements.digest)


class TestChecks(unittest.TestCase):
    def test_synthetic_pass_everywhere(self):
        for kind in ("tb1", "nc3", "tb3", "nc2", "tb3_nocff", "tb4", "esd9"):
            self.assertTrue(passing_checks(kind), kind)
        self.assertTrue(passing_checks("nc2open"))
        self.assertTrue(passing_checks("tb4_stretch"))

    def test_tb1_each_fault_fails_its_own_check(self):
        self.assertEqual(failing("tb1", synthetic("tb1", qch=35e-9)), ["path charge 0-110 ns (discharge NMOS channel)"])
        self.assertEqual(failing("tb1", synthetic("tb1", vrail_max=4.1)), ["ESD.5 rail peak 0-110 ns"])
        self.assertEqual(failing("tb1", synthetic("tb1", clamp_vgs_w_max=4.1)), ["ESD.6 clamp |VGS| w"])
        self.assertEqual(failing("tb1", synthetic("tb1", pdrv_vgd_w_min=-4.1)), ["ESD.6 pdrv |VGD| w"])
        self.assertEqual(failing("tb1", synthetic("tb1", ndrv_vgs_p_max=3.4)), ["ESD.6 ndrv |VGS| p"])
        self.assertEqual(failing("tb1", synthetic("tb1", clamp_vds_w_max=5.4)), ["ESD.7 clamp |VDS|"])

    def test_peak_takes_the_larger_magnitude(self):
        self.assertEqual(cb.peak({"a_max": 1.0, "a_min": -2.5}, "a"), 2.5)
        self.assertEqual(cb.peak({"a_max": 3.0, "a_min": 0.5}, "a"), 3.0)

    def test_windows_separate_the_pulse_allowance(self):
        m = synthetic("tb3", ndrv_vgs_p_max=3.31)
        self.assertEqual(failing("tb3", m), ["ESD.6 ndrv |VGS| p"])
        self.assertEqual(failing("tb3", synthetic("tb3", ndrv_vgs_w_max=3.9)), [])

    def test_tb3_recovery_and_charge(self):
        self.assertEqual(failing("tb3", synthetic("tb3", irec=2e-7)), ["recovery leakage, largest |supply current| 5-6 us"])
        self.assertEqual(failing("tb3", synthetic("tb3", qch=30e-9)),
                         ["path charge 0-110 ns (discharge NMOS channel)"])
        self.assertEqual(failing("nc3", synthetic("nc3", vrail_max=10.0)), ["NC.3 ESD.5 rail peak 0-110 ns"])

    def test_tb4_each_fault_fails_its_own_check(self):
        self.assertEqual(failing("tb4", synthetic("tb4", iramp=2e-4)),
                         [cb.TB4_CHANNEL_CHECK])
        self.assertEqual(failing("tb4", synthetic("tb4", ileak=2e-7)),
                         ["late |supply current| 120-130 us"])

    def test_esd9_at_the_high_rail_names_the_rail_equal_differentials(self):
        m = synthetic("esd9", clamp_vgd=-3.63, pdrv_vgd=3.63, ndrv_vgs=3.63)
        self.assertEqual(failing("esd9", m), ["ESD.6 clamp |VGD| standby", "ESD.6 ndrv |VGS| standby",
                                              "ESD.6 pdrv |VGD| standby"])

    def test_tb4_at_the_high_rail_names_the_rail_equal_differentials(self):
        m = synthetic("tb4", clamp_vgd_h_min=-3.63, pdrv_vgd_h_max=3.63, ndrv_vgs_h_max=3.63)
        self.assertEqual(failing("tb4", m), ["ESD.6 clamp |VGD| h", "ESD.6 ndrv |VGS| h",
                                            "ESD.6 pdrv |VGD| h"])

    def test_required_measurements_cover_the_checks(self):
        for kind in ("tb1", "nc3", "tb3", "nc2", "tb3_nocff", "tb4", "tb4_stretch",
                     "esd9", "mc_mm", "nc2open", "tb1long", "nc2_unpowered"):
            m = synthetic(kind)
            cb.evaluate(kind, m)
            self.assertTrue(all(name in m for name in cb.required_measurements(kind)))


def draw(kind, res, seed, isup=1.15e-10, w=2.28e-3, **rest):
    values = {"standby_current_a": isup, "w_ndrv_a": w, "w_clamp_a": 1.84 + w * 1e-3,
              "w_pdrv_a": 7.1e-2 * (1 + 1e-3 * (seed % 7 - 3)), "w_rppd_a": 9.9e-6 * (1 + 1e-4 * (seed % 5 - 2))}
    values.update(rest)
    measurements = {name: values[name] for name in ("standby_current_a", "w_ndrv_a", "w_clamp_a",
                                                       "w_pdrv_a", "w_rppd_a")}
    return {"id": f"{kind}_{res}_{seed}", "kind": kind, "status": "pass", "pass": True, "values": values,
            "measurements": measurements, "point": {"res": res, "seed": seed}}


def monte_carlo_results(mutate=None):
    results = []
    for res in cb.RESISTORS:
        for i in range(cb.N_DRAWS):
            seed = cb.SEED_BASE + i
            w = 2.28e-3 * (1 + 1e-3 * ((i * 7919) % 101 - 50))
            results.append(draw("mc_mm", res, seed, w=w))
            results.append(draw("mc_plain", res, seed, w_pdrv_a=7.1e-2, w_rppd_a=9.9e-6))
        for i in cb.REPLAY_DRAWS:
            seed = cb.SEED_BASE + i
            results.append(draw("mcr_mm", res, seed, w=2.28e-3 * (1 + 1e-3 * ((i * 7919) % 101 - 50))))
            results.append(draw("mcr_plain", res, seed, w_pdrv_a=7.1e-2, w_rppd_a=9.9e-6))
    if mutate:
        mutate(results)
    return results


class TestMonteCarloControl(unittest.TestCase):
    def test_valid_campaign_passes(self):
        blocks = cb.monte_carlo(monte_carlo_results())
        self.assertEqual(set(blocks), set(cb.RESISTORS))
        self.assertTrue(all(b["pass"] for b in blocks.values()))
        self.assertEqual(blocks["typ"]["mm"]["n_pass"], cb.N_DRAWS)
        self.assertTrue(blocks["typ"]["control"]["plain_all_seeds_identical"])

    def test_absent_replays_or_plain_draws_do_not_pass(self):
        full = monte_carlo_results()
        for drop in ("mcr_mm", "mcr_plain"):
            blocks = cb.monte_carlo([r for r in full if r["kind"] != drop])
            self.assertFalse(blocks["typ"]["pass"], drop)
        first = next(r for r in full if r["kind"] == "mc_plain")
        blocks = cb.monte_carlo([r for r in full if r is not first])
        self.assertFalse(blocks[first["point"]["res"]]["pass"])

    def test_a_replay_that_differs_invalidates(self):
        def mutate(results):
            next(r for r in results if r["kind"] == "mcr_mm" and r["point"]["res"] == "typ")["measurements"]["w_ndrv_a"] *= 1.01
        blocks = cb.monte_carlo(monte_carlo_results(mutate))
        self.assertFalse(blocks["typ"]["pass"])
        self.assertFalse(blocks["typ"]["control"]["replays_identical"])
        self.assertTrue(blocks["bcs"]["pass"])

    def test_matching_measurements_from_a_rejected_original_or_replay_do_not_count(self):
        for kind in ("mc_mm", "mcr_mm", "mc_plain", "mcr_plain"):
            with self.subTest(kind=kind):
                results = monte_carlo_results()
                seed = cb.SEED_BASE + cb.REPLAY_DRAWS[0]
                rejected = next(r for r in results if r["kind"] == kind and
                                r["point"] == {"res": "typ", "seed": seed})
                rejected.update(diagnostics=["deck_sha256_mismatch"], **{"pass": False})
                del rejected["values"]
                block = cb.monte_carlo(results)["typ"]
                tag = kind.split("_")[1]
                replay = next(r for r in block[tag]["replay"] if r["seed"] == seed)
                self.assertFalse(replay["identical"])
                self.assertFalse(block["control"]["pass"])
                self.assertFalse(block["pass"])

    def test_each_witness_needs_a_pair_among_matched_replays(self):
        results = monte_carlo_results()
        seeds = [cb.SEED_BASE + i for i in cb.REPLAY_DRAWS]
        for r in results:
            if r["kind"] in ("mc_mm", "mcr_mm") and r["point"]["seed"] in seeds:
                i = seeds.index(r["point"]["seed"])
                for witness, sequence in (("w_rppd_a", (1, 1, 2)), ("w_ndrv_a", (2, 1, 1))):
                    r["values"][witness] = r["measurements"][witness] = sequence[i]
        block = cb.monte_carlo(results)["typ"]
        self.assertTrue(block["pass"])
        self.assertEqual(block["control"]["selected_witness_seeds"]["w_rppd"], [seeds[0], seeds[2]])
        self.assertEqual(block["control"]["selected_witness_seeds"]["w_ndrv"], seeds[:2])
        for r in results:
            if r["kind"] in ("mc_mm", "mcr_mm") and r["point"]["seed"] == seeds[2]:
                r["values"]["w_rppd_a"] = r["measurements"]["w_rppd_a"] = 1
        block = cb.monte_carlo(results)["typ"]
        self.assertTrue(block["control"]["mm_all_witnesses_vary"])
        self.assertTrue(block["control"]["replays_identical"])
        self.assertEqual(block["control"]["selected_witness_seeds"]["w_rppd"], [])
        self.assertFalse(block["pass"])

    def test_repeated_seed_cannot_replace_a_planned_draw_or_replay(self):
        for kind in ("mc_mm", "mcr_mm", "mc_plain", "mcr_plain"):
            with self.subTest(kind=kind):
                results = monte_carlo_results()
                first, second = [r for r in results if r["kind"] == kind and r["point"]["res"] == "typ"][:2]
                second.update(first)
                self.assertFalse(cb.monte_carlo(results)["typ"]["pass"])

    def test_a_constant_witness_invalidates(self):
        def mutate(results):
            for r in results:
                if r["kind"] == "mc_mm" and r["point"]["res"] == "bcs":
                    r["measurements"]["w_rppd_a"] = r["values"]["w_rppd_a"] = 9.9e-6
        blocks = cb.monte_carlo(monte_carlo_results(mutate))
        self.assertFalse(blocks["bcs"]["control"]["mm_all_witnesses_vary"])
        self.assertFalse(blocks["bcs"]["pass"])

    def test_a_plain_control_that_moves_invalidates(self):
        def mutate(results):
            next(r for r in results if r["kind"] == "mc_plain" and r["point"]["res"] == "wcs")["measurements"]["standby_current_a"] = 2e-10
        blocks = cb.monte_carlo(monte_carlo_results(mutate))
        self.assertFalse(blocks["wcs"]["control"]["plain_all_seeds_identical"])
        self.assertFalse(blocks["wcs"]["pass"])

    def test_one_failing_draw_fails_the_point(self):
        def mutate(results):
            r = next(r for r in results if r["kind"] == "mc_mm" and r["point"]["res"] == "typ")
            r["pass"] = False
        blocks = cb.monte_carlo(monte_carlo_results(mutate))
        self.assertEqual(blocks["typ"]["mm"]["n_pass"], cb.N_DRAWS - 1)
        self.assertEqual(blocks["typ"]["mm"]["standby_current_a"]["n"], cb.N_DRAWS)
        self.assertFalse(blocks["typ"]["pass"])


class TestTrace(unittest.TestCase):
    def test_read_trace_takes_one_time_value_pair_per_vector(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.csv"
            path.write_text(" 0.0e+00  1.0e+00  0.0e+00  2.0e+00 \n"
                            " 1.0e-09  3.0e+00  1.0e-09  4.0e+00 \n")
            times, columns = cb.read_trace(path)
            self.assertEqual(times, [0.0, 1e-9])
            self.assertEqual(columns, [[1.0, 3.0], [2.0, 4.0]])
            path.write_text("")
            with self.assertRaises(ValueError):
                cb.read_trace(path)

    def test_cross_check_of_a_triangle_pulse(self):
        times = [i * 0.25e-9 for i in range(4001)]
        current = [cb.PULSE.value_at(t) for t in times]
        rail = [c / 0.5 for c in current]
        rows = [" ".join(f"{t:.10e}  {v:.10e}" for v in (r, g, n, c))
                for t, r, g, n, c in zip(times, rail, rail, [0.0] * len(times), current)]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.csv"
            path.write_text("\n".join(rows) + "\n")
            out = cb.cross_check("tb1", path)
            self.assertAlmostEqual(out["path_charge_c"] / 71.5e-9, 1.0, places=3)
            self.assertAlmostEqual(out["rail_peak_v"], 2.6, places=2)
            self.assertNotIn("recovery_leakage_a", out)
            with self.assertRaises((ValueError, IndexError)):
                cb.cross_check("tb3", path)        # a tb1 trace has no supply current column


class TestEnvironment(unittest.TestCase):
    def test_every_job_is_listed_in_either_report_shape(self):
        plain = {"environment": {"engine_version": "47", "max_workers": 16, "remote": {
            "job_id": "klt-sim-000000000001", "state": "done", "instance_type": "m6i.4xlarge",
            "runner_klt_version": "k", "pdk_stamp_comparison": "match",
            "worker_environment": {"pdk": {"stamp": "s"}}}}}
        split = {"environment": {"klt_version": "k", "remote": {"split": True, "shards": [
            {"index": 0, "job_id": "klt-sim-000000000002", "state": "done",
             "remote": {"instance_type": "c7i.4xlarge", "runner_klt_version": "k",
                        "worker_environment": {"pdk": {"stamp": "s2"}}},
             "pdk_stamp_comparison": "match"},
            {"index": 1, "job_id": "klt-sim-000000000002", "state": "done", "remote": None},
        ]}}}
        env = cb.environment([plain, split])
        self.assertEqual([j["job_id"] for j in env["jobs"]],
                         ["klt-sim-000000000001", "klt-sim-000000000002"])
        self.assertEqual((env["jobs"][1]["instance_type"], env["jobs"][1]["state"]),
                         ("c7i.4xlarge", "done"))
        self.assertIsNone(env["engine_version"])
        self.assertIsNone(env["worker_pdk"])
        self.assertEqual([w["job_id"] for w in env["workers"]],
                         ["klt-sim-000000000001", "klt-sim-000000000002", "klt-sim-000000000002"])
        self.assertEqual([w["worker_pdk"] for w in env["workers"]],
                         [{"stamp": "s"}, {"stamp": "s2"}, None])

    def test_a_unit_run_from_another_deck_is_not_evidence(self):
        """The worker digests the deck it ran; the collector compares it with the manifest."""
        with tempfile.TemporaryDirectory() as tmp:
            gen, out, report_path = Path(tmp) / "gen", Path(tmp) / "out", Path(tmp) / "report.json"
            manifest = cb.generate(gen, {"esd9"})
            units = []
            for i, entry in enumerate(manifest["groups"]["esd9"]):
                (out / entry["id"]).mkdir(parents=True)
                text = "".join(f"m_{name} = {value}\n" for name, value in synthetic("esd9").items())
                (out / entry["id"] / "stdout.bin").write_text(text)
                units.append({"id": entry["id"], "status": "pass", "exit_code": 0, "timed_out": False,
                              "duration_s": 0.1, "deck_sha256": (entry["deck_sha256"], "0" * 64, None)[i]})
            report_path.write_text(json.dumps({"status": "pass", "units": units, "environment": {}}))
            results = cb.collect(gen, [(out, report_path)])["results"]
            other = next(r for r in results if r["id"] == manifest["groups"]["esd9"][1]["id"])
            self.assertEqual(other["status"], "pass")
            self.assertIn("deck_sha256_mismatch", other["diagnostics"])
            self.assertFalse(other["pass"])
            self.assertNotIn("checks", other)
            self.assertTrue(results[0]["pass"])
            self.assertFalse(results[2]["pass"])
            self.assertEqual(results[2]["diagnostics"], ["deck_sha256_missing"])
            self.assertEqual(clamp_record.group_summary(results, ("esd9",))["incomplete"],
                             [other["id"], results[2]["id"]])


class TestRecordCollection(unittest.TestCase):
    def test_rejected_first_ramp_is_named_and_excluded_from_tables(self):
        with tempfile.TemporaryDirectory() as tmp:
            gen, out, record = (Path(tmp) / d for d in ("gen", "out", "record"))
            manifest = cb.generate(gen, {"tb4"})
            nominal = [u for u in manifest["groups"]["tb4"] if u["kind"] == "tb4"]
            log = "".join(f"m_{k} = {v}\n" for k, v in synthetic("tb4").items())
            report = []
            for i, u in enumerate(nominal):
                folder = out / u["id"]
                (folder / "out").mkdir(parents=True)
                (folder / "stdout.bin").write_text(log)
                (folder / "out" / "trace.csv").write_text("".join(
                    " ".join([f"{t} 0"] * 5) + "\n" for t in (0, 100e-6, 120e-6, 130e-6)))
                report.append({"id": u["id"], "status": "pass",
                               "deck_sha256": u["deck_sha256"] if i else "0" * 64})
            report_path = out / "report.json"
            report_path.write_text(json.dumps({"units": report}))
            with contextlib.redirect_stdout(io.StringIO()):
                cb.main(["bench", "collect", str(gen), str(record), f"{out}={report_path}"])
                cb.main(["bench", "record", str(record)])
            missing = json.loads((record / "missing.json").read_text())
            self.assertEqual([(r["id"], r["diagnostics"]) for r in missing["tb4"]["unusable"]],
                             [(nominal[0]["id"], ["deck_sha256_mismatch"])])
            text = (record / "record.md").read_text()
            self.assertIn("INCOMPLETE", text)
            self.assertIn(f"1 differ (`{nominal[0]['id']}`)", text)
            self.assertIn("26 of 26 evaluated healthy units meet every check (27 received)", text)
            self.assertIn("| 26 / 26 |", text)
            self.assertNotIn("| 26 / 27 |", text)

    def test_archives_measured_mc_deck_and_worker_stdout_per_corner(self):
        with tempfile.TemporaryDirectory() as tmp:
            gen, out, record = (Path(tmp) / d for d in ("gen", "out", "record"))
            gen.mkdir()
            units = []
            report = []
            for res in cb.RESISTORS:
                for i in (4, 3, 2):
                    uid = f"mc_mm_{res}_s{i:04}"
                    deck = cb.deck_standby("tt", 25, res, True, cb.SEED_BASE + i)
                    (gen / f"{uid}.spice").write_text(deck)
                    folder = out / uid
                    folder.mkdir(parents=True)
                    log = f"worker preamble for {uid}\n" + "".join(
                        f"m_{k} = {v}\n" for k, v in synthetic("mc_mm").items())
                    (folder / "stdout.bin").write_text(log)
                    point = dict(proc="tt", temp_c=25, res=res, cap="typ", mode="mm", draw=i, seed=cb.SEED_BASE+i)
                    units.append(dict(id=uid, point=point, kind="mc_mm", deck_sha256=cb.sha256_text(deck)))
                    report.append(dict(id=uid, status="pass", deck_sha256="wrong" if i == 2 else cb.sha256_text(deck)))
            (gen / "manifest.json").write_text(json.dumps({"groups": {"mc": units}}))
            report_path = out / "report.json"
            report_path.write_text(json.dumps({"units": report}))
            collected = cb.collect(gen, [(out, report_path)])
            cb.archive_evidence(cb.fresh_artifacts(gen, record, collected))
            self.assertEqual(len(list((record / "logs").iterdir())), 3)
            for res in cb.RESISTORS:
                uid = f"mc_mm_{res}_s0003"
                self.assertEqual((record / "decks" / f"{uid}.spice").read_bytes(), (gen / f"{uid}.spice").read_bytes())
                self.assertEqual((record / "logs" / f"{uid}.stdout.txt").read_bytes(),
                                 (out / uid / "stdout.bin").read_bytes())


class TestAttach(unittest.TestCase):
    job = "klt-sim-123456789abc"
    success = f"=== timestamp submit mc\nsubmitted: {job}  units: 7218\n"
    refusal = "=== later submit mc\nupload klt-sim-ffffffffffff\nlaunch refused [batch_no_capacity]\n"
    extra_field = success.rstrip() + " trailing\n"
    other_group = success.replace("submit mc", "submit tb4")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        klt = root / "klt"
        klt.write_text("""#!/bin/bash
set -eu
echo "$@" >> "$CLAMP_SCRATCH/invocations"
echo 'worker collection diagnostics'
while [[ "$1" != "--report-out" ]]; do shift; done
if [[ "$WRITE_REPORT" == 1 ]]; then
  echo '{"units":[]}' | gzip -c > "$2"
fi
exit "$KLT_EXIT"
""")
        klt.chmod(0o755)
        self.logs = root / "record" / "klt"
        self.logs.mkdir(parents=True)
        self.invocations = root / "invocations"
        self.env = dict(os.environ, CLAMP_SCRATCH=tmp.name, CLAMP_RECORD=str(self.logs.parent),
                        PATH=f"{root}:{os.environ['PATH']}", KLT_EXIT="0", WRITE_REPORT="1")

    def attach(self, history, *args, **env):
        (self.logs / "mc.submit.txt").write_text(history)
        self.invocations.unlink(missing_ok=True)
        cmd = [str(SIM / "clamp-vddio" / "run.sh"), "attach", "mc", *args]
        return subprocess.run(cmd, env=dict(self.env, **env), capture_output=True, text=True)

    def test_default_requires_one_whole_receipt_in_final_attempt(self):
        duplicate = self.success + f"submitted: {self.job}  units: 7218\n"
        for history in (self.refusal, self.success + self.refusal, self.extra_field, duplicate,
                        self.success + self.other_group):
            with self.subTest(history=history):
                proc = self.attach(history)
                self.assertIn("No successful submission receipt", proc.stderr)
                self.assertNotEqual(proc.returncode, 0)
                self.assertFalse(self.invocations.exists())

    def test_named_job_requires_one_whole_receipt_across_group_attempts(self):
        other_job = self.success.replace(self.job, "klt-sim-000000000001")
        for history in (self.extra_field, self.other_group, other_job, self.success + self.success):
            with self.subTest(history=history):
                proc = self.attach(history, self.job)
                self.assertNotEqual(proc.returncode, 0)
                self.assertFalse(self.invocations.exists())

        proc = self.attach(self.success + other_job + self.other_group + self.refusal, self.job)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn(f"--attach {self.job}", self.invocations.read_text())

    def test_collection_errors_survive_and_only_success_publishes_report(self):
        history = self.refusal + self.success
        proc = self.attach(history, KLT_EXIT="17")
        self.assertEqual(proc.returncode, 17)
        self.assertIn("worker collection diagnostics", (self.logs / "mc.attach.txt").read_text())
        self.assertIn(f"--attach {self.job}", self.invocations.read_text())
        self.assertFalse((self.logs / "mc.report.json.gz").exists())
        self.assertEqual(gzip.decompress((self.logs / "mc.attach-failed.json.gz").read_bytes()), b'{"units":[]}\n')
        proc = self.attach(history, WRITE_REPORT="0")
        self.assertNotEqual(proc.returncode, 0)
        self.assertFalse((self.logs / "mc.report.json.gz").exists())
        proc = self.attach(history)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(gzip.decompress((self.logs / "mc.report.json.gz").read_bytes()), b'{"units":[]}\n')


class TestGenerate(unittest.TestCase):
    def test_gen_writes_requests_and_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            manifest = cb.generate(out, {"esd9"})
            self.assertEqual(list(manifest["groups"]), ["esd9"])
            self.assertEqual(len(manifest["groups"]["esd9"]), 3)
            self.assertEqual((out / cb.DUT_FILE).read_bytes(), (SIM.parent / "design" / cb.DUT_FILE).read_bytes())
            nominal = (out / "esd9_tt_25C_typ.spice").read_text().splitlines()
            self.assertIn(f".include {cb.DUT_FILE}", nominal)
            instance = next(line for line in nominal if line.startswith("Xdut "))
            self.assertNotRegex(instance, r"\bct=")
            request = json.loads((out / "esd9.request.json").read_text())
            self.assertEqual(len(request["decks"]), 3)
            self.assertEqual(manifest["dut_sha256"], cb.sha256_file(SIM.parent / "design" / cb.DUT_FILE))
            for deck in request["decks"]:
                self.assertEqual(cb.sha256_text((out / deck["deck"]).read_text()),
                                 next(u["deck_sha256"] for u in manifest["groups"]["esd9"] if u["id"] == deck["id"]))

    def test_gen_states_the_wall_bound_where_the_serial_bound_passes_the_ceiling(self):
        plan = cb.plan()
        self.assertEqual(cb.batch_block(plan["esd9"]), {})
        for group in ("tb1", "tb3", "tb4"):
            serial = sum(u.timeout_s for u in plan[group]) + cb.STARTUP_S
            self.assertGreater(serial, cb.JOB_USABLE_S)
            self.assertEqual(cb.batch_block(plan[group]), {"job_timeout_s": cb.JOB_USABLE_S})
        self.assertEqual(cb.batch_block(plan["mc"]), {"job_timeout_s": cb.JOB_USABLE_S})
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            cb.generate(out, {"tb3", "esd9"})
            self.assertEqual(json.loads((out / "tb3.request.json").read_text())["batch"],
                             {"job_timeout_s": cb.JOB_USABLE_S})
            self.assertNotIn("batch", json.loads((out / "esd9.request.json").read_text()))


CONTROL_KINDS = ("nc3", "nc2", "nc2open", "nc2_unpowered", "tb3_nocff", "tb1long")


def full_results():
    """A passing result for every unit plan() emits."""
    by_kind, results = {}, []
    mc = monte_carlo_results()
    mc_by_key = {(r["kind"], r["point"]["res"], r["point"]["seed"]): r for r in mc}
    for units in cb.plan().values():
        for unit in units:
            if unit.kind.startswith("mc"):
                entry = dict(mc_by_key[unit.kind, unit.point["res"], unit.point["seed"]])
            else:
                if unit.kind not in by_kind:
                    by_kind[unit.kind] = cb.evaluate(unit.kind, synthetic(unit.kind))
                entry = dict(by_kind[unit.kind])
                entry["pass"] = all(c["pass"] for c in entry["checks"])
            entry.update(id=unit.id, kind=unit.kind, point=unit.point, status="pass",
                         missing=[], simulator_errors=[])
            results.append(entry)
    return results


class TestRecordCompleteness(unittest.TestCase):
    COMPLETE = "every planned point, trace and control came back"

    @classmethod
    def setUpClass(cls):
        cls.results = full_results()

    def render(self, results):
        payload = {"manifest": {"spec_sha256": "s", "git_head": "h", "dut_sha256": "d",
                                "seed_base": cb.SEED_BASE, "n_draws": cb.N_DRAWS},
                   "environment": {}, "results": results, "monte_carlo": cb.monte_carlo(results)}
        with tempfile.TemporaryDirectory() as tmp:
            record = Path(tmp)
            (record / "results.json").write_text(json.dumps(payload))
            with contextlib.redirect_stdout(io.StringIO()):
                clamp_record.write_record(record)
            return (record / "record.md").read_text()

    def test_a_full_set_is_complete(self):
        text = self.render(self.results)
        self.assertIn(self.COMPLETE, text)
        self.assertNotIn("INVALID", text)

    def test_the_complete_line_counts_every_planned_unit(self):
        text = self.render(self.results)
        planned = sum(len(units) for units in cb.plan().values())
        self.assertIn(f"all {planned} planned units", text)
        self.assertRegex(text, rf"TB\.1 135, TB\.3 9, TB\.4 27 plus 27 stretch, ESD\.9 3, Monte "
                                r"Carlo 3600 with its replays and plain controls 3618, and the TB\.1 and "
                                r"TB\.3 controls and variants 24")
        self.assertEqual(135 + 9 + 27 + 27 + 3 + 3600 + 3618 + 24, planned)

    def test_no_monte_carlo_unit_is_not_run_not_an_empty_digest(self):
        text = self.render([r for r in self.results if not r["kind"].startswith("mc")])
        self.assertIn("| ESD.9 mismatch Monte Carlo | 0 | 0 | not run |", text)
        self.assertNotIn("Witness digests", text)
        self.assertNotIn("MC.7's two planned seeds", text)

    def test_the_stretch_ramp_reports_the_full_measurement_window(self):
        text = self.render(self.results)
        self.assertLess(text.index("## TB.4 pwr_ramp"), text.index("### TB.4 stretch"))
        self.assertLess(text.index("### TB.4 stretch"), text.index("## ESD.9 standby"))
        self.assertIn("The same 27 of 27 points with the ramp compressed to 10 us.", text)
        self.assertNotIn("false-triggers", text)
        tripped = copy.deepcopy(self.results)
        for r in tripped:
            if r["kind"] == "tb4_stretch" and r["point"]["res"] == "wcs":
                r["checks"] = [dict(c) for c in r["checks"]]      # full_results() shares the list per kind
                check = next(c for c in r["checks"] if c["check"] == cb.TB4_CHANNEL_CHECK)
                check.update(value=3.1e-2, **{"pass": False})
        text = self.render(tripped)
        self.assertIn("0-100 us window includes the 10 us rise and 90 us at 3.63 V", text)
        self.assertRegex(text, r"exceeds 100 uA at 9 of 27 points\. The highest peak is 31 mA at `tb4_\w+_wcs_\w+_10u`")
        self.assertNotIn("during the ramp in", text)

    def test_absent_controls_are_incomplete_and_have_rows(self):
        kept = [r for r in self.results if r["kind"] not in CONTROL_KINDS]
        text = self.render(kept)
        self.assertNotIn(self.COMPLETE, text)
        self.assertIn("INCOMPLETE", text)
        for units in cb.plan().values():
            for unit in units:
                if unit.kind in ("nc3", "nc2", "nc2open", "nc2_unpowered"):
                    self.assertRegex(text, rf"`{unit.id}` .*no result \| - \| INVALID")

    def test_zero_pulse_results_distinguish_the_historical_nc2_measurement(self):
        text = self.render([r for r in self.results if r["kind"] in ("tb4", "tb4_stretch")])
        self.assertIn("0 of 9 planned faulted runs with a usable TB.3", text)
        self.assertIn("../20261224T154500Z/record.md", text)
        self.assertIn("37.28 pA at 5-6 us for `nc2_tt_25C_typ_typ`, below the 100 nA limit", text)
        self.assertNotIn("The benches show that", text)
        self.assertNotIn("The discharge NMOS carries", text)

    def test_rail_following_is_bounded_on_both_sides(self):
        points = [r for r in self.results if r["kind"] == "tb4"][:4]
        rows = []
        for r, peak in zip(points, (3.45, 3.60, 3.70, 4.80)):
            evaluated = cb.evaluate("tb4", synthetic("tb4", clamp_vgd_r_max=peak))
            rows.append(dict(r, **evaluated, **{"pass": False}))
        findings = self.render(rows).split("## Measured failures", 1)[1]
        follows = next(line for line in findings.splitlines() if "follows the rail" in line)
        self.assertIn("up to 3.6 V", follows)
        self.assertIn("1 of 4 runs", follows)
        self.assertRegex(findings, r"overshoot above the 3\.63 V rail.*4\.8 V \(1\.17 V above the rail\)")
        self.assertRegex(findings, r"\*\*TB\.4 ESD\.6 .*\*\*: 3\.45 V")

    def test_rejected_plain_replay_invalidates_the_rendered_point(self):
        rejected = next(r for r in self.results if r["kind"] == "mcr_plain")
        bad = dict(rejected, diagnostics=["deck_sha256_mismatch"], **{"pass": False})
        bad.pop("values")
        text = self.render([bad if r is rejected else r for r in self.results])
        self.assertIn("| res_typ | True | True | True | False | True | NOT met |", text)
        self.assertIn("| res_bcs | True | True | True | True | True | met |", text)
        self.assertRegex(text, r"\| NC\.5 \|.*INVALID")

    def test_one_absent_unit_of_any_kind_is_incomplete(self):
        for kind in sorted({r["kind"] for r in self.results}):
            with self.subTest(kind=kind):
                drop = next(r["id"] for r in self.results if r["kind"] == kind)
                text = self.render([r for r in self.results if r["id"] != drop])
                self.assertNotIn(self.COMPLETE, text)

    def test_a_control_without_its_check_is_incomplete_and_invalid(self):
        results = [dict(r) for r in self.results]
        control = next(r for r in results if r["kind"] == "nc3")
        del control["checks"], control["values"]
        control.update(missing=["vrail_max"], **{"pass": False})
        text = self.render(results)
        self.assertNotIn(self.COMPLETE, text)
        self.assertRegex(text, rf"`{control['id']}` .*no result \| - \| INVALID")

    def test_absent_monte_carlo_plain_control_and_replays_are_not_claimed(self):
        text = self.render([r for r in self.results if r["kind"] not in ("mc_plain", "mcr_plain", "mcr_mm")])
        self.assertNotIn(self.COMPLETE, text)
        self.assertRegex(text, r"\| NC\.5 \|.*INVALID")
        self.assertIn("no result (0 of 3 replays)", text)
        self.assertIn(f"no result (0 of {cb.N_DRAWS} draws)", text)
        self.assertNotIn("Every planned replay reproduced", text)
        self.assertNotRegex(text, r"\| res_typ \|.*\| met \|")

    NC2 = "NC.2, clamp hold-on, as the plan defines it"

    def test_nc2_is_reported_as_the_plan_defines_it_when_tb3_does_not_detect_it(self):
        text = self.render(self.results)
        self.assertIn(self.NC2, text)
        self.assertRegex(text, r"trigger resistor x 100; TB\.3, largest \|supply current\| 5-6 us; the "
                                r"recovery-leakage check must fail")
        self.assertRegex(text, r"detected, in 0 of the 9 faulted runs that came back with the check \(9 planned\)")
        self.assertIn("TB.3 measured 37.28 pA at 5-6 us for `nc2_tt_25C_typ_typ`, below the 100 nA limit", text)
        self.assertIn("Proposed correction: seed the hold-on as a release failure", text)
        self.assertNotIn("within 0.2 us", text)

    def test_nc2_reports_detection_when_the_check_fails(self):
        results = [dict(r) for r in self.results]
        for r in results:
            if r["kind"] == "nc2":
                r["checks"] = [dict(c) for c in r["checks"]]
                named = next(c for c in r["checks"] if c["check"] == clamp_record.HEALTHY_CHECK)
                named.update(value=5e-3, **{"pass": False})
                r["pass"] = False
        text = self.render(results)
        self.assertRegex(text, r"detected, in 9 of the 9 faulted runs that came back with the check \(9 planned\)")
        self.assertNotIn("Where it is not detected", text)
        self.assertIn("TB.3 did not detect the seeded timer fault there", text)


class TestRecordStatements(unittest.TestCase):
    def test_submit_summaries_count_only_what_the_log_holds(self):
        with tempfile.TemporaryDirectory() as tmp:
            klt = Path(tmp) / "klt"
            klt.mkdir()
            (klt / "tb1.submit.txt").write_text(
                "=== 2026-01-01T00:00:00Z submit tb1\nlaunch refused [batch_no_capacity]\n"
                "klt sim: batch backend failed: fleet instance cap reached\n")
            lines = clamp_record.submit_summaries(Path(tmp))
            self.assertIn("tb1: 1 submit attempt(s), 1 log line(s) reporting `batch_no_capacity`, no report", lines)
            self.assertIn("mc: no submit log", lines)
            self.assertIn("fleet instance cap reached", clamp_record.backend_error(Path(tmp), "tb1"))

    def test_every_over_limit_value_is_listed_with_its_conditions(self):
        results = [{"id": f"u{i}", "kind": "tb1", "point": {"proc": "tt", "temp_c": 25, "res": "typ", "cap": "typ"},
                    "checks": [cb.check("ESD.5 rail peak 0-110 ns", 5.0, 4.0)]} for i in range(9)]
        rows = clamp_record.over_limit_rows(results)
        self.assertEqual(len(rows), 9)
        self.assertIn("| `u8` | tb1 | tt | 25 | typ | typ |", rows[8])

    def test_the_job_bound_line_is_read_from_the_committed_requests(self):
        payload = {"manifest": {"spec_sha256": "s", "git_head": "h", "dut_sha256": "d",
                                "seed_base": cb.SEED_BASE, "n_draws": cb.N_DRAWS},
                   "environment": {}, "results": [], "monte_carlo": {}}
        with tempfile.TemporaryDirectory() as tmp:
            record = Path(tmp)
            (record / "klt").mkdir()
            (record / "results.json").write_text(json.dumps(payload))
            with contextlib.redirect_stdout(io.StringIO()):
                clamp_record.write_record(record)
            self.assertNotIn("**Job bound**", (record / "record.md").read_text())
            (record / "klt" / "tb1.request.json").write_text(json.dumps({"batch": {"job_timeout_s": 3480}}))
            (record / "klt" / "mc.request.json.gz").write_bytes(gzip.compress(
                json.dumps({"batch": {"job_timeout_s": 3480, "max_units_per_job": 1805}}).encode()))
            (record / "klt" / "esd9.request.json").write_text(json.dumps({"decks": []}))
            self.assertEqual(clamp_record.request_batch_blocks(record),
                             {"tb1": {"job_timeout_s": 3480}, "esd9": {},
                              "mc": {"job_timeout_s": 3480, "max_units_per_job": 1805}})
            with contextlib.redirect_stdout(io.StringIO()):
                clamp_record.write_record(record)
            text = (record / "record.md").read_text()
            self.assertIn("- **Job bound**, the `batch` block of each committed request: `tb1` "
                          "`job_timeout_s` 3480; `esd9` none; `mc` `job_timeout_s` 3480, "
                          "`max_units_per_job` 1805. A group whose serial bound", text)


class TestReuse(unittest.TestCase):
    """``collect --reuse``: the evaluated units of an earlier record, after a compatibility check."""

    ENV = {"engine_version": "47", "klt_version": "klt", "max_workers": 16, "remote": {
        "job_id": "klt-sim-000000000001", "state": "done", "instance_type": "m6i.4xlarge",
        "worker_environment": {"pdk": {"variant": "ihp-sg13g2", "stamp_sha256": "stamp",
                                       "stamp_text": "store:0.3.0", "install": {"sha256": "install"}}},
        "pdk_stamp_comparison": "match"}}

    def fleet(self, root, groups, env, ran=None, bad_digest=()):
        """A record as ``collect`` writes it from a synthetic fleet run.

        ``groups`` is what was planned, ``ran`` what came back with a report
        and a submit log; ``bad_digest`` holds the tb4 indexes whose worker
        digest is not the manifest's.
        """
        ran = set(groups) if ran is None else set(ran)
        gen, out, record, pairs = root / "gen", root / "out", root / "record", []
        manifest = cb.generate(gen, set(groups))
        record.mkdir(parents=True, exist_ok=True)
        (record / "manifest.json").write_bytes((gen / "manifest.json").read_bytes())   # as run.sh gen does
        for index, (group, entries) in enumerate(
                ((g, entries) for g, entries in manifest["groups"].items() if g in ran), 1):
            worker_env = copy.deepcopy(env)
            worker_env["remote"]["job_id"] = job = f"klt-sim-{index:012x}"
            units = []
            for i, u in enumerate(entries):
                folder = out / group / u["id"]
                (folder / "out").mkdir(parents=True)
                (folder / "stdout.bin").write_text("".join(f"m_{k} = {v}\n" for k, v in synthetic(u["kind"]).items()))
                if u["kind"] not in cb.NO_TRACE_KINDS:
                    (folder / "out" / "trace.csv").write_text("".join(
                        " ".join([f"{t} 0"] * 5) + "\n" for t in (0, 100e-6, 120e-6, 130e-6)))
                bad = group == "tb4" and i in bad_digest
                units.append({"id": u["id"], "status": "pass", "exit_code": 0,
                              "deck_sha256": "0" * 64 if bad else u["deck_sha256"]})
            (record / "klt").mkdir(parents=True, exist_ok=True)
            report = record / "klt" / f"{group}.report.json.gz"
            report.write_bytes(gzip.compress(json.dumps(
                {"status": "pass", "units": units, "environment": worker_env}).encode()))
            (record / "klt" / f"{group}.submit.txt").write_text(
                f"=== 2026-01-01T00:00:00Z submit {group}\nlaunch refused [batch_no_capacity]\n"
                f"submitted: {job}  units: {len(units)}\n")
            (record / "klt" / f"{group}.request.json.gz").write_bytes(
                gzip.compress((gen / f"{group}.request.json").read_bytes()))
            (record / "klt" / f"{group}.attach.txt").write_text("worker collection diagnostics\n")
            pairs.append(f"{out / group}={report}")
        with contextlib.redirect_stdout(io.StringIO()):
            cb.main(["bench", "collect", str(gen), str(record), *pairs])
            cb.main(["bench", "record", str(record)])
        (record / "traces").mkdir(exist_ok=True)
        seen = set()
        for group, entries in manifest["groups"].items():
            if group not in ran:
                continue
            for u in entries:                                 # one trace per kind
                if u["kind"] not in seen and u["kind"] not in cb.NO_TRACE_KINDS:
                    seen.add(u["kind"])
                    (record / "traces" / f"{u['id']}.csv.gz").write_bytes(gzip.compress(b"trace"))
        return gen, out, record, pairs

    def source(self, root, **kwargs):
        gen, out, record, _ = self.fleet(root, {"tb4", "esd9"}, self.ENV, **kwargs)
        before = {p.relative_to(record): p.read_bytes() for p in record.rglob("*") if p.is_file()}
        return gen, record, before

    def collect(self, gen, record, pairs, source, names="tb4"):
        with contextlib.redirect_stdout(io.StringIO()):
            cb.main(["bench", "collect", str(gen), str(record), *pairs, "--reuse", f"{source}={names}"])
            cb.main(["bench", "record", str(record)])
        return json.loads((record / "results.json").read_text())

    def test_reuse_takes_the_evaluated_units_and_carries_the_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, source, before = self.source(root / "source")
            gen, _, record, pairs = self.fleet(root / "new", {"tb4", "esd9"}, self.ENV, ran=("esd9",))
            payload = self.collect(gen, record, pairs, source)
            results = payload["results"]
            self.assertEqual(len(results), 57)
            self.assertTrue(all(r["source"] == "record" for r in results if r["kind"].startswith("tb4")))
            self.assertNotIn("source", next(r for r in results if r["kind"] == "esd9"))
            block = payload["sources"]["record"]
            self.assertEqual((block["units"], block["not_evaluated"]), (54, []))
            self.assertEqual([j["job_id"] for j in block["jobs"]], ["klt-sim-000000000001"])
            self.assertEqual(block["jobs"][0]["groups"], ["tb4"])
            self.assertEqual(block["environment_identical"], True)
            self.assertEqual(sorted(block["carried"]), ["tb4.attach.txt", "tb4.report.json.gz", "tb4.submit.txt"])
            for name, digest in block["carried"].items():
                self.assertEqual(cb.sha256_file(record / "klt" / name), digest)
                self.assertEqual(digest, cb.sha256_file(source / "klt" / name))
            self.assertEqual(block["traces"], ["tb4_tt_25C_typ_typ_100u.csv.gz", "tb4_tt_25C_typ_typ_10u.csv.gz"])
            self.assertEqual([j["groups"] for j in payload["environment"]["jobs"]], [["esd9"]])
            mc = cb.monte_carlo(results, cb.SEED_BASE)
            self.assertEqual(results[0]["checks"], json.loads((source / "results.json").read_text())["results"][0]["checks"])

    def test_the_monte_carlo_examples_of_a_reused_group_come_with_deck_and_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, gen, record = root / "source", root / "gen", root / "record"
            manifest = cb.generate(gen, {"mc"})
            (record / "klt").mkdir(parents=True)
            (source / "klt").mkdir(parents=True)
            uid = "mc_mm_typ_s0007"
            entry = next(u for u in manifest["groups"]["mc"] if u["id"] == uid)
            evaluated = dict(cb.evaluate("mc_mm", synthetic("mc_mm")), id=uid, kind="mc_mm", point=entry["point"],
                             status="pass", exit_code=0, timed_out=False, duration_s=0.4, diagnostics=[],
                             deck_sha256=entry["deck_sha256"], missing=[], simulator_errors=[], **{"pass": True},
                             measurements=synthetic("mc_mm"))
            source_manifest = json.loads((gen / "manifest.json").read_text())
            source_manifest["git_head"] = "older"
            (source / "manifest.json").write_text(json.dumps(source_manifest))
            (source / "results.json").write_text(json.dumps(
                {"results": [evaluated], "environment": self.ENV, "manifest": {}, "monte_carlo": {}}))
            count = len(manifest["groups"]["mc"])
            (source / "klt" / "mc.submit.txt").write_text(
                f"=== 2026-01-01T00:00:00Z submit mc\nsubmitted: klt-sim-000000000001  units: {count}\n")
            (source / "klt" / "mc.report.json.gz").write_bytes(gzip.compress(json.dumps(
                {"units": [{"id": uid, "status": "pass", "deck_sha256": entry["deck_sha256"]}],
                 "environment": self.ENV}).encode()))
            (source / "klt" / "mc.request.json.gz").write_bytes(gzip.compress((gen / "mc.request.json").read_bytes()))
            (source / "decks").mkdir()
            (source / "decks" / f"{uid}.spice").write_bytes((gen / f"{uid}.spice").read_bytes())
            (source / "logs").mkdir()
            (source / "logs" / f"{uid}.stdout.txt").write_text("worker log\n")
            results, block, files = cb.reuse(source, ["mc"], manifest, gen, record)
            cb.archive_evidence(files)
            self.assertEqual([r["id"] for r in results], [uid])
            self.assertEqual(block["examples"], [uid])
            self.assertEqual(len(block["not_evaluated"]), len(manifest["groups"]["mc"]) - 1)
            self.assertEqual((record / "decks" / f"{uid}.spice").read_bytes(), (gen / f"{uid}.spice").read_bytes())
            self.assertEqual((record / "logs" / f"{uid}.stdout.txt").read_text(), "worker log\n")
            (source / "decks" / f"{uid}.spice").write_text("another deck\n")
            with self.assertRaisesRegex(ValueError, "example deck mc_mm_typ_s0007 is not the deck that ran"):
                cb.reuse(source, ["mc"], manifest, gen, record)

    def test_the_source_is_untouched_and_the_copy_renders_from_its_own_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, source, before = self.source(root / "source")
            gen, _, record, pairs = self.fleet(root / "new", {"tb4", "esd9"}, self.ENV, ran=("esd9",))
            self.collect(gen, record, pairs, source)
            after = {p.relative_to(source): p.read_bytes() for p in source.rglob("*") if p.is_file()}
            self.assertEqual(before, after)
            copy = Path(tmp) / "copy" / record.name      # the record id is the directory's name
            shutil.copytree(record, copy, ignore=shutil.ignore_patterns("record.md"))
            with contextlib.redirect_stdout(io.StringIO()):
                clamp_record.write_record(copy)
            self.assertEqual((copy / "record.md").read_text(), (record / "record.md").read_text())

    def test_the_record_names_the_source_its_jobs_and_what_it_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, source, _ = self.source(root / "source")
            gen, _, record, pairs = self.fleet(root / "new", {"tb4", "esd9"}, self.ENV, ran=("esd9",))
            self.collect(gen, record, pairs, source)
            text = (record / "record.md").read_text()
            self.assertIn("**Evidence class**: PARTIAL batch-fleet grid. The units held here ran in the fleet "
                          "jobs listed under Identification (for tb4, the jobs of record `record`); the plan "
                          "is not complete.", text)
            self.assertIn("tb4 (54 unit(s)) are the evaluated results of record `record`", text)
            self.assertIn("tb4: 1 submit attempt(s), 1 log line(s) reporting `batch_no_capacity`, report "
                          "collected; the log is record `record`'s, carried byte for byte, and so are its attempts", text)
            self.assertIn("`klt-sim-000000000001` (m6i.4xlarge, done; esd9)", text)
            self.assertIn("whose job(s) they ran in: `klt-sim-000000000001` (tb4).", text)
            self.assertIn("- **Sources**: esd9 ran in this record's own jobs; tb4 (54 unit(s)) are the evaluated "
                          "results of record `record` ([record.md](../record/record.md))", text)
            self.assertIn("Units it did not evaluate, so none of them reused: none.", text)
            self.assertIn("its simulator (ngspice 47, klt klt) and worker PDK (ihp-sg13g2, stamp `store:0.3.0`, "
                          "comparison match) are equal to this record's own jobs'.", text)
            self.assertIn("byte-for-byte copies of record `record`'s, their sha256 under `sources` in `results.json`", text)
            self.assertIn("--reuse records/<source>=<group,...> for tb4", text)

    def test_a_complete_record_states_which_jobs_ran_which_group(self):
        results = full_results()
        for r in results:
            if r["kind"].startswith("tb4") or r["kind"].startswith("mc"):
                r["source"] = "older"
        jobs = [{"job_id": f"klt-sim-{i:012x}", "instance_type": "m6i.4xlarge", "lifecycle": "spot", "state": "done",
                 "elapsed_s": 20, "runner_klt_version": "klt", "groups": [g]}
                for i, g in enumerate(("tb1", "tb3", "tb4", "esd9", "mc"), 1)]
        payload = {"manifest": {"spec_sha256": "s", "git_head": "h", "dut_sha256": "d",
                                "seed_base": cb.SEED_BASE, "n_draws": cb.N_DRAWS},
                   "environment": {"engine_version": "47", "klt_version": "klt", "max_workers": 16, "jobs": jobs,
                                   "worker_pdk": {"variant": "ihp-sg13g2", "stamp_sha256": "stamp",
                                                  "stamp_text": "store:0.3.0", "install": {"sha256": "install"}},
                                   "pdk_stamp_comparison": {"status": "match"}},
                   "results": results, "monte_carlo": cb.monte_carlo(results),
                   "sources": {"older": {"record": "older", "groups": ["tb4", "mc"], "units": 7272,
                                         "jobs": [jobs[2], jobs[4]],
                                         "carried": {"tb4.submit.txt": "x"}, "traces": [], "not_evaluated": [],
                                         "environment": {"engine_version": "47", "klt_version": "klt",
                                                         "pdk_stamp_comparison": {"status": "match"},
                                                         "worker_pdk": {"variant": "ihp-sg13g2", "stamp_sha256": "stamp",
                                                                        "stamp_text": "store:0.3.0"}},
                                         "environment_identical": True}}}
        with tempfile.TemporaryDirectory() as tmp:
            record = Path(tmp)
            (record / "klt").mkdir()
            (record / "results.json").write_text(json.dumps(payload))
            (record / "klt" / "tb4.submit.txt").write_text("=== 2026-01-01T00:00:00Z submit tb4\nsubmitted: klt-sim-000000000003  units: 54\n")
            (record / "klt" / "tb4.report.json.gz").write_bytes(gzip.compress(b"{}"))
            with contextlib.redirect_stdout(io.StringIO()):
                clamp_record.write_record(record)
            text = (record / "record.md").read_text()
            self.assertIn("**Evidence class**: batch-fleet grid. Every unit of this record ran in a fleet job: "
                          "tb1, tb3 and esd9 in this record's own jobs, and tb4 and mc in the jobs of record "
                          "`older`, whose evaluated results are held here as committed there. The job ids are "
                          "under Identification.", text)
            self.assertIn("`klt-sim-000000000001` (m6i.4xlarge, spot, done, 20 s, runner klt klt; tb1)", text)
            self.assertIn("`klt-sim-000000000004` (m6i.4xlarge, spot, done, 20 s, runner klt klt; esd9)", text)
            self.assertIn("mc: no submit log", text)
            self.assertIn("tb4: 1 submit attempt(s), 0 log line(s) reporting `batch_no_capacity`, report "
                          "collected; the log is record `older`'s, carried byte for byte, and so are its attempts", text)
            self.assertIn("tb1, tb3 and esd9 ran in this record's own jobs; tb4 and mc (7272 unit(s)) are the "
                          "evaluated results of record `older`", text)
            self.assertIn("`klt/tb4.submit.txt`: byte-for-byte copies of record `older`'s, their sha256 under "
                          "`sources` in `results.json`. The submit attempts counted above for tb4 and mc are "
                          "that record's.", text)
            self.assertNotIn("INVALID", text)

    def test_an_aborted_attempt_is_counted_and_never_read_as_a_launch(self):
        with tempfile.TemporaryDirectory() as tmp:
            klt = Path(tmp) / "klt"
            klt.mkdir()
            (klt / "tb1.submit.txt").write_text(
                "=== 2026-01-01T00:00:00Z submit tb1\nlaunch refused [batch_no_capacity]\n"
                "=== 2026-01-01T00:10:00Z submit tb1\nsubmitted: klt-sim-123456789abc  units: 140\n"
                "=== 2026-01-01T00:20:00Z submit tb1\nlaunch refused [batch_no_capacity]\n"
                "aborted: builder stopped this attempt\n")
            lines = clamp_record.submit_summaries(Path(tmp))
            self.assertIn("tb1: 3 submit attempt(s), 2 log line(s) reporting `batch_no_capacity`, 1 attempt(s) "
                          "stopped by the builder before any launch (its `aborted:` line says why), no report", lines)

    def test_a_unit_the_source_did_not_evaluate_is_not_reused_and_keeps_the_record_incomplete(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, source, _ = self.source(root / "source", bad_digest=(0,))
            gen, _, record, pairs = self.fleet(root / "new", {"tb4", "esd9"}, self.ENV, ran=("esd9",))
            payload = self.collect(gen, record, pairs, source)
            block = payload["sources"]["record"]
            self.assertEqual(block["units"], 53)
            self.assertEqual(block["not_evaluated"], ["tb4_tt_25C_typ_typ_100u"])
            self.assertEqual(len(payload["results"]), 57)
            self.assertTrue(all("values" not in r for r in json.loads((source / "results.json").read_text())["results"]
                                if r["id"] == "tb4_tt_25C_typ_typ_100u"))
            text = (record / "record.md").read_text()
            self.assertIn("INCOMPLETE", text)
            self.assertIn("Units it did not evaluate, so none of them reused: `tb4_tt_25C_typ_typ_100u`.", text)
            missing = json.loads((record / "missing.json").read_text())
            self.assertEqual(missing["tb4"]["absent"], [])
            self.assertIsNone(missing["tb4"]["backend_error"])
            self.assertEqual(missing["tb4"]["unusable"][0]["diagnostics"],
                             ["deck_sha256_mismatch"])

    def test_another_plan_in_the_source_refuses_the_whole_group(self):
        for field, value in (("dut_sha256", "0" * 64), ("spec_sha256", "0" * 64), ("seed_base", 1)):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _, source, _ = self.source(root / "source")
                manifest = json.loads((source / "manifest.json").read_text())
                manifest[field] = value
                (source / "manifest.json").write_text(json.dumps(manifest))
                gen, _, record, pairs = self.fleet(root / "new", {"tb4", "esd9"}, self.ENV, ran=("esd9",))
                with self.assertRaisesRegex(ValueError, f"planned another {field}"):
                    self.collect(gen, record, pairs, source)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, source, _ = self.source(root / "source")
            manifest = json.loads((source / "manifest.json").read_text())
            manifest["groups"]["tb4"][0]["deck_sha256"] = "0" * 64
            (source / "manifest.json").write_text(json.dumps(manifest))
            gen, _, record, pairs = self.fleet(root / "new", {"tb4", "esd9"}, self.ENV, ran=("esd9",))
            with self.assertRaisesRegex(ValueError, "planned another tb4 group"):
                self.collect(gen, record, pairs, source)
            manifest = json.loads((source / "manifest.json").read_text())
            manifest["groups"]["tb4"][0]["deck_sha256"] = cb.sha256_text(cb.plan()["tb4"][0].deck)
            (source / "manifest.json").write_text(json.dumps(manifest))
            request = json.loads(gzip.decompress((source / "klt" / "tb4.request.json.gz").read_bytes()))
            request["options"]["max_workers"] = 8
            (source / "klt" / "tb4.request.json.gz").write_bytes(gzip.compress(json.dumps(request).encode()))
            with self.assertRaisesRegex(ValueError, "submitted another tb4 request"):
                self.collect(gen, record, pairs, source)

    def test_another_simulator_or_pdk_refuses_the_source(self):
        for change, complaint in (({"engine_version": "48"}, "simulator version differs"),
                                  ({"pdk_stamp_comparison": "mismatch"}, "is not a match")):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _, source, _ = self.source(root / "source")
                env = copy.deepcopy(self.ENV)
                if "pdk_stamp_comparison" in change:
                    env["remote"]["worker_environment"]["pdk_stamp_comparison"] = {"status": change["pdk_stamp_comparison"]}
                else:
                    env.update(change)
                gen, _, record, pairs = self.fleet(root / "new", {"tb4", "esd9"}, env, ran=("esd9",))
                with self.assertRaisesRegex(ValueError, complaint):
                    self.collect(gen, record, pairs, source)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, source, _ = self.source(root / "source")
            env = copy.deepcopy(self.ENV)
            env["remote"]["worker_environment"]["pdk"]["install"]["sha256"] = "another"
            gen, _, record, pairs = self.fleet(root / "new", {"tb4", "esd9"}, env, ran=("esd9",))
            with self.assertRaisesRegex(ValueError, "PDK install differs"):
                self.collect(gen, record, pairs, source)

    def test_a_record_without_a_fleet_job_compares_nothing_and_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, source, _ = self.source(root / "source")
            gen, _, record, _ = self.fleet(root / "new", {"tb4", "esd9"}, self.ENV, ran=())
            payload = self.collect(gen, record, [], source)
            self.assertIsNone(payload["sources"]["record"]["environment_identical"])
            self.assertIn("are not compared with this record's, which ran no job", (record / "record.md").read_text())
            self.assertIn("**Evidence class**: no fleet job is part of this record", (record / "record.md").read_text())

    def test_reports_are_bound_to_their_group_receipt_and_units(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, source, _ = self.source(root / "source")
            gen, _, record, pairs = self.fleet(root / "new", {"tb4", "esd9"}, self.ENV, ran=("esd9",))
            tb4 = source / "klt" / "tb4.report.json.gz"
            esd9 = source / "klt" / "esd9.report.json.gz"
            original = tb4.read_bytes()
            tb4.write_bytes(esd9.read_bytes())
            with self.assertRaisesRegex(ValueError, "tb4 report job.*submission receipts"):
                self.collect(gen, record, pairs, source)

            report = cb.read_json(esd9)
            report["environment"]["remote"]["job_id"] = "klt-sim-000000000001"
            tb4.write_bytes(gzip.compress(json.dumps(report).encode()))
            with self.assertRaisesRegex(ValueError, "tb4 report has an unexpected or duplicate unit"):
                self.collect(gen, record, pairs, source)

            tb4.write_bytes(original)
            tb4.rename(root / "saved-report.json.gz")
            with self.assertRaisesRegex(ValueError, "requires a tb4 worker report"):
                self.collect(gen, record, pairs, source)
            self.assertFalse((record / "klt" / "tb4.submit.txt").exists())

    def test_missing_measurement_and_worker_disagreement_are_unusable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, source, _ = self.source(root / "source")
            gen, _, record, pairs = self.fleet(root / "new", {"tb4", "esd9"}, self.ENV, ran=("esd9",))
            results_path = source / "results.json"
            payload = cb.read_json(results_path)
            original = next(r for r in payload["results"] if r["kind"] == "tb4")
            del original["measurements"]["ileak_mean"]
            del payload["results"][3]["harness"]
            results_path.write_text(json.dumps(payload))

            report_path = source / "klt" / "tb4.report.json.gz"
            report = cb.read_json(report_path)
            report["units"][1]["status"] = "error"
            report["units"][1]["diagnostics"] = [{"code": "worker_failed"}]
            report["units"][2]["deck_sha256"] = None
            report_path.write_bytes(gzip.compress(json.dumps(report).encode()))

            reused = self.collect(gen, record, pairs, source)
            self.assertEqual(reused["sources"]["record"]["units"], 50)
            missing = cb.read_json(record / "missing.json")["tb4"]
            self.assertEqual(missing["absent"], [])
            missing_measurement, bad_status, bad_digest, no_cross_check = missing["unusable"]
            self.assertEqual(missing_measurement["missing_measurements"], ["ileak_mean"])
            self.assertEqual(bad_status["diagnostics"], ["worker_failed", "worker_status_mismatch"])
            self.assertEqual(bad_digest["diagnostics"], ["deck_sha256_missing", "worker_deck_sha256_mismatch"])
            self.assertEqual(no_cross_check["diagnostics"], ["missing_trace_cross_check"])

    def test_a_later_fresh_report_cannot_mask_an_incompatible_worker(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, source, _ = self.source(root / "source")
            gen, _, record, pairs = self.fleet(root / "new", {"tb4", "tb3", "esd9"}, self.ENV, ran=("tb3", "esd9"))
            first = record / "klt" / "tb3.report.json.gz"
            report = cb.read_json(first)
            report["environment"]["engine_version"] = "48"
            report["environment"]["remote"]["pdk_stamp_comparison"] = "mismatch"
            first.write_bytes(gzip.compress(json.dumps(report).encode()))
            with self.assertRaisesRegex(ValueError, "tb3 job .* is not a match.*simulator version differs"):
                self.collect(gen, record, pairs, source)
            self.assertFalse((record / "klt" / "tb4.report.json.gz").exists())

    def test_each_shard_needs_its_own_compatible_worker_environment(self):
        first = dict(copy.deepcopy(self.ENV["remote"]), index=0, engine_version="47")
        second = dict(copy.deepcopy(first), index=1)
        second["worker_environment"]["pdk"]["install"]["version"] = "0.4.0"
        split = {"environment": {"engine_version": "47", "remote": {"shards": [first, second]}}}
        env = cb.environment([split], ["tb4"])
        self.assertEqual(len(env["jobs"]), 1)
        self.assertEqual(len(env["workers"]), 2)
        self.assertTrue(any("shard 1" in e and "pinned PDK release" in e for e in cb.environments_differ(env)))

    def test_manifest_groups_must_match_the_generated_plan_exactly(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = cb.generate(Path(tmp), {"tb1", "tb3", "esd9"})
            for mutation, error in (
                (lambda m: m["groups"]["esd9"].pop(), "group esd9"),
                (lambda m: m["groups"]["tb3"].insert(0, m["groups"]["tb1"].pop()), "group tb1"),
                (lambda m: m["groups"]["tb3"].reverse(), "group tb3"),
                (lambda m: m.update(n_draws=17), "draw count"),
                (lambda m: m.update(seed_base=17), "seed base"),
            ):
                altered = copy.deepcopy(manifest)
                mutation(altered)
                with self.assertRaisesRegex(ValueError, error):
                    cb.verify_manifest(altered)
            cb.verify_manifest(manifest)

    def test_a_manifest_that_is_not_this_checkout_is_refused_before_collection(self):
        with tempfile.TemporaryDirectory() as tmp:
            gen, _, record, pairs = self.fleet(Path(tmp), {"esd9"}, self.ENV)
            manifest = json.loads((gen / "manifest.json").read_text())
            for field, value, complaint in (("dut_sha256", "0" * 64, "DUT digest"),
                                            ("spec_sha256", "0" * 64, "spec digest"),
                                            ("deck_sha256", "0" * 64, "not what the code renders")):
                with self.subTest(field=field):
                    entry = manifest if field != "deck_sha256" else manifest["groups"]["esd9"][0]
                    kept = entry[field]
                    entry[field] = value
                    (gen / "manifest.json").write_text(json.dumps(manifest))
                    with contextlib.redirect_stdout(io.StringIO()):
                        with self.assertRaisesRegex(ValueError, complaint):
                            cb.main(["bench", "collect", str(gen), str(record), *pairs])
                    entry[field] = kept
            (gen / "manifest.json").write_text(json.dumps(manifest))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cb.main(["bench", "collect", str(gen), str(record), *pairs]), 0)

    def test_run_sh_collect_passes_the_reuse_and_skips_the_carried_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, source, _ = self.source(root / "source")
            gen, out, record, _ = self.fleet(root / "new", {"tb4", "esd9"}, self.ENV, ran=("esd9",))
            report = "tb4.report.json.gz"
            shutil.copyfile(source / "klt" / report, record / "klt" / report)
            uid = "tb4_tt_25C_typ_typ_100u"
            (record / "decks").mkdir()
            shutil.copyfile(gen / f"{uid}.spice", record / "decks" / f"{uid}.spice")
            stale_trace = out / "tb4" / uid / "out" / "trace.csv"
            stale_trace.parent.mkdir(parents=True)
            stale_trace.write_text("stale scratch trace")
            original_trace = (source / "traces" / f"{uid}.csv.gz").read_bytes()
            submit = record / "klt" / "tb4.submit.txt"
            refusal = "=== 2026-01-01T00:00:00Z submit tb4\nlaunch refused [batch_no_capacity]\n"
            submit.write_text(refusal)
            env = dict(os.environ, CLAMP_SCRATCH=str(root / "new"), CLAMP_RECORD=str(record),
                       CLAMP_REUSE=f"{source}:tb4")
            def retry():
                return subprocess.run([str(SIM / "clamp-vddio" / "run.sh"), "collect"],
                                      env=env, capture_output=True, text=True)

            before = (record / "results.json").read_bytes()
            proc = retry()
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("conflicting evidence", proc.stderr)
            self.assertEqual(submit.read_text(), refusal)
            self.assertEqual((record / "results.json").read_bytes(), before)
            self.assertFalse((record / "traces" / f"{uid}.csv.gz").exists())

            submit.rename(root / "saved-attempt.txt")
            for _ in range(2):
                proc = retry()
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual((record / "traces" / f"{uid}.csv.gz").read_bytes(), original_trace)
            payload = json.loads((record / "results.json").read_text())
            self.assertEqual(sorted(payload["sources"]), ["record"])
            self.assertEqual(payload["sources"]["record"]["units"], 54)
            self.assertEqual(len(payload["results"]), 57)
            self.assertTrue(all(r["pass"] for r in payload["results"]))


class TestCommittedRecord(unittest.TestCase):
    """A committed ``record.md`` is what the writer renders from its own ``results.json``.

    Records are append-only. If the writer changes after a record has merged,
    remove that record from ``PINNED`` instead of rewriting it.
    """

    PINNED = ("20261226T061128Z", "20261226T101949Z")

    def test_record_md_is_reproducible(self):
        for name in self.PINNED:
            with self.subTest(record=name), tempfile.TemporaryDirectory() as tmp:
                source = Path(cb.__file__).resolve().parent / "records" / name
                copy = Path(tmp) / name
                shutil.copytree(source, copy, ignore=shutil.ignore_patterns("record.md"))
                with contextlib.redirect_stdout(io.StringIO()):
                    clamp_record.write_record(copy)
                self.assertEqual((copy / "record.md").read_text(), (source / "record.md").read_text())

    COMPLETE = "every planned point, trace and control came back"

    def test_a_complete_record_holds_exactly_one_usable_result_per_planned_unit(self):
        for name in self.PINNED:
            record = Path(cb.__file__).resolve().parent / "records" / name
            if self.COMPLETE not in (record / "record.md").read_text():
                continue                       # an incomplete record names what is missing instead
            with self.subTest(record=name):
                payload = json.loads((record / "results.json").read_text())
                results = payload["results"]
                planned = [u.id for units in cb.plan().values() for u in units]
                self.assertEqual(Counter(r["id"] for r in results), Counter(planned))
                self.assertTrue(all(cb.evaluated(r) for r in results))
                self.assertTrue(all("harness" in r for r in results if r["kind"] not in cb.NO_TRACE_KINDS))
                reused = [r for r in results if "source" in r]
                self.assertEqual(Counter(r["source"] for r in reused),
                                 Counter({source: block["units"] for source, block in payload["sources"].items()}))
                self.assertTrue(all(r["source"] in payload["sources"] for r in reused))

    def test_tb3_explanation_cites_the_archived_waveform_and_measured_gate_samples(self):
        record = Path(cb.__file__).resolve().parent / "records" / "20261226T101949Z"
        text = (record / "record.md").read_text()
        self.assertIn("rail peaks at 4.598 V at 2 ns. At 110 ns it has fallen to 3.401 V", text)
        self.assertIn("clamp gate is -0.049 V, and the timer node is 3.407 V", text)
        self.assertIn("284.1 mV | 304.1 mV in the healthy run | informational sample", text)

    def test_results_point_at_the_manifest_beside_them(self):
        for name in self.PINNED:
            with self.subTest(record=name):
                record = Path(cb.__file__).resolve().parent / "records" / name
                held = json.loads((record / "results.json").read_text())["manifest"]
                self.assertEqual(held, cb.manifest_header(record / "manifest.json"))


if __name__ == "__main__":
    unittest.main()
