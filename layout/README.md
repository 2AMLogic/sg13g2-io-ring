# layout

Physical verification (DRC/LVS) and its tooling. Where the artifacts land is
decided by the flow this repo adopts. What is fixed today is the toolchain
pin, the one check that enforces it, and the template every later runner
calls.

| File | What it is |
|---|---|
| [`toolchain.json`](toolchain.json) | The klt pin: an install URL at an exact commit, the commands this repo relies on, and an append-only history of how the pin was verified. |
| [`toolchain_pin.py`](toolchain_pin.py) | The one shared check that klt lists every pinned command. Every script here that runs klt goes through it, and CI runs it. |
| [`check_mini_ring.py`](check_mini_ring.py) | Template: rail continuity for one cell or for the 4-corner abutted mini-ring, through `klt drc` and `klt lvs` on deck `sg13g2`. |
| [`tests/`](tests/) | Hermetic tests for the three files above. They need no klt, no PDK and no layout. |

## The pin is a capability list

`klt --version` reports klayout-tools' own static version, which can lag
behind what commands an install actually has. So the pin that matters is
`klt_required_commands`: the `klt` commands this repo's layout work invokes.
It currently lists `drc` and `lvs`, because those are the two the template
runs. A command that is pinned is a command that is enforced -- nothing under
`layout/` runs klt before `toolchain_pin.py` has looked each pinned name up
in the subcommand list of `klt --help`.

