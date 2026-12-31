"""Hermetic tests of the launch sequence the TB.5 and TB.6 entry points share
(sim/batch_launch.sh). Each entry point runs from outside its checkout, on a copy
of `sim/` and `design/` that is its own git repository, against a stub `klt` and
its real generator and collector. No PDK, no ngspice, no fleet."""

import gzip
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

#: What each entry point submits to the fleet and runs locally, in order.
FLEET = {"gpio-dc": ["drive_hh", "drive_ll", "drive_nn", "force_hh", "force_ll", "force_nn",
                     "ge9_hh", "ge9_hl", "ge9_lh", "ge9_ll", "ge9_nn"],
         "gpio-tran": ["ramp_ll", "ramp_nn", "ramp_hh"]}
LOCAL = {"gpio-dc": ["ctl4_hl", "nc4_hl"],
         "gpio-tran": ["tog_out_ll", "tog_in_ll", "tog_out_hl", "tog_in_hl"]}
IN_FLIGHT = {"gpio-dc": "4", "gpio-tran": "3"}
#: the environment variable that overrides each default
IN_FLIGHT_VAR = {"gpio-dc": "GPIO_DC_MAX_IN_FLIGHT", "gpio-tran": "GPIO_TRAN_MAX_IN_FLIGHT"}
#: points of one report, by the prefix of the request's name
POINTS = {"drive": 15, "force": 45, "ge9": 15, "ctl4": 1, "nc4": 1, "ramp": 15, "tog": 1}
#: how each collector names a local request that left no report
LOCAL_MISSING = {"gpio-dc": "single point, run on the launching host; it did not finish",
                 "gpio-tran": "single points, run on the launching host; they did not finish"}

