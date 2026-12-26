"""Hermetic tests of ``gpio-mc/mc_bench.py``: the plan, every deck's text, the
parser, the per-draw checks, the digests, the NC.5 control and the record.

No PDK, no ngspice and no fleet: decks are inspected as text, evaluators are fed
synthetic measurement dictionaries and synthetic per-draw results. The plan is
exercised at a small sample count; nothing in the bench depends on the number
beyond the counts the plan test derives from it.
"""

import gzip
import json
import sys
import tempfile
import unittest
from pathlib import Path

SIM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM))
sys.path.insert(0, str(SIM / "gpio-mc"))

import gpio_common as g  # noqa: E402
import mc_bench as mb  # noqa: E402
import measurements as shared  # noqa: E402

mb.N_DRAWS, mb.REPLAY_DRAWS = 24, (1, 7)
N = mb.N_DRAWS
CTL_UNITS = sum(len(p) for p in mb.GROUPS.values()) * 2 * len(mb.REPLAY_DRAWS)


def measurements(group: str, seed: int = 0) -> dict:
    """A passing measurement dictionary of one group. With a seed, its witnesses
    differ from those of every other seed, as a mismatch draw's do; the plain
    sections give the same values for every seed."""
    m = {name: 1e-3 * (i + 1) * (1 + 1e-3 * seed) for i, name in enumerate(mb.WITNESS_NAMES)}
    if group == "ge34":
        m.update(vih=1.7, vil=1.3, hyst=0.4, din_hi=1.2, din_lo=1e-7)
    elif group == "ge6":
        m.update(leak0=1e-10, leakm=2e-10, leakh=9e-10)
    else:
        m.update(rpull=35e3, pull_i=47e-6, pull_v=1.65)
    return m


def unit(group, corner, res, mode, seed, m=None):
    """One synthetic unit result as ``collect`` builds it (``m`` None: no result)."""
    draw = seed - mb.SEED_BASE
    kind = {"mm": "mm", "mmr": "mmr", "plain": "plain"}[mode]
    u = {"id": mb.unit_id(group, corner, res, kind, draw), "group": group, "kind": kind,
         "point": {"corner": corner, "res": res, "seed": seed, "draw": draw, "mode": kind},
         "status": "pass", "ran": m is not None, "missing": [] if m is not None else ["vih"],
         "simulator_errors": [], "measurements": dict(m) if m else {}}
    if kind == "plain":
        u["checks"], u["pass"] = [], u["ran"]
    else:
        u["checks"] = mb.checks_for(group, corner, m) if m else []
        u["pass"] = m is not None and all(c["pass"] for c in u["checks"])
    return u


def regrade(u):
    u["checks"] = mb.checks_for(u["group"], u["point"]["corner"], u["measurements"]) if u["ran"] else []
    u["pass"] = u["ran"] and u["kind"] != "plain" and all(c["pass"] for c in u["checks"])
    return u


def full_plan(override=None) -> list[dict]:
    """Every unit of the plan as a passing synthetic result."""
    out = []
    for group, points in mb.GROUPS.items():
        for corner, res in points:
            for i in range(N):
                u = unit(group, corner, res, "mm", mb.SEED_BASE + i, measurements(group, i))
                out.append(regrade(override(u)) if override else u)
            for i in mb.REPLAY_DRAWS:
                first = next(x for x in out if x["group"] == group and x["kind"] == "mm"
                             and x["point"]["corner"] == corner and x["point"]["res"] == res and x["point"]["draw"] == i)
                out.append(unit(group, corner, res, "mmr", mb.SEED_BASE + i, first["measurements"]))
                out.append(unit(group, corner, res, "plain", mb.SEED_BASE + i, measurements(group)))
    return out


def pick(results, **match):
    key = {"kind": "mm", "group": "ge34", "corner": "tt_25C_nn", "res": "typ", "draw": 0} | match
    return [u for u in results if all(u["point"].get(k, u.get(k)) == v for k, v in key.items())]


def prov():
    return {"spec_rev": "abc1234", "commit": "def5678", "klt": "0.10.12", "engine": "47",
            "pdk": {"variant": "ihp-sg13g2", "release": "0.3.0", "stamp": "store:0.3.0", "root": "/opt/pdk"},
            "pin": "0.3.0", "osdi": "psp103.osdi", "jobs": []}


