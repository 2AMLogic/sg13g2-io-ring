"""Tests for the shared klt capability check, layout/toolchain_pin.py.

Hermetic: ``klt --help`` is a fixed string laid out like argparse prints it,
and pin files are written to a temporary directory, so neither klt nor a PDK
is needed. ``LAYOUT_DIR`` is put on ``sys.path`` because ``layout/`` is a
script directory, not a package.
"""

from __future__ import annotations

import contextlib
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

LAYOUT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAYOUT_DIR))

import toolchain_pin

SHA = "14ac9485f78e7515be806b39154ee676270d2691"
INSTALL = f"git+https://github.com/2AMLogic/klayout-tools@{SHA}"

#: A subset of the pinned build's command list, in its own (non-sorted) order.
KLT_COMMANDS = (
    ("layers", ("enumerate layers of a GDSII/OASIS stream",)),
    ("drc", ("run a headless DRC deck against a GDSII/OASIS stream",)),
    (
        "deck",
        (
            "identify a built-in rule deck, resolve one to its release, report the",
            "installed build's own deck coverage, list the rule values a deck",
            "enforces, or diff two deck revisions",
        ),
    ),
    (
        "signoff",
        (
            "aggregate klt drc/lvs/extract/sim JSON envelopes into one pass/fail",
            "verdict, render a T1-T4 tier-verdict report",
        ),
    ),
    ("functional-verification", ("run a cocotb regression against Icarus/Verilog",)),
    (
        "extract",
        ("extract a schematic-equivalent netlist from a", "GDSII/OASIS stream"),
    ),
    (
        "lvs",
        (
            "compare an extracted/reference netlist pair and report",
            "mismatches",
        ),
    ),
    ("mcp", ("serve the klt verbs to MCP-capable agent frameworks",)),
    (
        "draw",
        ("write a primitive GDSII/OASIS stream from a JSON shape description",),
    ),
    (
        "version",
        ("report the running build's identity (release vs post-tag build)",),
    ),
    ("sim", ("run a headless SPICE PVT corner matrix (ngspice)",)),
    ("inspect", ("list the shapes and labels of a stream",)),
    ("diff", ("compare two layout streams",)),
    ("components", ("report connected components",)),
)
KLT_NAMES = tuple(name for name, _ in KLT_COMMANDS)

#: What ``klt drc --help`` looks like: a positional block that is not a
#: subcommand list, whose description still contains the words ``klt drc``.
SUBCOMMAND_HELP = """\
usage: klt drc [-h] [--deck DECK] [file|request]

Run a DRC rule deck against a GDSII or OASIS layout file.

positional arguments:
  file|request         path to a GDSII or OASIS layout file, OR a `klt drc`
                        request document

options:
  -h, --help            show this help message and exit
"""

MISSING = object()


def render_help(entries=KLT_COMMANDS, header="<command>", trailing=True):
    """Lay ``entries`` out the way argparse prints a subcommand list.

    The header (the subparsers metavar or its ``{a,b}`` choices) sits at
    indent 2, each command name at indent 4 and every description or
    continuation line at indent 24; a name too long for the column pushes
    its description onto the next line.
    """
    lines = [
        "usage: klt [-h] [--version] <command> ...",
        "",
        "Tools for AI agents to work with IC layout.",
        "",
        "positional arguments:",
        f"  {header}",
    ]
    for name, description in entries:
        if len(name) < 20:
            lines.append(f"    {name:<20}{description[0]}")
            rest = description[1:]
        else:
            lines.append(f"    {name}")
            rest = description
        lines.extend(f"{' ' * 24}{line}" for line in rest)
    if trailing:
        lines += [
            "",
            "options:",
            "  -h, --help            show this help message and exit",
            "  --version             print the running build's identity and exit (see `klt",
            "                        version --format json`)",
        ]
    return "\n".join(lines) + "\n"


KLT_HELP = render_help()


def help_without(*commands):
    entries = [entry for entry in KLT_COMMANDS if entry[0] not in commands]
    return render_help(entries)


def pin_mapping(**overrides):
    mapping = {
        "_comment": ["commentary keys are not pin entries"],
        "klt_install": INSTALL,
        "klt_required_commands": ["drc", "lvs"],
        "klt_last_verified_commit": SHA,
        "klayout_package_min": "klayout>=0.30",
    }
    for key, value in overrides.items():
        if value is MISSING:
            del mapping[key]
        else:
            mapping[key] = value
    return mapping


class PinCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def write_pin(self, content, name="toolchain.json"):
        path = self.root / name
        if not isinstance(content, str):
            content = json.dumps(content)
        path.write_text(content)
        return path

    def write_help(self, text, name="klt-help.txt"):
        path = self.root / name
        path.write_text(text)
        return path

    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = toolchain_pin.main(argv)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()


