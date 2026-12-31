"""Run the IHP SG13G2 PDK's own DRC decks and say, rule by rule, what was checked.

klt's curated deck ``sg13g2`` enforces 68 rules and lists the other 230 it
does not model -- the latch-up (``LU.*``), pad (``Pad.*``), passivation
(``Pas.*``), seal-ring, metal-slit (``Slt.*``), antenna and density rules an
I/O cell is signed off on. The PDK ships KLayout decks for them. This runner
executes those decks through ``klt drc --engine klayout --deck-file`` and
reports every rule in the table ``layout/native_drc/rule_table.json`` as one
of:

- ``clean`` -- a deck opened the rule's category on this layout and found
  nothing, or (for a rule the deck opens only when it fires) the deck's own
  log shows the rule executed and nothing was found;
- ``violations`` -- a deck found something; the count is recorded;
- ``not checked`` -- anything else. No executed deck ran the rule here: the
  deck that holds it did not open it on this layout, or the table maps it to
  a step done by hand. A layout is ``clean`` only when every rule in the table
  is ``clean``; ``not checked`` is never promoted to ``clean``.

Before the first deck is launched the runner proves, and refuses to run
without, each thing a verdict depends on:

1. the shared klt capability check (:mod:`toolchain_pin`), then that the klt
   build is the one that pin names (``klt version``);
2. the standalone KLayout application is exactly the version
   ``layout/native_drc/pin.json`` pins;
3. the PDK is the pinned one: its release marker when it records one, and
   the sha256 of every file the four decks read;
4. the pinned decks, under the pinned switches, declare exactly the rule
   categories recorded in ``layout/native_drc/deck_listing.json``, and
   ``klt deck info`` lists exactly the 230 unmodelled rules the table covers.

Each deck run is then held to its own provenance: klt's exit status, the
deck's content hash, the input's hash, the KLayout version and the klt commit
in the report must all match, or the run fails closed (exit 1) with no
verdict.

Usage::

    python3 layout/run_native_drc.py check --layout CELL.gds [--top T] [--pdk-dir DIR]
    python3 layout/run_native_drc.py controls [--pdk-dir DIR] [-o RECORD.json]
    python3 layout/run_native_drc.py listing [-o deck_listing.json]

Exit status: 0 every table rule clean (or every control passed), 1 the run
failed closed or a control failed, 2 usage error, 3 violations, 4 some table
rule not checked.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import toolchain_pin

#: Where the pin, the table, the listing and the controls live. The tests
#: point this at a throwaway directory.
DATA_DIR = Path(__file__).resolve().parent / "native_drc"
PIN_NAME = "pin.json"
TABLE_NAME = "rule_table.json"
LISTING_NAME = "deck_listing.json"
CONTROLS_NAME = "controls.json"
RECORDS_DIRNAME = "records"

PIN_SCHEMA = "sg13g2-io-ring/native-drc-pin/1"
TABLE_SCHEMA = "sg13g2-io-ring/native-drc-rule-table/1"
LISTING_SCHEMA = "sg13g2-io-ring/native-drc-deck-listing/1"
CONTROLS_SCHEMA = "sg13g2-io-ring/native-drc-controls/1"
RECORD_SCHEMA = "sg13g2-io-ring/native-drc-record/1"

CURATED_DECK = "sg13g2"
ENV_PDK_DIR = "SG13G2_PDK_PATH"
ENV_PDK_ROOT = "PDK_ROOT"
ENV_PDK_NAME = "PDK"
ENV_KLAYOUT = "KLT_KLAYOUT_BINARY"
KLAYOUT = "klayout"
#: klt's own ``klayout -v`` probe has a 15 s wall-clock budget that a loaded
#: shared host can stall past; the deck runs get a longer one.
KLAYOUT_PROBE_ENV = "KLT_KLAYOUT_PROBE_TIMEOUT_S"
KLAYOUT_PROBE_S = "60"
DECK_TIMEOUT_S = 900

CLEAN = "clean"
VIOLATIONS = "violations"
NOT_CHECKED = "not checked"
SIGN1, SIGN3 = "SIGN.1", "SIGN.3"
DECLARED, LOG, GEOMETRY = "declared", "log", "geometry"
#: The rule families the negative controls must cover between them: SIGN.3
#: names the latch-up and pad rules, SIGN.1 the metal-slit and passivation ones.
CONTROL_FAMILIES = ("LU", "Pad", "Slt", "Pas")
TOP_CELL = "TOP"

#: klt's exit codes for a native-deck run that ran to its own end.
COMPLETED_EXITS = (0, 3, 4)
COMPLETED_STATUSES = (
    "clean",
    "clean_partial",
    "violations",
    "coverage_unknown",
    "not_checked",
)

EXIT_CLEAN, EXIT_FAIL, EXIT_USAGE, EXIT_VIOLATIONS, EXIT_NOT_CHECKED = 0, 1, 2, 3, 4
EXIT_BY_STATUS = {CLEAN: EXIT_CLEAN, VIOLATIONS: EXIT_VIOLATIONS, NOT_CHECKED: EXIT_NOT_CHECKED}

_SHA = re.compile(r"[0-9a-f]{64}")
_VERSION = re.compile(r"\d+\.\d+\.\d+")
_EXECUTED = re.compile(r"Executing rule (\S+)")
DECK_LOG = "deck-stdout.log"


class NativeDrcError(RuntimeError):
    """The flow cannot run or must not be trusted: a pin, a tool or a run is wrong."""


def now_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def file_digest(path: Path | str) -> str:
    """Return the SHA-256 hex digest of a file, reading at most 1 MiB at a time."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_file(path: Path | str) -> str:
    try:
        return file_digest(path)
    except OSError as exc:
        raise NativeDrcError(f"{path} cannot be read: {exc}") from exc


def _load(path: Path, what: str) -> dict:
    if not path.is_file():
        raise NativeDrcError(f"{what} not found: {path}")
    try:
        mapping = json.loads(path.read_text())
    except ValueError as exc:
        raise NativeDrcError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(mapping, dict):
        raise NativeDrcError(f"{path} must contain a JSON object")
    return mapping


def _text(mapping: dict, key: str, source: str) -> str:
    value = mapping.get(key)
    if not isinstance(value, str) or not value.strip():
        raise NativeDrcError(f"{source}: field {key!r} must be a non-empty string")
    return value.strip()


# ---------------------------------------------------------------- the pin


@dataclass(frozen=True)
class Deck:
    """One PDK deck file and the ``-rd`` globals it is run with."""

    name: str
    file: str
    sha256: str
    vars: dict[str, str]

    @property
    def content_hash(self) -> str:
        return f"sha256:{self.sha256}"