class Plan(unittest.TestCase):
    def test_counts_and_seeds(self):
        groups = mb.plan()
        self.assertEqual({k: len(v) for k, v in groups.items()},
                         {"ge34": 4 * N, "ge6": 2 * N, "ge7": 12 * N, "ctl": CTL_UNITS})
        ids = [u.id for units in groups.values() for u in units]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all("/" not in i and "." not in i for i in ids))
        for units in groups.values():
            for u in units:
                self.assertEqual(u.point["seed"], mb.SEED_BASE + u.point["draw"])
                self.assertEqual(u.entry()["timeout_s"], mb.TIMEOUT_S[u.group])
                self.assertEqual(u.entry()["inputs"], ["io_gpio.spice"])
                self.assertEqual(u.entry()["deck"], f"{u.id}.spice")
        for group, points in mb.GROUPS.items():
            self.assertEqual(sorted((u.point["corner"], u.point["res"]) for u in groups[group] if u.kind == "mm"),
                             sorted(points * N))
        self.assertEqual(mb.GROUPS["ge34"], [(c, "typ") for c in ("tt_25C_nn", "ff_m40C_hh", "ss_125C_ll", "ff_125C_hh")])
        self.assertEqual(mb.GROUPS["ge6"], [(c, "typ") for c in ("tt_25C_nn", "ff_125C_hh")])
        self.assertEqual(len(mb.GROUPS["ge7"]), 12)
        controls = groups["ctl"]
        self.assertEqual({u.kind for u in controls}, {"mmr", "plain"})
        self.assertEqual({u.point["draw"] for u in controls}, set(mb.REPLAY_DRAWS))
        self.assertEqual(len(mb.plan({"ge6"})["ctl"]), 2 * 2 * len(mb.REPLAY_DRAWS))

    def test_request_is_a_deck_list(self):
        request = mb.request_for(mb.plan({"ge6"})["ge6"][:3])
        self.assertEqual(request["backend"], "batch")
        self.assertEqual(request["models"], {"pdk": g.model_libs()["default_variant"]})
        self.assertEqual(request["batch"], {"job_timeout_s": mb.JOB_TIMEOUT_S})
        self.assertEqual(request["options"], {"max_workers": mb.MAX_WORKERS})
        self.assertEqual(len(request["decks"]), 3)
        for key in ("netlist", "corners", "analysis", "measurements"):
            self.assertNotIn(key, request)

    def test_generate_writes_decks_and_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            manifest = mb.generate(tmp, {"ge6"})
            self.assertEqual(manifest["dut_sha256"], g.design_sha256())
            self.assertEqual(manifest["spec_sha256"], g.sha256_of(g.SPEC))
            self.assertEqual((manifest["seed_base"], manifest["n_draws"]), (mb.SEED_BASE, N))
            self.assertEqual({k: len(v) for k, v in manifest["groups"].items()}, {"ge6": 2 * N, "ctl": 8})
            self.assertTrue((tmp / "io_gpio.spice").is_file())
            request = json.loads((tmp / "ge6.request.json").read_text())
            self.assertEqual(len(request["decks"]), 2 * N)
            first = manifest["groups"]["ge6"][0]
            self.assertEqual(mb.sha256_text((tmp / f"{first['id']}.spice").read_text()), first["deck_sha256"])
            self.assertEqual(mb.plan({"ge6"})["ge6"][0].deck, (tmp / f"{first['id']}.spice").read_text())