class ParseSubcommandsTest(unittest.TestCase):
    def test_reads_every_command_name_from_the_klt_help_layout(self):
        self.assertEqual(toolchain_pin.parse_subcommands(KLT_HELP), KLT_NAMES)

    def test_reads_the_brace_choices_layout(self):
        header = "{" + ",".join(KLT_NAMES) + "}"
        text = render_help(header=header)
        self.assertEqual(toolchain_pin.parse_subcommands(text), KLT_NAMES)

    def test_reads_help_that_ends_with_the_command_list(self):
        text = render_help(trailing=False)
        self.assertEqual(toolchain_pin.parse_subcommands(text), KLT_NAMES)

    def test_crlf_line_endings_are_read(self):
        self.assertEqual(
            toolchain_pin.parse_subcommands(KLT_HELP.replace("\n", "\r\n")),
            KLT_NAMES,
        )

    def test_a_word_inside_a_description_is_not_a_command(self):
        entries = [
            ("signoff", ("aggregate klt drc/lvs/extract/sim JSON envelopes",)),
            ("mcp", ("serve the klt verbs to MCP-capable agent frameworks",)),
        ]
        names = toolchain_pin.parse_subcommands(render_help(entries))
        self.assertEqual(names, ("signoff", "mcp"))

    def test_unusable_help_is_refused(self):
        truncated = "positional arguments:\n  <command>\n"
        cases = {
            "empty": "",
            "blank": "   \n",
            "not-text": None,
            "usage-only": "usage: klt [-h] [--version] <command> ...\n",
            "subcommand-help": SUBCOMMAND_HELP,
            "list-less": KLT_HELP.replace("positional arguments:", "options:"),
            "header-only": truncated,
        }
        for label, text in cases.items():
            with (
                self.subTest(case=label),
                self.assertRaises(toolchain_pin.PinError),
            ):
                toolchain_pin.parse_subcommands(text)

    def test_an_entry_that_is_not_a_command_name_is_refused(self):
        text = render_help([("file.gds", ("a positional argument, not a command",))])
        with self.assertRaises(toolchain_pin.PinError):
            toolchain_pin.parse_subcommands(text)


class CommittedPinTest(unittest.TestCase):
    def test_committed_pin_is_valid(self):
        pin = toolchain_pin.load_pin()
        self.assertEqual(pin.install, INSTALL)
        self.assertEqual(pin.last_verified_commit, SHA)
        self.assertEqual(pin.klayout_package_min, "klayout>=0.30")
        self.assertIn("drc", pin.required_commands)
        self.assertIn("lvs", pin.required_commands)

    def test_committed_pin_passes_with_matching_help(self):
        result = toolchain_pin.check(KLT_HELP, toolchain_pin.load_pin())
        self.assertTrue(result.ok)
        self.assertEqual(result.missing, ())


class ValidatePinTest(PinCase):
    def test_a_well_formed_pin_loads(self):
        pin = toolchain_pin.load_pin(self.write_pin(pin_mapping()))
        self.assertEqual(pin.required_commands, ("drc", "lvs"))
        self.assertEqual(pin.source, str(self.root / "toolchain.json"))

    def test_a_missing_pin_file_is_rejected(self):
        with self.assertRaisesRegex(toolchain_pin.PinError, "not found"):
            toolchain_pin.load_pin(self.root / "absent.json")

    def test_non_json_is_rejected(self):
        path = self.write_pin("{not json")
        with self.assertRaisesRegex(toolchain_pin.PinError, "not valid JSON"):
            toolchain_pin.load_pin(path)

    def test_a_key_declared_twice_is_rejected(self):
        text = json.dumps(pin_mapping())[:-1] + ', "klt_required_commands": ["drc"]}'
        with self.assertRaisesRegex(toolchain_pin.PinError, "klt_required_commands"):
            toolchain_pin.load_pin(self.write_pin(text))

    def test_a_non_object_pin_is_rejected(self):
        with self.assertRaisesRegex(toolchain_pin.PinError, "JSON object"):
            toolchain_pin.validate_pin(["drc"])

    def test_every_pin_entry_is_required(self):
        for key in toolchain_pin.PIN_KEYS:
            with (
                self.subTest(key=key),
                self.assertRaisesRegex(toolchain_pin.PinError, f"missing pin.*{key}"),
            ):
                toolchain_pin.validate_pin(pin_mapping(**{key: MISSING}))

    def test_an_unknown_pin_entry_is_rejected(self):
        mapping = pin_mapping(klt_required_command=["drc"])
        with self.assertRaisesRegex(
            toolchain_pin.PinError, "unknown pin key 'klt_required_command'"
        ):
            toolchain_pin.validate_pin(mapping)

    def test_install_must_pin_a_full_commit(self):
        bad = {
            "branch": "git+https://github.com/2AMLogic/klayout-tools@main",
            "short-sha": "git+https://github.com/2AMLogic/klayout-tools@c3e630d",
            "unpinned-url": "https://github.com/2AMLogic/klayout-tools",
            "release": "klayout-tools==0.10.8",
            "blank": " ",
            "not-text": 42,
        }
        for label, value in bad.items():
            with (
                self.subTest(case=label),
                self.assertRaisesRegex(toolchain_pin.PinError, "klt_install"),
            ):
                toolchain_pin.validate_pin(pin_mapping(klt_install=value))

    def test_last_verified_commit_must_match_the_install_pin(self):
        mapping = pin_mapping(klt_last_verified_commit="0" * 40)
        with self.assertRaisesRegex(
            toolchain_pin.PinError, "klt_last_verified_commit.*update both"
        ):
            toolchain_pin.validate_pin(mapping)

    def test_required_commands_must_be_command_names(self):
        bad = {
            "empty": [],
            "not-a-list": "drc",
            "blank-entry": ["drc", " "],
            "with-flags": ["drc", "lvs --deck sg13g2"],
            "repeated": ["drc", "drc"],
            "not-text": ["drc", 1],
            "missing": None,
        }
        for label, value in bad.items():
            with (
                self.subTest(case=label),
                self.assertRaisesRegex(toolchain_pin.PinError, "klt_required_commands"),
            ):
                toolchain_pin.validate_pin(pin_mapping(klt_required_commands=value))

    def test_package_floor_must_be_a_name_and_a_version_floor(self):
        bad = {"bare-version": "0.30", "bare-name": "klayout", "exact": "klayout==0.30"}
        for label, value in bad.items():
            with (
                self.subTest(case=label),
                self.assertRaisesRegex(toolchain_pin.PinError, "klayout_package_min"),
            ):
                toolchain_pin.validate_pin(pin_mapping(klayout_package_min=value))


