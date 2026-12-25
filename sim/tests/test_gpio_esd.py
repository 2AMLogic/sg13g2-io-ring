"""Hermetic tests of the TB.2 bench (sim/gpio-esd): no PDK, no ngspice, no fleet."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gpio-esd"))

import esd_bench as eb  # noqa: E402

DEVS = eb.devices()


def healthy(pol: str) -> dict:
    """A measurement set that meets every check."""
    m = {name: 0.0 for name in eb.required(len(DEVS))}
    m.update(tlast=eb.STOP_S, q_src=71.5e-9 if pol == "pos" else -71.5e-9, q_dpu=60e-9, q_dpl=60e-9,
             q_clamp=71e-9, vpad_w_max=4.0 if pol == "pos" else 0.0,
             vpad_w_min=0.0 if pol == "pos" else -1.2, vrail_w_max=2.8)
    return m


def text_of(m: dict) -> str:
    return "".join(f"m_{k} = {v:.10e}\n" for k, v in m.items())


def failed(entry: dict) -> list[str]:
    return [c["check"] for c in entry["checks"] if not c["pass"]]


class Plan(unittest.TestCase):
    def test_counts_and_points(self):
        groups = eb.plan()
        self.assertEqual({k: len(v) for k, v in groups.items()}, {"tb2": 54, "nc3": 6, "diag": 12})
        points = {(u.point["pol"], u.point["proc"], u.point["temp_c"], u.point["res"], u.point["cap"])
                  for u in groups["tb2"]}
        self.assertEqual(len(points), 54)

    def test_both_cells_devices_are_checked(self):
        names = {d["instance"] for d in DEVS}
        self.assertLessEqual({"xclamp.xclamp", "xclamp.xpdrv", "xclamp.xndrv", "xdut.xsla.xmp_pad"}, names)

    def test_fixture(self):
        pos = eb.deck("tt", 25, "typ", "typ", "pos")
        neg = eb.deck("tt", 25, "typ", "typ", "neg")
        self.assertIn("Iesd 0 padf pwl(0 0 10n 1.3 110n 0)", pos)
        self.assertIn("Iesd padf 0 pwl(", neg)
        self.assertIn("Xdut pad din vss vss vss vss vdd vss vddio vssio io_gpio", pos)
        sources = [line.split()[0] for line in pos.splitlines() if line[:1] in "VI"]
        self.assertEqual(sources, ["Vssio", "Iesd", "Vpad"])       # no rail source, only VSSIO grounded
        self.assertNotIn("altermod", pos)

    def test_only_diag_units_alter_models(self):
        groups = eb.plan()
        for unit in groups["tb2"] + groups["nc3"]:
            self.assertNotIn("altermod", unit.deck, unit.id)
        for unit in groups["diag"]:
            self.assertIn("altermod", unit.deck, unit.id)
        for unit in groups["nc3"]:
            self.assertIn("wc=400u", unit.deck)


class Grading(unittest.TestCase):
    def test_healthy_passes_both_polarities(self):
        for pol in eb.POLARITIES:
            entry = eb.grade("pass", text_of(healthy(pol)), pol, DEVS)
            self.assertTrue(entry["complete"])
            self.assertEqual(failed(entry), [])

    def test_each_path_and_pad_limit_fails_alone(self):
        for pol, key, value, check in (
                ("pos", "q_dpu", 1e-9, "path charge, upper primary diode"),
                ("pos", "q_clamp", 1e-9, "path charge, clamp channel"),
                ("pos", "vrail_w_max", 4.2, "ESD.5 rail peak 0-110 ns"),
                ("pos", "vpad_w_max", 5.2, "ESD.11 PAD maximum 0-110 ns"),
                ("neg", "q_dpl", 1e-9, "path charge, lower primary diode"),
                ("neg", "vpad_w_min", -2.2, "ESD.11 PAD minimum 0-110 ns")):
            m = healthy(pol)
            m[key] = value
            self.assertEqual(failed(eb.grade("pass", text_of(m), pol, DEVS)), [check])

    def test_gate_ceiling_depends_on_the_window(self):
        i = next(n for n, d in enumerate(DEVS) if d["model"].startswith("sg13_hv"))
        m = healthy("pos")
        m[f"d{i}_vgs_w_max"] = 3.8                       # inside the 4.0 V pulse allowance
        self.assertEqual(failed(eb.grade("pass", text_of(m), "pos", DEVS)), [])
        m[f"d{i}_vgs_p_min"] = -3.4                      # outside the window the ceiling is 3.30 V
        self.assertEqual(failed(eb.grade("pass", text_of(m), "pos", DEVS)),
                         ["ESD.6 sg13_hv gate, 110 ns-1 us"])

    def test_incomplete_transient_fails_and_grades_nothing(self):
        m = healthy("pos")
        m["tlast"] = 136e-9
        text = text_of(m) + "doAnalyses: TRAN:  Timestep too small; time = 1.36e-07\n"
        entry = eb.grade("pass", text, "pos", DEVS)
        self.assertFalse(entry["complete"])
        self.assertFalse(entry["pass"])
        self.assertNotIn("checks", entry)
        self.assertIn("q_dpu", entry["window_only"])

    def test_missing_measurement_is_not_a_pass(self):
        m = healthy("neg")
        del m["q_dpl"]
        entry = eb.grade("pass", text_of(m), "neg", DEVS)
        self.assertFalse(entry["complete"])
        self.assertFalse(entry["pass"])


if __name__ == "__main__":
    unittest.main()
