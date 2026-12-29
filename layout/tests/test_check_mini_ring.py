"""Hermetic tests for the rail-continuity template, layout/check_mini_ring.py.

klt is replaced by a fake: a small script that records every invocation and
replays a canned JSON report with a canned exit code, shaped like the
contracts of the pinned build (klt@14ac9485). So no klt, PDK or layout is
needed. ``LAYOUT_DIR`` is put on ``sys.path`` because ``layout/`` is a script
directory, not a package.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shlex
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

LAYOUT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAYOUT_DIR))

import check_mini_ring
import toolchain_pin

RAILS = ("VDD", "VSS", "VDDIO", "VSSIO")

#: ``klt --help`` of a build that has every command the committed pin lists.
COMMANDS = {
    "drc": "run a headless DRC deck against a GDSII/OASIS stream",
    "extract": "extract a schematic-equivalent netlist from a\n"
    "                        GDSII/OASIS stream",
    "lvs": "compare an extracted/reference netlist pair and report\n"
    "                        mismatches",
    "deck": "identify a built-in rule deck, resolve one to its release",
    "version": "report the running build's identity (release vs post-tag build)",
    "draw": "write a primitive GDSII/OASIS stream from a JSON shape description",
    "sim": "run a headless SPICE PVT corner matrix (ngspice)",
    "inspect": "list the shapes and text labels of a stream",
    "diff": "compare two GDSII/OASIS streams",
    "components": "report connected components of a conductor stack",
}


def klt_help(*names):
    lines = [
        "usage: klt [-h] [--version] <command> ...",
        "",
        "positional arguments:",
        "  <command>",
        *(f"    {name:<20}{COMMANDS[name]}" for name in names),
        "",
        "options:",
        "  -h, --help            show this help message and exit",
    ]
    return "\n".join(lines) + "\n"


#: Every command the committed pin lists.
KLT_HELP = klt_help("drc", "extract", "lvs", "deck", "version", "draw", "sim",
                    "inspect", "diff", "components")
KLT_HELP_WITHOUT_LVS = klt_help("drc", "extract")

#: Records argv and stdin, then replays the step named by argv[0].
FAKE_KLT = """\
import json, os, sys

here = os.path.dirname(os.path.abspath(__file__))
argv, stdin = sys.argv[1:], sys.stdin.read()
with open(os.path.join(here, "fake_klt.log"), "a") as log:
    log.write(json.dumps({"argv": argv, "stdin": stdin}) + "\\n")
with open(os.path.join(here, "fake_klt_behaviour.json")) as handle:
    step = json.load(handle)["help" if argv[0] == "--help" else argv[0]]