#: The stub on PATH as `klt`. It simulates nothing: `sim` answers from the
#: request it is given, with one passing corner per point and every measurement
#: inside its limits (0 where there are none, an empty crossing series).
STUB_KLT = r'''#!/usr/bin/env python3
"""A stub `klt` for the launcher tests.

STUB_KLT_LOG          every invocation is appended as one JSON line
STUB_KLT_SET_RC       the exit status of a batch set (0)
STUB_KLT_SET_STDERR   what the batch set prints on stderr
STUB_KLT_UNLAUNCHED   comma-separated requests the batch set writes no report
                      for, each a `not_launched` entry of its set report; `*`
                      is every one, with no error named
STUB_KLT_FAIL_LOCAL   comma-separated requests whose local run fails, with no
                      report
"""
import gzip
import hashlib
import json
import os
import sys
from pathlib import Path


def value(argv, flag):
    """The argument after `flag` in `argv`; None when `flag` is absent."""
    return argv[argv.index(flag) + 1] if flag in argv else None


def design_sha256(request):
    """The sha256 of the design netlist in the request's repository."""
    for parent in request.resolve().parents:
        design = parent / "design" / "io_gpio.spice"
        if design.is_file():
            return hashlib.sha256(design.read_bytes()).hexdigest()
    return "0" * 64


def inside(measurement, rails):
    """A value inside the measurement's limits: halfway between a lower and an
    upper bound, twice a lower bound, half an upper bound, else 0."""
    limits = measurement.get("limits") or {}

    def bound(which):
        return (limits[which]["fraction"] * rails[limits[which]["frac_of"]]
                if isinstance(limits[which], dict) else limits[which])

    if "min" in limits and "max" in limits:
        return (bound("min") + bound("max")) / 2
    return bound("min") * 2 if "min" in limits else bound("max") / 2 if "max" in limits else 0.0


def report(request):
    """A passing report of `request`."""
    req = json.loads(request.read_text(encoding="utf-8"))
    declared = [(m, None) for m in req.get("measurements", [])]
    declared += [(m, step["name"]) for step in req.get("analysis_steps", []) for m in step["measurements"]]
    corners = req["corners"]
    out = []
    for process in corners["process"]:
        for temperature in corners["temperature_c"]:
            for i in range(len(corners["supply_v"]["vvdd"])):
                rails = {k: v[i] for k, v in corners["supply_v"].items()}
                measurements = []
                for m, step in declared:
                    entry = {"name": f"{step}.{m['name']}" if step else m["name"], "unit": m.get("unit"),
                             "value": inside(m, rails)}
                    if "crossings" in m:
                        entry.update(value=0, crossings={"times": [], "edges": []})
                    measurements.append(entry)
                out.append({"corner_id": f"{process['name']}_{temperature:g}_{i}", "process": process["name"],
                            "supply_v": rails, "temperature_c": temperature, "status": "pass",
                            "measurements": measurements})
    return {"schema_version": 1, "status": "pass", "netlist": {"path": req["netlist"], "scope": "repo"},
            "environment": {"engine": "ngspice", "engine_version": "47",
                            "backend": {"resolved": "stub"},
                            "netlist_closure": [{"path": "design/io_gpio.spice", "scope": "repo",
                                                 "sha256": design_sha256(request)}]},
            "provenance": {"klt_version": "0.0.0-stub"}, "corners": out}


def main():
    argv = sys.argv[1:]
    with open(os.environ["STUB_KLT_LOG"], "a", encoding="utf-8") as log:
        log.write(json.dumps({"argv": argv, "cwd": os.getcwd(),
                              "env": {k: os.environ.get(k) for k in ("PDK_ROOT", "PDK", "KLT_SIM_BACKEND")}}) + "\n")
    if argv == ["--version"]:
        print("klt 0.0.0-stub")
        return 0
    if "--batch-set" in argv:
        requests = [Path(a) for a in argv[argv.index("--batch-set") + 1:] if a.endswith(".json")]
        out = Path(value(argv, "-o"))
        rc = int(os.environ.get("STUB_KLT_SET_RC", "0"))
        unlaunched = os.environ.get("STUB_KLT_UNLAUNCHED", "")
        sys.stderr.write(os.environ.get("STUB_KLT_SET_STDERR", ""))
        entries = []
        for path in requests:
            if unlaunched == "*" or path.stem in filter(None, unlaunched.split(",")):
                entries.append({"request": path.name, "status": "error", "exit_code": 4,
                                "error": {"code": "not_launched", "message": "accepted but not launched"}
                                if unlaunched != "*" else None})
                continue
            (out / path.stem).mkdir(parents=True, exist_ok=True)
            (out / path.stem / "report.json").write_text(json.dumps(report(path)), encoding="utf-8")
            entries.append({"request": path.name, "status": "pass", "exit_code": 0, "error": None,
                            "report": f"klt/{path.stem}/report.json"})
        print(json.dumps({"schema_version": 1, "status": "error" if rc else "pass", "request_count": len(requests),
                          "max_in_flight": int(value(argv, "--max-in-flight")), "requests": entries}))
        return rc
    request = Path(argv[1])
    Path(value(argv, "-o")).mkdir(parents=True, exist_ok=True)
    if request.stem in filter(None, os.environ.get("STUB_KLT_FAIL_LOCAL", "").split(",")):
        sys.stderr.write(f"klt sim: {request.stem}: ngspice exited 1; no report\n")
        return 1
    text = json.dumps(report(request))
    Path(value(argv, "--report-out")).write_bytes(gzip.compress(text.encode("utf-8"), mtime=0))
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

#: Stands in for a bench's `gen_requests.py`, the real one moved to
#: `gen_requests_real.py` beside it (the collector imports the module by name).
#: STUB_GENERATOR is `fail`, or the comma-separated requests to write.
FIXTURE_GENERATOR = r'''#!/usr/bin/env python3
"""A stand-in for a bench's request generator."""
import importlib.util
import os
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("gen_requests_real", here / "gen_requests_real.py")
real = importlib.util.module_from_spec(spec)
spec.loader.exec_module(real)
globals().update({k: v for k, v in vars(real).items() if not k.startswith("__")})

if __name__ == "__main__":
    if os.environ["STUB_GENERATOR"] == "fail":
        print(sorted(real.REQUESTS)[0])
        sys.stderr.write("gen_requests: the design netlist changed under the request\n")
        raise SystemExit(1)
    print("\n".join(real.build(Path(sys.argv[1]), filter(None, os.environ["STUB_GENERATOR"].split(",")))))
