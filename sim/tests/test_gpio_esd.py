"""Hermetic tests of the TB.2 bench (sim/gpio-esd): no PDK, no ngspice, no fleet."""

import gzip
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gpio-esd"))

import esd_bench as eb  # noqa: E402

DEVS = eb.devices()
RECOVERY_MESSAGES = (
    'Warning: singular matrix: check node vddio\n'
    'Note: Starting dynamic gmin stepping\n'
    'Trying gmin = 1.0000E-03 Note: One successful gmin step\n'
    'Trying gmin = 1.0000E-04 Note: One successful gmin step\n'
    'Note: Dynamic gmin stepping completed\n'
)


def healthy(pol: str) -> dict:
    """A measurement set that meets every check."""
    m = {name: 0.0 for name in eb.required(len(DEVS))}
    m.update(tlast=eb.STOP_S, q_src=71.5e-9 if pol == "pos" else -71.5e-9, q_dpu=60e-9, q_dpl=60e-9,
             q_clamp=71e-9, vpad_w_max=4.0 if pol == "pos" else 0.0,
             vpad_w_min=0.0 if pol == "pos" else -1.2, vrail_w_max=2.8)
    return m


def text_of(m: dict) -> str:
    return "".join(f"m_{k} = {v:.10e}\n" for k, v in m.items())


