"""Generic PDK discovery.

GENERIC CORE. No PDK path is ever hardcoded into a netlist or a testbench;
everything resolves through this module so the harness runs unchanged on a
developer box, a CI runner, or a fresh agent container. Unlike a
single-PDK harness, this module does not know the PDK's name, model file
names, or variant scheme in advance — those live in ``sim/pdk.json``, a
config file the block author writes once when bootstrapping (see
"EXTENSION POINT" below).

Resolution order (first hit wins):

1. ``<PDK_NAME_UPPER>_PDK_PATH`` -- absolute path to the *variant* directory
   itself, e.g. ``GF180_PDK_PATH=~/.volare/gf180mcuD`` when
   ``sim/pdk.json``'s ``"name"`` is ``"gf180"``.
2. ``PDK_ROOT`` (+ ``PDK``, default from config) -- the conventional
   open_pdks / volare / ciel / OpenLane environment.
3. ``sim/pdk.local.json`` -- machine-local override, git-ignored.
4. ``sim/pdk.json`` -- committed defaults: name, variant, search roots, and
   the relative paths to the files that make a variant directory "valid".
5. Built-in search roots -- volare store, ciel store, common install
   prefixes.

EXTENSION POINT -- ``sim/pdk.json`` (block-authored, not part of this core):

    {
      "name": "gf180",                          // required; drives the
                                                  // <NAME>_PDK_PATH env var
      "default_variant": "gf180mcuD",            // required
      "model_lib": "libs.tech/ngspice/sm141064.ngspice",   // required,
                                                  // relative to the variant
                                                  // dir -- the file
                                                  // corners.py's ``.lib``
                                                  // sections are read from
      "model_libs": {                            // optional -- a device
        "mos": ".../cornerMOS.lib",              // family (an entry in
        "res": ".../cornerRES.lib"               // corners.FAMILIES) -> the
      },                                         // model file its sections
                                                  // are read from instead,
                                                  // relative to the variant
                                                  // dir. A family not listed
                                                  // reads from ``model_lib``.
      "osdi": [                                  // optional -- OSDI model
        "libs.tech/ngspice/osdi/psp103.osdi"     // files, relative to the
      ],                                         // variant dir, that every
                                                  // composed deck loads
                                                  // (``pre_osdi``) ahead of
                                                  // the models
      "design_include": "libs.tech/ngspice/design.ngspice", // optional --
                                                  // global switches/params
                                                  // included ahead of the
                                                  // model library, if the
                                                  // PDK ships one
      "search_roots": ["/extra/pdk/store"]       // optional, prepended to
                                                  // the built-in roots
    }

Every file the config names must exist in the located install: a variant
directory that lacks one is not a usable install, and :func:`find_pdk`
raises :class:`PdkNotFound` naming it rather than composing a deck that
ngspice fails on later.

A block with PDK-specific derived properties -- gf180-sar-adc's
``Pdk.mim_stack`` / ``Pdk.mim_subckt()``, which map a variant to the metal
pair its MIM capacitor model sits between -- adds them by subclassing
:class:`Pdk` or wrapping :func:`find_pdk`'s result, not by editing this
module. That is exactly the kind of block-specific derived data this core
has no way to know in advance.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent
SIM_DIR = HARNESS_DIR.parent
REPO_ROOT = SIM_DIR.parent

CONFIG_FILENAME = "pdk.json"
LOCAL_CONFIG_FILENAME = "pdk.local.json"

# Search roots used when nothing else pins the PDK down. Each is a directory
# expected to *contain* variant directories.
BUILTIN_SEARCH_ROOTS: tuple[str, ...] = (
    "~/.volare",
    "~/.ciel",
    "/usr/share/pdk",
    "/usr/local/share/pdk",
    "~/share/pdk",
    "/opt/pdk",
)

INSTALL_HINT = """\
PDK not found (or sim/pdk.json is not configured yet).

sim/pdk.json must name the PDK and the model file this harness resolves
paths against, e.g.:

    {
      "name": "<pdk-name>",
      "default_variant": "<variant>",
      "model_lib": "path/relative/to/the/variant/dir/models.ngspice"
    }

Once configured, point the harness at an install with one of:

    export <NAME>_PDK_PATH=/path/to/<variant>       # exact variant dir
    # or the conventional pair:
    export PDK_ROOT=/path/to/pdk-root
    export PDK=<variant>

