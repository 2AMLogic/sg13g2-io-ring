"""Tests for the source-digest freshness check. Hermetic: stdlib and git only."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LAYOUT = Path(__file__).resolve().parents[1]
REPO = LAYOUT.parent
sys.path.insert(0, str(LAYOUT))

import check_record_freshness as freshness  # noqa: E402

COMMAND = "python3 layout/check_record_freshness.py"


def run_check(tree: Path) -> subprocess.CompletedProcess:
    """The declared tree check, as the merge gate runs it: the tree's own copy, from its root."""
    return subprocess.run(
        [sys.executable, "layout/check_record_freshness.py"], cwd=tree, capture_output=True, text=True,
    )


class CommittedTree(unittest.TestCase):
    def test_every_newest_record_matches_its_sources(self):
        self.assertEqual(freshness.problems(REPO), [])

    def test_altering_any_recorded_source_is_reported_with_record_and_path(self):
        with tempfile.TemporaryDirectory() as scratch:
            tree = Path(scratch)
            shutil.copytree(LAYOUT, tree / "layout", ignore=shutil.ignore_patterns("__pycache__"))
            self.assertEqual(run_check(tree).returncode, 0)
            for directory, kind in freshness.FAMILIES:
                record = freshness.newest_record(tree / "layout", directory, kind)
                label = record.relative_to(tree).as_posix()
                for name in json.loads(record.read_text())["source_sha256"]:
                    with self.subTest(record=label, source=name):
                        source = freshness.source_path(tree, name)
                        self.assertIsNotNone(source, "refusing to write outside the copy's layout/")
                        original = source.read_bytes()
                        source.write_bytes(original + b"\n# altered\n")
                        found = freshness.problems(tree)
                        source.write_bytes(original)
                        self.assertTrue(any(p.startswith(f"{label}: layout/{name}:") for p in found), found)

    def test_the_merge_gate_declares_the_check(self):
        config = json.loads((REPO / ".loom" / "config.json").read_text())
        self.assertIn(COMMAND, config.get("merge", {}).get("treeChecks", []))


