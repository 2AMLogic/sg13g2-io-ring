"""Hermetic tests for the native-deck runner, layout/run_native_drc.py.

klt and the standalone KLayout binary are fakes: small scripts that record
every invocation and replay canned JSON documents with canned exit codes, so
no klt, no KLayout and no PDK is needed. The pin, the table, the listing and
the controls are written to a throwaway data directory, and a throwaway PDK
tree holds the files the pin hashes. The only thing read from this repository
is the klt pin's commit, which the fake klt reports so the runner's build
check passes. ``LAYOUT_DIR`` is put on ``sys.path`` because ``layout/`` is a
script directory, not a package.
"""

from __future__ import annotations

import contextlib
import hashlib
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

import run_native_drc
import toolchain_pin

KLT_COMMIT = toolchain_pin.load_pin().last_verified_commit
KLAYOUT_VERSION = "0.30.12"
COMMIT = "5" * 40
CURATED_HASH = "sha256:" + "b" * 64
DRC = "libs.tech/klayout/tech/drc"
SHAPE = [{"layer": [9, 0], "rect_um": [0, 0, 1, 10]}]

#: Records argv, then replays the step the behaviour file holds for it.
FAKE_KLT = """\
import hashlib, json, os, sys

here = os.path.dirname(os.path.abspath(__file__))
argv = sys.argv[1:]
with open(os.path.join(here, "calls.log"), "a") as log:
    log.write(json.dumps(argv) + "\\n")
with open(os.path.join(here, "behaviour.json")) as handle:
    behaviour = json.load(handle)


def replay(step):
    sys.stdout.write(step.get("stdout", ""))
    sys.stderr.write(step.get("stderr", ""))
    sys.exit(step["returncode"])


def argument(flag):
    return argv[argv.index(flag) + 1]


if argv[0] == "--help":
    replay(behaviour["help"])
if argv[0] == "version":
    replay(behaviour["version"])
if argv[0] == "deck":
    replay(behaviour["deck_info"])
if argv[0] == "draw":
    with open(argument("--params")) as handle:
        params = handle.read()
    with open(argument("-o"), "wb") as stream:
        stream.write(b"FAKEGDS" + hashlib.sha256(params.encode()).digest())
    print(json.dumps({"generator": "draw"}))
    sys.exit(0)
if argv[0] == "drc":
    deck = os.path.basename(argument("--deck-file"))
    if "--list-rule-categories" in argv:
        replay(behaviour["listing"][deck])
    layout = argv[-1]
    step = behaviour["runs"].get(deck + ":" + os.path.basename(layout), behaviour["runs"]["default"])
    report = step.get("report")
    if report is None:
        stdout = step.get("stdout", "")
    else:
        report["provenance"].setdefault("input", {}).setdefault(
            "content_hash",
            "sha256:" + hashlib.sha256(open(layout, "rb").read()).hexdigest(),
        )
        stdout = json.dumps(report)
    if "--keep-deck-artifacts" in argv:
        with open(os.path.join(argument("--keep-deck-artifacts"), "deck-stdout.log"), "w") as log:
            log.write(step.get("log", ""))
    replay({"returncode": step["returncode"], "stdout": stdout, "stderr": step.get("stderr", "")})
sys.stderr.write("fake klt: unexpected argv " + " ".join(argv))
sys.exit(99)
"""

#: Answers `-v` with the version a sibling file names.
FAKE_KLAYOUT = """\
#!/usr/bin/env python3
import os, sys
sys.stdout.write("KLayout " + open(os.path.splitext(sys.argv[0])[0] + ".version").read().strip() + "\\n")
"""


def klt_help(*names):
    lines = [
        "usage: klt [-h] [--version] <command> ...",
        "",
        "positional arguments:",
        "  <command>",
        *(f"    {name:<20}run something" for name in names),
    ]
    return "\n".join(lines) + "\n"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fake_stream(fixture: dict) -> str:
    """The sha256 of the stream the fake klt writes for a fixture description."""
    params = json.dumps({"dbu_um": 0.001, **fixture})
    return hashlib.sha256(b"FAKEGDS" + hashlib.sha256(params.encode()).digest()).hexdigest()


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


class FileDigestTest(unittest.TestCase):
    def test_hashes_all_bytes_with_bounded_reads(self):
        for data in (b"", b"abc", bytes(range(256)) * 8192 + b"tail"):
            with self.subTest(length=len(data)):
                with mock.patch("builtins.open", mock.mock_open(read_data=data)) as opened:
                    digest = run_native_drc.file_digest("layout.gds")
                self.assertEqual(digest, hashlib.sha256(data).hexdigest())
                opened.assert_called_once_with("layout.gds", "rb")
                for call in opened.return_value.read.call_args_list:
                    size, = call.args
                    self.assertGreater(size, 0)
                    self.assertLessEqual(size, 1 << 20)

    def test_missing_file_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "missing.gds"
            with self.assertRaises(FileNotFoundError):
                run_native_drc.file_digest(path)
            with self.assertRaisesRegex(run_native_drc.NativeDrcError, r"missing\.gds cannot be read") as cm:
                run_native_drc.sha256_file(path)
            self.assertIsInstance(cm.exception.__cause__, FileNotFoundError)