@dataclass(frozen=True)
class Switch:
    """A named group of ``-rd`` globals that enable a rule group in a deck."""

    name: str
    deck: str | None
    vars: dict[str, str]
    text: str


@dataclass(frozen=True)
class NativePin:
    """A validated ``native_drc/pin.json``."""

    pdk_name: str
    pdk_release: str
    pdk_commit: str
    pdk_source: str
    drc_dir: str
    files: dict[str, str]
    klayout_version: str
    decks: dict[str, Deck]
    switches: dict[str, Switch]
    source: str


def _vars(mapping: object, source: str) -> dict[str, str]:
    if not isinstance(mapping, dict) or not all(
        isinstance(key, str) and isinstance(value, str) for key, value in mapping.items()
    ):
        raise NativeDrcError(f"{source}: must map global names to string values")
    return dict(mapping)


def validate_pin(mapping: dict, source: str) -> NativePin:
    """Validate a decoded native pin; every failure is a :class:`NativeDrcError`."""
    if mapping.get("schema") != PIN_SCHEMA:
        raise NativeDrcError(f"{source}: schema must be {PIN_SCHEMA!r}")
    pdk = mapping.get("pdk")
    if not isinstance(pdk, dict):
        raise NativeDrcError(f"{source}: field 'pdk' must be an object")
    name = _text(pdk, "name", source)
    release = _text(pdk, "release", source)
    commit = _text(pdk, "commit", source)
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise NativeDrcError(f"{source}: field 'pdk.commit' must be a full commit sha")
    drc_dir = _text(pdk, "drc_dir", source).strip("/")
    files = pdk.get("files")
    if not isinstance(files, dict) or not files:
        raise NativeDrcError(f"{source}: field 'pdk.files' must be a non-empty object")
    for rel, digest in files.items():
        if (
            not isinstance(rel, str)
            or not isinstance(digest, str)
            or not _SHA.fullmatch(digest)
        ):
            raise NativeDrcError(
                f"{source}: field 'pdk.files' must map a path to a sha256 hex digest; "
                f"got {rel!r}: {digest!r}"
            )
    version = _text(mapping, "klayout_version", source)
    if not _VERSION.fullmatch(version):
        raise NativeDrcError(
            f"{source}: field 'klayout_version' must be an exact version like 0.30.12; "
            f"got {version!r}"
        )
    decks = mapping.get("decks")
    if not isinstance(decks, dict) or not decks:
        raise NativeDrcError(f"{source}: field 'decks' must be a non-empty object")
    parsed: dict[str, Deck] = {}
    for deck_name, entry in decks.items():
        where = f"{source}: deck {deck_name!r}"
        if not isinstance(entry, dict):
            raise NativeDrcError(f"{where} must be an object")
        file = _text(entry, "file", where)
        digest = _text(entry, "sha256", where)
        if files.get(file) != digest:
            raise NativeDrcError(
                f"{where}: its sha256 is not the one pdk.files records for {file}"
            )
        parsed[deck_name] = Deck(deck_name, file, digest, _vars(entry.get("vars", {}), where))

    switches = mapping.get("switches", {})
    if not isinstance(switches, dict):
        raise NativeDrcError(f"{source}: field 'switches' must be an object")
    parsed_switches: dict[str, Switch] = {}
    for switch_name, entry in switches.items():
        where = f"{source}: switch {switch_name!r}"
        if not isinstance(entry, dict):
            raise NativeDrcError(f"{where} must be an object")
        deck = entry.get("deck")
        if deck is not None and deck not in parsed:
            raise NativeDrcError(f"{where} names deck {deck!r}, which the pin does not run")
        variables = _vars(entry.get("vars", {}), where)
        if deck is not None and any(
            parsed[deck].vars.get(key) != value for key, value in variables.items()
        ):
            raise NativeDrcError(
                f"{where}: deck {deck!r} is not run with these globals, so the switch "
                f"never fires"
            )
        parsed_switches[switch_name] = Switch(
            switch_name, deck, variables, _text(entry, "text", where)
        )
    return NativePin(
        pdk_name=name,
        pdk_release=release,
        pdk_commit=commit,
        pdk_source=_text(pdk, "source", source),
        drc_dir=drc_dir,
        files=dict(files),
        klayout_version=version,
        decks=parsed,
        switches=parsed_switches,
        source=source,
    )


def load_pin(path: Path | str | None = None) -> NativePin:
    path = Path(path) if path is not None else DATA_DIR / PIN_NAME
    return validate_pin(_load(path, "native DRC pin"), str(path))


# ------------------------------------------------------------- the table


@dataclass(frozen=True)
class Row:
    """One rule of the table: the native deck that holds it, or a manual step."""

    id: str
    spec: str
    deck: str | None
    switch: str | None
    proof: str
    manual: str = ""


@dataclass(frozen=True)
class RuleTable:
    """The rules the curated deck does not model, each with its native deck."""

    rows: tuple[Row, ...]
    sign3: tuple[str, ...]
    source: str

    @property
    def ids(self) -> tuple[str, ...]:
        return tuple(row.id for row in self.rows)


def validate_table(mapping: dict, pin: NativePin, source: str) -> RuleTable:
    if mapping.get("schema") != TABLE_SCHEMA:
        raise NativeDrcError(f"{source}: schema must be {TABLE_SCHEMA!r}")
    entries = mapping.get("rows")
    if not isinstance(entries, list) or not entries:
        raise NativeDrcError(f"{source}: field 'rows' must be a non-empty list")
    sign3 = mapping.get("sign3")
    if not isinstance(sign3, dict) or not isinstance(sign3.get("rules"), list):
        raise NativeDrcError(f"{source}: field 'sign3.rules' must be a list")
    sign3_rules = tuple(str(rule) for rule in sign3["rules"])
    rows: list[Row] = []
    seen: set[str] = set()
    for entry in entries:
        where = f"{source}: row {len(rows)}"
        if not isinstance(entry, dict):
            raise NativeDrcError(f"{where} must be an object")
        rule_id = _text(entry, "id", where)
        if rule_id in seen:
            raise NativeDrcError(f"{source}: rule {rule_id!r} appears more than once")
        seen.add(rule_id)
        spec = _text(entry, "spec", where)
        if spec not in (SIGN1, SIGN3):
            raise NativeDrcError(f"{where}: spec must be {SIGN1!r} or {SIGN3!r}")
        if entry.get("manual") is not None:
            rows.append(Row(rule_id, spec, None, None, DECLARED, _text(entry, "manual", where)))
            continue
        deck = _text(entry, "deck", where)
        if deck not in pin.decks:
            raise NativeDrcError(f"{where}: deck {deck!r} is not one the pin runs")
        switch = _text(entry, "switch", where)
        if switch not in pin.switches:
            raise NativeDrcError(f"{where}: switch {switch!r} is not one the pin defines")
        holder = pin.switches[switch].deck
        if holder is not None and holder != deck:
            raise NativeDrcError(
                f"{where}: switch {switch!r} belongs to deck {holder!r}, not {deck!r}"
            )
        proof = _text(entry, "proof", where)
        if proof not in (DECLARED, LOG, GEOMETRY):
            raise NativeDrcError(
                f"{where}: proof must be one of {DECLARED!r}, {LOG!r}, {GEOMETRY!r}"
            )
        rows.append(Row(rule_id, spec, deck, switch, proof))
    return RuleTable(tuple(rows), sign3_rules, source)