'''


def checkout(root: Path, source: Path = REPO) -> Path:
    """A copy of `source`'s `sim/` (without its evidence) and `design/` under
    `root`, committed as its own git repository."""
    ignore = shutil.ignore_patterns("corners", "records", "__pycache__")
    copy = root / "checkout"
    shutil.copytree(source / "sim", copy / "sim", ignore=ignore)
    shutil.copytree(source / "design", copy / "design", ignore=ignore)
    git = ["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false"]
    environment = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    for command in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "checkout"]):
        subprocess.run(git + command, cwd=copy, env=environment, check=True, capture_output=True)
    return copy


def read_json(path: Path):
    """A JSON file, gzip-compressed or plain."""
    data = Path(path).read_bytes()
    if str(path).endswith(".gz"):
        data = gzip.decompress(data)
    return json.loads(data)


class EntryPoint(unittest.TestCase):
    """`run.sh` of one bench, run from outside its checkout."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.checkout = checkout(self.root)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        (self.bin / "klt").write_text(STUB_KLT, encoding="utf-8")
        (self.bin / "klt").chmod(0o755)
        self.log = self.root / "klt.log"

    def launch(self, bench, *args, **env):
        """Run the entry point of `bench` from `self.root`, with the stub `klt`
        first on PATH, a bare environment plus `env`, and `args` for collect.py:
        (the process, the stub's invocations in order)."""
        environment = {"PATH": f"{self.bin}:{os.environ['PATH']}", "HOME": str(self.root / "home"),
                       "STUB_KLT_LOG": str(self.log), **env}
        script = self.checkout / "sim" / bench / "run.sh"
        self.log.unlink(missing_ok=True)
        proc = subprocess.run([str(script), *args], cwd=self.root, env=environment, capture_output=True, text=True)
        calls = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()] if self.log.exists() else []
        return proc, calls

    def fixture_generator(self, bench):
        """Replace the bench's generator with the fixture."""
        generator = self.checkout / "sim" / bench / "gen_requests.py"
        generator.rename(generator.with_name("gen_requests_real.py"))
        generator.write_text(FIXTURE_GENERATOR, encoding="utf-8")

    @property
    def pdk_environment(self) -> dict:
        """The PDK variables every `klt` of a default run inherits."""
        return {"PDK_ROOT": f"{self.root}/home/share/pdk", "PDK": "ihp-sg13g2", "KLT_SIM_BACKEND": "batch"}

    def out(self, bench) -> Path:
        """The run directory of the one run of `bench`."""
        (record,) = sorted((self.checkout / "sim" / bench / "corners").iterdir())
        return record

    def records(self, bench) -> list:
        """The record files of `bench`."""
        return sorted((self.checkout / "sim" / bench / "records").glob("*.md"))

    def record(self, bench) -> str:
        """The Markdown of the one record of `bench`."""
        (record,) = self.records(bench)
        return record.read_text(encoding="utf-8")

    def batch_set(self, bench, out, in_flight=None):
        return ["sim", "--batch-set", *[f"{out}/{n}.json" for n in FLEET[bench]],
                "--max-in-flight", in_flight or IN_FLIGHT[bench], "--wait-for-capacity", "600",
                "-o", f"{out}/klt", "--format", "json"]

    def local_runs(self, bench, out, names=None):
        return [["sim", f"{out}/{n}.json", "--backend", "local", "-o", f"{out}/klt/{n}/art", "--format", "json",
                 "--report-out", f"{out}/klt/{n}/report.json.gz"] for n in names or LOCAL[bench]]

    def reports(self, path: Path) -> dict:
        """The reports under `path`, by request name, decompressed."""
        return {p.parent.name: read_json(p) for p in sorted(path.glob("*/report.json*"))}

    def test_defaults_submit_the_fleet_then_run_the_local_points_and_collect(self):
        for bench in FLEET:
            with self.subTest(bench=bench):
                proc, calls = self.launch(bench)
                out = self.out(bench)
                self.assertEqual((proc.returncode, proc.stderr), (0, ""))
                self.assertEqual(proc.stdout, f"record: {self.checkout}/sim/{bench}/records/{out.name}.md\n")
                self.assertEqual([c["argv"] for c in calls],
                                 [self.batch_set(bench, out)] + self.local_runs(bench, out) + [["--version"]])
                self.assertEqual([(c["cwd"], c["env"]) for c in calls],
                                 [(str(self.root), self.pdk_environment)] * len(calls))
                self.assertEqual((out / "requests.list").read_text().splitlines(), sorted(FLEET[bench] + LOCAL[bench]))
                files = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
                self.assertEqual(files - {"requests.list", "results.tsv"},
                                 {"klt/set-report.json", "klt/klt-sim.stderr"}
                                 | {f"klt/{n}/report.json.gz" for n in FLEET[bench] + LOCAL[bench]}
                                 | {f"klt/{n}/stdout" for n in LOCAL[bench]} | {f"klt/{n}/stderr" for n in LOCAL[bench]}
                                 | {f"{n}.{ext}" for n in FLEET[bench] + LOCAL[bench] for ext in ("json", "spice")})
                self.assertEqual(sorted(p.name for p in (out / "klt").iterdir() if (p / "art").is_dir()), sorted(LOCAL[bench]))
                self.assertEqual((out / "klt" / "klt-sim.stderr").read_text(), "")
                set_report = read_json(out / "klt" / "set-report.json")
                self.assertEqual((set_report["status"], set_report["max_in_flight"]),
                                 ("pass", int(IN_FLIGHT[bench])))
                self.assertEqual([r["request"] for r in set_report["requests"]], [f"{n}.json" for n in FLEET[bench]])
                reports = self.reports(out / "klt")
                self.assertEqual({n: len(r["corners"]) for n, r in reports.items()},
                                 {n: POINTS[next(p for p in POINTS if n.startswith(p))] for n in FLEET[bench] + LOCAL[bench]})
                for name in LOCAL[bench]:
                    self.assertEqual((out / "klt" / name / "stdout").read_text(), json.dumps(reports[name]) + "\n")
                    self.assertEqual((out / "klt" / name / "stderr").read_text(), "")
                self.assertEqual(self.record(bench).splitlines()[0], f"# {out.name}")
                self.assertIn("- Every request has a complete report.", self.record(bench))
                tsv = (out / "results.tsv").read_text().splitlines()
                self.assertEqual(tsv[0], "request\tpoint\tstatus\tmeasurement\tvalue\tlimit\tmargin")
                self.assertGreater(len(tsv), 100)

    def test_the_environment_overrides_and_the_collector_arguments_are_forwarded(self):
        for bench in FLEET:
            with self.subTest(bench=bench):
                overrides = {IN_FLIGHT_VAR[bench]: "2", "PDK_ROOT": "/elsewhere/pdk", "PDK": "another-pdk"}
                proc, calls = self.launch(bench, "--supersedes", "20260101-000000-abc", "--reason", "the up-shifter was re-sized", **overrides)
                out = self.out(bench)
                self.assertEqual((proc.returncode, proc.stderr), (0, ""))
                self.assertEqual([c["argv"] for c in calls],
                                 [self.batch_set(bench, out, "2")] + self.local_runs(bench, out) + [["--version"]])
                self.assertEqual([(c["cwd"], c["env"]) for c in calls],
                                 [(str(self.root), {"PDK_ROOT": "/elsewhere/pdk", "PDK": "another-pdk",
                                                    "KLT_SIM_BACKEND": "batch"})] * len(calls))
                self.assertIn("**Supersedes**: `20260101-000000-abc`. the up-shifter was re-sized", self.record(bench))

    def test_gpio_tran_toggle_timeout_override_reaches_the_requests(self):
        proc, _ = self.launch("gpio-tran", GPIO_TRAN_TOGGLE_TIMEOUT_S="300")
        self.assertEqual(proc.returncode, 0)
        for name in LOCAL["gpio-tran"]:
            self.assertEqual(read_json(self.out("gpio-tran") / f"{name}.json")["options"]["timeout_s"], 300.0)

    def test_a_refused_fleet_still_runs_the_local_points_collects_and_fails(self):
        for bench in FLEET:
            with self.subTest(bench=bench):
                refusal = "klt sim: waiting for capacity: launch refused [batch_no_capacity] -- shared vCPU budget exceeded\n"
                proc, calls = self.launch(bench, STUB_KLT_SET_RC="1", STUB_KLT_UNLAUNCHED="*", STUB_KLT_SET_STDERR=refusal)
                out = self.out(bench)
                self.assertEqual(proc.returncode, 1)
                self.assertEqual(proc.stderr,
                                 f"{bench}: batch set exited 1 (see {out}/klt/klt-sim.stderr); not falling back to local\n")
                self.assertIn(f"record: {self.checkout}/sim/{bench}/records/{out.name}.md", proc.stdout)
                self.assertEqual([c["argv"] for c in calls],
                                 [self.batch_set(bench, out)] + self.local_runs(bench, out) + [["--version"]])
                self.assertEqual((out / "klt" / "klt-sim.stderr").read_text(), refusal)
                self.assertEqual(read_json(out / "klt" / "set-report.json")["status"], "error")
                self.assertEqual(sorted(self.reports(out / "klt")), sorted(LOCAL[bench]))
                record = self.record(bench)
                self.assertIn("| not run |", record)
                self.assertIn("The batch fleet refused the launch (`batch_no_capacity`; see `klt/klt-sim.stderr`) "
                              "and the host rules forbid running the grid on the launching host.", record)
                self.assertIn(", ".join(f"`{n}`" for n in sorted(FLEET[bench])), record)

    def test_an_unlaunched_request_is_recorded_from_the_set_report(self):
        bench, unlaunched = "gpio-dc", FLEET["gpio-dc"][0]
        proc, calls = self.launch(bench, STUB_KLT_SET_RC="4", STUB_KLT_UNLAUNCHED=unlaunched)
        out = self.out(bench)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual([c["argv"] for c in calls],
                         [self.batch_set(bench, out)] + self.local_runs(bench, out) + [["--version"]])
        self.assertEqual((out / "klt" / "klt-sim.stderr").read_text(), "")
        self.assertNotIn(unlaunched, self.reports(out / "klt"))
        self.assertIn(f"No report for: `{unlaunched}`. The batch fleet accepted the jobs but launched none of these "
                      "within the capacity wait (`not_launched`; see `klt/set-report.json`)", self.record(bench))

    def test_a_failed_local_point_does_not_stop_the_run(self):
        for bench in FLEET:
            with self.subTest(bench=bench):
                failed = LOCAL[bench][-1]
                proc, calls = self.launch(bench, STUB_KLT_FAIL_LOCAL=failed)
                out = self.out(bench)
                self.assertEqual((proc.returncode, proc.stderr), (0, ""))
                self.assertEqual([c["argv"] for c in calls],
                                 [self.batch_set(bench, out)] + self.local_runs(bench, out) + [["--version"]])
                self.assertIn(f"klt sim: {failed}: ngspice exited 1; no report", (out / "klt" / failed / "stderr").read_text())
                self.assertEqual(set(self.reports(out / "klt")), set(FLEET[bench]) | (set(LOCAL[bench]) - {failed}))
                self.assertIn(f"No report for: `{failed}` ({LOCAL_MISSING[bench]}).", self.record(bench))

    def test_set_report_covering_all_missing_fleet_requests_takes_precedence_over_stderr(self):
        for bench in FLEET:
            with self.subTest(bench=bench):
                missing = sorted(FLEET[bench][:2])
                local = LOCAL[bench][0]
                proc, _ = self.launch(bench, STUB_KLT_SET_RC="4", STUB_KLT_UNLAUNCHED=",".join(missing),
                                      STUB_KLT_SET_STDERR="batch_no_capacity", STUB_KLT_FAIL_LOCAL=local)
                self.assertEqual(proc.returncode, 1)
                names = ", ".join(f"`{name}`" for name in missing)
                fleet_line = (f"- No report for: {names}. The batch fleet accepted the jobs but launched none of these "
                              "within the capacity wait (`not_launched`; see `klt/set-report.json`), and the host rules "
                              "forbid running the grid on the launching host.")
                local_line = f"- No report for: `{local}` ({LOCAL_MISSING[bench]})."
                lines = [line for line in self.record(bench).splitlines() if line.startswith("- No report for:")]
                self.assertEqual(lines, [local_line, fleet_line] if bench == "gpio-dc" else [fleet_line, local_line])

    def test_a_generator_failure_exits_before_any_launch(self):
        for bench in FLEET:
            with self.subTest(bench=bench):
                self.fixture_generator(bench)
                proc, calls = self.launch(bench, STUB_GENERATOR="fail")
                out = self.out(bench)
                self.assertEqual((proc.returncode, calls), (1, []))
                self.assertEqual(proc.stdout, "")
                self.assertIn("gen_requests: the design netlist changed under the request", proc.stderr)
                self.assertEqual(len((out / "requests.list").read_text().splitlines()), 1)
                self.assertEqual(list((out / "klt").iterdir()), [])
                self.assertEqual(self.records(bench), [])

    def test_a_collector_failure_exits_one_without_the_record_line(self):
        for bench in FLEET:
            with self.subTest(bench=bench):
                proc, calls = self.launch(bench, "--no-such-option")
                out = self.out(bench)
                self.assertEqual(proc.returncode, 1)
                self.assertEqual(proc.stdout, "")
                self.assertIn(f"{bench}: collect failed\n", proc.stderr)
                self.assertEqual([c["argv"] for c in calls],
                                 [self.batch_set(bench, out)] + self.local_runs(bench, out))
                self.assertEqual(self.records(bench), [])
                self.assertFalse((out / "results.tsv").exists())
                self.assertEqual(set(self.reports(out / "klt")), set(FLEET[bench]) | set(LOCAL[bench]))

    def test_an_empty_tb5_fleet_list_submits_nothing(self):
        self.fixture_generator("gpio-dc")
        proc, calls = self.launch("gpio-dc", STUB_GENERATOR=",".join(LOCAL["gpio-dc"]))
        out = self.out("gpio-dc")
        self.assertEqual((proc.returncode, proc.stderr), (0, ""))
        self.assertEqual([c["argv"] for c in calls], self.local_runs("gpio-dc", out) + [["--version"]])
        self.assertEqual((out / "requests.list").read_text().splitlines(), LOCAL["gpio-dc"])
        self.assertEqual({p.name for p in (out / "klt").iterdir()}, set(LOCAL["gpio-dc"]))
        record = self.record("gpio-dc")
        self.assertIn("No report for: " + ", ".join(f"`{n}`" for n in FLEET["gpio-dc"])
                      + ". No fleet launch is recorded in this bundle, and the host rules forbid running the grid "
                        "on the launching host.", record)

    def test_both_entry_points_delegate_to_the_one_launch_sequence(self):
        def invokes(text, command):
            """The lines of `text` that run `command`, not those that name it in prose."""
            return [line for line in text.splitlines() if line.lstrip().startswith(command)]

        entries = {bench: (REPO / "sim" / bench / "run.sh").read_text(encoding="utf-8") for bench in FLEET}
        for bench, text in entries.items():
            self.assertIn('source "$HERE/../batch_launch.sh"', text)
            self.assertIn(f"LOCAL=({' '.join(LOCAL[bench])})", text)
            self.assertIn(f"{IN_FLIGHT_VAR[bench]}:-{IN_FLIGHT[bench]}", text)
            self.assertEqual(invokes(text, "klt "), [])
        self.assertIn(f"FLEET=({' '.join(FLEET['gpio-tran'])})", entries["gpio-tran"])
        self.assertNotIn("FLEET=", entries["gpio-dc"])
        launcher = (REPO / "sim" / "batch_launch.sh").read_text(encoding="utf-8")
        self.assertEqual([line.split()[2] for line in invokes(launcher, "klt sim ")], ["--batch-set", "\"$out/$n.json\""])
        self.assertIn("--wait-for-capacity 600", launcher)
        self.assertIn("--backend local", launcher)


if __name__ == "__main__":
    unittest.main()
