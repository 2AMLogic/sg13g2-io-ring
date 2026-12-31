"""The one shared check that klt can run every command layout/ relies on.

``layout/toolchain.json`` pins klt as a *capability list* rather than a
version: ``klt --version`` reports klayout-tools' own static pyproject
version, which can lag well behind what commands an install actually has.
So the pin that matters is ``klt_required_commands``, and it is checked --
not merely recorded -- before any layout/ runner does anything: every
command in that list must appear by name in the subcommand list of ``klt
--help``.

This module is the single implementation of that check. A layout/ runner
imports it and calls :func:`ensure_capabilities` before its first ``klt``
invocation, and CI runs it as a script. One implementation is what keeps the
runners from drifting apart on what they check, so a second copy is a
hygiene failure (``reuse-check.py`` at the repository root).

- :func:`load_pin` reads and validates the pin file.
- :func:`parse_subcommands` reads command names out of ``klt --help``. A
  name is taken only from the name column of the subcommand list: a word
  inside another command's description (``signoff`` summarises ``klt
  drc/lvs/...``) is never a command, and the help of a subcommand (``klt
  drc --help``) is refused because it lists none.
- :func:`check` compares the two; :func:`ensure_capabilities` adds the
  ``klt --help`` run and raises on any failure.

It also holds the two klt invocations the runners share, so each has one
implementation: :func:`draw` (``klt draw``) and :func:`klt_json` (a command's
JSON report). Neither runs the capability check; the runner does that first.

Every failure is a :class:`PinError` whose message names what is wrong and
how to install the pinned build. As a script any failure exits 1::

    python3 layout/toolchain_pin.py            # klt on PATH
    python3 layout/toolchain_pin.py --pinned   # the pin's own klt_install, via uvx
    python3 layout/toolchain_pin.py --help-file saved-help.txt
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import subprocess
import sys
import tempfile
import textwrap
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

LAYOUT_DIR = Path(__file__).resolve().parent
PIN_FILENAME = "toolchain.json"

#: The pin entries, and the only non-commentary keys the pin file may hold.
PIN_KEYS = (
    "klt_install",
    "klt_required_commands",
    "klt_last_verified_commit",
    "klayout_package_min",
)

_SHA = r"[0-9a-f]{40}"
_VCS_PIN_RE = re.compile(rf"git\+[A-Za-z][A-Za-z0-9+.-]*://\S+@({_SHA})")
_COMMAND_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
_PACKAGE_FLOOR_RE = re.compile(
    r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?>=\d+(?:\.\d+)*"
)

#: The section heading argparse gives a subparsers block.
_HEADING_RE = re.compile(r"(?:positional arguments|commands?): ?")
#: The first token of that block: the metavar (``<command>``) or its choices.
_HEADER_RE = re.compile(r"(?:<[^<>]*\bcommand\b[^<>]*>|\{[^{}]*\}?)")

_UNUSABLE = "klt --help output is unusable: "


class PinError(RuntimeError):
    """The pin is unusable, klt's help could not be read, or a command is missing."""


@dataclass(frozen=True)
class Pin:
    """A validated ``layout/toolchain.json``."""

    install: str
    required_commands: tuple[str, ...]
    last_verified_commit: str
    klayout_package_min: str
    source: str = "pins"


@dataclass(frozen=True)
class CheckResult:
    """What ``klt --help`` lists, and which pinned commands it does not."""

    pin: Pin
    commands: tuple[str, ...]
    missing: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.missing