class Decks(unittest.TestCase):
    def test_sections_follow_mc2(self):
        mm = mb.deck("ge34", "ff_m40C_hh", "typ", True, 5)
        plain = mb.deck("ge34", "ff_m40C_hh", "typ", False, 5)
        libs = lambda d: [l for l in d.splitlines() if l.startswith(".lib")]  # noqa: E731
        self.assertEqual(libs(mm), [
            f'.lib "{mb.MODELS}/cornerMOSlv.lib" mos_ff_mismatch',
            f'.lib "{mb.MODELS}/cornerMOShv.lib" mos_ff_mismatch',
            f'.lib "{mb.MODELS}/cornerRES.lib" res_typ_mismatch',
            f'.lib "{mb.MODELS}/cornerCAP.lib" cap_typ',
            f'.lib "{mb.MODELS}/cornerDIO.lib" dio_tt'])
        self.assertEqual(libs(plain), [l.replace("_mismatch", "") for l in libs(mm)])
        self.assertIn(".temp -40", mm)
        self.assertIn(".include io_gpio.spice", mm)
        self.assertIn("VVDD vdd 0 1.32", mm)
        self.assertIn("VVDDIO vddio 0 3.63", mm)
        self.assertIn("XDUT pad din dout oe pd drv vdd vss vddio vssio io_gpio", mm)
        self.assertEqual(mm.count("setseed 5\nreset\nset num_threads=1"), 2)
        self.assertLess(mm.index("pre_osdi"), mm.index("setseed 5"))
        for path in g.model_libs()["osdi"]:
            self.assertIn(f"pre_osdi '{mb.OSDI[g.model_libs()['osdi'].index(path)]}'", mm)
        self.assertEqual(mb.OSDI[0], f"$PDK_ROOT/{g.model_libs()['default_variant']}/{g.model_libs()['osdi'][0]}")
        self.assertTrue(mm.startswith("* gpio_mc ge34 mismatch: io_gpio, ff_m40C_hh (VDD 1.32 V, VDDIO 3.63 V), res_typ, seed 5\n"))
        self.assertTrue(plain.startswith("* gpio_mc ge34 plain:"))

    def test_ramp_deck(self):
        d = mb.deck("ge34", "ss_125C_ll", "typ", True, 9)
        self.assertIn(".temp 125", d)
        self.assertIn("VPAD pad vssio PWL(0 0 0.0005 2.97 0.001 0 0.00105 0)", d)
        self.assertIn(f"tran {mb.RAMP_TRAN}", d)
        self.assertIn("meas tran m_vih FIND v(pad) WHEN v(din)=0.54 RISE=1", d)
        self.assertIn("meas tran m_vil FIND v(pad) WHEN v(din)=0.54 FALL=1", d)
        self.assertIn("let m_hyst = m_vih - m_vil", d)
        self.assertNotIn(".nodeset", d)
        for name in mb.measurements_of("ge34"):
            self.assertEqual(d.count(f"print m_{name}"), 1)
        self.assertEqual(mb.measurements_of("ge34"), ("vih", "vil", "hyst", "din_hi", "din_lo", *mb.WITNESS_NAMES))

    def test_leakage_deck_prints_each_value_once_where_made(self):
        d = mb.deck("ge6", "ff_125C_hh", "typ", True, 9)
        body = d.split(".control")[1]
        for name in ("leak0", "leakm", "leakh"):
            self.assertEqual(body.count(f"print m_{name}"), 1)
        self.assertLess(body.index("let m_leak0"), body.index("alter vpad = 1.815"))
        self.assertLess(body.index("print m_leak0"), body.index("alter vpad = 1.815"))
        self.assertLess(body.index("print m_leakm"), body.index("alter vpad = 3.63"))
        self.assertIn(".nodeset v(xdut.xs_na.la)=0 v(xdut.xs_na.lb)=3.63", d)
        self.assertIn("v(xdut.xs_pl.la)=0 v(xdut.xs_pl.lb)=3.63", d)
        self.assertNotIn("alter vpd", d)
        self.assertIn("VVDDIO vddio 0 3.63", d)

    def test_pull_deck(self):
        d = mb.deck("ge7", "ss_125C_ll", "wcs", False, 11)
        self.assertIn(".temp 125", d)
        self.assertIn(f'.lib "{mb.MODELS}/cornerRES.lib" res_wcs\n', d)
        self.assertNotIn("_mismatch", d)
        self.assertIn("alter vpd = 1.08", d)
        self.assertIn("alter vpad = 1.485", d)
        self.assertIn("let m_rpull = v(pad)/abs(i(vpad))", d)
        self.assertIn(".nodeset v(xdut.xs_na.la)=0 v(xdut.xs_na.lb)=2.97", d)
        self.assertIn("v(xdut.xs_pl.la)=2.97 v(xdut.xs_pl.lb)=0", d)
        self.assertEqual(d.count("setseed 11\nreset"), 2)

    def test_nodeset_covers_every_upshift_of_the_cell(self):
        subckts = g.parse_netlist(g.DESIGN.read_text())
        shifters = [t[0].lower() for t in subckts["io_gpio"].lines if t[-1].lower() == "io_gpio_upshift"]
        self.assertEqual(shifters, ["xs_na", "xs_pa", "xs_nb", "xs_pb", "xs_pl"])
        on, off = mb.latch_nodeset(True)[0], mb.latch_nodeset(False)[0]
        self.assertEqual(len(on.split()) - 1, 2 * len(shifters))
        for s in shifters:
            self.assertIn(f"v(xdut.{s}.la)", on)
            self.assertIn(f"v(xdut.{s}.lb)", on)
        self.assertIn("v(xdut.xs_na.la)=0 v(xdut.xs_na.lb)=VDDIO", on)
        self.assertIn("v(xdut.xs_pl.la)=VDDIO v(xdut.xs_pl.lb)=0", on)
        self.assertIn("v(xdut.xs_pl.la)=0 v(xdut.xs_pl.lb)=VDDIO", off)
        self.assertEqual(on.replace("v(xdut.xs_pl.la)=VDDIO v(xdut.xs_pl.lb)=0", ""),
                         off.replace("v(xdut.xs_pl.la)=0 v(xdut.xs_pl.lb)=VDDIO", ""))

    def test_witnesses_derive_from_dut_instances(self):
        d = mb.deck("ge7", "tt_25C_nn", "typ", True, 3)
        for name, model, subckt, wkey, lkey, inner, bias in mb.WITNESS_SPEC:
            w, length = g.subckt_default(subckt, wkey), g.subckt_default(subckt, lkey)
            n = name.upper()
            self.assertIn(f"XW{n} ", d)
            self.assertIn(f"w={w} l={length} m=1", d)
            self.assertIn(f"let m_w_{name} = abs(@n.xw{n}.{inner}[ids])", d)
            for device in g.design_devices(g.GPIO_PINS):
                if device["model"] == model:
                    self.assertEqual(device["params"]["l"].rstrip("u"), length.rstrip("u"))
                    break
        self.assertIn("XWHVN whvnd whvng 0 0 sg13_hv_nmos w=5u l=0.6u m=1", d)
        self.assertIn("VWHVND whvnd 0 3.3", d)
        self.assertIn("XWHVP 0 whvpg whvpd whvpd sg13_hv_pmos w=13u l=0.5u m=1", d)
        self.assertIn("VWHVPG whvpg 0 0", d)
        self.assertIn("XWLVN wlvnd wlvng 0 0 sg13_lv_nmos w=1.0u l=0.13u m=1", d)
        self.assertIn("XWLVP 0 wlvpg wlvpd wlvpd sg13_lv_pmos w=1.5u l=0.13u m=1", d)
        self.assertIn(f"XWRP wrp 0 0 rppd w={g.subckt_default('io_gpio_pulldown', 'wr')} "
                      f"l={g.subckt_default('io_gpio_pulldown', 'lr')} m=1", d)
        self.assertIn("VWRPD wrp 0 1.0", d)
        self.assertEqual(mb.WITNESSES, ("hvn", "hvp", "lvn", "lvp", "rp"))
        tail = d.split(".control")[1]
        self.assertLess(tail.rindex("reset"), tail.index("let m_w_hvn"))
        self.assertLess(tail.index("op", tail.rindex("reset")), tail.index("let m_w_hvn"))