def load_table(path: Path | str | None = None, pin: NativePin | None = None) -> RuleTable:
    path = Path(path) if path is not None else DATA_DIR / TABLE_NAME
    pin = load_pin() if pin is None else pin
    return validate_table(_load(path, "rule table"), pin, str(path))


# ------------------------------------------------------------ the listing


def load_listing(path: Path | str | None = None) -> dict:
    path = Path(path) if path is not None else DATA_DIR / LISTING_NAME
    mapping = _load(path, "deck listing")
    if mapping.get("schema") != LISTING_SCHEMA:
        raise NativeDrcError(f"{path}: schema must be {LISTING_SCHEMA!r}")
    return mapping


# ------------------------------------------------------------ the controls


def load_controls(path: Path | str | None = None) -> list[dict]:
    path = Path(path) if path is not None else DATA_DIR / CONTROLS_NAME
    mapping = _load(path, "controls")
    if mapping.get("schema") != CONTROLS_SCHEMA:
        raise NativeDrcError(f"{path}: schema must be {CONTROLS_SCHEMA!r}")
    controls = mapping.get("controls")
    if not isinstance(controls, list) or not controls:
        raise NativeDrcError(f"{path}: field 'controls' must be a non-empty list")
    for index, control in enumerate(controls):
        where = f"{path}: control {index}"
        if not isinstance(control, dict):
            raise NativeDrcError(f"{where} must be an object")
        for key in ("name", "family", "rule"):
            _text(control, key, where)
        if control["family"] not in CONTROL_FAMILIES:
            raise NativeDrcError(
                f"{where}: family {control['family']!r} is not one of "
                f"{', '.join(CONTROL_FAMILIES)}"
            )
        for side in ("fault", "clean"):
            shapes = control[side].get("shapes") if isinstance(control.get(side), dict) else None
            if not isinstance(shapes, list) or not shapes:
                raise NativeDrcError(f"{where}: {side!r} needs a non-empty 'shapes' list")
    return controls


# --------------------------------------------------------- running things


def klt_environment() -> dict[str, str]:
    """The environment klt runs in: the probe budget of a loaded, shared host."""
    env = dict(os.environ)
    env.setdefault(KLAYOUT_PROBE_ENV, KLAYOUT_PROBE_S)
    return env


def _run(argv: Sequence[str], env: dict[str, str] | None = None) -> tuple[int | None, str, str]:
    try:
        run = subprocess.run(list(argv), capture_output=True, text=True, check=False, env=env)
    except OSError as exc:
        return None, "", str(exc)
    return run.returncode, run.stdout, run.stderr


def _run_klt(argv: Sequence[str]) -> tuple[int | None, str, str]:
    return _run(argv, klt_environment())


def _tail(stderr: str) -> str:
    """klt's own words for a failed run: its error message, or its last lines."""
    try:
        envelope = json.loads(stderr)
    except ValueError:
        envelope = None
    error = envelope.get("error") if isinstance(envelope, dict) else None
    if isinstance(error, dict) and isinstance(error.get("message"), str):
        return error["message"]
    lines = [line.strip() for line in stderr.strip().splitlines() if line.strip()]
    return " | ".join(lines[-3:])


def _json(stdout: str, stderr: str, what: str) -> dict:
    try:
        decoded = json.loads(stdout) if stdout.strip() else None
    except ValueError:
        decoded = None
    if not isinstance(decoded, dict):
        raise NativeDrcError(f"{what} printed no JSON document: {_tail(stderr)}")
    return decoded


@dataclass
class Context:
    """Everything the preflight proved: the tools, the PDK and the table."""

    klt: list[str]
    klt_pin: toolchain_pin.Pin
    pin: NativePin
    table: RuleTable
    listing: dict
    listing_path: Path
    pdk_dir: Path
    klayout_binary: str | None
    klt_version: dict
    klayout_sha256: str | None
    pdk_record: dict


def resolve_pdk_dir(flag: str | None, pin: NativePin) -> Path:
    """The variant directory: the flag, then ``SG13G2_PDK_PATH``, then ``$PDK_ROOT/$PDK``."""
    env = os.environ
    if flag:
        return Path(os.path.abspath(os.path.expanduser(flag)))
    if env.get(ENV_PDK_DIR):
        return Path(os.path.abspath(os.path.expanduser(env[ENV_PDK_DIR])))
    if env.get(ENV_PDK_ROOT):
        root = Path(os.path.abspath(os.path.expanduser(env[ENV_PDK_ROOT])))
        return root / env.get(ENV_PDK_NAME, pin.pdk_name)
    raise NativeDrcError(
        "no PDK: pass --pdk-dir <variant directory>, or set SG13G2_PDK_PATH to it, or "
        f"PDK_ROOT (with PDK, default {pin.pdk_name}) to the install root; "
        "layout/README.md says how to obtain the pinned PDK"
    )


def klt_build(klt: Sequence[str], klt_pin: toolchain_pin.Pin) -> dict:
    """``klt version`` of the running build, refused unless it is the pinned commit."""
    shown = " ".join(klt)
    code, stdout, stderr = _run_klt([*klt, "version", "--format", "json"])
    if code is None or code != 0:
        raise NativeDrcError(f"`{shown} version --format json` did not run: {_tail(stderr)}")
    version = _json(stdout, stderr, f"`{shown} version`")
    commit = version.get("git_commit")
    if commit != klt_pin.last_verified_commit:
        raise NativeDrcError(
            f"klt build is not the pinned one: `{shown}` reports git commit {commit!r}, "
            f"the pin names {klt_pin.last_verified_commit!r}. Run the pinned build: "
            f"{toolchain_pin.pinned_command(klt_pin)}"
        )
    return version