def _count(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def _install(value: object, source: str) -> str:
    if not isinstance(value, str) or not _VCS_PIN_RE.fullmatch(value.strip()):
        raise PinError(
            f"{source}: field 'klt_install' must be a VCS install URL pinned to a full "
            f"commit, such as git+https://github.com/owner/repo@<40 hex digits> -- never "
            f"a branch, a tag or a short sha, all of which drift; got {value!r}"
        )
    return value.strip()


def _commit(value: object, source: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(_SHA, value.strip()):
        raise PinError(
            f"{source}: field 'klt_last_verified_commit' must be a full commit sha of "
            f"40 hex digits; got {value!r}"
        )
    return value.strip()


def _commands(value: object, source: str) -> tuple[str, ...]:
    field = f"{source}: field 'klt_required_commands'"
    if not isinstance(value, list) or not value:
        raise PinError(
            f'{field} must be a non-empty list of command names such as ["drc", "lvs"]; '
            f"got {value!r}"
        )
    names: list[str] = []
    for entry in value:
        if not isinstance(entry, str) or not _COMMAND_NAME_RE.fullmatch(entry):
            raise PinError(
                f"{field} holds {entry!r}, which is not a bare command name (an empty "
                f"list pins nothing, and a name carries no arguments)"
            )
        if entry in names:
            raise PinError(f"{field} lists {entry!r} more than once")
        names.append(entry)
    return tuple(names)


def _package_floor(value: object, source: str) -> str:
    if not isinstance(value, str) or not _PACKAGE_FLOOR_RE.fullmatch(value.strip()):
        raise PinError(
            f"{source}: field 'klayout_package_min' must be a package floor such as "
            f'"klayout>=0.30"; got {value!r}'
        )
    return value.strip()


def validate_pin(mapping: object, source: str = "pins") -> Pin:
    """Validate a decoded ``toolchain.json`` and return it as a :class:`Pin`.

    ``source`` names the origin (the file's path) and prefixes every
    :class:`PinError`. Every entry of :data:`PIN_KEYS` must be present and
    well-formed, any other key is a typo, and a key starting with ``_`` is
    commentary.
    """
    if not isinstance(mapping, dict):
        raise PinError(f"{source} must contain a JSON object")
    entries: dict[str, object] = {}
    for key, value in mapping.items():
        if not isinstance(key, str):
            raise PinError(f"{source}: pin key {key!r} must be a string")
        if key.startswith("_"):
            continue
        if key not in PIN_KEYS:
            raise PinError(
                f"{source}: unknown pin key {key!r} (expected one of "
                f"{', '.join(PIN_KEYS)}; a commentary key starts with '_')"
            )
        entries[key] = value
    absent = [key for key in PIN_KEYS if key not in entries]
    if absent:
        listed = ", ".join(repr(key) for key in absent)
        raise PinError(f"{source}: missing pin {_count(len(absent), 'entry')} {listed}")

    install = _install(entries["klt_install"], source)
    verified = _commit(entries["klt_last_verified_commit"], source)
    pinned = install.rsplit("@", 1)[1]
    if verified != pinned:
        raise PinError(
            f"{source}: field 'klt_last_verified_commit' is {verified!r} but klt_install "
            f"pins {pinned!r}; update both together"
        )
    return Pin(
        install=install,
        required_commands=_commands(entries["klt_required_commands"], source),
        last_verified_commit=verified,
        klayout_package_min=_package_floor(entries["klayout_package_min"], source),
        source=source,
    )


def _no_duplicate_keys(pairs: list[tuple[str, object]]) -> dict:
    """``json.loads`` hook refusing an object that declares a key twice.

    The stdlib decoder keeps only the last value, so a pin file could state
    one capability list and silently enforce another.
    """
    obj: dict = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON object key {key!r}")
        obj[key] = value
    return obj


def load_pin(path: Path | str | None = None) -> Pin:
    """Read and validate ``layout/toolchain.json``, or the file ``path`` names."""
    path = Path(path) if path is not None else LAYOUT_DIR / PIN_FILENAME
    if not path.is_file():
        raise PinError(f"pin file not found: {path}")
    try:
        text = path.read_text()
    except OSError as exc:
        raise PinError(f"{path} cannot be read: {exc}") from exc
    try:
        mapping = json.loads(text, object_pairs_hook=_no_duplicate_keys)
    except ValueError as exc:
        if "duplicate JSON object key" in str(exc):
            raise PinError(f"{path} declares the same key twice ({exc})") from exc
        raise PinError(f"{path} is not valid JSON: {exc}") from exc
    return validate_pin(mapping, str(path))


def parse_subcommands(help_text: object) -> tuple[str, ...]:
    """The command names in ``klt --help``, in the order it lists them.

    argparse prints a subcommand list under a ``positional arguments:``
    heading: first the subparsers metavar (``<command>``) or its ``{a,b}``
    choices at one indent, then one entry per command one level further in,
    each followed by its description. Only an entry's first token is a
    command; descriptions, their continuation lines and every later section
    (``options:``) are ignored. Anything that does not fit that shape raises
    :class:`PinError` rather than yielding an empty or partial list, which
    would read as "every command missing".
    """
    if not isinstance(help_text, str) or not help_text.strip():
        raise PinError(f"{_UNUSABLE}nothing was printed")
    lines = help_text.splitlines()
    start = next(
        (index for index, line in enumerate(lines) if _HEADING_RE.fullmatch(line)), None
    )
    if start is None:
        raise PinError(
            f"{_UNUSABLE}it has no 'positional arguments:' section -- pass the output "
            f"of `klt --help` itself"
        )

    block: list[tuple[int, str]] = []
    for line in lines[start + 1 :]:
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent == 0:
            break
        block.append((indent, line.strip()))
    if not block:
        raise PinError(f"{_UNUSABLE}its 'positional arguments:' section is empty")

    header_indent, header = block[0]
    if not _HEADER_RE.fullmatch(header.split()[0]):
        raise PinError(
            f"{_UNUSABLE}its 'positional arguments:' section lists {header.split()[0]!r}, "
            f"not commands -- pass the output of `klt --help` itself, not of a subcommand"
        )
    entry_indents = [indent for indent, _ in block if indent > header_indent]
    if not entry_indents:
        raise PinError(f"{_UNUSABLE}its subcommand list is empty")
    entry_indent = min(entry_indents)

    names: list[str] = []
    for indent, text in block:
        if indent != entry_indent:
            continue
        name = text.split()[0]
        if not _COMMAND_NAME_RE.fullmatch(name):
            raise PinError(
                f"{_UNUSABLE}{name!r} stands where a command name should, so this is "
                f"not a subcommand list"
            )
        names.append(name)
    return tuple(names)


def check(help_text: str, pin: Pin) -> CheckResult:
    """Compare the commands ``klt --help`` lists with the ones ``pin`` requires.

    ``missing`` keeps the pin's order. Raises :class:`PinError` when the help
    text carries no subcommand list.
    """
    commands = parse_subcommands(help_text)
    missing = tuple(name for name in pin.required_commands if name not in commands)
    return CheckResult(pin=pin, commands=commands, missing=missing)


def command_argv(command: str | Sequence[str]) -> list[str]:
    """``command`` as argv: a shell string is split, a sequence is taken as is."""
    if isinstance(command, str):
        argv = shlex.split(command)
    else:
        argv = [str(part) for part in command]
    if not argv:
        raise PinError("the klt command is empty")
    return argv


def _tail(text: str, lines: int = 5) -> str:
    """The last non-blank lines of ``text``, each on its own indented line."""
    kept = [line for line in text.strip().splitlines() if line.strip()][-lines:]
    return "".join(f"\n    {line}" for line in kept)


def capture_help(command: str | Sequence[str]) -> str:
    """Run ``command --help`` and return its stdout.

    Only stdout is read: a wrapper such as ``uvx`` reports its own build
    progress on stderr, and interleaving that would cut the command list
    short.
    """
    argv = [*command_argv(command), "--help"]
    shown = " ".join(shlex.quote(part) for part in argv)
    try:
        run = subprocess.run(argv, capture_output=True, text=True, check=False)
    except OSError as exc:
        raise PinError(f"`{shown}` could not run ({exc.strerror or exc})") from exc
    if run.returncode != 0:
        raise PinError(
            f"`{shown}` exited {run.returncode}{_tail(run.stderr or run.stdout)}"
        )
    return run.stdout


def pinned_command(pin: Pin) -> str:
    """``klt`` of the pinned build, run from a throwaway ``uvx`` environment."""
    return f"uvx --from {pin.install} klt"


def format_remedy(pin: Pin) -> str:
    """How to install the pinned build, and how to re-check without installing."""
    return (
        "Install the pinned build and re-check:\n"
        f"  uv tool install {pin.install}\n"
        f"  uvx --from {pin.install} klt --help"
    )


def format_failure(result: CheckResult) -> str:
    """The loud message for a failed check: each missing command, then the remedy."""
    pinned = result.pin.required_commands
    listed = textwrap.fill(
        ", ".join(result.commands) or "none",
        width=88,
        initial_indent="Commands `klt --help` lists: ",
        subsequent_indent="  ",
    )
    return "\n".join(
        [
            (
                "klt capability check FAILED: `klt --help` is missing "
                f"{_count(len(result.missing), 'command')} of the "
                f"{_count(len(pinned), 'command')} pinned in {result.pin.source}:"
            ),
            *(f"  - {name}" for name in result.missing),
            "",
            listed,
            "",
            format_remedy(result.pin),
        ]
    )


def format_ok(result: CheckResult) -> str:
    """The one-line message for a passed check."""
    pinned = result.pin.required_commands
    return (
        "klt capability check OK: `klt --help` lists all "
        f"{_count(len(pinned), 'command')} pinned in {result.pin.source}: "
        f"{', '.join(pinned)}"
    )


def ensure_capabilities(
    command: str | Sequence[str] = "klt",
    *,
    pin: Pin | None = None,
    pin_path: Path | str | None = None,
    help_text: str | None = None,
) -> CheckResult:
    """Check that ``command``'s klt lists every command the pin requires.

    This is what a layout/ runner calls before its first klt invocation. The
    pin comes from ``pin`` or from the file ``pin_path`` names (by default
    ``layout/toolchain.json``), and the subcommand list from ``help_text`` or
    from running ``command --help``. Raises :class:`PinError` for an unusable
    pin, a help that cannot be read or parsed, or a missing command; returns
    the :class:`CheckResult` otherwise.
    """
    pin = load_pin(pin_path) if pin is None else pin
    if help_text is None:
        try:
            help_text = capture_help(command)
        except PinError as exc:
            raise PinError(f"{exc}\n{format_remedy(pin)}") from exc
    result = check(help_text, pin)
    if not result.ok:
        raise PinError(format_failure(result))
    return result


def draw(klt: Sequence[str], cell: str, params: dict, target: Path) -> None:
    """Write one cell with ``klt draw``; raise ``RuntimeError`` if it does not."""
    with tempfile.TemporaryDirectory() as scratch:
        request = Path(scratch) / "params.json"
        request.write_text(json.dumps(params))
        done = subprocess.run(
            [*klt, "draw", "--params", str(request), "--cell-name", cell,
             "-o", str(target.resolve()), "--format", "json"],
            capture_output=True, text=True, check=False,
        )
    if done.returncode != 0:
        raise RuntimeError(f"klt draw failed for {cell}: {done.stderr.strip()[-800:]}")


def klt_json(klt: Sequence[str], arguments: Sequence[str], ok: tuple[int, ...] = (0,)) -> dict:
    """Run one klt command and decode its JSON report.

    ``ok`` lists the exit statuses that carry a report; any other one raises
    ``RuntimeError``.
    """
    done = subprocess.run([*klt, *arguments, "--format", "json"], capture_output=True, text=True, check=False)
    if done.returncode not in ok:
        raise RuntimeError(f"klt {arguments[0]} exited {done.returncode}: {done.stderr.strip()[-800:]}")
    return json.loads(done.stdout)


def _read_help_file(path: Path) -> str:
    try:
        return path.read_text()
    except OSError as exc:
        raise PinError(f"{path} cannot be read: {exc}") from exc


def main(argv: list[str] | None = None) -> int:
    """The CI entry point: 0 when the pin is valid and klt lists every command."""
    parser = argparse.ArgumentParser(
        prog="toolchain_pin.py",
        description=(
            "Validate layout/toolchain.json and check that `klt --help` lists every "
            "klt command it pins. Any failure exits 1."
        ),
    )
    parser.add_argument(
        "--pin",
        type=Path,
        default=None,
        help="pin file to validate (default: layout/toolchain.json next to this script)",
    )
    parser.add_argument(
        "--klt",
        default="klt",
        help="command that runs klt, e.g. 'uvx --from <klt_install> klt' (default: klt)",
    )
    parser.add_argument(
        "--pinned",
        action="store_true",
        help="run the pin's own klt_install through uvx instead of --klt",
    )
    parser.add_argument(
        "--help-file",
        type=Path,
        default=None,
        help="check saved `klt --help` output instead of running klt",
    )
    args = parser.parse_args(argv)
    if args.pinned and args.klt != "klt":
        parser.error("--pinned runs the pin's own klt_install; it takes no --klt")

    try:
        pin = load_pin(args.pin)
        command = pinned_command(pin) if args.pinned else args.klt
        help_text = _read_help_file(args.help_file) if args.help_file else None
        result = ensure_capabilities(command, pin=pin, help_text=help_text)
    except PinError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(format_ok(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
