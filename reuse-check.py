"""Hygiene check: the klt capability check stays single-sourced.

``layout/toolchain_pin.py`` is the one implementation of the check that
``klt --help`` lists every command ``layout/toolchain.json`` pins, and every
layout/ runner goes through it before its first klt invocation. A second
implementation -- a runner that reads the pin itself, or one that calls klt
without the check -- is how runners drift apart on what they verify, so this
script fails CI on one.

Over the Python files under ``layout/`` (its ``tests/`` excepted) it
enforces three rules:

1. The shared module exists and defines ``ensure_capabilities``, the entry
   point runners call.
2. Only the shared module names the pin: no other script holds the pin
   file's name or one of its entry names in a string. The entry names are
   read from the pin file itself, so this script carries no second list of
   them. Docstrings are prose and are not counted.
3. Every script that names the ``klt`` command imports the shared module
   and calls ``ensure_capabilities``. An import that is never used is not a
   check, and neither is a call to any other member of the module.

Usage::

    python3 reuse-check.py [--root DIR]

Exit status: 0 when every rule holds, 1 otherwise, with each violation on
its own line. ``--root`` defaults to this repository; the tests build
throwaway trees under a temporary directory and point ``--root`` at them.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
LAYOUT_DIR = Path("layout")
TESTS_DIR = LAYOUT_DIR / "tests"
SHARED_MODULE = "toolchain_pin"
SHARED_PATH = LAYOUT_DIR / f"{SHARED_MODULE}.py"
SHARED_ENTRY_POINT = "ensure_capabilities"
PIN_FILENAME = "toolchain.json"

#: ``klt`` as a word: not ``klayout``, not the pin entry ``klt_install``.
_KLT_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_.-])klt(?![A-Za-z0-9_.-])")


@dataclass(frozen=True)
class Report:
    """What ``scan`` found: the klt runners it checked, and every violation."""

    runners: tuple[str, ...]
    violations: tuple[str, ...]


def _docstrings(tree: ast.AST) -> set[int]:
    """Identities of the docstring constants of ``tree``, which are prose."""
    found: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(
            node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
        ):
            continue
        first = node.body[0] if node.body else None
        if (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)
        ):
            found.add(id(first.value))
    return found


def _strings(tree: ast.AST) -> Iterator[str]:
    """Every string constant of ``tree`` outside a docstring."""
    prose = _docstrings(tree)
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in prose
        ):
            yield node.value


def _names_klt(tree: ast.AST) -> bool:
    return any(_KLT_TOKEN_RE.search(text) for text in _strings(tree))


def _pin_only_literals(layout: Path) -> frozenset[str]:
    """The pin file's name and, when the pin parses, its entry names."""
    names = {PIN_FILENAME}
    try:
        entries = json.loads((layout / PIN_FILENAME).read_text())
    except (OSError, ValueError):
        return frozenset(names)
    if isinstance(entries, dict):
        names.update(
            key for key in entries if isinstance(key, str) and not key.startswith("_")
        )
    return frozenset(names)


def _pin_names_in(tree: ast.AST, pin_only: frozenset[str]) -> list[str]:
    """The pin file and entry names a script holds in its strings."""
    return sorted(
        {
            text
            for text in _strings(tree)
            if text in pin_only or text.endswith(f"/{PIN_FILENAME}")
        }
    )


def _module_names(tree: ast.AST) -> set[str]:
    """The names a script binds to the shared module itself."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(
                alias.asname or alias.name
                for alias in node.names
                if alias.name == SHARED_MODULE
            )
    return names


def _imported_names(tree: ast.AST, member: str | None = None) -> set[str]:
    """The names a script binds, by importing from the shared module, to ``member``
    -- or to anything the module holds when ``member`` is None."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.ImportFrom)
            and node.module == SHARED_MODULE
            and node.level == 0
        ):
            names.update(
                alias.asname or alias.name
                for alias in node.names
                if member is None or alias.name == member
            )
    return names


def _shared_names(tree: ast.AST) -> set[str]:
    """The names a script binds to the shared module or to something imported from it."""
    return _module_names(tree) | _imported_names(tree)