def _resolvable_file(command: str) -> Path | None:
    path = Path(command)
    if path.is_file():
        return path
    found = shutil.which(command)
    return Path(found) if found else None


def probe_klayout(binary: str | None, pin: NativePin) -> tuple[str | None, str | None]:
    """Resolve the standalone KLayout application and refuse any version but the pinned one.

    The resolution is klt's own: an explicit binary, then ``$KLT_KLAYOUT_BINARY``,
    then ``klayout`` on ``PATH``. Returns the explicit binary as klt is told to
    run it (``None`` when klt's own resolution is used) and the sha256 of the
    file that answered.
    """
    named = binary or os.environ.get(ENV_KLAYOUT) or KLAYOUT
    code, stdout, stderr = _run([named, "-v"])
    if code is None or code != 0 or not stdout.strip():
        raise NativeDrcError(
            f"standalone KLayout application `{named}` did not answer `-v` "
            f"({_tail(stderr) or _tail(stdout)}); the native decks need KLayout "
            f"{pin.klayout_version}. Pass --klayout-binary PATH or set {ENV_KLAYOUT}"
        )
    found = _VERSION.search(stdout)
    if found is None:
        raise NativeDrcError(f"`{named} -v` prints no version: {stdout.strip()[:200]!r}")
    version = found.group(0)
    if version != pin.klayout_version:
        raise NativeDrcError(
            f"KLayout version is wrong: `{named}` reports {version}, the pin names "
            f"{pin.klayout_version}. Marker sets depend on the engine build, so another "
            f"version, older or newer, is refused"
        )
    resolved = _resolvable_file(named)
    return binary, (sha256_file(resolved) if resolved else None)


def release_marker(variant: Path) -> str | None:
    """The release string a fetched tree records, in the variant or its parent."""
    for directory in (variant, variant.parent):
        marker = directory / ".fetched-version"
        if marker.is_file():
            return marker.read_text().strip() or None
    return None


def check_pdk(variant: Path, pin: NativePin) -> dict:
    """Refuse any PDK but the pinned one, by release marker and by file hash."""
    if not variant.is_dir():
        raise NativeDrcError(f"PDK directory not found: {variant}")
    marker = release_marker(variant)
    if marker is not None and marker != pin.pdk_release:
        raise NativeDrcError(
            f"PDK at {variant} records release {marker!r}; the pin names "
            f"{pin.pdk_release!r} at commit {pin.pdk_commit}"
        )
    problems: list[str] = []
    for rel, expected in sorted(pin.files.items()):
        path = variant / rel
        if not path.is_file():
            problems.append(f"{rel}: missing")
        elif sha256_file(path) != expected:
            problems.append(f"{rel}: sha256 differs from the pin")
    drc_dir = variant / pin.drc_dir
    if drc_dir.is_dir():
        for path in sorted(drc_dir.rglob("*")):
            rel = path.relative_to(variant).as_posix()
            if path.is_file() and path.suffix in (".drc", ".json") and rel not in pin.files:
                problems.append(f"{rel}: present in the PDK but not in the pin")
    else:
        problems.append(f"{pin.drc_dir}/: directory not found")
    if problems:
        raise NativeDrcError(
            f"PDK at {variant} is not the pinned IHP-Open-PDK {pin.pdk_release} "
            f"({pin.pdk_commit}):\n" + "".join(f"  - {problem}\n" for problem in problems).rstrip()
        )
    store = variant / ".pdk-store.json"
    store_sha256 = None
    if store.is_file():
        try:
            store_sha256 = json.loads(store.read_text()).get("sha256")
        except ValueError:
            store_sha256 = None
    return {
        "name": pin.pdk_name,
        "release": pin.pdk_release,
        "commit": pin.pdk_commit,
        "release_marker": f".fetched-version = {marker}" if marker is not None else "absent",
        "files_verified": len(pin.files),
        "install_store_sha256": store_sha256,
    }


def deck_path(pdk_dir: Path, deck: Deck) -> Path:
    return pdk_dir / deck.file


def deck_vars(deck: Deck) -> list[str]:
    argv: list[str] = []
    for name, value in deck.vars.items():
        argv += ["--deck-var", f"{name}={value}"]
    return argv


def listing_argv(
    klt: Sequence[str], deck: Deck, path: Path, pin: NativePin, binary: str | None
) -> list[str]:
    argv = [
        *klt,
        "drc",
        "--engine",
        "klayout",
        "--deck-file",
        str(path),
        *deck_vars(deck),
        "--min-klayout-version",
        pin.klayout_version,
        "--timeout-s",
        str(DECK_TIMEOUT_S),
    ]
    if binary:
        argv += ["--klayout-binary", binary]
    return [*argv, "--list-rule-categories", "--format", "json"]


def deck_info(klt: Sequence[str]) -> dict:
    """``klt deck info`` for the curated deck: the rules it enforces and those it does not."""
    argv = [*klt, "deck", "info", "--deck", CURATED_DECK, "--format", "json"]
    code, stdout, stderr = _run_klt(argv)
    if code is None or code != 0:
        raise NativeDrcError(f"`{' '.join(argv)}` did not run: {_tail(stderr)}")
    info = _json(stdout, stderr, "`klt deck info`")
    decks = [
        entry
        for entry in info.get("decks", [])
        if isinstance(entry, dict) and entry.get("deck") == CURATED_DECK
    ]
    if len(decks) != 1:
        raise NativeDrcError(f"`klt deck info` does not report deck {CURATED_DECK!r}")
    return decks[0]


def live_listings(ctx: Context) -> dict[str, dict]:
    """``klt drc --list-rule-categories`` of every pinned deck, under the pinned switches.

    Each listing is held to the pin before it is used: the deck it ran must be
    the pinned bytes, run by the pinned klt on the pinned KLayout.
    """
    pinned = {
        "klt_commit": ctx.klt_pin.last_verified_commit,
        "klayout_version": ctx.pin.klayout_version,
    }
    listings: dict[str, dict] = {}
    for name, deck in ctx.pin.decks.items():
        what = f"deck {name!r} listing"
        argv = listing_argv(
            ctx.klt, deck, deck_path(ctx.pdk_dir, deck), ctx.pin, ctx.klayout_binary
        )
        code, stdout, stderr = _run_klt(argv)
        if code is None or code != 0:
            raise NativeDrcError(f"{what} did not run: {_tail(stderr)}")
        listing = _json(stdout, stderr, what)
        problems = _provenance_problems(listing, what, pinned, deck.content_hash, None)
        if problems:
            raise NativeDrcError("\n".join(problems))
        listings[name] = {
            "content_hash": deck.content_hash,
            "rule_category_count": listing.get("rule_category_count"),
            "rule_categories": list(listing.get("rule_categories", [])),
        }
    return listings


