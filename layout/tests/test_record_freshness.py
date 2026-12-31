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

COMMAND = "python3 layout/check_record_freshness.py --root ."


def run_check(tree: Path) -> subprocess.CompletedProcess:
    """The declared tree check, as the merge gate runs it: the tree's own copy, from its root."""
    return subprocess.run(
        [sys.executable, *COMMAND.split()[1:]], cwd=tree, capture_output=True, text=True,
    )


class CommittedTree(unittest.TestCase):
    def test_every_newest_record_matches_its_sources(self):
        self.assertEqual(freshness.problems(REPO), [])

    def test_altering_any_recorded_source_is_reported_with_record_and_path(self):
        with tempfile.TemporaryDirectory() as scratch:
            tree = Path(scratch)
            shutil.copytree(LAYOUT, tree / "layout", symlinks=True, ignore=shutil.ignore_patterns("__pycache__"))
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

    def test_the_declared_command_checks_the_tree_it_runs_in(self):
        with tempfile.TemporaryDirectory() as scratch:
            tree, other = Path(scratch) / "candidate", Path(scratch) / "other"
            for copy in (tree, other):
                shutil.copytree(LAYOUT, copy / "layout", symlinks=True, ignore=shutil.ignore_patterns("__pycache__"))
            # The candidate's entry point resolves into a clean checkout; its own sources are stale.
            entry = tree / "layout" / "check_record_freshness.py"
            entry.unlink()
            entry.symlink_to(other / "layout" / entry.name)
            record = freshness.newest_record(tree / "layout", "clamp", "clamp")
            name = next(iter(json.loads(record.read_text())["source_sha256"]))
            with (tree / "layout" / name).open("a") as source:
                source.write("\n# altered\n")
            result = run_check(tree)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn(f"layout/{name}: recorded sha256", result.stdout)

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

    def test_a_record_reached_through_a_link_out_of_layout_is_rejected(self):
        outside = self.root / "evidence"
        outside.mkdir()
        name = "20260101T000000Z-clamp.json"
        (outside / name).write_text(json.dumps({"source_sha256": {"a.py": self.digest}}))
        expected = [f"layout/clamp/records/{name}: record is not a file inside layout/"]
        (self.records / name).symlink_to(outside / name)
        self.assertEqual(self.clamp_problems(), expected)
        (self.records / name).unlink()
        self.records.rmdir()
        self.records.symlink_to(outside)
        self.assertEqual(self.clamp_problems(), expected)

    def test_a_missing_record_fails(self):
        self.assertEqual(self.clamp_problems(), ["layout/clamp/records: no clamp record"])