class Harness(unittest.TestCase):
    #: The controls besides Pas.a: name, family, and the rule each targets.
    others = (("lu", "LU", "LU.x"), ("pad", "Pad", "Pad.a1"), ("slt", "Slt", "Slt.x"))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.fake_dir = self.root / "fake"
        self.fake_dir.mkdir()
        self.calls = self.fake_dir / "calls.log"

        # The PDK tree the pin hashes, with a release marker in its parent.
        self.pdk = self.root / "pdk" / "ihp-sg13g2"
        self.decks = {"main": f"{DRC}/main.drc", "extra": f"{DRC}/rule_decks/extra.drc"}
        for rel in self.decks.values():
            write(self.pdk / rel, f"# {rel}\n")
        write(self.pdk / DRC / "rule_decks/sg13g2_tech_default.json", "{}\n")
        write(self.root / "pdk" / ".fetched-version", "0.3.0\n")

        # The data directory: pin, table, listing, controls.
        self.data = self.root / "layout" / "native_drc"
        files = {
            path.relative_to(self.pdk).as_posix(): sha256(path)
            for path in sorted(self.pdk.rglob("*"))
            if path.is_file()
        }
        self.hashes = {name: files[rel] for name, rel in self.decks.items()}
        self.pin = {
            "schema": run_native_drc.PIN_SCHEMA,
            "pdk": {
                "name": "ihp-sg13g2",
                "release": "0.3.0",
                "commit": COMMIT,
                "source": "https://example.invalid/pdk",
                "drc_dir": DRC,
                "files": files,
            },
            "klayout_version": KLAYOUT_VERSION,
            "decks": {
                "main": {"file": self.decks["main"], "sha256": self.hashes["main"], "vars": {"tables": "main", "no_beol": "false", "threads": "2"}},
                "extra": {"file": self.decks["extra"], "sha256": self.hashes["extra"], "vars": {"threads": "2"}},
            },
            "switches": {
                "always": {"text": "no switch"},
                "beol": {"deck": "main", "vars": {"no_beol": "false"}, "text": "BEOL on"},
                "sealring_boundary": {"deck": "main", "vars": {}, "text": "EdgeSeal.boundary"},
            },
        }
        write(self.data / run_native_drc.PIN_NAME, json.dumps(self.pin))
        self.declared = {
            "main": ["Pas.a", "Seal.n", "Other.a", "Slt.x"],
            "extra": ["Pad.a1", "Ant.a", "LU.x"],
        }
        self.unmodelled = [
            "Ant.a",
            "Den.g",
            "LU.a",
            "LU.x",
            "Pad.a1",
            "Pas.a",
            "Pas.b",
            "Seal.l",
            "Seal.n",
            "Slt.x",
        ]
        listing = {
            "schema": run_native_drc.LISTING_SCHEMA,
            "klt_git_commit": KLT_COMMIT,
            "klt_version": "0.10.8.test",
            "klayout_version": KLAYOUT_VERSION,
            "curated_deck": {
                "name": "sg13g2",
                "content_hash": CURATED_HASH,
                "enforced_rule_count": 68,
                "unmodeled_rules": self.unmodelled,
            },
            "decks": {
                name: {
                    "content_hash": "sha256:" + self.hashes[name],
                    "rule_category_count": len(rules),
                    "rule_categories": rules,
                }
                for name, rules in self.declared.items()
            },
        }
        write(self.data / run_native_drc.LISTING_NAME, json.dumps(listing))
        self.rows = [
            {"id": "Pas.a", "spec": "SIGN.3", "deck": "main", "switch": "always", "proof": "declared"},
            {"id": "Seal.n", "spec": "SIGN.1", "deck": "main", "switch": "beol", "proof": "declared"},
            {"id": "Pad.a1", "spec": "SIGN.3", "deck": "extra", "switch": "always", "proof": "declared"},
            {"id": "Ant.a", "spec": "SIGN.1", "deck": "extra", "switch": "always", "proof": "declared"},
            # Den.g is not in main's listing: the deck opens it only when it fires.
            {"id": "Den.g", "spec": "SIGN.1", "deck": "main", "switch": "always", "proof": "log"},
            {"id": "Seal.l", "spec": "SIGN.1", "deck": "main", "switch": "sealring_boundary", "proof": "geometry"},
            {"id": "Pas.b", "spec": "SIGN.1", "deck": "main", "switch": "always", "proof": "declared"},
            {"id": "LU.a", "spec": "SIGN.3", "manual": "measure the tie distance by hand"},
            {"id": "Slt.x", "spec": "SIGN.1", "deck": "main", "switch": "always", "proof": "declared"},
            {"id": "LU.x", "spec": "SIGN.3", "deck": "extra", "switch": "always", "proof": "declared"},
        ]
        write(
            self.data / run_native_drc.TABLE_NAME,
            json.dumps(
                {
                    "schema": run_native_drc.TABLE_SCHEMA,
                    "sign3": {"rules": ["LU.a", "Pad.a1", "Pas.a"]},
                    "rows": self.rows,
                }
            ),
        )
        self.clean_shapes = {"shapes": [{"layer": [9, 0], "rect_um": [0, 0, 3, 10]}]}
        # One control per family; `others` names the three besides Pas.a.
        self.controls = [
            {
                "name": "pas",
                "family": "Pas",
                "rule": "Pas.a",
                "planted_fault": "narrow",
                "fault": {"shapes": SHAPE},
                "clean": self.clean_shapes,
            },
            *(
                {
                    "name": name,
                    "family": family,
                    "rule": rule,
                    "planted_fault": "planted",
                    "fault": {"shapes": SHAPE},
                    "clean": self.clean_shapes,
                }
                for name, family, rule in self.others
            ),
        ]
        write(
            self.data / run_native_drc.CONTROLS_NAME,
            json.dumps({"schema": run_native_drc.CONTROLS_SCHEMA, "controls": self.controls}),
        )

        # The fakes and their default behaviour.
        # An executable script: `--klayout-binary` takes one path, as klt's does.
        self.klayout = self.fake_dir / "klayout"
        write(self.klayout, FAKE_KLAYOUT)
        self.klayout.chmod(0o755)
        write(self.fake_dir / "klayout.version", KLAYOUT_VERSION + "\n")
        self.klt = self.fake_dir / "klt.py"
        write(self.klt, FAKE_KLT)
        self.behaviour = {
            "help": {"returncode": 0, "stdout": klt_help(
                "deck", "draw", "drc", "lvs", "version", "sim", "extract", "inspect", "diff", "components")},
            "version": {"returncode": 0, "stdout": json.dumps({"version": "0.10.8.test", "git_commit": KLT_COMMIT})},
            "deck_info": self.step({"decks": [listing["curated_deck"] | {"deck": "sg13g2"}]}),
            # keyed by deck-file basename, which is what the fake dispatches on
            "listing": {
                Path(self.decks[name]).name: self.step(
                    {
                        "rule_categories": rules,
                        "rule_category_count": len(rules),
                        "provenance": self.provenance(name),
                    }
                )
                for name, rules in self.declared.items()
            },
            # Every deck completes cleanly on the default layout; a run on any
            # other layout name falls back to `default`, which carries main's
            # deck hash and so fails closed for any other deck.
            "runs": {"default": self.run_report("main")},
        }
        for name in self.decks:
            self.set_run(name, self.run_report(name))
        self.layout = self.root / "cell.gds"
        self.layout.write_bytes(b"cell")
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ("KLT_KLAYOUT_BINARY", "SG13G2_PDK_PATH", "PDK_ROOT", "PDK"):
            os.environ.pop(name, None)
        self.data_patch = mock.patch.object(run_native_drc, "DATA_DIR", self.data)
        self.data_patch.start()
        self.addCleanup(self.data_patch.stop)
        self.flush()

    # -- building canned documents -------------------------------------

    def step(self, document: dict, returncode: int = 0, stderr: str = "") -> dict:
        return {"returncode": returncode, "stdout": json.dumps(document) + "\n", "stderr": stderr}

    def provenance(self, deck: str) -> dict:
        return {
            "deck": {"name": self.decks[deck], "content_hash": "sha256:" + self.hashes[deck]},
            "klt_git_commit": KLT_COMMIT,
            "klt_version": "0.10.8.test",
            "klayout_version": KLAYOUT_VERSION,
        }

    def run_report(self, name: str, counts: dict | None = None, declared: list | None = None, **overrides) -> dict:
        """A completed native-deck report for deck ``name``; ``overrides`` replace provenance."""
        counts = counts or {}
        report = {
            "schema_version": 3,
            "status": "violations" if counts else "coverage_unknown",
            "violation_count": sum(counts.values()),
            "rule_counts": counts,
            "coverage": {"rule_categories": list(self.declared[name] if declared is None else declared)},
            "provenance": self.provenance(name) | overrides,
        }
        return {"returncode": 3 if counts else 4, "report": report, "log": ""}

    def set_run(self, deck: str, step: dict, layout: str = "cell.gds") -> None:
        """Queue the fake's answer for ``deck`` on the layout named ``layout``.
        The fake keys its answers by deck-file basename and layout basename."""
        self.behaviour["runs"][f"{Path(self.decks[deck]).name}:{layout}"] = step

    def set_for_layouts(self, decks: dict[str, dict], *names: str) -> None:
        for name in names or ("cell.gds",):
            for deck, step in decks.items():
                self.set_run(deck, step, name)

    def flush(self) -> None:
        (self.fake_dir / "behaviour.json").write_text(json.dumps(self.behaviour))

    # -- running the runner --------------------------------------------

    def argv(self, *arguments: str, pdk: bool = True) -> list[str]:
        argv = [
            *arguments,
            "--klt",
            shlex.join([sys.executable, str(self.klt)]),
            "--klayout-binary",
            str(self.klayout),
        ]
        return [*argv, "--pdk-dir", str(self.pdk)] if pdk else argv

    def invoke(self, *arguments: str, pdk: bool = True) -> tuple[int, str, str]:
        self.flush()
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = run_native_drc.main(self.argv(*arguments, pdk=pdk))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def deck_calls(self) -> list[list[str]]:
        """The argv of every fake klt call that ran a deck on a layout."""
        if not self.calls.exists():
            return []
        calls = [json.loads(line) for line in self.calls.read_text().splitlines()]
        return [argv for argv in calls if argv[0] == "drc" and "--list-rule-categories" not in argv]

    def clean_all(self) -> dict[str, dict]:
        """Every deck completes with no finding and opens every rule it declares."""
        return {name: self.run_report(name) for name in self.decks}