def verify_listing(ctx: Context) -> None:
    """The live decks declare exactly what the committed listing says they declare."""
    live = deck_info(ctx.klt)
    recorded = ctx.listing.get("curated_deck")
    if not isinstance(recorded, dict):
        raise NativeDrcError(f"{ctx.listing_path}: has no curated_deck entry")
    for live_key, saved_key in (
        ("deck", "name"),
        ("content_hash", "content_hash"),
        ("enforced_rule_count", "enforced_rule_count"),
        ("unmodeled_rules", "unmodeled_rules"),
    ):
        if live.get(live_key) != recorded.get(saved_key):
            raise NativeDrcError(
                f"klt deck info: {live_key} differs from {ctx.listing_path}. The curated "
                "deck's disclosure changed, so the rule table is stale: re-derive the "
                "listing and review the table"
            )
    for name, listing in live_listings(ctx).items():
        saved = ctx.listing.get("decks", {}).get(name)
        if not isinstance(saved, dict) or any(
            listing[key] != saved.get(key)
            for key in ("content_hash", "rule_category_count", "rule_categories")
        ):
            raise NativeDrcError(
                f"deck {name!r} declares different rule categories from "
                f"{ctx.listing_path}. Re-derive the listing and review the table"
            )


def preflight(
    klt: str | Sequence[str] = "klt",
    *,
    pdk_dir: str | None = None,
    klayout_binary: str | None = None,
    data_dir: Path | str | None = None,
    verify: bool = True,
) -> Context:
    """Prove the tools, the PDK and the table before any deck is launched."""
    data = Path(data_dir) if data_dir is not None else DATA_DIR
    klt = toolchain_pin.command_argv(klt)
    klt_pin = toolchain_pin.ensure_capabilities(klt).pin
    pin = load_pin(data / PIN_NAME)
    table = load_table(data / TABLE_NAME, pin)
    version = klt_build(klt, klt_pin)
    binary, binary_sha256 = probe_klayout(klayout_binary, pin)
    variant = resolve_pdk_dir(pdk_dir, pin)
    pdk_record = check_pdk(variant, pin)
    listing_path = data / LISTING_NAME
    ctx = Context(
        klt=klt,
        klt_pin=klt_pin,
        pin=pin,
        table=table,
        # The listing is only read when it is verified against; `listing`
        # derives it and must run without one.
        listing=load_listing(listing_path) if verify else {},
        listing_path=listing_path,
        pdk_dir=variant,
        klayout_binary=binary,
        klt_version=version,
        klayout_sha256=binary_sha256,
        pdk_record=pdk_record,
    )
    if verify:
        verify_listing(ctx)
    return ctx


# ----------------------------------------------------------- a deck run


@dataclass(frozen=True)
class DeckRun:
    """One native deck run on one layout: what klt reported, and whether it can be trusted."""

    deck: str
    file: str
    content_hash: str | None
    tree_hash: str | None
    switches: dict[str, str]
    exit_code: int | None
    status: str | None
    violation_count: int
    rule_counts: dict[str, int]
    declared: frozenset[str]
    executed: frozenset[str]
    completed: bool
    problems: tuple[str, ...]
    input_hash: str | None
    log_sha256: str | None

    def record(self) -> dict:
        """The run as a record states it (SIGN.4): hashes, switches, verdict, findings."""
        return {
            "file": self.file,
            "content_hash": self.content_hash,
            "tree_content_hash": self.tree_hash,
            "switches": self.switches,
            "status": self.status,
            "exit_code": self.exit_code,
            "violation_count": self.violation_count,
            "rule_counts": self.rule_counts,
            "declared_category_count": len(self.declared),
            "deck_log_sha256": self.log_sha256,
        }


def drc_argv(
    klt: Sequence[str],
    deck: Deck,
    path: Path,
    layout: Path,
    top: str | None,
    pin: NativePin,
    binary: str | None,
    artifacts: Path,
) -> list[str]:
    """``klt drc --engine klayout`` for one deck, with every pin asserted in argv."""
    argv = [
        *klt,
        "drc",
        "--engine",
        "klayout",
        "--deck-file",
        str(path),
        *deck_vars(deck),
        "--min-klayout-version",
        pin.klayout_version,
        "--expect-deck-hash",
        deck.content_hash,
        "--timeout-s",
        str(DECK_TIMEOUT_S),
        "--portable-paths",
        "--keep-deck-artifacts",
        str(artifacts),
    ]
    if binary:
        argv += ["--klayout-binary", binary]
    if top:
        argv += ["--top", top]
    return [*argv, "--format", "json", str(layout)]


def _provenance_problems(
    report: dict,
    what: str,
    pinned: dict,
    content_hash: str | None,
    layout_hash: str | None,
) -> list[str]:
    """Why a klt report cannot be trusted: each pinned value it does not record."""
    provenance = report.get("provenance")
    if not isinstance(provenance, dict):
        return [f"{what}: report has no provenance block"]
    recorded_deck = provenance.get("deck") if isinstance(provenance.get("deck"), dict) else {}
    recorded_input = provenance.get("input") if isinstance(provenance.get("input"), dict) else {}
    problems = []
    if content_hash is not None and recorded_deck.get("content_hash") != content_hash:
        problems.append(
            f"{what}: ran deck hash {recorded_deck.get('content_hash')!r}, "
            f"not the pinned {content_hash}"
        )
    expected_input = f"sha256:{layout_hash}" if layout_hash else None
    if layout_hash is not None and recorded_input.get("content_hash") != expected_input:
        problems.append(
            f"{what}: hashed the input as {recorded_input.get('content_hash')!r}, "
            f"not the file given"
        )
    if provenance.get("klt_git_commit") != pinned["klt_commit"]:
        problems.append(
            f"{what}: records klt commit {provenance.get('klt_git_commit')!r}, "
            f"not the pinned {pinned['klt_commit']!r}"
        )
    if provenance.get("klayout_version") != pinned["klayout_version"]:
        problems.append(
            f"{what}: records KLayout {provenance.get('klayout_version')!r}, "
            f"not the pinned {pinned['klayout_version']!r}"
        )
    return problems


def _counts(report: dict, what: str, problems: list[str]) -> dict[str, int]:
    rules = report.get("rule_counts")
    if not isinstance(rules, dict) or not all(
        isinstance(key, str) and isinstance(value, int) and value > 0
        for key, value in rules.items()
    ):
        problems.append(f"{what}: report has no rule_counts of positive integers")
        return {}
    return dict(rules)