class Parser(unittest.TestCase):
    def test_both_print_forms_and_the_last_value_wins(self):
        text = ("\nm_vih               =  1.63535e+00\nm_vih = 1.6353480000e+00\n"
                "m_w_hvn = 2.2697391527e-03\nm_rp = 3.5e+04 at=0.5\n")
        self.assertEqual(mb.parse_measurements(text), {"vih": 1.635348, "w_hvn": 2.2697391527e-03, "rp": 3.5e4})

    def test_engine_errors_of_either_stream(self):
        for text in ("doAnalyses: TRAN:  Timestep too small; time = 0.00025\n", "tran simulation(s) aborted\n",
                     " meas tran m_vih find v(pad) when v(din)=0.66 rise=1 failed!\n",
                     "Warning from checkvalid: vector m_leak0 is not available or has zero length.\n",
                     "Error: RHS \"m_vih - m_vil\" invalid\n", "Fatal: blah\n"):
            self.assertTrue(mb._ERROR_RE.findall(text), text)
        self.assertEqual(mb._ERROR_RE.findall("m_vih = 1.6353480000e+00\nCircuit: * gpio_mc\nNote: x\n"), [])


class Checks(unittest.TestCase):
    def test_each_limit_fails_alone(self):
        cases = {"ge34": [("vih", 2.1), ("vil", 0.7), ("hyst", 0.1)],
                 "ge7": [("rpull", 19e3), ("rpull", 61e3)],
                 "ge6": [("leak0", 2e-7), ("leakm", 2e-7), ("leakh", 2e-7)]}
        for group, failures in cases.items():
            self.assertTrue(all(c["pass"] for c in mb.checks_for(group, "tt_25C_nn", measurements(group))), group)
            for name, value in failures:
                checks = mb.checks_for(group, "tt_25C_nn", measurements(group) | {name: value})
                self.assertEqual(sum(not c["pass"] for c in checks), 1, (group, name))
        self.assertEqual([c["check"] for c in mb.checks_for("ge34", "tt_25C_nn", measurements("ge34"))],
                         ["GE.3 rising threshold VIH", "GE.3 falling threshold VIL", "GE.4 hysteresis VIH - VIL"])

    def test_leakage_limit_follows_the_point(self):
        self.assertEqual(mb.checks_for("ge6", "tt_25C_nn", measurements("ge6"))[0]["limit"], 100e-9)
        self.assertEqual(mb.checks_for("ge6", "ff_125C_hh", measurements("ge6"))[0]["limit"], 1e-6)
        self.assertTrue(all(c["pass"] for c in mb.checks_for("ge6", "ff_125C_hh", measurements("ge6") | {"leakh": 5e-7})))
        self.assertFalse(all(c["pass"] for c in mb.checks_for("ge6", "ff_125C_hh", measurements("ge6") | {"leakh": 2e-6})))

    def test_digest(self):
        d = mb.digest([1.0, 2.0, 3.0])
        self.assertEqual(list(d), ["n", "mean", "sigma", "min", "max"])
        self.assertEqual((d["n"], d["mean"], d["sigma"], d["min"], d["max"]), (3, 2.0, 1.0, 1.0, 3.0))
        self.assertEqual(mb.digest([2.0])["sigma"], 0.0)
        self.assertIsNone(mb.digest([]))
        self.assertIs(mb.digest, shared.digest)