...or commit-free machine-local config in sim/pdk.local.json (same shape as
sim/pdk.json; local wins on every key).
"""


class PdkConfigError(RuntimeError):
    """``sim/pdk.json`` is missing a key this module cannot proceed without."""


class PdkNotFound(RuntimeError):
    """Raised when no usable PDK install can be located."""


#: Files an install may record its revision in, in the order
#: :attr:`Pdk.version` reads them: the first that exists and holds a
#: nonblank line names the revision (its first nonblank line). ``SOURCES``
#: is the marker this core has always read, wherever an install writes its
#: revision there (an ``open_pdks`` hash for one kind of install);
#: ``.fetched-version`` is what an IHP-Open-PDK release archive carries (the
#: release tag, e.g. ``0.3.0``).
VERSION_MARKERS: tuple[str, ...] = ("SOURCES", ".fetched-version")


@dataclass(frozen=True)
class Pdk:
    """A located PDK install."""

    name: str            # e.g. "gf180" -- from sim/pdk.json's "name"
    path: Path            # the resolved variant directory
    variant: str          # e.g. "gf180mcuD"
    source: str           # how it was found (for provenance)
    model_lib_rel: str    # relative path to the model .lib file, from config
    design_include_rel: str | None = None
    #: ``model_libs`` from the config: device family (an entry in
    #: ``corners.FAMILIES``) -> model file relative to the variant dir. A
    #: family not listed reads its sections from ``model_lib``.
    model_libs_rel: dict[str, str] = field(default_factory=dict)
    #: ``osdi`` from the config: OSDI model files relative to the variant
    #: dir, in load order.
    osdi_rel: tuple[str, ...] = ()

    @property
    def model_lib(self) -> Path:
        """Model ``.lib`` file. ``corners.py`` sections are read from here."""
        return self.path / self.model_lib_rel

    def model_lib_for(self, family: str | None) -> Path:
        """The ``.lib`` file ``family``'s corner sections are read from.

        ``None`` (or a family the config's ``model_libs`` does not name)
        means :attr:`model_lib`.
        """
        return self.path / self.model_libs_rel.get(family or "", self.model_lib_rel)

    @property
    def osdi_files(self) -> tuple[Path, ...]:
        """OSDI model files every composed deck loads, in order."""
        return tuple(self.path / rel for rel in self.osdi_rel)

    @property
    def design_include(self) -> Path | None:
        """Global switches/params include, if the PDK config names one."""
        return (self.path / self.design_include_rel) if self.design_include_rel else None

    def _version(self) -> tuple[str, str | None]:
        """``(revision, marker file)`` the install records, if any."""
        for marker in VERSION_MARKERS:
            file = self.path / marker
            if not file.is_file():
                continue
            try:
                text = file.read_text()
            except (OSError, UnicodeDecodeError):
                continue
            for line in text.splitlines():
                if line.strip():
                    return line.strip(), marker
        return "unknown", None

    @property
    def version(self) -> str:
        """The revision the install records, or ``"unknown"``.

        Read from the first of :data:`VERSION_MARKERS` the install carries
        (``SOURCES``, then ``.fetched-version``): its first nonblank line,
        verbatim. ``"unknown"`` is what :mod:`toolchain` reports as drift
        when a ``pdk_version`` pin exists.
        """
        return self._version()[0]

    @property
    def version_source(self) -> str | None:
        """The marker file :attr:`version` was read from, or ``None``."""
        return self._version()[1]

    def missing_files(self) -> list[str]:
        """Config-named files (relative to the variant dir) the install lacks."""
        named = [self.model_lib_rel, *self.model_libs_rel.values(), *self.osdi_rel]
        if self.design_include_rel:
            named.append(self.design_include_rel)
        return [rel for rel in dict.fromkeys(named) if not (self.path / rel).is_file()]

    def provenance(self) -> dict:
        return {
            "name": self.name,
            "path": str(self.path),
            "variant": self.variant,
            "version": self.version,
            "version_source": self.version_source,
            "discovered_via": self.source,
            "osdi": list(self.osdi_rel),
        }


def _expand(path: str) -> Path:
    """Expand ``~``/``$VAR``, then anchor to an absolute, lexically normalized path.

    The result is relative to the cwd at discovery time, never the cwd of a
    later simulator subprocess (which runs in its own workdir). Uses
    ``os.path.abspath`` semantics: ``..``/``.`` are collapsed textually and
    symlinks are NOT resolved, so a symlinked install keeps its spelling.
    """
    return Path(os.path.abspath(os.path.expandvars(os.path.expanduser(path))))


def _load_config(sim_dir: Path) -> dict:
    """Merge ``sim/pdk.json`` with ``sim/pdk.local.json`` (local wins)."""
    config: dict = {}
    for name in (CONFIG_FILENAME, LOCAL_CONFIG_FILENAME):
        candidate = sim_dir / name
        if candidate.is_file():
            try:
                config.update(json.loads(candidate.read_text()))
            except json.JSONDecodeError as exc:  # pragma: no cover - config typo
                raise PdkConfigError(f"{candidate} is not valid JSON: {exc}") from exc
    return config


def _require_config(config: dict, key: str, path_hint: Path) -> str:
    value = config.get(key)
    if not value:
        raise PdkConfigError(
            f"{path_hint / CONFIG_FILENAME}: missing required key {key!r}.\n\n" + INSTALL_HINT
        )
    return value


def _is_valid_variant_dir(path: Path, model_lib_rel: str) -> bool:
    return (path / model_lib_rel).is_file()


def _config_model_libs(config: dict, sim_dir: Path) -> dict[str, str]:
    """``model_libs`` from the config: device family -> model file.

    Absent or ``{}`` means every family reads from ``model_lib``. Present
    means a JSON object mapping nonblank family names to nonblank paths
    relative to the variant dir.
    """
    value = config.get("model_libs")
    if value is None:
        return {}
    where = f"{sim_dir / CONFIG_FILENAME}: 'model_libs'"
    if not isinstance(value, dict):
        raise PdkConfigError(
            f"{where} must be a JSON object mapping a device family to a model file "
            f"path relative to the variant dir, got {type(value).__name__}"
        )
    out: dict[str, str] = {}
    for family, rel in value.items():
        if (
            not isinstance(family, str) or not family.strip()
            or not isinstance(rel, str) or not rel.strip()
        ):
            raise PdkConfigError(
                f"{where}: entry {family!r}: {rel!r} must map a nonblank family name "
                "to a nonblank model file path relative to the variant dir"
            )
        out[family] = rel
    return out


def _config_osdi(config: dict, sim_dir: Path) -> tuple[str, ...]:
    """``osdi`` from the config: OSDI model files relative to the variant dir.

    Absent or ``[]`` means no OSDI file is loaded. Present means a JSON
    array of nonblank paths, kept verbatim; duplicates load once.
    """
    value = config.get("osdi")
    if value is None:
        return ()
    where = f"{sim_dir / CONFIG_FILENAME}: 'osdi'"
    if not isinstance(value, list) or not all(
        isinstance(rel, str) and rel.strip() for rel in value
    ):
        raise PdkConfigError(
            f"{where} must be a JSON array of OSDI file paths relative to the "
            f"variant dir, got {value!r}"
        )
    return tuple(dict.fromkeys(value))


def _usable(pdk: Pdk) -> Pdk:
    """``pdk`` if the install holds every file the config names, else raise.

    A variant directory that was located by its ``model_lib`` but lacks a
    file named by ``model_libs``, ``osdi`` or ``design_include`` is not an
    install a composed deck can run against, so it is refused here, before
    any simulator starts, naming each missing file.
    """
    missing = pdk.missing_files()
    if missing:
        raise PdkNotFound(
            f"{pdk.path} is missing file(s) that sim/{CONFIG_FILENAME} names:\n  "
            + "\n  ".join(missing)
            + f"\n\nIt is not a usable {pdk.name} install. Re-install the release, or "
            "point the harness at a complete one (see below).\n\n" + INSTALL_HINT
        )
    return pdk


def find_pdk(sim_dir: Path | None = None) -> Pdk:
    """Locate a PDK install, or raise :class:`PdkNotFound` / :class:`PdkConfigError`."""
    sim_dir = sim_dir or SIM_DIR
    config = _load_config(sim_dir)

    name = _require_config(config, "name", sim_dir)
    model_lib_rel = _require_config(config, "model_lib", sim_dir)
    design_include_rel = config.get("design_include")
    model_libs_rel = _config_model_libs(config, sim_dir)
    osdi_rel = _config_osdi(config, sim_dir)
    variant = os.environ.get("PDK") or config.get("variant") or config.get("default_variant")
    if not variant:
        raise PdkConfigError(
            f"{sim_dir / CONFIG_FILENAME}: missing 'default_variant' (or set $PDK)."
        )

    def found(path: Path, variant_name: str, source: str) -> Pdk:
        return _usable(Pdk(
            name=name, path=path, variant=variant_name, source=source,
            model_lib_rel=model_lib_rel, design_include_rel=design_include_rel,
            model_libs_rel=model_libs_rel, osdi_rel=osdi_rel,
        ))

    env_var = f"{name.upper()}_PDK_PATH"
    direct = os.environ.get(env_var)
    if direct:
        path = _expand(direct)
        if not _is_valid_variant_dir(path, model_lib_rel):
            raise PdkNotFound(
                f"${env_var}={direct} does not look like a {name} variant directory "
                f"(expected {path / model_lib_rel}).\n\n" + INSTALL_HINT
            )
        return found(path, path.name, env_var)

    tried: list[str] = []

    pdk_root = os.environ.get("PDK_ROOT")
    if pdk_root:
        path = _expand(pdk_root) / variant
        tried.append(str(path))
        if _is_valid_variant_dir(path, model_lib_rel):
            return found(path, variant, "PDK_ROOT")

    roots = list(config.get("search_roots") or ()) + list(BUILTIN_SEARCH_ROOTS)
    for root in roots:
        path = _expand(root) / variant
        tried.append(str(path))
        if _is_valid_variant_dir(path, model_lib_rel):
            return found(path, variant, f"search_root:{root}")

    raise PdkNotFound(
        "Looked for %s variant %r in:\n  %s\n\n%s"
        % (name, variant, "\n  ".join(tried), INSTALL_HINT)
    )