def _calls_entry_point(tree: ast.AST) -> bool:
    """Whether a script calls the shared entry point: as a member of the shared
    module under any of its names, or by a name a ``from`` import bound to it.
    A call to any other member of the module is not the check."""
    modules = _module_names(tree)
    bound = _imported_names(tree, SHARED_ENTRY_POINT)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        function = node.func
        if isinstance(function, ast.Name) and function.id in bound:
            return True
        if (
            isinstance(function, ast.Attribute)
            and function.attr == SHARED_ENTRY_POINT
            and isinstance(function.value, ast.Name)
            and function.value.id in modules
        ):
            return True
    return False


def scan(root: Path) -> Report:
    """Apply the three rules to the ``layout/`` tree under ``root``."""
    root = Path(root)
    layout = root / LAYOUT_DIR
    if not layout.is_dir():
        return Report(
            runners=(), violations=(f"{LAYOUT_DIR.as_posix()}/: directory not found",)
        )

    trees: dict[Path, ast.Module] = {}
    violations: list[str] = []
    for path in sorted(layout.rglob("*.py")):
        if path.is_relative_to(root / TESTS_DIR):
            continue
        try:
            trees[path] = ast.parse(path.read_text(), filename=str(path))
        except (OSError, SyntaxError, ValueError) as exc:
            violations.append(
                f"{path.relative_to(root).as_posix()}: cannot be analyzed ({type(exc).__name__}: {exc})"
            )

    shared = root / SHARED_PATH
    shared_tree = trees.get(shared)
    if shared_tree is None:
        if not shared.is_file():
            violations.append(
                f"{SHARED_PATH.as_posix()}: the shared klt capability check is missing"
            )
    elif not any(
        isinstance(node, ast.FunctionDef) and node.name == SHARED_ENTRY_POINT
        for node in shared_tree.body
    ):
        violations.append(
            f"{SHARED_PATH.as_posix()}: does not define {SHARED_ENTRY_POINT}(), the entry "
            f"point every layout runner calls"
        )

    pin_only = _pin_only_literals(layout)
    runners: list[str] = []
    for path, tree in trees.items():
        if path == shared:
            continue
        relative = path.relative_to(root).as_posix()
        leaked = _pin_names_in(tree, pin_only)
        if leaked:
            violations.append(
                f"{relative}: names the pin itself ({', '.join(repr(name) for name in leaked)}); "
                f"only {SHARED_PATH.as_posix()} may read it"
            )
        if not _names_klt(tree):
            continue
        runners.append(relative)
        if not _shared_names(tree):
            violations.append(
                f"{relative}: runs klt without the shared check; import {SHARED_MODULE} and "
                f"call {SHARED_ENTRY_POINT}() before the first klt run"
            )
        elif not _calls_entry_point(tree):
            violations.append(
                f"{relative}: imports {SHARED_MODULE} but never calls {SHARED_ENTRY_POINT}(); "
                f"call it before the first klt run"
            )
    return Report(runners=tuple(runners), violations=tuple(violations))


def find_violations(root: Path) -> list[str]:
    """Every rule the ``layout/`` tree under ``root`` breaks; empty when it breaks none."""
    return list(scan(root).violations)


def main(argv: list[str] | None = None) -> int:
    """The CI entry point: 0 when the capability check is single-sourced."""
    parser = argparse.ArgumentParser(
        prog="reuse-check.py",
        description=(
            "Fail unless layout/toolchain_pin.py is the one klt capability check and "
            "every layout/ script that runs klt goes through it."
        ),
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=REPO_ROOT,
        help="repository root to check (default: the one this script lives in)",
    )
    args = parser.parse_args(argv)

    report = scan(args.root)
    if report.violations:
        for violation in report.violations:
            print(f"reuse check: FAIL -- {violation}", file=sys.stderr)
        return 1
    if report.runners:
        noun = "klt runner" if len(report.runners) == 1 else "klt runners"
        verb = "calls" if len(report.runners) == 1 else "call"
        checked = (
            f"{noun} {', '.join(report.runners)} {verb} "
            f"{SHARED_MODULE}.{SHARED_ENTRY_POINT}() before klt"
        )
    else:
        checked = f"no script under {LAYOUT_DIR.as_posix()}/ names klt yet"
    print(f"reuse check: OK -- {checked}; only {SHARED_PATH.as_posix()} names the pin")
    return 0


if __name__ == "__main__":
    sys.exit(main())