class MonteCarlo(unittest.TestCase):
    def test_every_point_passes_on_a_complete_plan(self):
        mc = mb.monte_carlo(full_plan())
        self.assertEqual(len(mc), 18)
        self.assertEqual({b["verdict"] for b in mc.values()}, {"pass"})
        self.assertTrue(all(b["n_pass"] == N and b["control"]["pass"] for b in mc.values()))
        self.assertEqual(mc["ge34_tt_25C_nn_typ"]["digest"]["vih"]["mean"], 1.7)
        self.assertEqual(mc["ge7_ss_125C_ll_wcs"]["digest"]["rpull"]["min"], 35e3)
        self.assertEqual({k.split("_")[0] for k in mc}, {"ge34", "ge6", "ge7"})
        self.assertTrue(all(b["n_missing"] == 0 and b["n_aborted"] == 0 for b in mc.values()))

    def test_one_failing_draw_fails_the_point(self):
        def override(u):
            if u["group"] == "ge7" and u["point"]["res"] == "wcs" and u["point"]["corner"] == "ff_m40C_hh" \
                    and u["point"]["draw"] == 3:
                u["measurements"]["rpull"] = 19e3
            return u
        mc = mb.monte_carlo(full_plan(override))
        bad = mc["ge7_ff_m40C_hh_wcs"]
        self.assertEqual((bad["verdict"], bad["n_failing"], bad["n_pass"], bad["pass"]), ("FAIL", 1, N - 1, False))
        self.assertEqual(bad["failures"], [{"seed": mb.SEED_BASE + 3, "check": "GE.7 pull resistance, low",
                                            "value": 19e3, "limit": 20000.0}])
        self.assertEqual({b["verdict"] for k, b in mc.items() if k != "ge7_ff_m40C_hh_wcs"}, {"pass"})

    def test_a_draw_that_did_not_converge_fails_the_point(self):
        def override(u):
            if u["group"] == "ge34" and u["point"]["corner"] == "ff_125C_hh" and u["point"]["draw"] == 5:
                u.update(measurements={}, ran=False, simulator_errors=["stderr: doAnalyses: Timestep too small"])
            return u
        bad = mb.monte_carlo(full_plan(override))["ge34_ff_125C_hh_typ"]
        self.assertEqual((bad["verdict"], bad["n_aborted"], bad["n_failing"], bad["n_back"]), ("FAIL", 1, 0, N))
        self.assertEqual(bad["not_run"][0]["seed"], mb.SEED_BASE + 5)

    def test_a_draw_that_never_came_back_is_not_run(self):
        results = [u for u in full_plan() if not (u["group"] == "ge6" and u["point"]["corner"] == "tt_25C_nn"
                                                  and u["kind"] == "mm" and u["point"]["draw"] in (1, 2))]
        bad = mb.monte_carlo(results)["ge6_tt_25C_nn_typ"]
        self.assertEqual((bad["verdict"], bad["n_missing"], bad["n_aborted"]), ("INCOMPLETE", 2, 0))
        results = [u for u in results if not (u["group"] == "ge6" and u["point"]["corner"] == "ff_125C_hh"
                                              and u["kind"] == "mm")]
        self.assertEqual(mb.monte_carlo(results)["ge6_ff_125C_hh_typ"]["verdict"], "not run")

    def test_repeated_seeds_are_not_counted(self):
        results = full_plan()
        twin = dict(pick(results, draw=0)[0])
        results = [u for u in results if not (u["group"] == "ge34" and u["kind"] == "mm" and u["point"]["draw"] == 1)]
        results.append(twin)
        bad = mb.monte_carlo(results)["ge34_tt_25C_nn_typ"]
        self.assertEqual((bad["verdict"], bad["seeds_unique"], bad["n_pass"], bad["n_back"]), ("INCOMPLETE", False, N, N))

    def test_replay_that_differs_invalidates_the_point(self):
        results = full_plan()
        replay = pick(results, kind="mmr", group="ge7", corner="tt_25C_nn", res="bcs", draw=mb.REPLAY_DRAWS[0])[0]
        replay["measurements"]["w_hvn"] *= 2
        bad = mb.monte_carlo(results)["ge7_tt_25C_nn_bcs"]
        self.assertEqual((bad["verdict"], bad["control"]["replays_identical"]), ("INCOMPLETE", False))
        self.assertEqual([r["identical"] for r in bad["replay"]], [False, True])

    def test_plain_control_must_be_invariant_and_present(self):
        results = full_plan()
        plain = pick(results, kind="plain", group="ge6", corner="ff_125C_hh", draw=mb.REPLAY_DRAWS[1])[0]
        plain["measurements"]["leak0"] += 1e-12
        results = [u for u in results if not (u["kind"] == "plain" and u["group"] == "ge6" and u["point"]["corner"] == "tt_25C_nn")]
        mc = mb.monte_carlo(results)
        c = mc["ge6_ff_125C_hh_typ"]["control"]
        self.assertEqual((c["plain_n_ran"], c["plain_invariant"], c["pass"], mc["ge6_ff_125C_hh_typ"]["verdict"]),
                         (2, False, False, "INCOMPLETE"))
        c = mc["ge6_tt_25C_nn_typ"]["control"]
        self.assertEqual((c["plain_n_ran"], c["plain_invariant"], c["pass"]), (0, False, False))

    def test_a_constant_witness_invalidates_the_point(self):
        def override(u):
            if u["group"] == "ge34" and u["point"]["corner"] == "ss_125C_ll":
                u["measurements"]["w_rp"] = 2.8e-5
            return u
        bad = mb.monte_carlo(full_plan(override))["ge34_ss_125C_ll_typ"]
        self.assertEqual((bad["control"]["witness_vary"]["w_rp"], bad["control"]["all_witnesses_vary"],
                          bad["control"]["selected_seeds_distinct"], bad["verdict"]), (False, False, False, "INCOMPLETE"))
        self.assertIn("constant: w_rp", mb.record_text(Path("/x/20261225-000000-abc1234"), 18 * N,
                                                     mb.monte_carlo(full_plan(override)), prov(), [], []))

    def test_witness_digests_come_from_passing_draws_only(self):
        def override(u):
            if u["group"] == "ge7" and u["point"]["corner"] == "tt_25C_nn" and u["point"]["res"] == "typ" \
                    and u["point"]["draw"] == 4:
                u["measurements"]["rpull"] = 61e3
            return u
        bad = mb.monte_carlo(full_plan(override))["ge7_tt_25C_nn_typ"]
        self.assertEqual((bad["digest"]["rpull"]["n"], bad["digest"]["rpull"]["max"]), (N - 1, 35e3))
        self.assertEqual(bad["witness"]["w_rp"]["n"], N - 1)