class PreflightTest(Harness):
    def test_the_clean_layout_is_clean_only_while_every_rule_is_covered(self):
        decks = self.clean_all()
        decks["main"]["log"] = "Executing rule Den.g\n"
        decks["main"]["report"]["coverage"]["rule_categories"].append("Pas.b")
        self.set_for_layouts(decks)
        code, out, err = self.invoke("check", "--layout", str(self.layout))
        # LU.a is a manual row and Seal.l is geometry-gated: neither is ever
        # clean here, so the layout is `not checked` although nothing was found.
        self.assertEqual(code, 4, err)
        self.assertIn("table: 8 clean, 0 violations, 2 not checked", out)
        self.assertIn("not checked: LU.a", out)
        self.assertIn("not checked: Seal.l", out)
        self.assertIn("native DRC: not checked", out)

    def test_every_rule_proved_clean_makes_the_layout_clean(self):
        table = json.loads((self.data / run_native_drc.TABLE_NAME).read_text())
        table["rows"] = [row for row in table["rows"] if row["id"] != "LU.a" and row["id"] != "Seal.l"]
        write(self.data / run_native_drc.TABLE_NAME, json.dumps(table))
        decks = self.clean_all()
        decks["main"]["log"] = "Executing rule Den.g\n"
        decks["main"]["report"]["coverage"]["rule_categories"].append("Pas.b")
        self.set_for_layouts(decks)
        code, out, err = self.invoke("check", "--layout", str(self.layout))
        self.assertEqual(code, 0, err)
        self.assertIn("table: 8 clean, 0 violations, 0 not checked", out)
        self.assertIn("native DRC: clean", out)

    def test_the_pin_check_runs_before_any_deck(self):
        self.behaviour["help"] = {"returncode": 0, "stdout": klt_help("drc")}
        code, out, err = self.invoke("check", "--layout", str(self.layout))
        self.assertEqual(code, 1)
        self.assertEqual(self.deck_calls(), [])
        self.assertIn("missing 9 commands", err)
        self.assertIn("- deck", err)
        self.assertIn("- draw", err)
        self.assertIn("- sim", err)

    def test_a_klt_that_is_not_the_pinned_build_is_refused(self):
        self.behaviour["version"]["stdout"] = json.dumps({"git_commit": "0" * 40})
        code, _out, err = self.invoke("check", "--layout", str(self.layout))
        self.assertEqual(code, 1)
        self.assertIn("not the pinned one", err)
        self.assertEqual(self.deck_calls(), [])

    def test_another_klayout_version_is_refused(self):
        write(self.fake_dir / "klayout.version", "0.30.11\n")
        code, _out, err = self.invoke("check", "--layout", str(self.layout))
        self.assertEqual(code, 1)
        self.assertIn("KLayout version is wrong", err)
        self.assertEqual(self.deck_calls(), [])

    def test_a_missing_klayout_binary_is_refused(self):
        self.klayout.unlink()
        code, _out, err = self.invoke("check", "--layout", str(self.layout))
        self.assertEqual(code, 1)
        self.assertIn("did not answer `-v`", err)

    def test_another_pdk_release_is_refused(self):
        write(self.root / "pdk" / ".fetched-version", "0.4.0\n")
        code, _out, err = self.invoke("check", "--layout", str(self.layout))
        self.assertEqual(code, 1)
        self.assertIn("records release '0.4.0'", err)

    def test_a_changed_pdk_file_is_refused(self):
        write(self.pdk / DRC / "rule_decks/extra.drc", "# edited\n")
        code, _out, err = self.invoke("check", "--layout", str(self.layout))
        self.assertEqual(code, 1)
        self.assertIn(f"{DRC}/rule_decks/extra.drc: sha256 differs from the pin", err)
        self.assertEqual(self.deck_calls(), [])

    def test_a_pdk_file_the_pin_does_not_name_is_refused(self):
        write(self.pdk / DRC / "rule_decks/sneaky.drc", "# not pinned\n")
        code, _out, err = self.invoke("check", "--layout", str(self.layout))
        self.assertEqual(code, 1)
        self.assertIn("sneaky.drc: present in the PDK but not in the pin", err)

    def test_a_pdk_without_a_release_marker_is_held_to_its_hashes(self):
        (self.root / "pdk" / ".fetched-version").unlink()
        self.set_for_layouts(self.clean_all())
        out = self.root / "record.json"
        code, _out, err = self.invoke("check", "--layout", str(self.layout), "-o", str(out))
        self.assertEqual(code, 4, err)  # LU.a and Seal.l stay not checked
        pdk = json.loads(out.read_text())["toolchain"]["pdk"]
        self.assertEqual((pdk["release"], pdk["release_marker"]), ("0.3.0", "absent"))

    def test_a_stale_listing_is_refused_before_any_deck_runs(self):
        live = self.behaviour["deck_info"]["stdout"]
        document = json.loads(live)
        document["decks"][0]["unmodeled_rules"] = self.unmodelled[:-1]
        self.behaviour["deck_info"]["stdout"] = json.dumps(document)
        code, _out, err = self.invoke("check", "--layout", str(self.layout))
        self.assertEqual(code, 1)
        self.assertIn("unmodeled_rules differs", err)
        self.assertIn("re-derive the listing", err)
        self.assertEqual(self.deck_calls(), [])

    def test_a_deck_that_declares_other_categories_is_refused(self):
        document = json.loads(self.behaviour["listing"]["extra.drc"]["stdout"])
        document["rule_categories"].append("Pad.a2")
        self.behaviour["listing"]["extra.drc"]["stdout"] = json.dumps(document)
        code, _out, err = self.invoke("check", "--layout", str(self.layout))
        self.assertEqual(code, 1)
        self.assertIn("deck 'extra' declares different rule categories", err)

    def test_a_listing_run_by_another_build_is_refused(self):
        document = json.loads(self.behaviour["listing"]["extra.drc"]["stdout"])
        document["provenance"]["klayout_version"] = "0.30.11"
        self.behaviour["listing"]["extra.drc"]["stdout"] = json.dumps(document)
        code, _out, err = self.invoke("check", "--layout", str(self.layout))
        self.assertEqual(code, 1)
        self.assertIn("records KLayout '0.30.11'", err)