class CheckTest(PinCase):
    def test_missing_commands_are_reported_in_pin_order(self):
        pin = toolchain_pin.validate_pin(
            pin_mapping(klt_required_commands=["lvs", "drc", "pex"])
        )
        result = toolchain_pin.check(help_without("lvs", "pex"), pin)
        self.assertFalse(result.ok)
        self.assertEqual(result.missing, ("lvs", "pex"))
        self.assertEqual(result.commands, tuple(n for n in KLT_NAMES if n != "lvs"))

    def test_failure_message_names_each_command_and_the_install_remedy(self):
        result = toolchain_pin.check(
            help_without("lvs"), toolchain_pin.validate_pin(pin_mapping())
        )
        message = toolchain_pin.format_failure(result)
        self.assertIn("- lvs", message)
        self.assertNotIn("- drc", message)
        self.assertIn(f"uv tool install {INSTALL}", message)
        self.assertIn(f"uvx --from {INSTALL} klt --help", message)

    def test_ok_message_names_the_checked_commands(self):
        result = toolchain_pin.check(
            KLT_HELP, toolchain_pin.validate_pin(pin_mapping())
        )
        message = toolchain_pin.format_ok(result)
        self.assertIn("drc, lvs", message)


class EnsureCapabilitiesTest(PinCase):
    def setUp(self):
        super().setUp()
        self.pin_path = self.write_pin(pin_mapping())

    def test_uses_supplied_help_text(self):
        result = toolchain_pin.ensure_capabilities(
            help_text=KLT_HELP, pin_path=self.pin_path
        )
        self.assertTrue(result.ok)

    def test_runs_the_command_with_help_appended(self):
        script = (
            "import sys; assert sys.argv[1:] == ['--help'], sys.argv;"
            f"print({KLT_HELP!r})"
        )
        result = toolchain_pin.ensure_capabilities(
            [sys.executable, "-c", script], pin_path=self.pin_path
        )
        self.assertTrue(result.ok)

    def test_a_command_that_cannot_run_names_the_remedy(self):
        for command in (str(self.root / "no-such-klt"), "no-such-klt --flag"):
            with (
                self.subTest(command=command),
                self.assertRaises(toolchain_pin.PinError) as caught,
            ):
                toolchain_pin.ensure_capabilities(command, pin_path=self.pin_path)
            self.assertIn(f"uv tool install {INSTALL}", str(caught.exception))

    def test_a_failing_command_reports_its_exit_and_output(self):
        command = [sys.executable, "-c", "import sys; sys.exit('klt exploded')"]
        with self.assertRaisesRegex(
            toolchain_pin.PinError, re.compile("exited 1.*klt exploded", re.DOTALL)
        ):
            toolchain_pin.ensure_capabilities(command, pin_path=self.pin_path)

    def test_a_missing_command_raises_with_the_remedy(self):
        with self.assertRaises(toolchain_pin.PinError) as caught:
            toolchain_pin.ensure_capabilities(
                help_text=help_without("lvs"), pin_path=self.pin_path
            )
        message = str(caught.exception)
        self.assertIn("- lvs", message)
        self.assertIn(f"uv tool install {INSTALL}", message)

    def test_pinned_command_runs_the_pin_through_uvx(self):
        pin = toolchain_pin.load_pin(self.pin_path)
        self.assertEqual(toolchain_pin.pinned_command(pin), f"uvx --from {INSTALL} klt")