class Collect(unittest.TestCase):
    def test_collect_reads_both_streams_and_the_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            gen = tmp / "gen"
            mb.generate(gen, {"ge6"})
            out = tmp / "out"
            ids = [f"ge6_tt_25C_nn_typ_mm_s{i:04d}" for i in range(3)]
            for i, uid in enumerate(ids):
                (out / uid).mkdir(parents=True)
                text = "banner\n" + "".join(f"m_{name} = {measurements('ge6')[name]:.10e}\n"
                                             for name in mb.measurements_of("ge6"))
                (out / uid / "stdout.bin").write_text(text)
                (out / uid / "stderr.bin").write_text("" if i != 1 else "doAnalyses: TRAN: Timestep too small\n")
            report = tmp / "report.json.gz"
            with gzip.open(report, "wt") as fh:
                json.dump({"units": [{"id": u, "status": "pass" if i != 2 else "timeout"} for i, u in enumerate(ids)],
                           "environment": {}}, fh)
            collected = mb.collect(gen, [(out, report)])
        by_id = {r["id"]: r for r in collected["results"]}
        self.assertEqual(len(collected["results"]), 3)
        self.assertTrue(by_id[ids[0]]["ran"] and by_id[ids[0]]["pass"])
        self.assertEqual((by_id[ids[1]]["ran"], by_id[ids[1]]["simulator_errors"]),
                         (False, ["stderr: doAnalyses: TRAN: Timestep too small"]))