def _declared(report: dict, what: str, problems: list[str]) -> list[str]:
    coverage = report.get("coverage")
    declared = coverage.get("rule_categories") if isinstance(coverage, dict) else None
    if not isinstance(declared, list) or not all(isinstance(rule, str) for rule in declared):
        problems.append(f"{what}: report lists no rule_categories")
        return []
    return list(declared)


def judge_deck(
    name: str,
    deck: Deck,
    returncode: int | None,
    stdout: str,
    stderr: str,
    deck_log: str | None,
    layout_hash: str,
    pinned: dict,
) -> DeckRun:
    """Read one deck run. ``completed`` is false unless klt finished the deck and
    every pinned thing the report records is the pinned value."""
    what = f"deck {name!r} run"
    problems: list[str] = []
    report: dict | None = None
    if returncode is None:
        problems.append(f"{what} could not run: {_tail(stderr)}")
    elif returncode not in COMPLETED_EXITS:
        problems.append(f"{what} exited {returncode}: {_tail(stderr)}")
    elif stdout.strip():
        try:
            decoded = json.loads(stdout)
        except ValueError:
            decoded = None
        if isinstance(decoded, dict):
            report = decoded
    if report is None:
        problems.append(f"{what} printed no JSON report: {_tail(stderr)}")
    status = report.get("status") if report else None
    if report is not None and status not in COMPLETED_STATUSES:
        problems.append(f"{what} has status {status!r}, not a completed run")
    if report is not None and "engine_deck_errors" in report:
        problems.append(f"{what} tolerated deck errors, so it is a partial run")
    provenance = (
        report.get("provenance") if report and isinstance(report.get("provenance"), dict) else {}
    )
    recorded_deck = provenance.get("deck") if isinstance(provenance.get("deck"), dict) else {}
    tree = recorded_deck.get("tree") if isinstance(recorded_deck.get("tree"), dict) else {}
    recorded_input = provenance.get("input") if isinstance(provenance.get("input"), dict) else {}
    if report is not None:
        problems += _provenance_problems(
            report, what, pinned, deck.content_hash, layout_hash
        )
        if deck_log is None:
            problems.append(f"{what} kept no deck log, so log-proved rules cannot be judged")
    rule_counts = _counts(report, what, problems) if report is not None else {}
    declared = _declared(report, what, problems) if report is not None else []
    return DeckRun(
        deck=name,
        file=deck.file,
        content_hash=recorded_deck.get("content_hash"),
        tree_hash=tree.get("content_hash"),
        switches=dict(deck.vars),
        exit_code=returncode,
        status=status,
        violation_count=report.get("violation_count") if report else 0,
        rule_counts=rule_counts,
        declared=frozenset(declared),
        executed=frozenset(_EXECUTED.findall(deck_log or "")),
        completed=not problems,
        problems=tuple(problems),
        input_hash=recorded_input.get("content_hash"),
        log_sha256=(
            "sha256:" + hashlib.sha256(deck_log.encode()).hexdigest()
            if deck_log is not None
            else None
        ),
    )


def run_deck(ctx: Context, name: str, layout: Path, top: str | None, layout_hash: str) -> DeckRun:
    """Run one pinned deck on ``layout`` and read its report."""
    deck = ctx.pin.decks[name]
    pinned = {
        "klt_commit": ctx.klt_pin.last_verified_commit,
        "klayout_version": ctx.pin.klayout_version,
    }
    with tempfile.TemporaryDirectory(prefix="native-drc-") as scratch:
        artifacts = Path(scratch)
        argv = drc_argv(
            ctx.klt,
            deck,
            deck_path(ctx.pdk_dir, deck),
            layout,
            top,
            ctx.pin,
            ctx.klayout_binary,
            artifacts,
        )
        code, stdout, stderr = _run_klt(argv)
        log = artifacts / DECK_LOG
        return judge_deck(
            name,
            deck,
            code,
            stdout,
            stderr,
            log.read_text(errors="replace") if log.is_file() else None,
            layout_hash,
            pinned,
        )


# --------------------------------------------------------- the verdicts


def rule_status(row: Row, runs: dict[str, DeckRun]) -> tuple[str, str]:
    """One rule of the table: ``clean``, ``violations`` or ``not checked``, and why."""
    if row.manual:
        return NOT_CHECKED, "a written manual step; no deck runs it"
    run = runs.get(row.deck) if row.deck else None
    if run is None or not run.completed:
        return NOT_CHECKED, f"deck {row.deck!r} did not complete"
    count = run.rule_counts.get(row.id, 0)
    if count:
        return VIOLATIONS, f"{count} finding(s) in {row.deck}"
    if row.id in run.declared:
        return CLEAN, f"{row.deck} opened the rule on this layout and found nothing"
    if row.proof == LOG:
        if row.id in run.executed:
            return CLEAN, f"{row.deck} log shows the rule executed and found nothing"
        return NOT_CHECKED, f"{row.deck} log does not show the rule executed"
    if row.proof == GEOMETRY:
        return NOT_CHECKED, (
            f"{row.deck} opens this rule only when the layout draws EdgeSeal.boundary; "
            "it did not"
        )
    return NOT_CHECKED, f"{row.deck} did not open the rule on this layout"


def overall(runs: dict[str, DeckRun], statuses: dict[str, tuple[str, str]]) -> str:
    """A layout is ``violations`` on any finding, ``clean`` only when every table rule
    is clean and every deck completed, and ``not checked`` otherwise."""
    if any(run.completed and run.rule_counts for run in runs.values()):
        return VIOLATIONS
    if runs and all(run.completed for run in runs.values()) and all(
        status == CLEAN for status, _ in statuses.values()
    ):
        return CLEAN
    return NOT_CHECKED


def summarize(statuses: dict[str, tuple[str, str]]) -> dict:
    """The table's verdicts: how many rules are clean, and every rule that is not."""
    violations = {
        rule: int(re.match(r"\d+", why).group(0))
        for rule, (status, why) in statuses.items()
        if status == VIOLATIONS
    }
    not_checked = sorted(rule for rule, (status, _) in statuses.items() if status == NOT_CHECKED)
    return {
        "clean": len(statuses) - len(violations) - len(not_checked),
        "violations": dict(sorted(violations.items())),
        "not_checked": not_checked,
    }