class Selection(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.records = self.root / "layout" / "clamp" / "records"
        self.records.mkdir(parents=True)
        (self.root / "layout" / "a.py").write_text("a\n")
        self.digest = hashlib.sha256(b"a\n").hexdigest()

    def record(self, name: str, content: object) -> None:
        (self.records / name).write_text(json.dumps(content))

    def clamp_problems(self) -> list[str]:
        return [p for p in freshness.problems(self.root) if "clamp" in p]

    def test_older_and_native_drc_records_are_not_read(self):
        self.record("20260101T000000Z-clamp.json", {"source_sha256": {"a.py": "0" * 64}})
        self.record("20260102T000000Z-clamp.json", {"source_sha256": {"a.py": self.digest}})
        self.record("20260103T000000Z-native-drc-io_clamp.json", {})
        self.assertEqual(self.clamp_problems(), [])

    def test_a_record_that_pins_nothing_fails(self):
        for content in ({}, {"source_sha256": {}}, [], {"source_sha256": {"gone.py": self.digest}}):
            with self.subTest(content=content):
                self.record("20260101T000000Z-clamp.json", content)
                self.assertEqual(len(self.clamp_problems()), 1)

    def test_a_misnamed_record_is_rejected_and_still_read_as_newest(self):
        self.record("20260101T000000Z-clamp.json", {"source_sha256": {"a.py": self.digest}})
        self.record("20270101T000000Z-rerun-clamp.json", {"source_sha256": {"a.py": "0" * 64}})
        # The layout tests select through newest_record; the gate must see the same file.
        newest = freshness.newest_record(self.root / "layout", "clamp", "clamp")
        self.assertEqual(newest.name, "20270101T000000Z-rerun-clamp.json")
        found = self.clamp_problems()
        self.assertTrue(any("not named <UTC stamp>-clamp.json" in p for p in found), found)
        self.assertTrue(any("rerun-clamp.json: layout/a.py: recorded sha256" in p for p in found), found)

    def test_a_source_outside_layout_is_rejected_even_when_its_digest_matches(self):
        outside = self.root / "outside.py"
        outside.write_text("a\n")
        (self.root / "layout" / "link.py").symlink_to(outside)
        for name in (str(outside), "../outside.py", "link.py"):
            with self.subTest(name=name):
                self.assertIsNone(freshness.source_path(self.root, name))
                self.record("20260101T000000Z-clamp.json", {"source_sha256": {name: self.digest}})
                found = self.clamp_problems()
                self.assertEqual(len(found), 1, found)
                self.assertIn("not a file inside layout/", found[0])

    def test_a_missing_record_fails(self):
        self.assertEqual(self.clamp_problems(), ["layout/clamp/records: no clamp record"])


@unittest.skipUnless(shutil.which("bash") and shutil.which("jq"), "needs bash and jq")
class MovedBaseIsNotRetried(unittest.TestCase):
    """merge-pr.sh writes once when tree checks are declared: a retry would land on an unchecked base."""

    SCRIPT = (REPO / ".loom" / "scripts" / "merge-pr.sh").read_text()
    # The gate line, merge-exec wrapper and shell merge loop are run from the script, with the forge stubbed.
    START = "\nMAX_MERGE_RETRIES=3\n"

    def merge_calls(self, config: dict, daemon_has_merge_exec: bool) -> list[str]:
        gate = next(line for line in self.SCRIPT.splitlines() if line.startswith("_check_tree_checks() {"))
        merge_exec = self.SCRIPT[self.SCRIPT.index("\n_execute_merge_and_verify() {"):
                                 self.SCRIPT.index("\n# Verify merge\n")]
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            (root / ".loom").mkdir()
            (root / ".loom" / "config.json").write_text(json.dumps(config))
            calls = root / "calls"
            daemon = root / "daemon"
            daemon.write_text(f"""#!/usr/bin/env bash
case "$2" in
  tree-checks) echo LOOM-TREE-CHECKS-CLEAN ;;
  --help) {'echo "  merge-exec"' if daemon_has_merge_exec else 'true'} ;;
  merge-exec) echo "$*" >> '{calls}'; printf 'LOOM-MERGE-EXEC FAIL\\nBase branch was modified\\n'; exit 1 ;;
  *) exit 2 ;;
esac
""")
            daemon.chmod(0o755)
            script = "\n".join([
                "set -euo pipefail",
                "info() { :; }; warning() { :; }; success() { :; }; sleep() { :; }",
                "error() { echo \"$*\" >&2; exit 1; }",
                "_mr_say() { :; }; _mp_daemon_roll_hint() { :; }; SCRIPT_DIR=.; forge_get_pr_nocache() { echo '{}'; }",
                "_classify_merge_response() { echo base-modified; }",
                f"forge_merge_pr() {{ echo shell >> '{calls}'; echo 'Base branch was modified'; return 1; }}",
                f"LOOM_DAEMON_BIN='{daemon}'; LOOM_DAEMON_SELF_BIN='{daemon}'; REPO_ROOT='{root}'",
                "PR_NUMBER=7; PR_JSON='{}'; PR_HEAD_SHA=a; MERGE_PRECONDITION_SHA=a; REPO_NWO=o/r; REPO_MERGE_METHOD=merge",
                "DRY_RUN=false; ALLOW_RED_TREE=false; _LOOM_FORGE_HELPERS_LIB_DIR=.; GH=false",
                gate, "MAX_MERGE_RETRIES=3", "_check_tree_checks", merge_exec, "fi",
            ])
            result = subprocess.run(["bash", "-c", script], capture_output=True, text=True, stdin=subprocess.DEVNULL)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("Base branch was modified", result.stderr)
            return calls.read_text().splitlines()

    GATED = {"merge": {"treeChecks": [COMMAND]}}

    def test_the_setup_precedes_the_gate_call(self):
        self.assertIn("\n_check_tree_checks\n", self.SCRIPT[self.SCRIPT.index(self.START):])

    def test_the_shell_loop_writes_once_when_gated(self):
        self.assertEqual(self.merge_calls(self.GATED, False), ["shell"])
        self.assertEqual(self.merge_calls({}, False), ["shell"] * 3)

    def test_merge_exec_is_limited_to_one_attempt_when_gated(self):
        for config, attempts in ((self.GATED, "1"), ({}, "3")):
            (argv,) = self.merge_calls(config, True)
            self.assertIn(f"--max-retries {attempts}", argv)


class TwoBranches(unittest.TestCase):
    """The sequence behind 17a5b0a: each branch is green, the combined tree is stale."""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)
        self.repo = self.scratch / "repo"
        (self.repo / "layout").mkdir(parents=True)
        shutil.copy(LAYOUT / "check_record_freshness.py", self.repo / "layout")
        self.env = {
            **os.environ,
            "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@invalid",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@invalid",
        }
        self.git("init", "-q", "-b", "main")
        (self.repo / "layout" / "shared.py").write_text("old\n")
        for directory, kind in freshness.FAMILIES:
            (self.repo / "layout" / f"{directory}.py").write_text("base\n")
            self.write_record(directory, kind, "20260101T000000Z")
        self.commit("base")

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=self.repo, env=self.env, check=True, capture_output=True, text=True,
        ).stdout.strip()

    def commit(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def write_record(self, directory: str, kind: str, stamp: str) -> None:
        sources = {
            name: hashlib.sha256((self.repo / "layout" / name).read_bytes()).hexdigest()
            for name in ("shared.py", f"{directory}.py")
        }
        path = self.repo / "layout" / directory / "records" / f"{stamp}-{kind}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"source_sha256": sources}))

    def check_merge_tree(self, base: str, head: str) -> subprocess.CompletedProcess:
        tree = self.git("merge-tree", "--write-tree", base, head)
        out = Path(tempfile.mkdtemp(dir=self.scratch))
        archive = out / "tree.tar"
        self.git("archive", "-o", str(archive), tree)
        shutil.unpack_archive(archive, out, filter="data") if sys.version_info >= (3, 12) \
            else shutil.unpack_archive(archive, out)
        return run_check(out)

    def test_an_earlier_green_result_does_not_cover_the_advanced_base(self):
        # "other" changes the clamp and records it against the old shared source.
        self.git("checkout", "-q", "-b", "other")
        (self.repo / "layout" / "clamp.py").write_text("other\n")
        self.write_record("clamp", "clamp", "20260103T000000Z")
        self.commit("other")
        # "shared" changes the shared source and records everything it sees.
        self.git("checkout", "-q", "-b", "shared", "main")
        (self.repo / "layout" / "shared.py").write_text("new\n")
        for directory, kind in freshness.FAMILIES:
            self.write_record(directory, kind, "20260102T000000Z")
        self.commit("shared")

        # Both are green against the original base.
        self.assertEqual(self.check_merge_tree("main", "other").returncode, 0)
        self.assertEqual(self.check_merge_tree("main", "shared").returncode, 0)
        # The base advances; the same "other" head is now refused.
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "merge shared", "shared")
        result = self.check_merge_tree("main", "other")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(
            "layout/clamp/records/20260103T000000Z-clamp.json: layout/shared.py:", result.stdout)


if __name__ == "__main__":
    unittest.main()