class Record(unittest.TestCase):
    def test_pass_record(self):
        results = full_plan()
        mc = mb.monte_carlo(results)
        text = mb.record_text(Path("/x/20261225-000000-abc1234"), len(results) - CTL_UNITS, mc, prov(), ["klt sim x"], [])
        self.assertIn("**Status**: pass (exploratory: limits are proposed)", text)
        self.assertIn("sha256 `" + g.design_sha256() + "`", text)
        self.assertIn("met at every draw", text)
        planned = 18 * N
        self.assertIn(f"{len(results) - CTL_UNITS} of {planned} mismatch draws came back; 0 over a limit; "
                      "0 came back without a complete result; 0 not run.", text)
        self.assertIn("## NC.5: replay and plain control", text)
        self.assertEqual(text.count("| pass |"), 36)       # eighteen digests, eighteen NC.5 rows
        self.assertIn("None: every draw met every limit at every point.", text)
        self.assertIn("```\\nklt sim x\\n```".replace("\\n", "\n"), text)
        self.assertNotIn("## Fleet", text)

    def test_failures_are_named_with_their_correction(self):
        def override(u):
            if u["group"] == "ge34" and u["point"]["corner"] == "ff_m40C_hh" and u["point"]["draw"] == 5:
                u.update(measurements={}, ran=False, simulator_errors=["stderr: tran simulation(s) aborted"])
            if u["group"] == "ge7" and u["point"]["res"] == "bcs" and u["point"]["corner"] == "ff_m40C_hh" \
                    and u["point"]["draw"] == 2:
                u["measurements"]["rpull"] = 2.4
            return u
        results = full_plan(override)
        mc = mb.monte_carlo(results)
        text = mb.record_text(Path("/x/20261225-000000-abc1234"), len(results) - CTL_UNITS, mc, prov(), [],
                              ["no job waited"])
        self.assertIn("**Status**: FAIL (exploratory: limits are proposed)", text)
        self.assertIn("FAILED: GE.3 and GE.4 at `ff_m40C_hh`, GE.7 at `ff_m40C_hh`, `res_bcs`", text)
        self.assertIn("Recorded as a failure under MC.6 (a draw that does not converge fails)", text)
        self.assertIn("`GE.7 pull resistance, low` measured 2.4 against the limit 20000", text)
        self.assertIn("## Fleet\n\n- no job waited", text)
        self.assertIn("- ESD diodes have no corner and no mismatch model", text)
        jobs = prov() | {"max_workers": 16, "jobs": [
            {"job_id": "klt-sim-1", "state": "done", "instance_type": "c7i.4xlarge", "runner_klt_version": "0.10.0",
             "pdk_stamp": "match", "capacity_wait": {"attempts": 1, "waited_s": 30.0}}]}
        text = mb.record_text(Path("/x/20261225-000000-abc1234"), len(results) - CTL_UNITS, mc, jobs, [], [])
        self.assertIn("- Fleet jobs: 1, on `c7i.4xlarge` (runner klt `0.10.0`, pool of `16` workers, PDK stamp match)", text)
        self.assertIn("1 job(s) re-launched, longest wait 30 s of the 600 s asked", text)

    def test_draws_table_lists_every_unit_by_seed(self):
        results = full_plan()[:3] + full_plan()[-2:]
        rows = [r.split("\t") for r in mb.draws_tsv(results).strip().split("\n")]
        self.assertEqual(rows[0][:7], ["group", "corner", "res", "mode", "seed", "status", "pass"])
        self.assertEqual(len(rows), 6)
        self.assertEqual([r[4] for r in rows[1:]], sorted(r[4] for r in rows[1:]))
        self.assertIn("m_rpull", rows[0])
        self.assertEqual(rows[-1][3], "plain")

    def test_draws_table_holds_the_values_of_every_group(self):
        results = full_plan()
        aborted = pick(results, kind="mm", group="ge34", corner="ff_125C_hh", draw=5)[0]
        aborted.update(measurements={}, ran=False)
        aborted["pass"] = False
        header, *rows = [r.split("\t") for r in mb.draws_tsv(results).rstrip("\n").split("\n")]
        table = {(r[0], r[1], r[2], r[3], int(r[4])): dict(zip(header, r)) for r in rows}
        self.assertEqual(len(table), len(results))
        for u in results:
            p = u["point"]
            row = table[u["group"], p["corner"], p["res"], u["kind"], p["seed"]]
            cells = {k[2:]: float(v) for k, v in row.items() if k.startswith("m_") and v != ""}
            self.assertEqual(cells, u["measurements"])
        self.assertEqual({u["group"] for u in results if u["measurements"]}, set(mb.GROUPS))

    def test_nodeset_prose_matches_the_committed_tables(self):
        """The figures quoted for the latch nodeset are those of the two records' tables."""
        def pull_draws(record):
            with gzip.open(SIM / "gpio-mc" / "records" / record / "draws.tsv.gz", "rt") as f:
                header, *rows = [line.rstrip("\n").split("\t") for line in f]
            table = (dict(zip(header, r)) for r in rows)
            return {(r["corner"], r["res"], r["seed"]): r for r in table if r["group"] == "ge7" and r["mode"] == "mm"}

        before, after = pull_draws("20261224-230836-2c98491"), pull_draws("20261224-233048-e95a663")
        bad = [float(r["m_rpull"]) for r in before.values() if r["pass"] != "1"]
        count = f"{len(bad)} of"
        span = f"{min(bad):.1f} Ω to {max(bad):.1f} Ω"
        root = SIM.parent
        docs = [root / "design" / "README.md", SIM / "gpio-mc" / "README.md",
                *sorted((SIM / "gpio-mc" / "records").glob("*/record.md"))]
        for doc in docs:
            text = " ".join(doc.read_text(encoding="utf-8").split())
            self.assertRegex(text, rf"{count} (the first )?14,400 pull draws", doc)
            self.assertIn(span, text, doc)
        drift = [abs(float(r["m_rpull"]) / float(after[k]["m_rpull"]) - 1) for k, r in before.items() if r["pass"] == "1"]
        self.assertLessEqual(max(drift), 5.4e-4)
        self.assertEqual(sum(d > 0 for d in drift), 2153)

    def test_environment_reads_split_and_single_reports(self):
        reports = [
            {"environment": {"engine_version": "47", "klt_version": "0.10.0", "max_workers": 16, "remote": {
                "shards": [{"job_id": "j1", "state": "collected", "worker_pdk": {"variant": "ihp-sg13g2"},
                            "pdk_stamp_comparison": {"status": "match"},
                            "capacity_wait": {"attempts": 0, "waited_s": 0.0},
                            "remote": {"state": "done", "instance_type": "c7i.4xlarge", "elapsed_seconds": 120.0,
                                       "runner_klt_version": "0.10.0"}}]}}},
            {"environment": {"engine_version": "47", "klt_version": "0.10.0", "max_workers": 16, "remote": {
                "job_id": "j2", "state": "done", "instance_type": "c7i.4xlarge", "runner_klt_version": "0.10.0",
                "worker_environment": {"pdk": {"variant": "ihp-sg13g2", "install": {"version": "0.3.0"}}}}}},
        ]
        env = mb.environment(reports)
        self.assertEqual([j["job_id"] for j in env["jobs"]], ["j1", "j2"])
        self.assertEqual((env["jobs"][0]["state"], env["jobs"][0]["instance_type"], env["jobs"][0]["pdk_stamp"]),
                         ("done", "c7i.4xlarge", "match"))
        self.assertEqual(env["worker_pdk"], {"variant": "ihp-sg13g2"})
        self.assertEqual(mb._pdk_summary(None), "not recorded")
        self.assertEqual(mb._pdk_summary(reports[1]["environment"]["remote"]["worker_environment"]["pdk"]),
                         {"variant": "ihp-sg13g2", "release": "0.3.0", "stamp": None, "root": None})


if __name__ == "__main__":
    unittest.main()