class DeckRunTest(Harness):
    def closed(self, step: dict, *words: str) -> None:
        self.set_run("main", step)
        out = self.root / "record.json"
        code, _out, err = self.invoke("check", "--layout", str(self.layout), "-o", str(out))
        self.assertEqual(code, 1, err)
        self.assertIn("failed closed; no verdict", err)
        for word in words:
            self.assertIn(word, err)
        self.assertFalse(out.exists())

    def test_a_deck_that_errors_fails_closed(self):
        step = self.run_report("main")
        step.update(returncode=1, report=None, stdout="", stderr=json.dumps({"error": {"message": "klayout reported an error while running the deck script"}}))
        self.closed(step, "exited 1", "klayout reported an error")

    def test_a_usage_error_fails_closed(self):
        step = self.run_report("main")
        step.update(returncode=2, report=None, stdout="")
        self.closed(step, "exited 2")

    def test_a_report_that_is_not_json_fails_closed(self):
        step = self.run_report("main")
        step.update(report=None, stdout="not json")
        self.closed(step, "printed no JSON report")

    def test_a_run_that_tolerated_deck_errors_fails_closed(self):
        step = self.run_report("main")
        step["report"]["engine_deck_errors"] = {"exit_status": 1, "error_lines": ["ERROR: boom"]}
        self.closed(step, "tolerated deck errors")

    def test_a_run_with_an_unfinished_status_fails_closed(self):
        step = self.run_report("main")
        step["report"]["status"] = "error"
        self.closed(step, "'error', not a completed run")

    def test_a_run_of_another_deck_hash_fails_closed(self):
        step = self.run_report("main", deck={"name": "other.drc", "content_hash": "sha256:" + "c" * 64})
        self.closed(step, "ran deck hash 'sha256:" + "c" * 64 + "'")

    def test_a_run_on_another_input_fails_closed(self):
        step = self.run_report("main")
        step["report"]["provenance"]["input"] = {"content_hash": "sha256:" + "d" * 64}
        self.closed(step, "hashed the input as 'sha256:" + "d" * 64 + "'")

    def test_a_report_from_another_klt_or_klayout_fails_closed(self):
        self.closed(self.run_report("main", klt_git_commit="0" * 40), "records klt commit")
        self.closed(self.run_report("main", klayout_version="0.30.11"), "records KLayout '0.30.11'")

    def test_a_run_that_kept_no_deck_log_fails_closed(self):
        original = FAKE_KLT.replace('"deck-stdout.log"', '"elsewhere.log"')
        write(self.klt, original)
        self.closed(self.run_report("main"), "kept no deck log")

    def test_a_report_without_rule_counts_fails_closed(self):
        step = self.run_report("main")
        step["report"]["rule_counts"] = "none"
        self.closed(step, "no rule_counts")

    def test_every_pin_is_passed_to_klt_in_argv(self):
        self.set_for_layouts(self.clean_all())
        self.invoke("check", "--layout", str(self.layout), "--top", "TOP")
        main = next(argv for argv in self.deck_calls() if argv[argv.index("--deck-file") + 1].endswith("main.drc"))
        self.assertEqual(main[main.index("--expect-deck-hash") + 1], "sha256:" + self.hashes["main"])
        self.assertEqual(main[main.index("--min-klayout-version") + 1], KLAYOUT_VERSION)
        self.assertEqual(main[main.index("--deck-file") + 1], str(self.pdk / DRC / "main.drc"))
        self.assertIn("--deck-var", main)
        self.assertEqual(main[main.index("--top") + 1], "TOP")
        self.assertEqual(main[-1], str(self.layout))
        self.assertIn("--keep-deck-artifacts", main)
        self.assertEqual(main[main.index("--klayout-binary") + 1], str(self.klayout))