def toolchain_record(ctx: Context) -> dict:
    """SIGN.4 provenance: the klt commit, the KLayout version, the PDK release and commit."""
    version = ctx.klt_version
    curated = ctx.listing["curated_deck"]
    return {
        "klt": {
            "version": version.get("version"),
            "git_commit": version.get("git_commit"),
            "klayout_version_expected": version.get("klayout_version_expected"),
        },
        "klayout": {"version": ctx.pin.klayout_version, "binary_sha256": ctx.klayout_sha256},
        "pdk": dict(ctx.pdk_record),
        "curated_deck": {
            "name": curated["name"],
            "content_hash": curated["content_hash"],
            "enforced_rule_count": curated["enforced_rule_count"],
            "unmodeled_rule_count": len(curated["unmodeled_rules"]),
        },
    }


@dataclass(frozen=True)
class LayoutResult:
    """One layout under every deck: the runs, the rule statuses and the verdict."""

    layout: Path
    sha256: str
    top: str | None
    runs: dict[str, DeckRun]
    statuses: dict[str, tuple[str, str]]
    status: str

    def findings(self) -> dict[str, int]:
        found: dict[str, int] = {}
        for run in self.runs.values():
            for rule, count in run.rule_counts.items():
                found[rule] = found.get(rule, 0) + count
        return dict(sorted(found.items()))

    def record(self) -> dict:
        return {
            "file": self.layout.name,
            "sha256": self.sha256,
            "top": self.top,
            "status": self.status,
            "decks": {name: run.record() for name, run in self.runs.items()},
            "findings": self.findings(),
            "table": summarize(self.statuses),
        }


def check_layout(ctx: Context, layout: Path | str, top: str | None = None) -> LayoutResult:
    """Run every pinned deck on ``layout``; fail closed unless each run completes."""
    layout = Path(os.path.abspath(os.fspath(layout)))
    if not layout.is_file():
        raise NativeDrcError(f"layout not found: {layout}")
    layout_hash = sha256_file(layout)
    runs = {name: run_deck(ctx, name, layout, top, layout_hash) for name in ctx.pin.decks}
    incomplete = [run for run in runs.values() if not run.completed]
    if incomplete:
        problems = [problem for run in incomplete for problem in run.problems]
        raise NativeDrcError(
            "native DRC failed closed; no verdict:\n"
            + "".join(f"  - {problem}\n" for problem in problems).rstrip()
        )
    statuses = {row.id: rule_status(row, runs) for row in ctx.table.rows}
    return LayoutResult(layout, layout_hash, top, runs, statuses, overall(runs, statuses))


def record_document(ctx: Context, kind: str, body: dict) -> dict:
    return {
        "schema": RECORD_SCHEMA,
        "kind": kind,
        "generated_by": "layout/run_native_drc.py",
        "generated_utc": now_stamp(),
        "toolchain": toolchain_record(ctx),
        **body,
    }


def _print_result(result: LayoutResult) -> None:
    for name, run in result.runs.items():
        found = f"{run.violation_count} finding(s)" if run.violation_count else "no findings"
        print(
            f"{name}: {run.status} (exit {run.exit_code}; {found}; "
            f"{len(run.declared)} rule(s) opened)"
        )
    summary = summarize(result.statuses)
    print(
        f"table: {summary['clean']} clean, {len(summary['violations'])} violations, "
        f"{len(summary['not_checked'])} not checked"
    )
    for rule, count in summary["violations"].items():
        print(f"  violations: {rule} ({count})")
    for rule in summary["not_checked"]:
        print(f"  not checked: {rule}")
    print(f"native DRC: {result.status} ({result.layout} sha256:{result.sha256})")


# ------------------------------------------------------------- controls


def draw_fixture(ctx: Context, params: dict, target: Path) -> str:
    """Write a fixture with ``klt draw`` and return the sha256 of the stream."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
        json.dump({"dbu_um": 0.001, **params}, handle)
        params_path = Path(handle.name)
    try:
        argv = [
            *ctx.klt,
            "draw",
            "--params",
            str(params_path),
            "--cell-name",
            TOP_CELL,
            "-o",
            str(target),
            "--format",
            "json",
        ]
        code, stdout, stderr = _run_klt(argv)
    finally:
        params_path.unlink()
    if code is None or code != 0 or not target.is_file():
        raise NativeDrcError(f"`klt draw` did not write {target}: {_tail(stderr)}")
    return sha256_file(target)


def control_verdict(ctx: Context, control: dict, scratch: Path) -> dict:
    """Run a control's fault and clean fixtures and judge the target rule on each."""
    rule = control["rule"]
    row = next((row for row in ctx.table.rows if row.id == rule), None)
    if row is None or row.deck is None:
        raise NativeDrcError(
            f"control {control['name']!r} targets {rule!r}, which no run deck holds"
        )
    sides = {}
    for side in ("fault", "clean"):
        target = scratch / f"{control['name']}-{side}.gds"
        digest = draw_fixture(ctx, control[side], target)
        result = check_layout(ctx, target)
        sides[side] = {
            "sha256": digest,
            "target_status": result.statuses[rule][0],
            "target_count": result.runs[row.deck].rule_counts.get(rule, 0),
            **result.record(),
        }
    fault, clean = sides["fault"], sides["clean"]
    return {
        "name": control["name"],
        "family": control["family"],
        "rule": rule,
        "deck": row.deck,
        "planted_fault": control.get("planted_fault", ""),
        "fault": fault,
        "clean": clean,
        "verdict": (
            "pass"
            if fault["target_status"] == VIOLATIONS and clean["target_status"] == CLEAN
            else "fail"
        ),
    }


def run_controls(ctx: Context, controls: list[dict]) -> dict:
    """Run every control; the set passes only if each one passes and each family is held."""
    with tempfile.TemporaryDirectory(prefix="native-drc-controls-") as scratch:
        verdicts = [control_verdict(ctx, control, Path(scratch)) for control in controls]
    families = {verdict["family"] for verdict in verdicts if verdict["verdict"] == "pass"}
    passed = (
        all(verdict["verdict"] == "pass" for verdict in verdicts)
        and set(CONTROL_FAMILIES) <= families
    )
    return record_document(
        ctx, "controls", {"status": "pass" if passed else "fail", "controls": verdicts}
    )


