"""Tests for reuse-check.py, the hygiene check that keeps the klt capability
check single-sourced.

Each test builds a small ``layout/`` tree in a temporary directory, so no klt
is needed; one test runs the check over this repository itself. The script
lives at the repository root with a hyphen in its name, so it is loaded by
path rather than imported.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "reuse_check", REPO_ROOT / "reuse-check.py"
)
reuse_check = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = reuse_check
SPEC.loader.exec_module(reuse_check)

SHARED = """\
def ensure_capabilities(command, *, pin=None, pin_path=None, help_text=None):
    return True
"""

GOOD_RUNNER = '''\
"""Runs klt drc; a docstring may mention klt --help freely."""
import toolchain_pin

KLT = "klt"

def run(layout):
    toolchain_pin.ensure_capabilities(KLT)
    return [KLT, "drc", layout]
'''

SHA = "0" * 40
PIN = f"""\
{{
  "klt_install": "git+https://example.invalid/owner/klt@{SHA}",
  "klt_required_commands": ["drc"],
  "klt_last_verified_commit": "{SHA}",
  "klayout_package_min": "klayout>=0.30"
}}
"""


def write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


class ReuseCheckCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def violations(self):
        return reuse_check.find_violations(self.root)

    def good_tree(self):
        write(self.root, "layout/toolchain.json", PIN)
        write(self.root, "layout/toolchain_pin.py", SHARED)
        write(self.root, "layout/check_mini_ring.py", GOOD_RUNNER)


class LayoutTreeTest(ReuseCheckCase):
    def test_passes_when_the_runner_imports_and_calls_the_shared_check(self):
        self.good_tree()
        self.assertEqual(self.violations(), [])

    def test_fails_when_the_shared_module_is_missing(self):
        write(self.root, "layout/check_mini_ring.py", GOOD_RUNNER)
        violations = self.violations()
        self.assertEqual(len(violations), 1)
        self.assertIn("layout/toolchain_pin.py", violations[0])

    def test_fails_when_the_shared_module_has_no_entry_point(self):
        self.good_tree()
        write(self.root, "layout/toolchain_pin.py", "CHECK = True\n")
        violations = self.violations()
        self.assertEqual(len(violations), 1)
        self.assertIn("ensure_capabilities", violations[0])

    def test_fails_when_a_klt_runner_skips_the_shared_check(self):
        self.good_tree()
        write(
            self.root,
            "layout/run_drc.py",
            'import subprocess\n\nsubprocess.run(["klt", "drc", "cell.gds"])\n',
        )
        violations = self.violations()
        self.assertEqual(len(violations), 1)
        self.assertIn("layout/run_drc.py", violations[0])
        self.assertIn("toolchain_pin", violations[0])

    def test_fails_when_a_runner_imports_the_shared_check_but_never_calls_it(self):
        self.good_tree()
        write(
            self.root,
            "layout/run_drc.py",
            'import subprocess\nimport toolchain_pin\n\nKLT = "klt"\n'
            'subprocess.run([KLT, "drc", "cell.gds"])\n',
        )
        violations = self.violations()
        self.assertEqual(len(violations), 1)
        self.assertIn("layout/run_drc.py", violations[0])
        self.assertIn("never calls", violations[0])

    def test_a_from_import_that_is_called_counts_as_reuse(self):
        self.good_tree()
        write(
            self.root,
            "layout/run_drc.py",
            "from toolchain_pin import ensure_capabilities\n\n"
            'ensure_capabilities("klt")\n',
        )
        self.assertEqual(self.violations(), [])

    def test_aliased_imports_of_the_module_and_the_entry_point_count_as_reuse(self):
        for runner in (
            'import subprocess\nimport toolchain_pin as tp\n\n'
            'subprocess.run(tp.command_argv("klt"), check=True)\n'
            'tp.ensure_capabilities("klt")\n',
            'import subprocess\nfrom toolchain_pin import ensure_capabilities as ec\n\n'
            'subprocess.run(["klt", "drc", "cell.gds"], check=True)\n'
            'ec("klt")\n',
        ):
            with self.subTest(runner=runner):
                self.good_tree()
                write(self.root, "layout/run_drc.py", runner)
                self.assertEqual(self.violations(), [])

    def test_a_call_to_another_member_of_the_shared_module_is_not_the_check(self):
        for runner in (
            'import subprocess\nimport toolchain_pin\n\n'
            'subprocess.run(toolchain_pin.command_argv("klt"), check=True)\n',
            'import subprocess\nimport toolchain_pin as tp\n\n'
            'subprocess.run(tp.command_argv("klt"), check=True)\n',
            'import subprocess\nfrom toolchain_pin import command_argv\n\n'
            'subprocess.run(command_argv("klt"), check=True)\n',
        ):
            with self.subTest(runner=runner):
                self.good_tree()
                write(self.root, "layout/fixture_runner.py", runner)
                violations = self.violations()
                self.assertEqual(len(violations), 1)
                self.assertIn("layout/fixture_runner.py", violations[0])
                self.assertIn("ensure_capabilities", violations[0])

    def test_fails_for_a_second_implementation_of_the_pin_check(self):
        self.good_tree()
        write(
            self.root,
            "layout/run_drc.py",
            GOOD_RUNNER + "\nwith open(TOOLCHAIN) as handle:\n"
            '    required = json.load(handle)["klt_required_commands"]\n',
        )
        violations = self.violations()
        self.assertEqual(len(violations), 1)
        self.assertIn("klt_required_commands", violations[0])

    def test_reading_the_pin_file_by_name_is_a_second_implementation(self):
        for literal in ("toolchain.json", "layout/toolchain.json"):
            with self.subTest(literal=literal):
                self.good_tree()
                write(
                    self.root,
                    "layout/run_drc.py",
                    GOOD_RUNNER + f"\nPIN = {literal!r}\n",
                )
                violations = self.violations()
                self.assertEqual(len(violations), 1)
                self.assertIn("toolchain.json", violations[0])

    def test_layout_tests_are_exempt(self):
        self.good_tree()
        write(
            self.root,
            "layout/tests/test_toolchain_pin.py",
            'PIN = {"klt_required_commands": ["drc"]}\nNAME = "toolchain.json"\n',
        )
        self.assertEqual(self.violations(), [])

    def test_a_layout_script_that_never_names_klt_needs_no_import(self):
        self.good_tree()
        write(
            self.root,
            "layout/cell_outline.py",
            'import klayout.db\n\ndb.Layout().read("cell.gds")\n',
        )
        self.assertEqual(self.violations(), [])

    def test_a_layout_script_that_cannot_be_parsed_is_a_violation(self):
        self.good_tree()
        write(self.root, "layout/run_drc.py", "def broken(:\n")
        violations = self.violations()
        self.assertEqual(len(violations), 1)
        self.assertIn("layout/run_drc.py", violations[0])
        self.assertIn("SyntaxError", violations[0])

    def test_a_missing_layout_directory_is_a_violation(self):
        violations = self.violations()
        self.assertEqual(len(violations), 1)
        self.assertIn("layout/", violations[0])


class RepositoryTest(unittest.TestCase):
    def test_this_repository_passes(self):
        self.assertEqual(reuse_check.find_violations(REPO_ROOT), [])


class CliTest(ReuseCheckCase):
    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = reuse_check.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_exit_0_and_a_summary_on_pass(self):
        self.good_tree()
        code, out, err = self.run_cli(["--root", str(self.root)])
        self.assertEqual(code, 0, err)
        self.assertIn("layout/check_mini_ring.py", out)
        self.assertIn("toolchain_pin.ensure_capabilities()", out)
        self.assertEqual(err, "")

    def test_exit_1_and_each_violation_on_failure(self):
        write(self.root, "layout/check_mini_ring.py", GOOD_RUNNER)
        write(
            self.root,
            "layout/run_drc.py",
            'import subprocess\n\nsubprocess.run(["klt", "drc", "cell.gds"])\n',
        )
        code, out, err = self.run_cli(["--root", str(self.root)])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertEqual(len(err.strip().splitlines()), 2)
        self.assertIn("layout/toolchain_pin.py", err)
        self.assertIn("layout/run_drc.py", err)

    def test_defaults_to_the_repository_root(self):
        code, out, err = self.run_cli([])
        self.assertEqual(code, 0, err)
        self.assertIn("layout/check_mini_ring.py", out)


if __name__ == "__main__":
    unittest.main()