class RuleStatusTest(Harness):
    def statuses(self, decks: dict[str, dict]) -> dict[str, str]:
        self.set_for_layouts(decks)
        out = self.root / "record.json"
        code, _stdout, err = self.invoke("check", "--layout", str(self.layout), "-o", str(out))
        self.assertIn(code, (0, 3, 4), err)
        layout = json.loads(out.read_text())["layout"]
        return {
            "violations": layout["table"]["violations"],
            "not_checked": layout["table"]["not_checked"],
            "clean": layout["table"]["clean"],
        }

    def test_a_finding_is_a_violation_with_its_count(self):
        decks = self.clean_all()
        decks["main"]["report"]["rule_counts"] = {"Pas.a": 2, "Act.a": 1}
        decks["main"]["report"]["violation_count"] = 3
        decks["main"]["report"]["status"] = "violations"
        decks["main"]["returncode"] = 3
        result = self.statuses(decks)
        self.assertEqual(result["violations"], {"Pas.a": 2})
        # Den.g has no log line and Pas.b was not opened: both stay not checked.
        self.assertEqual(result["not_checked"], ["Den.g", "LU.a", "Pas.b", "Seal.l"])
        self.assertEqual(result["clean"], 5)  # every declared row but Pas.a

    def test_a_rule_the_deck_did_not_open_is_not_checked(self):
        decks = self.clean_all()
        decks["main"]["report"]["coverage"]["rule_categories"] = ["Seal.n", "Other.a"]
        decks["extra"]["report"]["coverage"]["rule_categories"] = ["Ant.a"]
        result = self.statuses(decks)
        self.assertEqual(
            result["not_checked"],
            ["Den.g", "LU.a", "LU.x", "Pad.a1", "Pas.a", "Pas.b", "Seal.l", "Slt.x"],
        )

    def test_a_rule_no_run_deck_holds_is_not_checked(self):
        result = self.statuses(self.clean_all())
        self.assertIn("LU.a", result["not_checked"])
        self.assertEqual(result["clean"], 6)  # every row a run deck opens

    def test_a_finding_only_rule_needs_the_decks_own_log_line(self):
        decks = self.clean_all()
        decks["main"]["log"] = "2026-01-01: Executing rule Den.g\n"
        result = self.statuses(decks)
        self.assertNotIn("Den.g", result["not_checked"])
        decks["main"]["log"] = "Executing rule Other.a\n"
        result = self.statuses(decks)
        self.assertIn("Den.g", result["not_checked"])

    def test_a_geometry_gated_rule_is_clean_only_when_the_deck_opens_it(self):
        decks = self.clean_all()
        decks["main"]["report"]["coverage"]["rule_categories"].append("Seal.l")
        result = self.statuses(decks)
        self.assertNotIn("Seal.l", result["not_checked"])
        decks["main"]["report"]["coverage"]["rule_categories"].remove("Seal.l")
        self.assertIn("Seal.l", self.statuses(decks)["not_checked"])

    def test_not_checked_is_never_promoted_to_clean(self):
        deck = run_native_drc.Deck("main", self.decks["main"], self.hashes["main"], {})
        layout_hash = sha256(self.layout)
        pinned = {"klt_commit": KLT_COMMIT, "klayout_version": KLAYOUT_VERSION}

        def judged(declared: list[str]) -> run_native_drc.DeckRun:
            report = self.run_report("main", declared=declared)["report"]
            report["provenance"]["input"] = {"content_hash": "sha256:" + layout_hash}
            run = run_native_drc.judge_deck(
                "main", deck, 4, json.dumps(report), "", "", layout_hash, pinned
            )
            self.assertTrue(run.completed, run.problems)
            return run

        silent, opened = judged([]), judged(["Pas.a"])
        row = run_native_drc.Row("Pas.a", "SIGN.1", "main", "always", "declared")
        self.assertEqual(run_native_drc.rule_status(row, {"main": silent})[0], "not checked")
        self.assertEqual(run_native_drc.rule_status(row, {})[0], "not checked")
        self.assertEqual(run_native_drc.rule_status(row, {"main": opened})[0], "clean")
        unchecked = (run_native_drc.NOT_CHECKED, "no")
        self.assertEqual(run_native_drc.overall({"main": silent}, {"Pas.a": unchecked}), run_native_drc.NOT_CHECKED)
        self.assertEqual(run_native_drc.overall({"main": opened}, {"Pas.a": unchecked}), run_native_drc.NOT_CHECKED)
        clean = (run_native_drc.CLEAN, "yes")
        self.assertEqual(run_native_drc.overall({"main": opened}, {"Pas.a": clean}), run_native_drc.CLEAN)

    def test_the_record_names_everything_a_verdict_depends_on(self):
        decks = self.clean_all()
        decks["main"]["log"] = "Executing rule Den.g\n"
        self.set_for_layouts(decks)
        out = self.root / "record.json"
        self.invoke("check", "--layout", str(self.layout), "-o", str(out))
        document = json.loads(out.read_text())
        layout = document["layout"]
        self.assertEqual(layout["sha256"], sha256(self.layout))
        self.assertEqual(
            document["toolchain"]["klt"],
            {"version": "0.10.8.test", "git_commit": KLT_COMMIT, "klayout_version_expected": None},
        )
        self.assertEqual(document["toolchain"]["klayout"]["version"], KLAYOUT_VERSION)
        pdk = document["toolchain"]["pdk"]
        self.assertEqual((pdk["release"], pdk["commit"], pdk["files_verified"]), ("0.3.0", COMMIT, 3))
        self.assertEqual(pdk["release_marker"], ".fetched-version = 0.3.0")
        for name in self.decks:
            run = layout["decks"][name]
            self.assertEqual(run["content_hash"], "sha256:" + self.hashes[name])
            self.assertEqual(run["switches"], self.pin["decks"][name]["vars"])
        self.assertEqual(sorted(layout["decks"]), sorted(self.decks))
        self.assertEqual(layout["table"]["clean"] + len(layout["table"]["not_checked"]), len(self.rows))