def controls_markdown(document: dict) -> str:
    toolchain = document["toolchain"]
    lines = [
        "# Native-deck negative controls",
        "",
        f"Generated {document['generated_utc']} by `layout/run_native_drc.py controls`.",
        "",
        "Each control is a pair of small generated layouts: one with a planted fault, "
        "its twin without it. A control passes when the fault is `violations` for the "
        "target rule and the twin is `clean` for it: checked, nothing found. The other "
        "findings on each layout are the PDK's own verdict on that geometry and are "
        "recorded as they came out.",
        "",
        "| Control | Rule | Deck | Fault | Clean | Verdict |",
        "|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {control['name']} | `{control['rule']}` | {control['deck']} | "
        f"{control['fault']['target_count']} ({control['fault']['target_status']}) | "
        f"{control['clean']['target_count']} ({control['clean']['target_status']}) | "
        f"{control['verdict']} |"
        for control in document["controls"]
    ]
    lines += [
        "",
        "## Toolchain",
        "",
        f"- klt: `{toolchain['klt']['git_commit']}` ({toolchain['klt']['version']})",
        f"- KLayout: {toolchain['klayout']['version']} "
        f"(binary sha256 `{toolchain['klayout']['binary_sha256']}`)",
        f"- PDK: {toolchain['pdk']['name']} release {toolchain['pdk']['release']}, "
        f"commit `{toolchain['pdk']['commit']}`; {toolchain['pdk']['files_verified']} "
        f"files hash-verified; release marker {toolchain['pdk']['release_marker']}",
        f"- Curated deck `{toolchain['curated_deck']['name']}`: "
        f"{toolchain['curated_deck']['enforced_rule_count']} rules enforced, "
        f"{toolchain['curated_deck']['unmodeled_rule_count']} not modelled "
        f"({toolchain['curated_deck']['content_hash']})",
        "",
    ]
    return "\n".join(lines)


def _write_record(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


# ------------------------------------------------------------------ main


def cmd_listing(ctx: Context, out: Path | None) -> int:
    """Re-derive ``deck_listing.json`` from the live pinned decks."""
    live = deck_info(ctx.klt)
    snapshot = {
        "schema": LISTING_SCHEMA,
        "klt_git_commit": ctx.klt_pin.last_verified_commit,
        "klt_version": ctx.klt_version.get("version"),
        "klayout_version": ctx.pin.klayout_version,
        "curated_deck": {
            "name": live.get("deck"),
            "content_hash": live.get("content_hash"),
            "enforced_rule_count": live.get("enforced_rule_count"),
            "unmodeled_rules": live.get("unmodeled_rules"),
        },
        "decks": live_listings(ctx),
    }
    path = out or DATA_DIR / LISTING_NAME
    _write_record(path, json.dumps(snapshot, indent=2) + "\n")
    print(
        f"wrote {path}: {len(snapshot['decks'])} decks, "
        f"{len(snapshot['curated_deck']['unmodeled_rules'])} unmodelled rules"
    )
    return EXIT_CLEAN


def cmd_check(ctx: Context, layout: Path, top: str | None, out: Path | None) -> int:
    result = check_layout(ctx, layout, top)
    if out:
        document = record_document(ctx, "check", {"layout": result.record()})
        _write_record(out, json.dumps(document, indent=2) + "\n")
    _print_result(result)
    return EXIT_BY_STATUS[result.status]


def cmd_controls(ctx: Context, out: Path | None) -> int:
    path = out or DATA_DIR / RECORDS_DIRNAME / f"{now_stamp()}-controls.json"
    if path.suffix.lower() != ".json":
        raise NativeDrcError(f"the controls record must be a .json path, not {path}")
    document = run_controls(ctx, load_controls())
    _write_record(path, json.dumps(document, indent=2) + "\n")
    _write_record(path.with_suffix(".md"), controls_markdown(document))
    print(f"wrote {path} and {path.with_suffix('.md')}")
    for control in document["controls"]:
        print(
            f"{control['name']}: {control['verdict']} (rule {control['rule']}; fault "
            f"{control['fault']['target_count']}, clean {control['clean']['target_count']})"
        )
    print(f"controls: {document['status']}")
    return EXIT_CLEAN if document["status"] == "pass" else EXIT_FAIL


def main(argv: list[str] | None = None) -> int:
    """The command-line entry point; see the module docstring for the exit status."""
    parser = argparse.ArgumentParser(
        prog="run_native_drc.py",
        description=(
            "Run the IHP SG13G2 PDK's own DRC decks and report every rule klt's curated "
            "deck does not model as clean, violations or not checked."
        ),
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--klt",
        default="klt",
        help="command that runs the pinned klt, e.g. 'uvx --from <klt_install> klt' (default: klt)",
    )
    common.add_argument(
        "--pdk-dir",
        default=None,
        help=f"the PDK variant directory (default: ${ENV_PDK_DIR}, else ${ENV_PDK_ROOT}/${ENV_PDK_NAME})",
    )
    common.add_argument(
        "--klayout-binary",
        default=None,
        help=f"standalone KLayout application to run the decks (default: ${ENV_KLAYOUT}, else klayout on PATH)",
    )
    sub = parser.add_subparsers(dest="command", metavar="{check,controls,listing}", required=True)
    check = sub.add_parser("check", help="run every pinned deck on one layout", parents=[common])
    check.add_argument("--layout", type=Path, required=True, help="GDSII or OASIS stream to check")
    check.add_argument("--top", help="top cell to check, when the stream has more than one")
    check.add_argument("-o", "--output", type=Path, help="also write the record to this JSON file")
    controls = sub.add_parser(
        "controls", help="run the negative controls and record the verdicts", parents=[common]
    )
    controls.add_argument(
        "-o",
        "--output",
        type=Path,
        help="record to write (default: <utc stamp>-controls.json under the records directory)",
    )
    listing = sub.add_parser(
        "listing", help="re-derive the deck listing from the pinned decks", parents=[common]
    )
    listing.add_argument("-o", "--output", type=Path, help=f"listing to write (default: {LISTING_NAME})")
    args = parser.parse_args(argv)

    try:
        ctx = preflight(
            args.klt,
            pdk_dir=args.pdk_dir,
            klayout_binary=args.klayout_binary,
            verify=args.command != "listing",
        )
        print("pin check: OK")
        print(
            f"klt: {ctx.klt_version.get('version')} "
            f"({ctx.klt_pin.last_verified_commit[:12]}); KLayout: {ctx.pin.klayout_version}; "
            f"PDK: {ctx.pdk_record['name']} release {ctx.pdk_record['release']}, commit "
            f"{ctx.pdk_record['commit'][:12]}, {ctx.pdk_record['files_verified']} files verified"
        )
        if args.command == "listing":
            return cmd_listing(ctx, args.output)
        print(f"listing: OK (matches {ctx.listing_path.name})")
        if args.command == "check":
            return cmd_check(ctx, args.layout, args.top, args.output)
        return cmd_controls(ctx, args.output)
    except (NativeDrcError, toolchain_pin.PinError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main())