sys.stderr.write(step.get("stderr", ""))
sys.stdout.write(step.get("stdout", ""))
sys.exit(step["returncode"])
"""


def drc_report(status="clean"):
    return {"schema_version": 3, "status": status, "violations": []}


def fragmented(supply, count=2):
    return {
        "category": "net.supply_fragmented",
        "severity": "warning",
        "description": f"{count} disconnected layout nets labelled {supply}",
        "side": "layout",
        "details": {"supply": supply, "fragment_count": count},
        "net": {"layout": supply, "reference": None},
    }


def lvs_report(status="match", mismatches=(), supply_nets=RAILS):
    return {
        "schema_version": 4,
        "status": status,
        "mismatch_count": len(mismatches),
        "mismatches": list(mismatches),
        "options": {"supply_nets": list(supply_nets)},
    }


class FakeKlt:
    """A stand-in for klt that records every call and replays canned steps."""

    def __init__(self, directory: Path):
        directory.mkdir(parents=True)
        script = directory / "fake_klt.py"
        script.write_text(FAKE_KLT)
        self.log = directory / "fake_klt.log"
        self.behaviour_file = directory / "fake_klt_behaviour.json"
        self.command = [sys.executable, str(script)]
        self.behaviour = {}
        self.set(help=(0, KLT_HELP), drc=(0, drc_report()), lvs=(0, lvs_report()))

    def set(self, **steps):
        """Queue a step: ``(returncode, report_or_text)`` or a dict of parts."""
        for name, step in steps.items():
            if isinstance(step, dict):
                self.behaviour[name] = step
                continue
            returncode, payload = step
            text = (
                payload
                if isinstance(payload, str) or payload is None
                else json.dumps(payload)
            )
            self.behaviour[name] = {
                "returncode": returncode,
                "stdout": (text or "") + "\n",
                "stderr": "",
            }
        self.behaviour_file.write_text(json.dumps(self.behaviour))

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def shell_command(self):
        return shlex.join(self.command)


class RingCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.layout = self.root / "io_gpio.gds"
        self.layout.write_bytes(b"")
        self.netlist = self.root / "io_gpio.spice"
        self.netlist.write_text(".subckt io_gpio VDD VSS VDDIO VSSIO\n.ends\n")
        self.fake = FakeKlt(self.root / "fake")

    def verify(self, target="cell", **kwargs):
        kwargs.setdefault("klt", self.fake.command)
        return check_mini_ring.verify(target, self.layout, self.netlist, **kwargs)

    def run_cli(self, *arguments):
        argv = list(arguments)
        for flag, value in (
            ("--layout", str(self.layout)),
            ("--netlist", str(self.netlist)),
            ("--klt", self.fake.shell_command()),
        ):
            if flag not in argv:
                argv += [flag, value]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = check_mini_ring.main(argv)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()


class CommandConstructionTest(RingCase):
    def test_cell_runs_drc_then_lvs_on_deck_sg13g2(self):
        with mock.patch.object(toolchain_pin, "ensure_capabilities") as pin_check:
            verdict = self.verify("cell", top="io_gpio")

        pin_check.assert_called_once_with(self.fake.command)
        self.assertEqual(
            [call["argv"] for call in self.fake.calls()],
            [
                [
                    "drc",
                    "--deck",
                    "sg13g2",
                    "--format",
                    "json",
                    "--top",
                    "io_gpio",
                    str(self.layout),
                ],
                ["lvs", "--deck", "sg13g2", "--format", "json", "-"],
            ],
        )
        self.assertEqual(
            json.loads(self.fake.calls()[1]["stdin"]),
            {
                "schema": "klt.lvs.request/1",
                "engine": "klayout",
                "layout": {"file": str(self.layout), "top": "io_gpio"},
                "reference": {"netlist": str(self.netlist), "top": "io_gpio"},
                "options": {"supply_nets": ["VDD", "VSS", "VDDIO", "VSSIO"]},
            },
        )
        self.assertEqual([step.name for step in verdict.steps], ["drc", "lvs"])
        self.assertEqual(verdict.target, "cell")

    def test_ring_runs_the_same_two_checks(self):
        with mock.patch.object(toolchain_pin, "ensure_capabilities"):
            verdict = self.verify("ring")

        drc, lvs = [call["argv"] for call in self.fake.calls()]
        self.assertEqual(drc[:4], ["drc", "--deck", "sg13g2", "--format"])
        self.assertNotIn("--top", drc)
        self.assertEqual(lvs, ["lvs", "--deck", "sg13g2", "--format", "json", "-"])
        request = json.loads(self.fake.calls()[1]["stdin"])
        self.assertEqual(
            request["layout"],
            {"file": str(self.layout)},
        )
        self.assertEqual(request["reference"], {"netlist": str(self.netlist)})
        self.assertEqual(verdict.target, "ring")

    def test_relative_input_paths_are_resolved_before_klt_sees_them(self):
        previous = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, previous)
        with mock.patch.object(toolchain_pin, "ensure_capabilities"):
            check_mini_ring.verify(
                "cell", "io_gpio.gds", "io_gpio.spice", klt=self.fake.command
            )
        self.assertEqual(self.fake.calls()[0]["argv"][-1], str(self.layout))

    def test_a_shell_command_and_an_argv_reach_the_pin_check_as_the_same_argv(self):
        with mock.patch.object(toolchain_pin, "ensure_capabilities") as pin_check:
            self.verify(klt=self.fake.shell_command())
        pin_check.assert_called_once_with(self.fake.command)
        self.assertEqual(len(self.fake.calls()), 2)

    def test_an_unknown_target_is_refused(self):
        with (
            mock.patch.object(toolchain_pin, "ensure_capabilities") as pin_check,
            self.assertRaises(check_mini_ring.CheckError),
        ):
            self.verify("package")
        pin_check.assert_not_called()
        self.assertEqual(self.fake.calls(), [])


class FailureHandlingTest(RingCase):
    def test_passes_when_drc_is_clean_and_lvs_matches_with_whole_rails(self):
        verdict = self.verify()
        self.assertTrue(verdict.ok)
        self.assertEqual(
            [step.line() for step in verdict.steps],
            [
                "drc: PASS (status clean)",
                "lvs: PASS (status match; rails VDD, VSS, VDDIO, VSSIO unfragmented)",
            ],
        )

    def test_drc_violations_fail_the_verdict(self):
        self.fake.set(drc=(3, drc_report("violations")))
        verdict = self.verify()
        self.assertFalse(verdict.ok)
        self.assertEqual(
            verdict.steps[0].line(),
            "drc: FAIL (klt drc exited 3; status 'violations', not 'clean')",
        )
        self.assertTrue(verdict.steps[1].ok)

    def test_drc_clean_partial_is_not_a_pass(self):
        self.fake.set(drc=(0, drc_report("clean_partial")))
        verdict = self.verify()
        self.assertFalse(verdict.ok)
        self.assertIn("status 'clean_partial'", verdict.steps[0].line())

    def test_lvs_mismatch_fails_the_verdict(self):
        self.fake.set(lvs=(3, lvs_report("mismatch")))
        verdict = self.verify()
        self.assertFalse(verdict.ok)
        self.assertTrue(verdict.steps[0].ok)
        self.assertIn("exited 3", verdict.steps[1].line())

    def test_a_tool_error_fails_the_verdict(self):
        self.fake.set(
            lvs={
                "returncode": 1,
                "stdout": "",
                "stderr": "klt lvs: reference netlist not found\n",
            }
        )
        verdict = self.verify()
        self.assertFalse(verdict.ok)
        self.assertEqual(
            verdict.steps[1].line(),
            "lvs: FAIL (klt lvs exited 1; printed no JSON report; "
            "klt lvs: reference netlist not found)",
        )

    def test_klt_error_envelope_is_quoted_by_its_message(self):
        envelope = {
            "schema_version": 1,
            "error": {
                "command": "lvs",
                "message": "top cell/subcircuit 'TOP' not found in layout netlist",
            },
        }
        self.fake.set(
            lvs={
                "returncode": 1,
                "stdout": "",
                "stderr": json.dumps(envelope, indent=2),
            }
        )
        verdict = self.verify()
        self.assertEqual(
            verdict.steps[1].line(),
            "lvs: FAIL (klt lvs exited 1; printed no JSON report; "
            "top cell/subcircuit 'TOP' not found in layout netlist)",
        )

    def test_a_fragmented_rail_fails_even_though_lvs_matches(self):
        self.fake.set(lvs=(0, lvs_report("match", [fragmented("VDDIO", 3)])))
        verdict = self.verify()
        self.assertFalse(verdict.ok)
        self.assertEqual(
            verdict.steps[1].line(),
            "lvs: FAIL (rail VDDIO is fragmented into 3 disconnected layout nets)",
        )

    def test_a_fragmented_supply_outside_the_four_rails_is_not_a_rail_failure(self):
        self.fake.set(lvs=(0, lvs_report("match", [fragmented("AVDD", 2)])))
        self.assertTrue(self.verify().ok)

    def test_a_report_that_is_not_json_fails(self):
        self.fake.set(drc=(0, "all good\n"))
        verdict = self.verify()
        self.assertFalse(verdict.ok)
        self.assertIn("not JSON", verdict.steps[0].line())

    def test_a_report_without_a_status_fails(self):
        self.fake.set(drc=(0, {"violations": []}))
        verdict = self.verify()
        self.assertFalse(verdict.ok)
        self.assertIn("no status", verdict.steps[0].line())

    def test_lvs_that_did_not_check_every_rail_fails(self):
        self.fake.set(lvs=(0, lvs_report(supply_nets=("VDD", "VSS", "VDDIO"))))
        verdict = self.verify()
        self.assertFalse(verdict.ok)
        self.assertIn("rail VSSIO was not", verdict.steps[1].line())

    def test_lvs_report_without_a_mismatches_list_fails(self):
        self.fake.set(lvs=(0, {"status": "match"}))
        verdict = self.verify()
        self.assertFalse(verdict.ok)
        self.assertIn("cannot be judged", verdict.steps[1].line())

    def test_a_step_that_cannot_run_fails(self):
        step = check_mini_ring.judge_drc(None, "", "No such file or directory", ["klt", "drc"])
        self.assertFalse(step.ok)
        self.assertEqual(
            step.line(),
            "drc: FAIL (klt drc could not run; No such file or directory)",
        )


class PinCheckTest(RingCase):
    def test_the_template_imports_the_shared_check(self):
        self.assertIs(check_mini_ring.toolchain_pin, toolchain_pin)

    def test_refuses_to_proceed_when_the_pin_check_fails(self):
        failure = toolchain_pin.PinError(
            f"klt capability check FAILED: lvs is missing\nuv tool install {toolchain_pin.load_pin().install}"
        )
        with mock.patch.object(
            toolchain_pin, "ensure_capabilities", side_effect=failure
        ):
            code, out, err = self.run_cli("ring")

        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("lvs is missing", err)
        self.assertIn("uv tool install", err)
        self.assertFalse(self.fake.log.exists())

    def test_runs_against_a_klt_that_lists_every_pinned_command(self):
        code, _out, err = self.run_cli("cell")
        self.assertEqual(code, 0, err)
        self.assertEqual([call["argv"] for call in self.fake.calls()][:1], [["--help"]])
        self.assertEqual(
            [call["argv"][0] for call in self.fake.calls()], ["--help", "drc", "lvs"]
        )

    def test_stops_before_verification_when_klt_lacks_a_pinned_command(self):
        self.fake.set(help=(0, KLT_HELP_WITHOUT_LVS))
        code, out, err = self.run_cli("cell")
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("lvs", err)
        self.assertEqual([call["argv"] for call in self.fake.calls()], [["--help"]])

    def test_committed_pin_lists_every_command_the_template_runs(self):
        pin = toolchain_pin.load_pin()
        self.assertTrue({"drc", "lvs"} <= set(pin.required_commands))


class CliTest(RingCase):
    def test_pass_prints_one_line_per_check_and_the_verdict(self):
        code, out, err = self.run_cli("cell", "--top", "io_gpio")
        self.assertEqual(code, 0, err)
        self.assertEqual(
            out.splitlines(),
            [
                "pin check: OK",
                "drc: PASS (status clean)",
                "lvs: PASS (status match; rails VDD, VSS, VDDIO, VSSIO unfragmented)",
                f"cell: PASS ({self.layout} vs {self.netlist})",
            ],
        )

    def test_failure_exits_1_and_names_the_failing_checks(self):
        self.fake.set(drc=(3, drc_report("violations")))
        code, out, _err = self.run_cli("ring")
        self.assertEqual(code, 1)
        self.assertIn("drc: FAIL", out)
        self.assertIn("lvs: PASS", out)
        self.assertIn("ring: FAIL (drc)", out)

    def test_a_missing_input_is_refused_before_any_klt_run(self):
        code, _out, err = self.run_cli(
            "cell", "--layout", str(self.root / "absent.gds")
        )
        self.assertEqual(code, 1)
        self.assertIn("absent.gds", err)
        self.assertFalse(self.fake.log.exists())

    def test_an_unknown_target_is_a_usage_error(self):
        code, _out, _err = self.run_cli("package")
        self.assertEqual(code, 2)
        self.assertFalse(self.fake.log.exists())


if __name__ == "__main__":
    unittest.main()