class ControlsTest(Harness):
    def register(self, name: str, deck: str, fault: dict, clean: dict) -> None:
        """Queue the fake's answers for control ``name``: ``fault`` on its fault
        layout, ``clean`` on its twin, and a clean run of every other deck."""
        for layout, step in ((f"{name}-fault.gds", fault), (f"{name}-clean.gds", clean)):
            self.set_for_layouts(
                {other: step if other == deck else self.run_report(other) for other in self.decks},
                layout,
            )

    def pass_others(self) -> None:
        for name, _family, rule in self.others:
            deck = "main" if rule == "Slt.x" else "extra"
            self.register(name, deck, self.run_report(deck, {rule: 1}), self.run_report(deck))

    def control_run(self, fault: dict, clean: dict) -> tuple[int, str, str]:
        self.register("pas", "main", fault, clean)
        self.pass_others()
        return self.invoke("controls")

    def record(self) -> tuple[dict, Path]:
        (path,) = (self.data / "records").glob("*-controls.json")
        return json.loads(path.read_text()), path

    def test_the_controls_pass_when_each_fault_fires_and_each_twin_is_clean(self):
        code, out, err = self.control_run(self.run_report("main", {"Pas.a": 1}), self.run_report("main"))
        self.assertEqual(code, 0, err)
        self.assertIn("pas: pass (rule Pas.a; fault 1, clean 0)", out)
        self.assertIn("lu: pass (rule LU.x; fault 1, clean 0)", out)
        document, record_path = self.record()
        self.assertEqual(document["status"], "pass")
        self.assertEqual(len(document["controls"]), 4)
        (control,) = [c for c in document["controls"] if c["name"] == "pas"]
        self.assertEqual(control["verdict"], "pass")
        self.assertEqual(
            (control["fault"]["target_status"], control["clean"]["target_status"]),
            ("violations", "clean"),
        )
        self.assertEqual(
            (control["fault"]["target_count"], control["clean"]["target_count"]), (1, 0)
        )
        # Each fixture's stream hash is recorded: the fault and the twin differ.
        self.assertEqual(control["fault"]["sha256"], fake_stream({"shapes": SHAPE}))
        self.assertEqual(control["clean"]["sha256"], fake_stream(self.clean_shapes))
        self.assertNotEqual(control["fault"]["sha256"], control["clean"]["sha256"])
        self.assertTrue(record_path.with_suffix(".md").exists())

    def test_the_fixtures_are_written_with_klt_draw(self):
        code, _out, err = self.control_run(self.run_report("main", {"Pas.a": 1}), self.run_report("main"))
        self.assertEqual(code, 0, err)
        calls = [json.loads(line) for line in self.calls.read_text().splitlines()]
        draws = [argv for argv in calls if argv[0] == "draw"]
        self.assertEqual(len(draws), 8)
        self.assertEqual(draws[0][draws[0].index("--cell-name") + 1], "TOP")
        self.assertTrue(draws[0][draws[0].index("-o") + 1].endswith("pas-fault.gds"))

    def test_a_control_fails_when_the_fault_is_not_flagged(self):
        code, out, _err = self.control_run(self.run_report("main"), self.run_report("main"))
        self.assertEqual(code, 1)
        self.assertIn("pas: fail (rule Pas.a; fault 0, clean 0)", out)
        self.assertIn("controls: fail", out)

    def test_a_control_fails_when_the_clean_twin_is_flagged(self):
        code, out, _err = self.control_run(
            self.run_report("main", {"Pas.a": 1}), self.run_report("main", {"Pas.a": 1})
        )
        self.assertEqual(code, 1)
        self.assertIn("pas: fail (rule Pas.a; fault 1, clean 1)", out)

    def test_a_control_fails_when_the_clean_twin_only_left_the_rule_unchecked(self):
        clean = self.run_report("main", declared=["Seal.n"])
        code, out, _err = self.control_run(self.run_report("main", {"Pas.a": 1}), clean)
        self.assertEqual(code, 1)
        self.assertIn("fault 1, clean 0", out)
        self.assertIn("pas: fail", out)
        document, _path = self.record()
        (control,) = [c for c in document["controls"] if c["name"] == "pas"]
        self.assertEqual(control["clean"]["target_status"], "not checked")

    def test_the_controls_fail_when_a_family_has_no_passing_control(self):
        self.register("pas", "main", self.run_report("main", {"Pas.a": 1}), self.run_report("main"))
        for name, _family, rule in self.others:
            deck = "main" if rule == "Slt.x" else "extra"
            self.register(name, deck, self.run_report(deck), self.run_report(deck))
        code, out, _err = self.invoke("controls")
        self.assertEqual(code, 1)
        self.assertIn("pas: pass", out)
        self.assertIn("lu: fail", out)
        self.assertIn("controls: fail", out)

    def test_a_control_naming_an_unknown_rule_is_refused(self):
        controls = json.loads((self.data / run_native_drc.CONTROLS_NAME).read_text())
        controls["controls"][0]["rule"] = "Nope.a"
        write(self.data / run_native_drc.CONTROLS_NAME, json.dumps(controls))
        code, _out, err = self.invoke("controls")
        self.assertEqual(code, 1)
        self.assertIn("which no run deck holds", err)

    def test_a_control_in_no_known_family_is_refused(self):
        controls = json.loads((self.data / run_native_drc.CONTROLS_NAME).read_text())
        controls["controls"][0]["family"] = "Mim"
        write(self.data / run_native_drc.CONTROLS_NAME, json.dumps(controls))
        code, _out, err = self.invoke("controls")
        self.assertEqual(code, 1)
        self.assertIn("family 'Mim' is not one of LU, Pad, Slt, Pas", err)