The `_comment` array in `toolchain.json` is the pin's history and is
**append-only**. Record a new pin, or a re-verification, as a new paragraph
there, naming the issue and what was observed; never edit or delete an
earlier paragraph. A correction gets its own paragraph. The latest paragraph
records the verification of 2026-12-19 (klt `c3e630d2`, issue #6): the
install URL is unchanged, `drc` and `lvs` are both in its command list, and
`klayout_package_min` still matches klayout-tools' own `klayout>=0.30` floor.

## Checking the pin

```
python3 layout/toolchain_pin.py                        # a klt on PATH
python3 layout/toolchain_pin.py --pinned               # the pin's own klt_install, through uvx
python3 layout/toolchain_pin.py --klt "uvx --from <klt_install> klt"
python3 layout/toolchain_pin.py --help-file saved.txt  # output of `klt --help`, saved earlier
```

`--pinned` is what CI uses. It runs `uvx --from <klt_install> klt --help`,
which builds the pinned commit in a throwaway environment and installs
nothing on the host.

The check refuses, with exit 1:

- **an invalid pin file.** It must be a JSON object holding every entry
  (`klt_install`, `klt_required_commands`, `klt_last_verified_commit`,
  `klayout_package_min`) and no other key except `_`-prefixed commentary;
  `klt_install` must be a VCS URL at a full 40-hex-digit commit, never a
  branch, a tag or a short sha; `klt_last_verified_commit` must be that same
  commit; `klt_required_commands` a non-empty list of unique bare command
  names; `klayout_package_min` a `name>=version` floor; and no key may be
  declared twice.
- **an unusable help text.** The subcommand list is read structurally from
  the `positional arguments:` section argparse prints, taking each entry's
  name column only. A word inside another command's description -- `signoff`
  summarises "klt drc/lvs/extract/sim" -- is never taken for a command, and
  the help of a subcommand such as `klt drc --help` is refused because it
  lists none.
- **a missing command.** The message names each one and the two commands
  that fix it: `uv tool install <klt_install>`, and the `uvx --from` form
  that re-checks without installing.

A script runs the same check by importing it. This is the only supported
way; see the hygiene check below.

```python
import toolchain_pin

toolchain_pin.ensure_capabilities("klt")   # raises toolchain_pin.PinError
```

Exit status: 0 when the pin is valid and every pinned command is listed,
1 otherwise, 2 for a usage error.

## Rail continuity template

`check_mini_ring.py` is the entry point for the target specification's ring
row: clean `klt drc` / `klt lvs` on single cells and on an abutted 4-side
mini-ring, with `VDD`, `VSS`, `VDDIO` and `VSSIO` continuous. **It is a
template.** No cell layout exists yet, so it has never run on this repo's
geometry. Its tests exercise it against a fake klt, and one probe against
the real pinned build (an empty cell, 2026-12-19) confirmed only that klt
accepts the commands it builds.

```
python3 layout/check_mini_ring.py cell --layout CELL.gds --netlist CELL.spice
python3 layout/check_mini_ring.py ring --layout MINI_RING.gds --netlist MINI_RING.spice
```

Both targets take the same inputs and run the same two checks; `cell` is for
a single cell, `ring` for the assembly.

- `--layout` -- a GDSII or OASIS stream.
- `--netlist` -- the reference side of LVS: a schematic-equivalent SPICE
  netlist of the same design, in the plain-element form `klt lvs` reads by
  default. klt's contract (klt `c3e630d2`) refuses a simulation-form
  netlist there, with exit 1; how the reference is produced from the xschem
  schematic is part of the later cell design work.
- `--top` -- the cell name in the layout and the subcircuit name in the
  netlist, when the two files do not each have exactly one top. One name
  serves both sides.
- `--klt` -- the command that runs klt, default `klt`.

Paths are resolved to absolute before klt sees them, so the result does not
depend on klt's working directory.

Exit status: 0 when both checks pass, 1 when either fails or nothing could
run, 2 for a usage error. The pin check runs first; when it fails, klt is
not invoked at all.

### The two checks

After the pin check, both run against deck `sg13g2`, whatever the first one
returned, and the verdict is one line per check plus a summary:

```
pin check: OK
drc: PASS (status clean)
lvs: PASS (status match; rails VDD, VSS, VDDIO, VSSIO unfragmented)
ring: PASS (/path/MINI_RING.gds vs /path/MINI_RING.spice)
```

1. **DRC.** `klt drc --deck sg13g2 --format json [--top T] LAYOUT` passes
   only when the report's `status` is `clean`.
2. **LVS.** `klt lvs --deck sg13g2 --format json -` reads a request from
   stdin that names the layout (extracted inline) and the reference netlist
   by absolute path, and sets `options.supply_nets` to the four rails. It
   passes only when `status` is `match` **and** no `net.supply_fragmented`
   finding names a rail **and** the report shows all four rails were among
   the supply nets it checked.

The verdict is read from each report's `status`, never from the exit code
alone. klt's exit codes are an additive contract that carries only the
signal verdict (as of klt `c3e630d2`):

| klt exit | `klt drc` | `klt lvs` |
|---|---|---|
| 0 | `clean`, or `clean_partial` | `match` |
| 1 | failed to run; no report | failed to run; no report |
| 2 | usage error | usage error |
| 3 | `violations` | `mismatch` |
| 4 | `coverage_unknown` or `not_checked` | `inconclusive` |

`clean_partial` exits 0 but means a rule the deck asked for did not run, so
it is not a pass here. A report that is missing, not JSON, or without a
`status` fails. A failed run writes a JSON error envelope to stderr and
nothing to stdout; its `error.message` is quoted in the `FAIL` line.

### The four rails

`VDD` and `VSS` are the 1.2 V core rails; `VDDIO` and `VSSIO` are the 3.3 V
I/O rails. For the ring target, **continuous** means, for each of the four:

1. every conductor labelled with the rail's name is one net -- klt reports
   no `net.supply_fragmented` finding for it. Two or more disconnected
   layout nets carrying one supply name produce that finding, with the
   fragment count;
2. that net is the one the reference declares -- LVS matches, so a rail
   shorted onto another net, or onto another rail, is a `mismatch`;
3. the geometry is DRC clean.

Extraction is inline and flat, so a rail labelled in several abutting cells
is one net only if the conductors really connect across the seams. That is
why the assembly, not the isolated cells, is the abutment evidence: a cell
can pass on its own and still break the ring.

What this does **not** prove, in klt's own words for the finding: it does
not prove the absence of unlabelled supply islands, and it does not verify
current capacity. Nor can LVS see a rail that is missing from *both* sides,
so the reference netlist must declare all four rails as ports of its top
subcircuit. A rail absent from the reference is untested, not continuous.

### Supplying the abutted fixture

No fixture exists yet. When the cells are designed, the `ring` target takes
two files and nothing in the template changes:

- **the assembly stream** -- one top cell holding the four corner cells,
  the GPIO cell and the supply cells abutted edge to edge, with the rail
  bus drawn across every seam and each rail labelled with its name;
- **its reference netlist** -- the same instances wired together, with
  `VDD`, `VSS`, `VDDIO` and `VSSIO` as ports of the top-level subcircuit.

Both paths are arguments, so where the fixture is committed follows the flow
this repo adopts. Without a klt on `PATH`, pass the pinned build itself:
`<klt_install>` below is the `klt_install` entry of `toolchain.json`.

```
python3 layout/check_mini_ring.py ring \
    --layout layout/mini_ring/mini_ring.gds \
    --netlist layout/mini_ring/mini_ring.spice \
    --top MINI_RING \
    --klt "uvx --from <klt_install> klt"
```

Until the cells exist this only shows the intended shape; the two files are
not there.

## Tests

From the repository root:

```
python3 -m unittest discover -s layout/tests
```

- `test_toolchain_pin.py` -- the pin validation's pass and fail paths, the
  help parser against both layouts argparse prints, and the command line's
  exit codes. `klt --help` is a fixed string; no klt is run.
- `test_check_mini_ring.py` -- the commands built for each target, the LVS
  request, and every failure path, against a fake klt script that records
  its invocations and replays canned reports. One test runs the whole
  command line end to end, pin check included.
- `test_reuse_check.py` -- the hygiene check below, over throwaway trees and
  over this repository.

## Hygiene check: `reuse-check.py`

A second copy of the pin check is how scripts drift apart on what they
verify, so the repository-root script [`reuse-check.py`](../reuse-check.py)
fails CI when one appears:

```
python3 reuse-check.py            # exit 0, or 1 with one line per violation
```

Over the Python files under `layout/`, with `layout/tests/` exempt, it
enforces three rules:

1. `layout/toolchain_pin.py` exists and defines `ensure_capabilities`, the
   entry point runners call.
2. Only that file names the pin: no other script holds the pin file's name
   or one of its entry names in a string. The entry names are read from
   `toolchain.json` itself, so the check carries no second list of them.
3. Every script that names the `klt` command imports `toolchain_pin` *and
   calls `ensure_capabilities`*. An import that is never used is not a
   check, and neither is a call to any other member of the module.

A script under `layout/` that never names klt needs no import. Docstrings
are prose and are not counted.

## CI

[`.github/workflows/ci.yml`](../.github/workflows/ci.yml) runs on every pull
request, merge-queue trial merge and push to `main`:

- the layout tests above;
- `reuse-check.py`;
- the simulation tests under `sim/tests/`. If that directory is absent
  the step says so and passes, so the layout and simulation tracks never
  block each other;
- `python3 layout/toolchain_pin.py --pinned`, the pin validated against the
  command list of the very build it installs.

Each is its own step, so any failure fails the workflow. The tests need
neither a PDK nor a klt installation; only the last step fetches klt, into a
throwaway `uvx` environment.