def grade(status: str, stdout: str, pol: str = "pos", **streams) -> dict:
    """``eb.grade`` as ``collect`` feeds it: the parsed stdout, and the stream itself."""
    return eb.grade(status, eb.parse_measurements(stdout), pol, DEVS, stdout=stdout, **streams)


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

    def test_request_states_its_own_job_bound(self):
        units = [u for group in eb.plan().values() for u in group]
        request = eb.request_for(units)
        waves = -(-len(units) // request["options"]["max_workers"])
        self.assertEqual({u.timeout_s for u in units}, {eb.UNIT_TIMEOUT_S})
        self.assertEqual(request["batch"], {"job_timeout_s": eb.JOB_TIMEOUT_S})
        self.assertGreaterEqual(eb.JOB_TIMEOUT_S, waves * eb.UNIT_TIMEOUT_S)   # every wave at its bound fits


class Grading(unittest.TestCase):
    def test_healthy_passes_both_polarities(self):
        for pol in eb.POLARITIES:
            entry = grade("pass", text_of(healthy(pol)), pol)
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
            self.assertEqual(failed(grade("pass", text_of(m), pol)), [check])

    def test_gate_ceiling_depends_on_the_window(self):
        i = next(n for n, d in enumerate(DEVS) if d["model"].startswith("sg13_hv"))
        m = healthy("pos")
        m[f"d{i}_vgs_w_max"] = 3.8                       # inside the 4.0 V pulse allowance
        self.assertEqual(failed(grade("pass", text_of(m))), [])
        m[f"d{i}_vgs_p_min"] = -3.4                      # outside the window the ceiling is 3.30 V
        self.assertEqual(failed(grade("pass", text_of(m))),
                         ["ESD.6 sg13_hv gate, 110 ns-1 us"])

    def test_incomplete_transient_fails_and_grades_nothing(self):
        m = healthy("pos")
        m["tlast"] = 136e-9
        text = text_of(m) + "doAnalyses: TRAN:  Timestep too small; time = 1.36e-07\n"
        entry = grade("pass", text)
        self.assertFalse(entry["complete"])
        self.assertFalse(entry["pass"])
        self.assertNotIn("checks", entry)
        self.assertIn("q_dpu", entry["window_only"])
        self.assertEqual(entry["reason"], "`timestep too small` at 136.0 ns")

    def test_abort_reason_comes_from_stderr_and_names_the_node(self):
        # ngspice-47 prints the aborted analysis on stderr; the control block
        # still runs, so the measurements and `m_tlast` are in stdout.
        m = healthy("pos")
        m["tlast"] = 1.3610157028e-07
        stderr = ('doAnalyses: TRAN:  Timestep too small; time = 1.36102e-07, timestep = 6.25e-23:'
                  ' trouble with node "vssio#branch"\n\ntran simulation(s) aborted\n')
        entry = grade("pass", text_of(m), stderr=RECOVERY_MESSAGES + stderr)
        self.assertFalse(entry["complete"])
        self.assertNotIn("checks", entry)
        self.assertEqual(entry["reason"], "`timestep too small` at 136.1 ns on `vssio#branch`")
        self.assertTrue(any("Timestep too small" in line for line in entry["errors"]))

        # A display cap on earlier errors must not hide the detailed abort reason.
        stdout = text_of(m) + "Error: earlier measurement failed\n" * 5
        capped = grade("pass", stdout, stderr=stderr)
        self.assertEqual(len(capped["errors"]), 4)
        self.assertEqual(capped["reason"], entry["reason"])

    def test_recovery_messages_keep_electrical_failures(self):
        m = healthy("pos")
        m.update(q_dpu=1e-9, q_clamp=1e-9, vrail_w_max=4.2, vpad_w_max=5.2)
        text = text_of(m)
        expected = failed(grade("pass", text))
        self.assertEqual(len(expected), 4)
        entry = grade("pass", text, stderr=RECOVERY_MESSAGES)
        self.assertTrue(entry["complete"])
        self.assertEqual(entry["errors"], [])
        self.assertEqual(failed(entry), expected)

    def test_late_fatal_diagnostics_in_either_stream(self):
        text = text_of(healthy("pos"))
        for diagnostic in ("Error: measure m_tlast failed", "meas tran m_tlast failed!",
                           "tran simulation(s) aborted"):
            for stream in ("stdout", "stderr"):
                with self.subTest(diagnostic=diagnostic, stream=stream):
                    log = RECOVERY_MESSAGES + diagnostic + "\n"
                    stdout, stderr = (text + log, "") if stream == "stdout" else (text, log)
                    entry = grade("pass", stdout, stderr=stderr)
                    self.assertFalse(entry["complete"])
                    self.assertNotIn("checks", entry)
                    self.assertEqual(entry["reason"], diagnostic)

    def test_timed_out_unit_fails_and_says_so(self):
        entry = grade("timeout", "", timed_out=True)
        self.assertFalse(entry["complete"])
        self.assertFalse(entry["pass"])
        self.assertEqual(entry["reason"], f"killed at the {eb.UNIT_TIMEOUT_S} s unit timeout")

    def test_a_run_with_no_reason_is_not_called_complete(self):
        entry = grade("error", text_of(healthy("pos")))
        self.assertFalse(entry["complete"])
        self.assertEqual(entry["reason"], "status `error`, no reason reported")


def deck_digest(gen: Path, uid: str) -> str:
    groups = json.loads((gen / "manifest.json").read_text())["groups"]
    return next(u["deck_sha256"] for units in groups.values() for u in units if u["id"] == uid)


def write_trace(unit_dir: Path) -> None:
    (unit_dir / "out").mkdir()
    (unit_dir / "out" / "trace.csv").write_text("0 0\n")


class Record(unittest.TestCase):
    """The record names where an incomplete run stopped and why, and a unit that
    did not come back as not run."""

    POINT = {"proc": "tt", "temp_c": 25, "pol": "pos", "res": "typ", "cap": "typ"}

    def entry(self, **fields) -> dict:
        base = {"id": "tb2_pos_tt_25C_typ_typ", "group": "tb2", "point": self.POINT, "status": "error",
                "complete": False, "pass": False, "tlast_s": None, "window_only": {}}
        base.update(fields)
        return base

    def test_path_table_separates_aborted_timed_out_and_not_run(self):
        import esd_record as er
        rows = er.path_rows([self.entry(tlast_s=136.1e-9, reason="`timestep too small` at 136.1 ns"),
                             self.entry(timed_out=True, reason="killed at the 300 s unit timeout"),
                             self.entry(status=None, reason="no result returned")])
        self.assertEqual([row[-1] for row in rows],
                         ["no, stops at 136 ns", "no, killed at the 300 s unit timeout", "not run"])

    def test_missing_measurement_is_not_a_pass(self):
        m = healthy("neg")
        del m["q_dpl"]
        entry = grade("pass", text_of(m), "neg")
        self.assertFalse(entry["complete"])
        self.assertFalse(entry["pass"])

    def test_run_sh_collect_archives_generated_decks_and_writes_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp) / "scratch"
            record = Path(tmp) / "record"
            env = {**os.environ, "ESD_CELL": "io_gpio", "GPIO_ESD_SCRATCH": str(scratch), "GPIO_ESD_RECORD": str(record)}
            script = eb.HERE / "run.sh"
            subprocess.run([script, "gen"], env=env, check=True, capture_output=True, text=True)

            uid = "tb2_pos_tt_25C_typ_typ"
            out = scratch / "out"
            unit_dir = out / "all" / uid
            unit_dir.mkdir(parents=True)
            m = healthy("pos")
            m["vpad_w_max"] = 5.2
            (unit_dir / "stdout.bin").write_text(text_of(m))
            (unit_dir / "stderr.bin").write_text(RECOVERY_MESSAGES)
            write_trace(unit_dir)
            (out / "all.log").write_text("fixture report\n")
            with gzip.open(out / "all.report.json.gz", "wt") as report:
                json.dump({"units": [{"id": uid, "status": "pass",
                                      "deck_sha256": deck_digest(scratch / "gen", uid)}]}, report)

            result = subprocess.run([script, "collect"], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            decks = {deck.name: deck.read_bytes() for deck in (record / "decks").glob("*.spice")}
            self.assertEqual(set(decks), {"tb2_pos_tt_25C_typ_typ.spice", "tb2_neg_tt_25C_typ_typ.spice",
                                          "nc3_pos_tt_25C_typ_typ.spice", "diag_rs0_pos_tt_25C.spice",
                                          "diag_tt1p_pos_tt_25C.spice"})
            for name, data in decks.items():
                self.assertEqual(data, (scratch / "gen" / name).read_bytes(), name)
            results = json.loads((record / "results.json").read_text())["results"]
            self.assertEqual(len(results), 72)
            entry = next(r for r in results if r["id"] == uid)
            self.assertTrue(entry["complete"])
            self.assertEqual(failed(entry), ["ESD.11 PAD maximum 0-110 ns"])
            with gzip.open(record / "measurements.json.gz", "rt") as archive:
                self.assertEqual(json.load(archive), {uid: m})
            self.assertIn("**Status**: FAIL", (record / "record.md").read_text())

    def collect_one(self, unit: dict, streams: dict) -> tuple[dict, str]:
        """Collect a one-unit report; the unit's entry and the rendered record."""
        with tempfile.TemporaryDirectory() as tmp:
            gen, out, record = (Path(tmp) / name for name in ("gen", "out", "record"))
            eb.generate(gen)
            uid = "tb2_pos_tt_25C_typ_typ"
            (out / uid).mkdir(parents=True)
            for name, data in streams.items():
                (out / uid / name).write_text(data)
            write_trace(out / uid)
            report = Path(tmp) / "report.json"
            report.write_text(json.dumps({"units": [{"id": uid, "deck_sha256": deck_digest(gen, uid), **unit}]}))
            eb.main(["esd_bench.py", "collect", str(gen), str(record), f"{out}={report}"])
            results = json.loads((record / "results.json").read_text())["results"]
            return next(r for r in results if r["id"] == uid), (record / "record.md").read_text()

    def test_absent_stream_is_incomplete_and_named_but_an_empty_one_passes(self):
        streams = {"stdout.bin": text_of(healthy("pos")), "stderr.bin": ""}
        entry, _ = self.collect_one({"status": "pass"}, streams)
        self.assertTrue(entry["complete"])
        self.assertTrue(entry["pass"])
        for name in streams:
            with self.subTest(absent=name):
                entry, record = self.collect_one({"status": "pass"},
                                                 {k: v for k, v in streams.items() if k != name})
                self.assertFalse(entry["complete"])
                self.assertFalse(entry["pass"])
                self.assertNotIn("checks", entry)
                self.assertEqual(entry["reason"], f"missing `{name}`")
                self.assertIn(f"(missing `{name}`)", record)

    def test_whole_job_timeout_is_stated_and_not_called_a_unit_timeout(self):
        diagnostic = {"severity": "error", "code": "batch_job_timeout",
                      "message": "batch job klt-sim-0 finished 'timeout' (exit 124)"}
        unit = {"status": "error", "timed_out": False, "diagnostics": [diagnostic]}
        cause = "`batch_job_timeout`: batch job klt-sim-0 finished 'timeout' (exit 124)"
        entry, record = self.collect_one(unit, {"stdout.bin": "", "stderr.bin": ""})
        self.assertEqual(entry["reason"], cause)
        self.assertIn(cause, record)
        self.assertNotIn("unit timeout", entry["reason"])
        entry, _ = self.collect_one(unit, {})
        self.assertEqual(entry["reason"], f"{cause}; missing `stdout.bin`, `stderr.bin`")
        # A cause in the unit's own streams comes before the report's diagnostic.
        entry, _ = self.collect_one(unit, {"stdout.bin": "", "stderr.bin": "tran simulation(s) aborted\n"})
        self.assertEqual(entry["reason"], "tran simulation(s) aborted")

    def test_results_match_the_archived_inputs_when_the_scratch_inputs_change(self):
        """The scratch manifest and reports are replaced just before or just after grading."""
        collect = eb.collect
        for cell in (eb.GPIO, *eb.ANALOG):
            for names in (("one.json",), ("one.json.gz",), ("one.json", "two.json.gz")):
                for when in ("before", "after"):
                    with self.subTest(cell=cell, reports=names, replaced=when), tempfile.TemporaryDirectory() as tmp:
                        root = Path(tmp)
                        gen, record = root / "gen", root / "record"
                        planned = eb.generate(gen, cell)["groups"]["tb2"][:len(names)]
                        uids = [unit["id"] for unit in planned]
                        pairs = []
                        for name, unit in zip(names, planned):
                            report = root / name
                            text = json.dumps({"units": [{"id": unit["id"], "status": "pass",
                                                          "deck_sha256": unit["deck_sha256"]}]}).encode()
                            report.write_bytes(gzip.compress(text) if report.suffix == ".gz" else text)
                            pairs.append((root / f"out-{name}", report))
                        manifest = (gen / "manifest.json").read_bytes()
                        reports = [report.read_bytes() for _, report in pairs]

                        def replace():
                            (gen / "manifest.json").write_bytes(manifest + b"\n")
                            for _, report in pairs:
                                empty = b'{"units": []}'
                                report.write_bytes(gzip.compress(empty) if report.suffix == ".gz" else empty)

                        def racing(*args):
                            if when == "before":
                                replace()
                            payload = collect(*args)
                            replace()
                            return payload

                        with mock.patch.object(eb, "collect", racing):
                            eb.publish_record(gen, record, pairs)
                        data = json.loads((record / "results.json").read_text())
                        self.assertEqual([r["id"] for r in data["results"] if r["status"] is not None], uids)
                        self.assertEqual((record / "manifest.json").read_bytes(), manifest)
                        self.assertEqual(data["manifest"]["manifest_sha256"],
                                         eb.cb.sha256_file(record / "manifest.json"))
                        folders = [record / "klt"] if len(names) == 1 else [record / "klt" / "1", record / "klt" / "2"]
                        self.assertEqual([(d / name).read_bytes() for d, name in zip(folders, names)], reports)

    def test_colliding_archive_names_publish_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gen, out = root / "gen", root / "out"
            eb.generate(gen)
            (root / "out.log").write_text("fleet log\n")
            (root / "in").mkdir()
            for name in ("all.request.json.gz", "out.log"):
                with self.subTest(report=name):
                    report = root / "in" / name
                    data = b'{"units": []}'
                    report.write_bytes(gzip.compress(data) if report.suffix == ".gz" else data)
                    with self.assertRaisesRegex(FileExistsError, f"overwrite the archived {name}"):
                        eb.main(["esd_bench.py", "collect", str(gen), str(root / "records" / "r"), f"{out}={report}"])
                    self.assertEqual(list((root / "records").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