class CliTest(Harness):
    def test_a_missing_layout_is_refused_before_any_deck_runs(self):
        code, _out, err = self.invoke("check", "--layout", str(self.root / "absent.gds"))
        self.assertEqual(code, 1)
        self.assertIn("absent.gds", err)

    def test_an_unknown_command_is_a_usage_error(self):
        code, _out, _err = self.invoke("signoff")
        self.assertEqual(code, 2)

    def test_the_pdk_is_found_through_the_environment(self):
        with mock.patch.dict(os.environ, {"SG13G2_PDK_PATH": str(self.pdk)}):
            code, _out, err = self.invoke("check", "--layout", str(self.layout), pdk=False)
        self.assertEqual(code, 4, err)
        self.assertEqual(len(self.deck_calls()), 2)
        with mock.patch.dict(os.environ, {"PDK_ROOT": str(self.root / "pdk"), "PDK": "ihp-sg13g2"}):
            code, _out, err = self.invoke("check", "--layout", str(self.layout), pdk=False)
        self.assertEqual(code, 4, err)
        # with none of them set there is no PDK, and the run is refused
        code, _out, err = self.invoke("check", "--layout", str(self.layout), pdk=False)
        self.assertEqual(code, 1)
        self.assertIn("no PDK", err)

    def test_listing_is_derived_from_the_live_decks(self):
        out = self.root / "listing.json"
        code, stdout, err = self.invoke("listing", "-o", str(out))
        self.assertEqual(code, 0, err)
        document = json.loads(out.read_text())
        self.assertEqual(document["curated_deck"]["name"], "sg13g2")
        self.assertEqual(sorted(document["decks"]), ["extra", "main"])
        self.assertEqual(document["klt_git_commit"], KLT_COMMIT)
        self.assertIn("wrote", stdout)

    def test_the_controls_record_must_be_json(self):
        code, _out, err = self.invoke("controls", "-o", str(self.root / "record.txt"))
        self.assertEqual(code, 1)
        self.assertIn("must be a .json path", err)


