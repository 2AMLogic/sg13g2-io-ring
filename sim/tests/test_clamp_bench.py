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
from pathlib import Path

SIM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM))
sys.path.insert(0, str(SIM / "clamp-vddio"))

import clamp_bench as cb  # noqa: E402
import clamp_record  # noqa: E402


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
        self.assertEqual((env["engine_version"], env["klt_version"], env["max_workers"]), ("47", "k", 16))
        self.assertEqual((env["worker_pdk"], env["pdk_stamp_comparison"]), ({"stamp": "s2"}, "match"))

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
                              "duration_s": 0.1, "deck_sha256": "0" * 64 if i == 1 else entry["deck_sha256"]})
            report_path.write_text(json.dumps({"status": "pass", "units": units, "environment": {}}))
            results = cb.collect(gen, [(out, report_path)])["results"]
            other = next(r for r in results if r["id"] == manifest["groups"]["esd9"][1]["id"])
            self.assertEqual(other["status"], "pass")
            self.assertIn("deck_sha256_mismatch", other["diagnostics"])
            self.assertFalse(other["pass"])
            self.assertNotIn("checks", other)
            self.assertEqual([r["pass"] for r in results if r["id"] != other["id"]], [True, True])
            self.assertEqual(clamp_record.group_summary(results, ("esd9",))["incomplete"], [other["id"]])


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
            cb.collect(gen, [(out, report_path)], record)
            self.assertEqual(len(list((record / "logs").iterdir())), 3)
            for res in cb.RESISTORS:
                uid = f"mc_mm_{res}_s0003"
                self.assertEqual((record / "decks" / f"{uid}.spice").read_bytes(), (gen / f"{uid}.spice").read_bytes())
                self.assertEqual((record / "logs" / f"{uid}.stdout.txt").read_bytes(),
                                 (out / uid / "stdout.bin").read_bytes())


class TestAttach(unittest.TestCase):
    def test_only_final_receipt_can_attach_and_collection_errors_survive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            klt = root / "klt"
            klt.write_text("""#!/bin/bash
echo "$@" >> "$CLAMP_SCRATCH/invocations"
echo 'worker collection diagnostics'
while [[ "$1" != "--report-out" ]]; do shift; done
if [[ "$WRITE_REPORT" == 1 ]]; then
  echo '{"units":[]}' | gzip -c > "$2"
fi
exit "$KLT_EXIT"
""")
            klt.chmod(0o755)
            logs = root / "record" / "klt"
            logs.mkdir(parents=True)
            receipt = logs / "mc.submit.txt"
            success = "=== timestamp submit mc\nsubmitted: klt-sim-123456789abc  units: 7218\n"
            refusal = "=== later submit mc\nupload klt-sim-ffffffffffff\nlaunch refused [batch_no_capacity]\n"
            env = dict(os.environ, CLAMP_SCRATCH=tmp, CLAMP_RECORD=str(logs.parent),
                       PATH=f"{root}:{os.environ['PATH']}", KLT_EXIT="17", WRITE_REPORT="1")
            cmd = [str(SIM / "clamp-vddio" / "run.sh"), "attach", "mc"]
            for history in (refusal, success + refusal):
                receipt.write_text(history)
                proc = subprocess.run(cmd, env=env, capture_output=True, text=True)
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn("No successful submission receipt", proc.stderr)
                self.assertFalse((root / "invocations").exists())
            receipt.write_text(refusal + success)
            proc = subprocess.run(cmd, env=env, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 17)
            self.assertIn("worker collection diagnostics", (logs / "mc.attach.txt").read_text())
            self.assertIn("--attach klt-sim-123456789abc", (root / "invocations").read_text())
            self.assertFalse((logs / "mc.report.json.gz").exists())
            self.assertEqual(gzip.decompress((logs / "mc.attach-failed.json.gz").read_bytes()), b'{"units":[]}\n')
            proc = subprocess.run(cmd, env=dict(env, KLT_EXIT="0", WRITE_REPORT="0"), capture_output=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse((logs / "mc.report.json.gz").exists())
            proc = subprocess.run(cmd, env=dict(env, KLT_EXIT="0"), capture_output=True)
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(gzip.decompress((logs / "mc.report.json.gz").read_bytes()), b'{"units":[]}\n')


class TestGenerate(unittest.TestCase):
    def test_gen_writes_requests_and_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            manifest = cb.generate(out, {"esd9"})
            self.assertEqual(list(manifest["groups"]), ["esd9"])
            self.assertEqual(len(manifest["groups"]["esd9"]), 3)
            self.assertTrue((out / "io_clamp_vddio.spice").exists())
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


class TestCommittedRecord(unittest.TestCase):
    """A committed ``record.md`` is what the writer renders from its own ``results.json``.

    Records are append-only. If the writer changes after a record has merged,
    remove that record from ``PINNED`` instead of rewriting it.
    """

    PINNED = ("20261226T061128Z",)

    def test_record_md_is_reproducible(self):
        for name in self.PINNED:
            with self.subTest(record=name), tempfile.TemporaryDirectory() as tmp:
                source = Path(cb.__file__).resolve().parent / "records" / name
                copy = Path(tmp) / name
                shutil.copytree(source, copy, ignore=shutil.ignore_patterns("record.md", "traces"))
                with contextlib.redirect_stdout(io.StringIO()):
                    clamp_record.write_record(copy)
                self.assertEqual((copy / "record.md").read_text(), (source / "record.md").read_text())

    def test_results_point_at_the_manifest_beside_them(self):
        for name in self.PINNED:
            with self.subTest(record=name):
                record = Path(cb.__file__).resolve().parent / "records" / name
                held = json.loads((record / "results.json").read_text())["manifest"]
                self.assertEqual(held, cb.manifest_header(record / "manifest.json"))


if __name__ == "__main__":
    unittest.main()