class SharedInvocationTest(unittest.TestCase):
    """``draw`` and ``klt_json``, with the klt subprocess simulated."""

    def run_as(self, returncode, stdout="", stderr=""):
        seen = []

        def fake(argv, **kwargs):
            if "--params" in argv:
                request = Path(argv[argv.index("--params") + 1])
                seen.append((argv, request, json.loads(request.read_text())))
            else:
                seen.append((argv, None, None))
            return subprocess.CompletedProcess(argv, returncode, stdout, stderr)

        return seen, mock.patch.object(toolchain_pin.subprocess, "run", side_effect=fake)

    def test_a_failed_draw_names_the_cell_and_removes_the_request(self):
        seen, patched = self.run_as(1, stderr="x" * 900 + "boom\n")
        with patched, self.assertRaises(RuntimeError) as caught:
            toolchain_pin.draw(["klt"], "cell", {"dbu_um": 0.001}, Path("out.gds"))
        self.assertEqual(str(caught.exception), "klt draw failed for cell: " + "x" * 796 + "boom")
        ((argv, request, params),) = seen
        self.assertEqual(params, {"dbu_um": 0.001})
        self.assertEqual(argv[-4:], ["-o", str(Path("out.gds").resolve()), "--format", "json"])
        self.assertFalse(request.parent.exists())

    def test_only_an_accepted_status_is_decoded(self):
        _, patched = self.run_as(3, stdout='{"status": "different"}')
        with patched:
            self.assertEqual(toolchain_pin.klt_json(["klt"], ["diff"], ok=(0, 3)), {"status": "different"})
            with self.assertRaisesRegex(RuntimeError, "klt diff exited 3"):
                toolchain_pin.klt_json(["klt"], ["diff"])

    def test_output_that_is_not_json_is_refused(self):
        _, patched = self.run_as(0, stdout="not json")
        with patched, self.assertRaises(json.JSONDecodeError):
            toolchain_pin.klt_json(["klt"], ["drc"])


class CliTest(PinCase):
    def setUp(self):
        super().setUp()
        self.pin_path = self.write_pin(pin_mapping())

    def test_passes_and_prints_the_checked_commands(self):
        help_path = self.write_help(KLT_HELP)
        code, out, err = self.run_cli(
            ["--pin", str(self.pin_path), "--help-file", str(help_path)]
        )
        self.assertEqual(code, 0, err)
        self.assertIn("drc, lvs", out)

    def test_exits_1_naming_the_missing_command_and_the_remedy(self):
        help_path = self.write_help(help_without("lvs"))
        code, out, err = self.run_cli(
            ["--pin", str(self.pin_path), "--help-file", str(help_path)]
        )
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("- lvs", err)
        self.assertIn(f"uv tool install {INSTALL}", err)

    def test_exits_1_for_an_invalid_pin(self):
        path = self.write_pin(pin_mapping(klt_required_commands=[]))
        help_path = self.write_help(KLT_HELP)
        code, _out, err = self.run_cli(
            ["--pin", str(path), "--help-file", str(help_path)]
        )
        self.assertEqual(code, 1)
        self.assertIn("klt_required_commands", err)

    def test_exits_1_when_the_help_file_cannot_be_read(self):
        code, _out, err = self.run_cli(
            ["--pin", str(self.pin_path), "--help-file", str(self.root / "absent.txt")]
        )
        self.assertEqual(code, 1)
        self.assertIn("absent.txt", err)

    def test_runs_klt_on_path_by_default(self):
        with mock.patch.object(
            toolchain_pin, "capture_help", return_value=KLT_HELP
        ) as capture:
            code, _out, err = self.run_cli(["--pin", str(self.pin_path)])
        self.assertEqual(code, 0, err)
        capture.assert_called_once_with("klt")

    def test_pinned_flag_checks_the_pin_through_uvx(self):
        with mock.patch.object(
            toolchain_pin, "capture_help", return_value=KLT_HELP
        ) as capture:
            code, _out, err = self.run_cli(["--pin", str(self.pin_path), "--pinned"])
        self.assertEqual(code, 0, err)
        capture.assert_called_once_with(f"uvx --from {INSTALL} klt")

    def test_pinned_flag_refuses_a_klt_command_too(self):
        code, _out, _err = self.run_cli(
            ["--pin", str(self.pin_path), "--pinned", "--klt", "other-klt"]
        )
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