class PinFileTest(Harness):
    def test_a_switch_the_deck_is_not_run_with_is_refused(self):
        pin = json.loads((self.data / run_native_drc.PIN_NAME).read_text())
        pin["switches"]["beol"]["vars"] = {"no_feol": "false"}
        write(self.data / run_native_drc.PIN_NAME, json.dumps(pin))
        code, _out, err = self.invoke("check", "--layout", str(self.layout))
        self.assertEqual(code, 1)
        self.assertIn("is not run with these globals", err)

    def test_a_deck_whose_hash_is_not_the_pinned_file_is_refused(self):
        pin = json.loads((self.data / run_native_drc.PIN_NAME).read_text())
        pin["decks"]["extra"]["sha256"] = "a" * 64
        write(self.data / run_native_drc.PIN_NAME, json.dumps(pin))
        code, _out, err = self.invoke("check", "--layout", str(self.layout))
        self.assertEqual(code, 1)
        self.assertIn("not the one pdk.files records", err)

    def test_a_table_row_naming_another_decks_switch_is_refused(self):
        table = json.loads((self.data / run_native_drc.TABLE_NAME).read_text())
        table["rows"][2]["switch"] = "beol"
        write(self.data / run_native_drc.TABLE_NAME, json.dumps(table))
        code, _out, err = self.invoke("check", "--layout", str(self.layout))
        self.assertEqual(code, 1)
        self.assertIn("belongs to deck 'main', not 'extra'", err)


if __name__ == "__main__":
    unittest.main()