@unittest.skipUnless(shutil.which("bash") and shutil.which("jq"), "needs bash and jq")
class GatedMerge(unittest.TestCase):
    """merge-pr.sh from the tree check to the merge call, with the daemon and forge stubbed.

    A gated merge writes only the head that was checked, once, and a moved base is re-queued (exit 5).
    """

    SCRIPT = (REPO / ".loom" / "scripts" / "merge-pr.sh").read_text()
    GATED = {"merge": {"treeChecks": [COMMAND]}}
    CHECKED, PUSHED = "a" * 40, "b" * 40

    def line(self, prefix: str) -> str:
        return next(line for line in self.SCRIPT.splitlines() if line.startswith(prefix))

    def merge(self, config: dict, *, native: bool, head_now: str = CHECKED, gate_rc: int = 0,
              base_now: str = "main", pending: bool = False, merged_after: int = 99,
              release: bool = False, dry_run: bool = False, base_later: str | None = None):
        """(exit status, merge calls, output). ``native`` picks the daemon paths over the shell fallbacks.

        ``pending`` answers the write with a merge already in progress, which completes after
        ``merged_after`` waits. ``release`` leaves a Champion hold release pending; its forge writes
        are collected in ``self.writes``. ``base_later`` retargets the PR during the precondition gate.
        """
        # What the real merge-exec and the forge each say (the former after its own wait).
        exec_fail = ("Merge API call returned but PR #7 is not merged" if pending else
                     "Failed to merge PR #7 after 1 attempts: Branch remains behind base branch")
        forge_says = "Merge already in progress" if pending else "Base branch was modified"
        kind = "merge-in-progress" if pending else "base-modified"
        flow = self.SCRIPT[self.SCRIPT.index("\n_run_merge_precondition() {"):
                           self.SCRIPT.index('\nsuccess "PR #$PR_NUMBER merged successfully"')]
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            (root / ".loom").mkdir()
            (root / ".loom" / "config.json").write_text(json.dumps(config))
            calls = root / "calls"
            calls.touch()
            waits = root / "waits"
            waits.touch()
            writes = root / "writes"
            writes.touch()
            moved = root / "moved"
            later = base_now if base_later is None else base_later
            verbs = "printf '  merge-precondition\\n  merge-exec\\n'" if native else "true"
            gate = "echo LOOM-TREE-CHECKS-CLEAN" if gate_rc == 0 else f"echo 'Merge blocked: STALE'; exit {gate_rc}"
            daemon = root / "daemon"
            daemon.write_text(f"""#!/usr/bin/env bash
case "$2" in
  tree-checks) {gate} ;;
  --help) {verbs} ;;
  merge-precondition)
    for a in "$@"; do [[ "$a" != --expected-head-sha=* ]] || pin="${{a#*=}}"; done
    if [[ -n "$pin" && "$pin" != {head_now} ]]; then echo 'LOOM-MERGE-PRECONDITION HEAD-MISMATCH'; exit 8; fi
    touch '{moved}'
    if [[ " $* " == *" --dry-run "* ]]; then printf 'INFO\\t[dry-run] Would merge PR #7\\nLOOM-MERGE-PRECONDITION DRY-RUN\\n'; exit 0; fi
    if [[ " $* " == *" --release-hold-pending "* ]]; then
      printf 'comment\\nunlabel\\n' >> '{writes}'; echo HOLD-RELEASE
    fi
    printf 'PRECONDITION\\t{head_now}\\nLOOM-MERGE-PRECONDITION DONE\\n' ;;
  merge-exec)
    echo "$*" >> '{calls}'
    printf 'LOOM-MERGE-EXEC FAIL\\n%s\\n' '{exec_fail}'
    exit 1 ;;
  *) exit 2 ;;
esac
""")
            daemon.chmod(0o755)
            script = "\n".join([
                "set -euo pipefail",
                "info() { echo \"$*\"; }; success() { :; }; warning() { echo \"$*\"; }",
                f"sleep() {{ echo >> '{waits}'; }}",
                "error() { echo \"$*\" >&2; exit 1; }",
                "_mr_say() { :; }; _mp_daemon_roll_hint() { :; }; SCRIPT_DIR=.; RED=; NC=",
                f"_check_required_checks() {{ touch '{moved}'; }}",
                f"forge_gh_comment_rl_safe() {{ echo comment >> '{writes}'; }}",
                f"forge_gh_remove_label_rl_safe() {{ echo unlabel >> '{writes}'; }}",
                f"_classify_merge_response() {{ echo {kind}; }}",
                f"forge_get_pr_nocache() {{ local m=false; [[ $(wc -l < '{waits}') -lt {merged_after} ]] || m=true; "
                f"local b='{base_now}'; [[ ! -e '{moved}' ]] || b='{later}'; "
                f"echo '{{\"head\":{{\"sha\":\"{head_now}\"}},\"base\":{{\"ref\":\"'$b'\"}},\"merged\":'$m'}}'; }}",
                f"forge_merge_pr() {{ echo \"shell $3\" >> '{calls}'; echo '{forge_says}'; return 1; }}",
                f"LOOM_DAEMON_BIN='{daemon}'; LOOM_DAEMON_SELF_BIN='{daemon}'; REPO_ROOT='{root}'",
                f"PR_NUMBER=7; PR_JSON='{{}}'; PR_HEAD_SHA={self.CHECKED}; EXPECTED_HEAD_SHA=",
                "PR_BRANCH=topic; REPO_NWO=o/r; REPO_MERGE_METHOD=merge; CLEANUP_WORKTREE=true",
                f"DRY_RUN={str(dry_run).lower()}; RELEASE_HOLD={str(release).lower()}",
                "ALLOW_RED_TREE=false; ALLOW_RED_REQUIRED=(); ALLOW_MISSING_REQUIRED=()",
                # As the review-signal guards leave it: a dry run only previews, nothing is left pending.
                f"_HOLD_RELEASE_PENDING={str(release and not dry_run).lower()}; _HOLD_RELEASE_OP=op; _HOLD_RELEASE_COMMENT=audit",
                "_LOOM_FORGE_HELPERS_LIB_DIR=.; GH=false",
                self.line("_check_expected_head() {"),
                self.line("TREE_GATED=false"), self.line("_hold_moved_base() {"),
                self.line("_hold_retargeted() {"), self.line("_await_gated_merge() {"),
                self.line("_apply_champion_hold_release() {"),
                self.line("_check_tree_checks() {"), "_check_tree_checks",
                flow, "fi",
            ])
            result = subprocess.run(["bash", "-c", script], capture_output=True, text=True, stdin=subprocess.DEVNULL)
            self.writes = writes.read_text().splitlines()
            return result.returncode, calls.read_text().splitlines(), result.stdout + result.stderr

    def test_the_setup_precedes_the_gate_call(self):
        self.assertLess(self.SCRIPT.index("\nTREE_GATED=false"), self.SCRIPT.index("\n_check_tree_checks\n"))
        self.assertLess(self.SCRIPT.index("\n_check_tree_checks\n"), self.SCRIPT.index("\n_run_merge_precondition()"))

    def test_a_moved_base_is_written_once_and_requeued(self):
        for native in (False, True):
            with self.subTest(native=native):
                status, calls, output = self.merge(self.GATED, native=native)
                self.assertEqual(status, 5, output)
                self.assertEqual(len(calls), 1, calls)
                self.assertIn("the new base is unchecked", output)
        self.assertIn("--max-retries 1", calls[0])

    def test_without_tree_checks_nothing_changes(self):
        status, calls, output = self.merge({}, native=False)
        self.assertEqual((status, calls), (1, [f"shell {self.CHECKED}"] * 3), output)
        status, calls, output = self.merge({}, native=True)
        self.assertEqual(status, 1, output)
        self.assertIn("--max-retries 3", calls[0])
        status, calls, output = self.merge({}, native=False, head_now=self.PUSHED)
        self.assertEqual(calls[0], f"shell {self.PUSHED}", output)

    def test_a_head_pushed_after_the_check_gets_no_merge_call(self):
        for native in (False, True):
            with self.subTest(native=native):
                status, calls, output = self.merge(self.GATED, native=native, head_now=self.PUSHED)
                self.assertEqual((status, calls), (8, []), output)

    def test_a_retargeted_pr_gets_no_merge_call(self):
        for native in (False, True):
            with self.subTest(native=native):
                status, calls, output = self.merge(self.GATED, native=native, base_now="release")
                self.assertEqual((status, calls), (5, []), output)
                self.assertIn("now targets 'release'", output)

    def test_a_changed_or_unreadable_target_keeps_the_champion_hold(self):
        # Changed before the precondition gate, and changed while it ran; "" is an unreadable target.
        for native in (False, True):
            for moved in ({"base_now": "release"}, {"base_now": ""},
                          {"base_later": "release"}, {"base_later": ""}):
                with self.subTest(native=native, **moved):
                    status, calls, output = self.merge(self.GATED, native=native, release=True, **moved)
                    self.assertEqual((status, calls, self.writes), (5, [], []), output)

    def test_a_pending_release_is_written_once_when_the_target_is_unchanged(self):
        for config in (self.GATED, {}):
            for native in (False, True):
                with self.subTest(gated=bool(config), native=native):
                    status, calls, output = self.merge(config, native=native, release=True)
                    self.assertEqual(self.writes, ["comment", "unlabel"], output)
                    self.assertTrue(calls, output)

    def test_a_dry_run_previews_the_retarget_hold(self):
        for native in (False, True):
            for target in ("release", ""):
                with self.subTest(native=native, target=target):
                    status, calls, output = self.merge(
                        self.GATED, native=native, release=True, dry_run=True, base_now=target)
                    self.assertEqual((status, calls, self.writes), (0, [], []), output)
                    self.assertIn("[dry-run] Would HOLD merge of PR #7", output)
                    self.assertNotIn("Would merge", output)
            status, calls, output = self.merge(self.GATED, native=native, dry_run=True)
            self.assertEqual((status, calls), (0, []), output)
            self.assertIn("Would merge PR #7", output)

    def test_a_merge_in_progress_is_written_once_then_awaited(self):
        for native in (False, True):
            with self.subTest(native=native):
                status, calls, output = self.merge(self.GATED, native=native, pending=True)
                self.assertEqual((status, len(calls)), (5, 1), output)
                self.assertIn("still pending", output)
                status, calls, output = self.merge(self.GATED, native=native, pending=True, merged_after=3)
                self.assertEqual((status, len(calls)), (0, 1), output)

    def test_a_stale_digest_refusal_stays_a_failure(self):
        status, calls, output = self.merge(self.GATED, native=True, gate_rc=1)
        self.assertEqual((status, calls), (1, []), output)
        self.assertIn("STALE", output)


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
