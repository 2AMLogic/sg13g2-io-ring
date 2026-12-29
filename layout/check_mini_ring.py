"""Rail continuity for one cell, or for the 4-corner abutted mini-ring.

TEMPLATE for the ring target: no mini-ring exists yet. It has run on the filler
and corner cells and their fixtures (``check_ring_cells.py``). What is fixed is
the entry point and the contract a target must satisfy to pass; the hermetic
tests next to this file exercise it against a fake klt.

After the shared pin check (:mod:`toolchain_pin`) has proved that klt lists
both commands, two runs go against deck ``sg13g2``:

- ``klt drc --deck sg13g2 --format json [--top T] LAYOUT`` passes only when
  the report's ``status`` is ``clean``. ``clean_partial`` also exits 0, but a
  rule the deck asked for did not run, so it is not a pass.
- ``klt lvs --deck sg13g2 --format json -`` reads a request from stdin that
  binds LAYOUT (extracted inline) to the reference netlist and names the
  four rails as ``options.supply_nets``. It passes only when ``status`` is
  ``match`` and no ``net.supply_fragmented`` finding names a rail.

The verdict is read from each report, never from the exit code alone. klt's
exit codes are an additive contract carrying the signal verdict only: a rail
split into two labelled islands is a ``warning`` that leaves ``status:
"match"`` and the exit code at 0. Anything unreadable therefore fails.

Usage::

    python3 layout/check_mini_ring.py cell --layout cell.gds --netlist cell.spice
    python3 layout/check_mini_ring.py ring --layout mini_ring.gds --netlist mini_ring.spice
    python3 layout/check_mini_ring.py ring --layout mini_ring.gds --netlist mini_ring.spice \\
        --top MINI_RING --klt "uvx --from <klt_install> klt"

Exit status: 0 when both checks pass, 1 when either fails or nothing could
run, 2 for a usage error.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import toolchain_pin

DECK = "sg13g2"
RAILS = ("VDD", "VSS", "VDDIO", "VSSIO")
TARGETS = ("cell", "ring")
LVS_REQUEST_SCHEMA = "klt.lvs.request/1"
DRC_PASS = "clean"
LVS_PASS = "match"
FRAGMENTED = "net.supply_fragmented"
SCOPED = "options.supply_nets"
UNFRAGMENTED = f"rails {', '.join(RAILS)} unfragmented"


class CheckError(RuntimeError):
    """The check could not run: an input is missing or the target is unknown."""


def absolute_path(path: Path | str) -> Path:
    """``path`` anchored to the current directory, so klt never sees a relative one."""
    return Path(os.path.abspath(os.fspath(path)))


def drc_command(klt: Sequence[str], layout: Path, top: str | None = None) -> list[str]:
    """``klt drc`` against deck ``sg13g2`` on ``layout``, as JSON, with an optional top cell."""
    argv = [*klt, "drc", "--deck", DECK, "--format", "json"]
    if top:
        argv += ["--top", top]
    return [*argv, str(layout)]


def lvs_command(klt: Sequence[str]) -> list[str]:
    """``klt lvs`` against deck ``sg13g2``, as JSON, reading its request from stdin."""
    return [*klt, "lvs", "--deck", DECK, "--format", "json", "-"]


def lvs_request(layout: Path, netlist: Path, top: str | None = None) -> str:
    """The request ``klt lvs`` reads: both inputs by absolute path, the four rails
    as the supply nets whose fragmentation is reported."""
    request: dict = {
        "schema": LVS_REQUEST_SCHEMA,
        "engine": "klayout",
        "layout": {"file": str(layout)},
        "reference": {"netlist": str(netlist)},
        "options": {"supply_nets": list(RAILS)},
    }
    if top:
        request["layout"]["top"] = top
        request["reference"]["top"] = top
    return json.dumps(request, indent=2) + "\n"


@dataclass(frozen=True)
class StepResult:
    """One klt run: what was run, what it returned, and why it is not a pass."""

    name: str
    command: tuple[str, ...]
    returncode: int | None
    status: str | None
    problems: tuple[str, ...]
    passed: str = ""

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.problems

    def line(self) -> str:
        if self.ok:
            detail = [f"status {self.status}", *([self.passed] if self.passed else [])]
        else:
            detail = list(self.problems)
        return f"{self.name}: {'PASS' if self.ok else 'FAIL'} ({'; '.join(detail)})"


@dataclass(frozen=True)
class Verdict:
    """Both klt runs for one target."""

    target: str
    layout: Path
    netlist: Path
    steps: tuple[StepResult, ...]

    @property
    def ok(self) -> bool:
        return all(step.ok for step in self.steps)

    def summary(self) -> str:
        failed = [step.name for step in self.steps if not step.ok]
        if not failed:
            return f"{self.target}: PASS ({self.layout} vs {self.netlist})"
        return f"{self.target}: FAIL ({', '.join(failed)})"


def _diagnostic(stderr: str) -> list[str]:
    """klt's own words for a failed run.

    A failed run writes a JSON error envelope to stderr and nothing to
    stdout, so its ``error.message`` is used when present; anything else is
    quoted from its last lines.
    """
    try:
        envelope = json.loads(stderr)
    except ValueError:
        envelope = None
    error = envelope.get("error") if isinstance(envelope, dict) else None
    if isinstance(error, dict) and isinstance(error.get("message"), str):
        return [error["message"]]
    return [line.strip() for line in stderr.strip().splitlines() if line.strip()][-3:]


def _read_report(
    step: str, returncode: int | None, stdout: str, stderr: str
) -> tuple[dict | None, list[str]]:
    """The JSON report klt printed, and the problems already evident without
    knowing which command ran."""
    lead: list[str] = []
    tail: list[str] = []
    if returncode is None:
        lead = [f"klt {step} could not run"]
        tail = _diagnostic(stderr)
    elif returncode != 0:
        lead = [f"klt {step} exited {returncode}"]
        tail = _diagnostic(stderr)

    report: dict | None = None
    problems: list[str] = []
    if not stdout.strip():
        if returncode is not None:
            problems = ["printed no JSON report"]
    else:
        try:
            decoded = json.loads(stdout)
        except ValueError:
            problems = ["printed a report that is not JSON"]
        else:
            if not isinstance(decoded, dict) or not isinstance(
                decoded.get("status"), str
            ):
                problems = ["report has no status"]
            else:
                report = decoded
    return report, [*lead, *problems, *tail]


def rail_problems(report: dict) -> list[str]:
    """Why the LVS report does not prove every rail is one connected net.

    Empty means it does. ``net.supply_fragmented`` is a ``warning`` that never
    changes ``status``, so it is read here rather than trusted to the exit
    code. A report whose supply check did not cover a rail proves nothing
    about that rail, so that fails too.
    """
    options = report.get("options")
    scoped = options.get("supply_nets") if isinstance(options, dict) else None
    if not isinstance(scoped, list):
        return [f"report does not echo {SCOPED}, so rail continuity cannot be judged"]
    checked = {str(name).upper() for name in scoped}
    unchecked = [rail for rail in RAILS if rail not in checked]
    if unchecked:
        return [
            f"rail {rail} was not among the supply nets klt lvs checked"
            for rail in unchecked
        ]

    mismatches = report.get("mismatches")
    if not isinstance(mismatches, list):
        return ["report has no mismatches[] list, so rail continuity cannot be judged"]
    problems: list[str] = []
    for entry in mismatches:
        if not isinstance(entry, dict) or entry.get("category") != FRAGMENTED:
            continue
        details = entry.get("details")
        supply = details.get("supply") if isinstance(details, dict) else None
        if isinstance(supply, str) and supply.upper() in RAILS:
            problems.append(
                f"rail {supply.upper()} is fragmented into "
                f"{details.get('fragment_count')} disconnected layout nets"
            )
    return problems


def judge_drc(
    returncode: int | None, stdout: str, stderr: str, command: Sequence[str]
) -> StepResult:
    """A DRC run passes only when klt exited 0 and its report says ``clean``."""
    report, problems = _read_report("drc", returncode, stdout, stderr)
    status = report["status"] if report else None
    if status is not None and status != DRC_PASS:
        problems.append(f"status {status!r}, not {DRC_PASS!r}")
    return StepResult("drc", tuple(command), returncode, status, tuple(problems))


def judge_lvs(
    returncode: int | None, stdout: str, stderr: str, command: Sequence[str]
) -> StepResult:
    """An LVS run passes only on ``match`` with no rail reported fragmented."""
    report, problems = _read_report("lvs", returncode, stdout, stderr)
    status = report["status"] if report else None
    if status is not None and status != LVS_PASS:
        problems.append(f"status {status!r}, not {LVS_PASS!r}")
    if report is not None:
        problems.extend(rail_problems(report))
    passed = "" if problems else UNFRAGMENTED
    return StepResult(
        "lvs", tuple(command), returncode, status, tuple(problems), passed
    )


def run_step(
    argv: Sequence[str], stdin: str | None = None
) -> tuple[int | None, str, str]:
    """Run klt once: its exit code (``None`` if it could not run), stdout, stderr."""
    try:
        run = subprocess.run(
            list(argv), input=stdin, capture_output=True, text=True, check=False
        )
    except OSError as exc:
        return None, "", str(exc)
    return run.returncode, run.stdout, run.stderr


def verify(
    target: str,
    layout: Path | str,
    netlist: Path | str,
    top: str | None = None,
    klt: str | Sequence[str] = "klt",
) -> Verdict:
    """Check one ``target`` and return its :class:`Verdict`.

    ``target`` is ``cell`` or ``ring``; both run the same two checks. The
    shared pin check runs before anything else and its
    :class:`toolchain_pin.PinError` propagates, so klt is never invoked
    without its commands proven. A missing input raises :class:`CheckError`
    before that.
    """
    if target not in TARGETS:
        raise CheckError(
            f"unknown target {target!r}; expected one of {', '.join(TARGETS)}"
        )
    layout, netlist = absolute_path(layout), absolute_path(netlist)
    absent = [str(path) for path in (layout, netlist) if not path.is_file()]
    if absent:
        raise CheckError(f"input not found: {', '.join(absent)}")

    klt = toolchain_pin.command_argv(klt)
    toolchain_pin.ensure_capabilities(klt)
    drc = drc_command(klt, layout, top)
    lvs = lvs_command(klt)
    return Verdict(
        target=target,
        layout=layout,
        netlist=netlist,
        steps=(
            judge_drc(*run_step(drc), drc),
            judge_lvs(*run_step(lvs, lvs_request(layout, netlist, top)), lvs),
        ),
    )


def main(argv: list[str] | None = None) -> int:
    """The command-line entry point; see the module docstring for the exit status."""
    parser = argparse.ArgumentParser(
        prog="check_mini_ring.py",
        description=(
            "Check rail continuity (klt drc and klt lvs on deck sg13g2) for one cell "
            "or for the abutted mini-ring."
        ),
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--klt",
        default="klt",
        help="command that runs klt, e.g. 'uvx --from <klt_install> klt' (default: klt)",
    )
    target = parser.add_subparsers(dest="target", metavar="{cell,ring}", required=True)
    for name, what in (
        ("cell", "a single cell"),
        ("ring", "the 4-corner abutted mini-ring assembly"),
    ):
        sub = target.add_parser(name, help=f"check {what}", parents=[common])
        sub.add_argument(
            "--layout",
            type=Path,
            required=True,
            help=f"GDSII or OASIS stream of {what}",
        )
        sub.add_argument(
            "--netlist",
            type=Path,
            required=True,
            help="schematic-equivalent SPICE reference netlist of the same design",
        )
        sub.add_argument(
            "--top",
            help="cell name in the layout and subcircuit name in the netlist "
            "(default: each file's single top)",
        )
    args = parser.parse_args(argv)

    try:
        verdict = verify(args.target, args.layout, args.netlist, args.top, args.klt)
    except (toolchain_pin.PinError, CheckError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print("pin check: OK")
    for step in verdict.steps:
        print(step.line())
    print(verdict.summary())
    return 0 if verdict.ok else 1


if __name__ == "__main__":
    sys.exit(main())
