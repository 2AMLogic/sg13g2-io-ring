# layout

Physical verification (DRC/LVS) and its tooling. Where the artifacts land is
decided by the flow this repo adopts. What is fixed today is the toolchain
pin, the one check that enforces it, the template every later runner calls,
the runner for the PDK's own DRC decks, and the first cells: the four supply
pads, the four fillers, the corner, the two analog pads and the `VDDIO` rail
clamp.

| File | What it is |
|---|---|
| [`toolchain.json`](toolchain.json) | The klt pin: an install URL at an exact commit, the commands this repo relies on, and an append-only history of how the pin was verified. |
| [`toolchain_pin.py`](toolchain_pin.py) | The one shared check that klt lists every pinned command. Every script here that runs klt goes through it, and CI runs it. |
| [`check_mini_ring.py`](check_mini_ring.py) | Template: rail continuity for one cell or for the 4-corner abutted mini-ring, through `klt drc` and `klt lvs` on deck `sg13g2`. |
| [`run_native_drc.py`](run_native_drc.py) | The PDK's own DRC decks, run on a layout, reporting each of the 230 rules the curated deck does not model as clean, violations or not checked. |
| [`native_drc/`](native_drc/) | What that runner is pinned to and what it recorded: the PDK, KLayout and deck pin, the rule table, the deck listing, the negative controls and their records. |
| [`rails.py`](rails.py) | The one definition of the four rails (CELL.7 to CELL.9), for every cell generator to draw. |
| [`supply_pads.py`](supply_pads.py) | Generator for the four supply pad cells. **Exploratory.** |
| [`check_supply_pads.py`](check_supply_pads.py) | Geometry, EM arithmetic, rail identity and cell-to-cell comparison for those cells. |
| [`supply_pads/`](supply_pads/) | The four GDSII streams and their append-only records. **Exploratory.** |
| [`ring_cells.py`](ring_cells.py) | Generator for the four fillers, the corner and their abutment fixtures. **Exploratory.** |
| [`gds_compose.py`](gds_compose.py) | Places generated cells with right-angle rotations (never mirrored), and reads polygon vertices back. |
| [`check_ring_cells.py`](check_ring_cells.py) | Geometry, conductor count, rail identity, DRC/LVS and the negative control for those cells. |
| [`ring_cells/`](ring_cells/) | Their streams, LVS references and append-only records. **Exploratory.** |
| [`passive_ring.py`](passive_ring.py) | Assembler for the closed ring of corner, supply pad and filler cells, and its two controls. **Exploratory.** |
| [`check_passive_ring.py`](check_passive_ring.py) | Rail continuity, isolation and pad identity on that ring, and the controls. |
| [`rail_resistance.py`](rail_resistance.py) | VDDIO rail resistance and clamp spacing estimated from the passive ring GDS. |
| [`passive_ring/`](passive_ring/) | The streams, references, diagnostics and append-only records. **Exploratory.** |
| [`analog_pads.py`](analog_pads.py) | Generator for the two analog pad cells and their LVS references. **Exploratory.** |
| [`check_analog_pads.py`](check_analog_pads.py) | Geometry, isolation, sized LVS, LU.3, current path and abutment for those cells. |
| [`analog_pad_cap.py`](analog_pad_cap.py) | Extracted `PAD` capacitance of those cells (TB.7). |
| [`analog_pads/`](analog_pads/) | Their streams, references, fixtures and append-only records. **Exploratory.** |
| [`clamp.py`](clamp.py) | Generator for `io_clamp_vddio`, its LVS reference and its abutment fixture. **Exploratory.** |
| [`check_clamp.py`](check_clamp.py) | Geometry, guard rings and LU.3, isolation, sized LVS, planted faults and abutment for that cell. |
| [`clamp/`](clamp/) | Its streams, references, fixture and append-only records. **Exploratory.** |
| [`check_record_freshness.py`](check_record_freshness.py) | Do the newest records still pin the sources in this tree? Run by the tests and before every merge ([below](#record-freshness-gate)). |
| [`tests/`](tests/) | Hermetic tests for everything above. They need no klt, no KLayout, no PDK and no layout. |

## The pin is a capability list

`klt --version` reports klayout-tools' own static version, which can lag
behind what commands an install actually has. So the pin that matters is
`klt_required_commands`: the `klt` commands this repo's layout work invokes.
It currently lists `drc`, `lvs`, `deck`, `version`, `draw`, `sim`, `extract`,
`inspect`, `diff` and `components`: the first two are the template's, the next
three the native-deck runner's, `sim` the simulation benches', the next three
the supply pad checker's and `components` the filler and corner checker's. A command that is
pinned is a command that is enforced -- nothing under `layout/` runs klt
before `toolchain_pin.py` has looked each pinned name up in the subcommand
list of `klt --help`.

The `_comment` array in `toolchain.json` is the pin's history and is
**append-only**. Record a new pin, or a re-verification, as a new paragraph
there, naming the issue and what was observed; never edit or delete an
earlier paragraph. A correction gets its own paragraph. The latest paragraph
records the pin bump of 2026-12-24 (klt `14ac9485`, issue #31): why the pin
moved from `c3e630d2`, which commands were added, and that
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
template** for the ring: no mini-ring exists. Its results on the
[filler and corner cells](#filler-and-corner-cells-exploratory) are the only
record of it running on this repo's geometry. On a device-free cell its LVS `match` does not show rail identity or isolation
(2AMLogic/klayout-tools#11759). Its tests exercise it against a fake klt, and one probe against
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
  default. klt's contract (klt `14ac9485`) refuses a simulation-form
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
signal verdict (as of klt `14ac9485`):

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

No mini-ring fixture exists yet. When the cells are designed, the `ring` target takes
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

Until the pad cells exist this only shows the intended shape; the two files are
not there.

## Native DRC: the PDK's own decks

klt's curated deck `sg13g2` enforces 68 rules. At the pin it also lists the
230 it does not model: the latch-up (`LU.*`), pad (`Pad.*`), passivation
(`Pas.*`), seal-ring (`Seal.*`), metal-slit (`Slt.*`), antenna (`Ant.*`) and
density rules SIGN.1 and SIGN.3 in `spec/io-ring.md` sign a cell off on. A
`clean` from `check_mini_ring.py` says nothing about them. IHP ships KLayout
decks for them, and `run_native_drc.py` runs those decks and reports each of
the 230 rules on a layout as one of:

- **clean** -- a deck opened the rule's category on this layout and found
  nothing; or, for a rule the deck opens only when it fires, the deck's own
  log shows the rule executed and found nothing;
- **violations** -- a deck found something, with the count;
- **not checked** -- anything else. No run deck checked the rule here: the
  deck that holds it did not open it on this layout (it reads a geometry the
  layout does not draw), or no deck holds it.

A layout is `clean` only when every one of the 230 is clean. `not checked` is
never promoted to `clean`, and a finding anywhere, in or out of the table,
makes the layout `violations`.

| File under `native_drc/` | What it is |
|---|---|
| [`pin.json`](native_drc/pin.json) | The PDK (release, commit, and the sha256 of the 44 files the decks read), the exact KLayout application version, the four deck files with their `-rd` globals, and the named switch groups. Append-only history in `_comment`. |
| [`rule_table.json`](native_drc/rule_table.json) | The table: one row per unmodelled rule with its spec row (SIGN.3 or SIGN.1), the deck that holds it, the switch that enables it, and what proves a pass. |
| [`deck_listing.json`](native_drc/deck_listing.json) | What the pinned build declares: `klt deck info` for the curated deck, and each native deck's rule categories on an empty layout. The runner refuses to run if the live decks declare anything else. |
| [`controls.json`](native_drc/controls.json) | The negative controls: four small layouts with one planted fault each, and their twins without it. |
| [`records/`](native_drc/records/) | What the controls run recorded. Append-only evidence. |

### Running it

```
python3 layout/run_native_drc.py check --layout CELL.gds [--top T] [-o RECORD.json]
python3 layout/run_native_drc.py controls
python3 layout/run_native_drc.py listing
```

All three take `--klt`, `--pdk-dir` and `--klayout-binary`; `<klt_install>`
below is the `klt_install` entry of `toolchain.json`.

- `--klt` -- the command that runs klt, default `klt`. Without the pinned
  build on `PATH`, pass it: `--klt "uvx --from <klt_install> klt"`.
- `--pdk-dir` -- the PDK variant directory `ihp-sg13g2`. Default: the
  `SG13G2_PDK_PATH` directory, else `$PDK_ROOT/$PDK` (`PDK` defaults to
  `ihp-sg13g2`), the same conventions `sim/` uses.
- `--klayout-binary` -- the standalone KLayout application. Default:
  `$KLT_KLAYOUT_BINARY`, else `klayout` on `PATH`.

`check` runs every pinned deck on one layout and prints, per deck, klt's own
status and finding count, then the table's verdicts and one line per rule
that is not clean. `controls` runs the negative controls and writes a record
pair (`.json` and `.md`) under `native_drc/records/`, or where `-o` says.
`listing` re-derives `deck_listing.json` from the live decks; run it after a
pin change, then review the table against it.

Exit status: 0 every table rule clean (for `controls`: every control passed),
1 the run failed closed or a control failed, 2 usage error, 3 violations,
4 some table rule not checked.

On a shared host the preflight takes about a minute (it runs each deck once
against an empty layout) and each deck about ten seconds on a tiny layout.

### What it proves before it runs anything

The runner fails closed, with exit 1 and no verdict, unless every one of
these holds:

1. **klt.** The shared capability check passes, and `klt version` reports
   the commit `toolchain.json` pins.
2. **KLayout.** The standalone application prints exactly the version
   `native_drc/pin.json` pins, `0.30.12`. Another version, older or newer, is
   refused: a deck's markers are a function of the engine build, not only of
   the deck and the input. The pip `klayout` module is a different install
   and does not count.
3. **The PDK.** The variant directory (or its parent) records the pinned
   release in `.fetched-version`, when it records one, and all 44 files hash
   to the pinned values: the four entry decks, the 38 rule files the main deck
   splices in, and the two JSON files the rule values come from. A missing
   file, a different hash, or an extra `.drc` under the DRC directory refuses
   the run. This is what `--expect-deck-hash` cannot do: that flag pins the
   entry script, and the latch-up rules live in an included file.
4. **The listing.** `klt deck info` lists exactly the 230 unmodelled rules in
   `deck_listing.json`, and each deck, under the pinned globals, declares
   exactly the rule categories recorded there.

Each deck run is then held to its own report: klt's exit status, the deck's
content hash, the input's hash, the KLayout version and the klt commit must
all be the pinned ones, the report must be a completed run with no tolerated
deck error, and the deck log must be kept. The record names all of it
(SIGN.4): the GDS hash, the native deck hash and the hash of the deck's
include tree, the deck switches, the KLayout version and binary hash, the klt
commit, and the PDK release and commit.

### The four decks

| Deck | Holds, of the 230 | Run with |
|---|---|---|
| `ihp-sg13g2.drc` (main) | 47 (FEOL, BEOL and seal-ring rules, `Pas.*` among them), plus `Seal.l`, which it opens only on a layout that draws a seal ring | every table on, `precheck_drc=false`, recommended rules on |
| `rule_decks/sg13g2_maximal.drc` | 135: the `LU.*` and `Pad.*` rules SIGN.3 names, `Slt.*`, `TGO.*`, via and metal endcaps | `latchUpRules=true`, `fillerRules=true`, recommended rules on |
| `rule_decks/antenna.drc` | 31: every `Ant.*` rule | no switch |
| `rule_decks/density.drc` | 7 `Slt.i_*` rules, and 9 density rules it opens only when they fire | `precheck_drc=false` |

The globals mirror what the PDK's own `run_drc.py` passes by default, with
threads capped at 2. The antenna deck is run although `run_drc.py` leaves it
off by default: SIGN.1 names antenna as a family to check or report.

`--pdk ihp-sg13g2` on its own resolves the main deck only, which is why the
runner names each file with `--deck-file`: the main deck's pad table holds
`Pad.m`, `Pad.fR` and `Pad.i`, not the `Pad.*` rules of SIGN.3.

### How a pass is proved

KLayout opens a report category the moment a rule calls `output`, whether or
not the layer holds shapes, so a category the deck opened on the layout with
no finding is proof the rule ran. That is the `declared` proof, and 220 rows
of the table carry it. Two groups need more:

- **`log`** (9 density rows: `AFil.g` to `AFil.g3`, `GFil.g`, `TM1.c`,
  `TM1.d`, `TM2.c`, `TM2.d`). The density deck opens these only when they
  fire, so a zero-finding report cannot tell "checked, nothing found" from
  "never ran". The deck prints `Executing rule <id>` before each one, and the
  runner reads that line from the kept deck log. The deck bytes are pinned,
  so the line is part of the pin.
- **`geometry`** (`Seal.l`). The main deck opens it only when the layout
  draws `EdgeSeal.boundary` (39/4). A cell without a seal ring reports it
  `not checked`, which is the truth: the rule was not run on that cell.

The global density minima are chip-level rules and fire on any small layout:
every control fixture below is flagged `AFil.g`, `GFil.g`, `TM1.c` and
`TM2.c` for having too little Activ, GatPoly and TopMetal1 or 2. A cell is
not a chip; what a cell-level signoff does with them is a later decision.

### Obtaining the pinned PDK and KLayout

The pin is IHP-Open-PDK release v0.3.0, commit
`5cccb161f7492697cfa52eb14dc03beb00bdca9e`, the commit `sim/pdk.json` names.
A sparse checkout of it takes a few seconds:

```
git clone --filter=blob:none --sparse https://github.com/IHP-GmbH/IHP-Open-PDK.git
cd IHP-Open-PDK
git sparse-checkout set ihp-sg13g2/libs.tech/klayout
git checkout 5cccb161f7492697cfa52eb14dc03beb00bdca9e
```

Then `--pdk-dir /path/to/IHP-Open-PDK/ihp-sg13g2`. A checkout records no
release marker; the runner accepts it because every file hashes to the pin.
An install by volare or ciel of the same release works the same way (the
committed record was taken on one) and also records its release. Any tree
that differs is refused by name of the file, whatever its version string.

KLayout 0.30.12 is the standalone application, not the pip module: for
example the Ubuntu package `klayout` (`0.30.12-1`), whose binary (sha256
`1e67b171e258…`, recorded in the committed record) produced it. klt does not
fetch it. The klt pin was tested
by its authors against KLayout 0.30.14 and prints a warning on every run
under 0.30.12; the verdict is unaffected, and `provenance.klayout_version`
is asserted, so the warning is expected and recorded, not silenced.

### Negative controls

`controls` writes each fixture of `controls.json` with `klt draw` (a
deterministic function of the description and the pinned klt, so a stream's
sha256 can be regenerated), runs every deck on the fault and on its twin, and
passes a control only when the fault is `violations` for the target rule and
the twin is `clean` for it. The latest record,
[`records/20261224T115049Z-controls.md`](native_drc/records/20261224T115049Z-controls.md),
passes all four: `LU.a` (a p+ diffusion in an NWell with no n+ tie), `Pad.a1`
(a 160 µm pad opening), `Slt.a.M1` (a 1 µm Metal1 slit) and `Pas.a` (a 1 µm
passivation shape). Each fault is flagged once; each twin has zero findings
for the rule and is proved `clean`, not merely unflagged.

It has run on the [supply pads](#supply-pad-cells-exploratory), on the
[filler and corner cells](#filler-and-corner-cells-exploratory) and on the
[passive ring](#passive-ring-exploratory). For any cell, `check --layout CELL.gds` is the command, and its
`not checked` list is what SIGN.3 still owes.

## Supply pad cells (exploratory)

`io_pad_vdd`, `io_pad_vss`, `io_pad_vddio` and `io_pad_vssio`, in
[`supply_pads/cells/`](supply_pads/cells/). **Exploratory: the CELL rows they
draw are proposed, this ratifies none of them, and nothing here is signoff.**

Each is 80 x 250 µm (outline on `prBoundary`, 189/4) and holds **no devices
and no pad-protection diodes** (spec §1; ESD.1 does not apply), so no ESD
device is missing from it. The bond pad is a 60 µm `Passiv` opening in a 66 µm
`TopMetal2` plate with `dfpad`, centred at (40, 47.5). A 30 µm `TopMetal2`
strap runs from the plate over the rails, with no via on the way, and drops
through `TopVia2` onto the rail the cell is named for. Only the strap length
and the via array differ between cells.

| Path stage (limit) | `vdd`, `vss` (need 150 mA) | `vddio`, `vssio` (need 450 mA) |
|---|---|---|
| Pad plate, `TopMetal2` (16 mA/µm) | 66 µm = 1056 mA | 66 µm = 1056 mA |
| Strap, `TopMetal2` (16 mA/µm) | 30 µm = 480 mA | 30 µm = 480 mA |
| `TopVia2` (10 mA per cut) | 56 cuts = 560 mA | 196 cuts = 1960 mA |
| Rail, `TopMetal1` (15 mA/µm) | 10 µm = 150 mA | 30 µm = 450 mA |

This is width or cut count times the DC electromigration limit. It assumes the
cuts share current evenly. For the estimated rail drop at the ESD pulse peak,
see [VDDIO rail resistance and clamp spacing](#vddio-rail-resistance-and-clamp-spacing).
The specification sets no pad current limit.

### Rerunning

`<klt_install>` is the entry in `toolchain.json`; the PDK and KLayout are the
ones under [Obtaining the pinned PDK and KLayout](#obtaining-the-pinned-pdk-and-klayout).

```
K="uvx --from <klt_install> klt"
S=$(date -u +%Y%m%dT%H%M%SZ); R=layout/supply_pads/records
python3 layout/supply_pads.py --klt "$K"
python3 layout/check_supply_pads.py --klt "$K" -o $R/$S-supply-pads.json
for c in vdd vss vddio vssio; do
  python3 layout/run_native_drc.py check --klt "$K" --pdk-dir <pdk>/ihp-sg13g2 \
      --layout layout/supply_pads/cells/io_pad_$c.gds -o $R/$S-native-drc-io_pad_$c.json
done
```

The native runs exit 3 on these cells, for the findings below.

### What the records show

[`supply_pads/records/`](supply_pads/records/), taken 2026-12-28. They name
the input hashes, the klt commit, the deck hashes and the PDK commit (SIGN.4).

- `*-supply-pads.json`: curated `klt drc --deck sg13g2` is `clean` on all four.
  `klt extract` shows four nets per cell, `PAD` merged with the intended rail
  only. A wrong-rail variant, a second-via short and a `VDD`-`VSS` bridge each
  fail that check. LVS status is deliberately not used as evidence here.
- `*-native-drc-*.json`: the PDK's decks report **`violations`** on every cell,
  so the cells are **not** native-DRC clean. Of the 230 table rules, 227 are
  clean, 2 are violations and 1 is not checked:

| Finding | What it is |
|---|---|
| `AFil.g`, `GFil.g` | Global minimum `Activ` and `GatPoly` density. The cells draw neither: they have no devices, and filler is not drawn. Left to chip-level fill. |
| `M1.j` to `M5.j` (outside the table) | Global minimum density of `Metal1` to `Metal5`, which these cells do not draw. Left to chip-level fill. |
| `Seal.l` | **Not checked**: the cell draws no seal ring. |

No local geometry rule fired. The `Pad.*` and `Pas.*` rows are clean in the
sense defined under [How a pass is proved](#how-a-pass-is-proved): the deck
opened them on the cell and found nothing. That is not the SIGN.3 written
procedure. Extracted pad capacitance is not covered. Abutment of these cells is
exercised by the [passive ring](#passive-ring-exploratory).

## Filler and corner cells (exploratory)

`io_fill_05`, `io_fill_10`, `io_fill_20`, `io_fill_50` (that many µm wide,
250 µm high) and `io_corner` (250 x 250 µm), in
[`ring_cells/cells/`](ring_cells/cells/). **Exploratory: the CELL rows they
draw are proposed, this ratifies none of them (nor SUP.6), and nothing here is
signoff.** Ground bonding and the core-clamp policy are still open; the cells
use the four-rail target as it stands.

Each holds the four `TopMetal1` rails of [`rails.py`](rails.py), one label per
rail and a `prBoundary` outline: no pad, no device, no tie. In the corner the
die edges are x = 0 and y = 0; each rail enters on the face x = 250 and leaves
on the face y = 250 at the same band offsets, through a 45-degree mitre. The
diagonal edge at offset d lies on x + y = 146 + d·√2 µm, snapped to the 5 nm
grid towards the rail's centre, and its span is capped at 2 nm (in x + y)
under nominal before snapping. So every rail is **narrower** on the diagonal
than on its legs, by less than 10 nm, and a gap is no less than 5 µm:

| Rail | CELL.7 width | On the diagonal | Shortfall |
|---|---|---|---|
| `VSSIO` | 30 µm | 29.9955 µm | 4.5 nm |
| `VDDIO` | 30 µm | 29.9955 µm | 4.5 nm |
| `VSS` | 10 µm | 9.9950 µm | 5.0 nm |
| `VDD` | 10 µm | 9.9950 µm | 5.0 nm |

It cannot be exact on the grid, and rounding the other way fails `Slt.c.TM1`,
the 30 µm slit-free limit: the first draft did, as
`records/20261228T234416Z-native-drc-io_corner.json` shows. Rounding inwards
alone is not enough either: a 29.999 µm `VDDIO` diagonal passed unturned and
failed on turned, abutted corners (#79). The constant 146 and the 2 nm are
choices of this generator, not of the specification.

**Fixtures** ([`ring_cells/fixtures/`](ring_cells/fixtures/)):
`fix_corner_fill_05` to `_50` each hold the corner with one filler of that
width on both faces, the second turned 270 degrees. They instance the generated
cells unchanged. `klt gen-compose` has no 90-degree orientation
(2AMLogic/klayout-tools#11831), so [`gds_compose.py`](gds_compose.py) places
them. Each layout has a four-port reference in
[`ring_cells/reference/`](ring_cells/reference/).

**Negative control.** `fix_nc_vddio_gap` is the 20 µm fixture with `VDDIO` cut
from x = 9 to 11 µm in the x-face filler, both pieces labelled and the reference
left intact. It stays DRC clean. It must fail, on `VDDIO` alone, the geometry
check, the conductor count (5, not 4), extraction (two `VDDIO` nets) and
`check_mini_ring.py ring` (`VDDIO` fragmented). This is a local exercise of the
method, not NC.1 or TB.8.

### Rerunning

`<klt_install>` is the entry in `toolchain.json`; the PDK and KLayout are the
ones under [Obtaining the pinned PDK and KLayout](#obtaining-the-pinned-pdk-and-klayout).

```
K="uvx --from <klt_install> klt"
S=$(date -u +%Y%m%dT%H%M%SZ); R=layout/ring_cells/records
python3 layout/ring_cells.py --klt "$K"
python3 layout/check_ring_cells.py --klt "$K" -o $R/$S-ring-cells.json
for f in layout/ring_cells/cells/io_fill_{05,10,20,50}.gds layout/ring_cells/cells/io_corner.gds \
         layout/ring_cells/fixtures/fix_corner_fill_*.gds; do
  python3 layout/run_native_drc.py check --klt "$K" --pdk-dir <pdk>/ihp-sg13g2 \
      --layout $f -o $R/$S-native-drc-$(basename $f .gds).json
done
```

The native runs exit 3 on these layouts, for the findings below.

### What the records show

[`ring_cells/records/`](ring_cells/records/), taken 2026-12-28 and -29; the latest of
each name is the one that matches the committed streams. They name the
spec revision, input hashes, klt commit, deck hashes and PDK commit (SIGN.4).

- `*-ring-cells.json`: all five cells and four fixtures have curated DRC
  `clean` and `check_mini_ring.py` passing. The `TopMetal1` vertices are the
  expected pieces, with full-band contact on every end face and on both corner
  seams. `klt components` finds four connected pieces of metal, one per name,
  and `klt extract` four nets with no merged label.
- **Tool limit:** the LVS `match` is not evidence of isolation. On a device-free
  layout `klt lvs` matches even with rails shorted
  (2AMLogic/klayout-tools#11759). Isolation rests on the component and
  extraction checks. It does catch the labelled split of the control.
- `*-native-drc-*.json`: the PDK's decks report **`violations`** on all nine
  healthy layouts, so none is native-DRC clean. Every finding is a chip-level
  density minimum; no local geometry rule fired on the committed streams.
  Fillers: 226 table rules clean, 3 violations, 1 not checked. Corner and
  corner fixtures: 225 clean, 4 violations, 1 not checked.

| Finding | Layouts | Disposition |
|---|---|---|
| `AFil.g`, `GFil.g` | all nine | Global minimum `Activ` and `GatPoly` density. The cells draw neither. Left to chip-level fill. |
| `TM2.c` | all nine | Global minimum `TopMetal2` density; the cells draw none. Left to chip-level fill. |
| `TM1.c` | corner and its fixtures | Global minimum `TopMetal1` density. Left to chip-level fill. |
| `M1.j` to `M5.j` (outside the table) | per record | Global minimum density of `Metal1` to `Metal5`, not drawn. Left to chip-level fill. |
| `Seal.l` | all nine | **Not checked**: no cell draws a seal ring. It is a die-level structure. |

  Two local errors were found on the way, both `Slt.c.TM1` on the corner's
  30 µm rails and both fixed: the first draft's
  (`20261228T234416Z-native-drc-io_corner.json`), and one on `VDDIO` that only
  showed on turned corners ([passive ring](#passive-ring-exploratory)). The
  records of those earlier streams are kept and are superseded by the later
  ones.

The [rail resistance estimate](#vddio-rail-resistance-and-clamp-spacing) includes
these fillers and mitres. Rail current capacity, current crowding in the mitre,
the full TB.8 ring and NC.1, abutment against signal and clamp cells, extracted
capacitance and SIGN.3's written procedure remain open. The
other corner rotations and abutment against supply pads are exercised by the
[passive ring](#passive-ring-exploratory).

## Passive ring (exploratory)

A closed 665 µm square built from the committed cells, unchanged: `io_corner`
in all four orientations and, on each side, `io_fill_05`, `io_fill_10`, one
supply pad, `io_fill_20` and `io_fill_50` (`VDD` bottom, `VSS` right, `VDDIO`
top, `VSSIO` left). Nothing is mirrored. **Exploratory: this is the passive part
of TB.8 and NC.1 only.** It has no signal or clamp cell, ratifies no CELL, RAIL
or SUP row, and completes neither TB.8 nor NC.1. RAIL.1 remains unverified.

**Controls.** `_nc_vddio_cut2` swaps both the bottom and top `io_fill_20` for
`io_fill_20_nc_vddio_gap`: two cuts, because one leaves a closed ring
connected. `_nc_vss_vdd_short` lays one extra `TopMetal1` bridge cell from
`VSS` to `VDD` over the bottom `io_fill_50`.

### Rerunning

```
K="uvx --from <klt_install> klt"
S=$(date -u +%Y%m%dT%H%M%SZ); R=layout/passive_ring/records
python3 layout/passive_ring.py --klt "$K"
python3 layout/check_passive_ring.py --klt "$K" -o $R/$S-passive-ring.json
for f in layout/passive_ring/io_passive_ring.gds layout/passive_ring/diagnostics/*.gds; do
  python3 layout/run_native_drc.py check --klt "$K" --pdk-dir <pdk>/ihp-sg13g2 \
      --layout $f -o $R/$S-native-drc-$(basename $f .gds).json
done
```

The native runs exit 3 on these layouts, for the findings below.

### What the records show

[`passive_ring/records/`](passive_ring/records/), taken 2026-12-29.

| Layout | Curated DRC | `klt components` | `klt extract` nets | `check_mini_ring.py ring` |
|---|---|---|---|---|
| ring | `clean` | 4, one per rail, each pad on its own | 4: `PAD` with one rail each | pass |
| `VDDIO` cut twice | `clean` | 5 (`VDDIO` twice) | 5 (`VDDIO` twice) | fail, `VDDIO` only |
| `VSS`-`VDD` bridge | `clean` | 3 (`VSS`, `VDD` merged) | 3 (`PAD\|VDD\|VSS`) | **pass, not counted** |

The last cell is the tool limit of 2AMLogic/klayout-tools#11759: `klt lvs`
returns `match` on a shorted device-free layout. Isolation rests on the
component and extraction checks.

**Native DRC of the ring: `violations`, chip-level density only.** 225 table
rules clean, 4 violations, 1 not checked. No local geometry rule fires. Every
finding:

| Finding (count) | Kind | Disposition |
|---|---|---|
| `AFil.g` (1), `GFil.g` (1) | Chip-level density minimum | The cells draw no `Activ` or `GatPoly`. Left to chip-level fill. |
| `TM1.c` (1), `TM2.c` (1) | Chip-level density minimum | Global `TopMetal1` and `TopMetal2` density. Left to chip-level fill. |
| `M1.j` to `M5.j` (1 each, outside the table) | Chip-level density minimum | `Metal1` to `Metal5` are not drawn. Left to chip-level fill. |
| `Seal.l` | **Not checked** | No seal ring is drawn. |

The diagnostics in
[`passive_ring/diagnostics/`](passive_ring/diagnostics/) (the corner turned,
alone and with a 20 µm filler on each face) report the same, with no
`Slt.c.TM1`.

**History of `Slt.c.TM1` (#79).** The first ring records
(`20261229T02*`, kept) have three `Slt.c.TM1` markers on the ring and one on
each of `diag_corner_fill_20_r90`, `_r180` and `_r270`, none on the turned
corner alone or on the unturned fixture. The drawn `VDDIO` diagonal was then
29.999 µm, 1 nm under the limit; it is now 29.9955 µm
([corner](#filler-and-corner-cells-exploratory)). Rounding in the deck's width
test on a turned 45-degree edge is the likely cause; that remains an
inference, though the extra margin removes the markers.

### VDDIO rail resistance and clamp spacing

**One ideal clamp covers this ring in the exploratory model.** The VDDIO
centre line measures 992.42 µm around the ring. Its series resistance is
0.69471 Ω at the RAIL.1 sheet resistance of 21 mΩ/square. Reproduce the
[exploratory record](passive_ring/records/20261229T123728Z-rail-resistance.json)
from the repository root with `python3 layout/rail_resistance.py`.

The sole drawn RAIL.1 endpoint is the centre of the strap landing in
`io_pad_vddio`, at (360, 465) µm. The model places an ideal clamp on the opposite
VDDIO rail at (305, 200) µm, halfway across `io_pad_vdd`. Either arc between those
points is 496.21 µm and 0.34736 Ω. Future signal-pad endpoints may lie
anywhere on the rail. All clamp positions in this calculation are points.

| At 1.3 A, with a 0.5 V budget | Full current on nearest arm | Current split between both arms |
|---|---:|---:|
| Worst drop with one clamp on this ring | 0.45156 V | 0.22578 V |
| Maximum resistance of an arm at the midpoint between clamps | 0.38462 Ω | 0.76923 Ω |
| Equivalent maximum distance from midpoint to clamp on uniform 30 µm rail | 549.45 µm | 1098.90 µm |
| Minimum ideal clamps on the drawn ring | 1 | 1 |

For `N` clamps spaced equally in accumulated rail resistance and held at the
same potential, the worst strike is halfway in resistance between clamps. Each
arm there has `R_loop/(2N)`. The single-arm case sends the full pulse down one
arm, as assumed in DR-0001. With both arms available, the same strike sees
`R_loop/(4N)`. Away from the midpoint the arms carry unequal currents and their
parallel resistance sets the drop. The distance limits use 0.7 Ω/mm for a
uniform rail. The clamp counts use the measured strips, including each mitre.

The runner checks the GDS placements and fixed cell elements against the assembled
reference, then reads each VDDIO boundary from the input. It accepts centred
rectangles and symmetric mitres and rejects gaps or unsupported polygons.
Each strip contributes `0.021 × length / width` ohms. For the 50 µm filler the
hand calculation gives `0.021 × 50 / 30 = 0.035 Ω`, the same as the runner.
The 5, 10 and 20 µm fillers contribute 3.5, 7 and 14 mΩ respectively, and
each supply pad contributes 56 mΩ. The corner's two 21.160 µm straight legs
and its 40.786 µm diagonal contribute 58.178 mΩ in total. The diagonal follows
the centre line between the actual 45° edges, with its 29.9955 µm width
measured perpendicular to them. This series model assumes ideal seams and
omits bend current crowding, contact resistance and inductance. An independent
check with the pinned `klt power` gives one 0.035 Ω edge for the 50 µm filler.
It reports zero nodes on the mitred ring. The tool limitation is tracked in
[klayout-tools#11992](https://github.com/2AMLogic/klayout-tools/issues/11992).

On a scratch copy, halving the 50 µm filler's VDDIO width to 15 µm doubles
its resistance to 70 mΩ. Four instances add 0.140 Ω to the loop. The
single-arm drop rises by 0.091 V and the split drop by 0.0455 V, taking
the single-arm clamp count to two. RAIL.1 still needs endpoint-to-clamp
evidence on the populated TB.8 ring. Rail current capacity is outside this model.

## Analog pad cells (exploratory)

`io_ana` and `io_ana_lc`, in [`analog_pads/cells/`](analog_pads/cells/), written
by [`analog_pads.py`](analog_pads.py), which reads device sizes and
connectivity from [`design/`](../design/README.md). The first cells here with
devices. **Exploratory: the CELL rows they draw, GE.8 and TB.7 are proposed,
this ratifies none of them, and nothing here is signoff. TB.2 was not run, so
ESD adequacy is unverified.**

Each is 80 x 250 µm with the rails and pad stack of the supply pads. A 30 µm
`TopMetal2` strap runs from the plate over the two primary diode blocks
(`dantenna` below, `dpantenna` above), then the series `rppd` and the two
secondary diodes. `A` leaves on a 2 µm `Metal2` track to y = 250. `VSSIO` is
returned by a `TopMetal1` plate that runs into its rail, `VDDIO` by a plate and
a `TopMetal2` strap. `VDD` and `VSS` only pass through. Diodes and ties follow
the PDK's `sg13g2_DCNDiode`, `sg13g2_DCPDiode` and
`sg13g2_SecondaryProtection`, **without the PDK's outer guard rings**.

**LVS reference.** [`analog_pads/reference/`](analog_pads/reference/): one
plain element per design device (two per side for the parallel primary diodes
of `io_ana`), a diode by its area and perimeter, the resistor by width and
length. `klt lvs` does not compare those sizes by default: it matched a diode
of half the area (2AMLogic/klayout-tools#12000). The checker sets
`options.compare_parameters`; `check_mini_ring.py` alone does not, so its
`match` says nothing about device size.

### Current path

The tightest calculated DC upper bounds for `io_ana` are **82.68 mA to VSSIO**
and **84.28 mA to VDDIO**, both at the transfer into the return plate. For
`io_ana_lc` the finger vias bound either path at **45.6 mA**. The table
multiplies the drawn width or cut count by the DC electromigration limit in
the process specification §2.15. Values are `io_ana` / `io_ana_lc`. These
cross-sections assume ideal current sharing. The spec sets no pad DC current
limit. TB.2 requires a separate 1.3 A, 100 ns pulse test.

| Stage, `PAD` to rail (primary diodes) | Drawn | DC capacity, mA |
|---|---|---|
| Pad strap, `TopMetal2` | 30 µm | 480 |
| `TopVia2` onto the finger lands | 26 / 13 cuts | 260 / 130 |
| `TopVia1` | 108 / 54 cuts | 151 / 76 |
| Finger stack, each of `Via4` to `Via1` | 228 / 114 cuts | 91.2 / 45.6 |
| Finger `Cont` | 486 / 243 cuts | 146 / 73 |
| Tie ring `Cont`; ring `Via1` | 981 / 636; 456 / 296 cuts | 294 / 191; 182 / 118 |
| Bus at plate edge, `Metal2` + `Metal3` + `Metal4` | 15.74 / 11.24 µm per layer | 94.44 / 67.44 |
| `Via2` in bus end + `Metal3` and `Metal4` at edge | 128 / 92 cuts on VSSIO, 132 / 92 on VDDIO, plus two metal widths | 114.16 / 81.76 on VSSIO, 115.76 / 81.76 on VDDIO |
| `Via3` in bus end + `Metal4` at edge | 128 / 92 cuts on VSSIO, 132 / 92 on VDDIO, plus one metal width | 82.68 / 59.28 on VSSIO, 84.28 / 59.28 on VDDIO |
| Side plate `Via4`; `TopVia1` | 3193; 686 cuts (`VDDIO`: 2280; 504) | 1277; 960 (912; 706) |
| `VSSIO`: plate into the rail, `TopMetal1` | 15 µm | 225 |
| `VDDIO`: `TopVia2` up; `TopMetal2` strap; `TopVia2` down | 126 cuts; 15 µm; 105 cuts | 1260; 240; 1050 |
| Rail, `TopMetal1` | 30 µm | 450 |

The side plate starts on `Metal4`. Current must either cross its edge on
`Metal4` or reach that layer through `Via3` in the last 2 µm of bus. For the
`io_ana` VSSIO return this gives 15.74 µm × 2 mA/µm + 128 cuts × 0.4 mA/cut.
The count includes the full bus height and any cut straddling the edge. The
larger `Via4` array on the plate carries current after this transfer.

The path `PAD` to `A` is limited by the resistor: head `Cont` 3 cuts (0.9 mA),
`rppd` 1 µm (1.2 mA), `A` track 2 µm (4 mA). The secondary diodes: `dantenna`
finger `Cont` 18, `Via1` 6, ring `Via1` and `Via2` 8 cuts each (2.4 mA at the
narrowest); `dpantenna` 28, 10, 3 and 3 (1.2 mA). The full table, one row per
stage, is in the record.

### Rerunning

```
K="uvx --from <klt_install> klt"
S=$(date -u +%Y%m%dT%H%M%SZ); R=layout/analog_pads/records
python3 layout/analog_pads.py --klt "$K"
python3 layout/check_analog_pads.py --compose
python3 layout/check_analog_pads.py --klt "$K" -o $R/$S-analog-pads.json
python3 layout/analog_pad_cap.py --klt "$K" --pdk-dir <pdk>/ihp-sg13g2 -o $R/$S-capacitance.json
for f in cells/io_ana cells/io_ana_lc fixtures/fix_io_ana fixtures/fix_io_ana_lc; do
  python3 layout/run_native_drc.py check --klt "$K" --pdk-dir <pdk>/ihp-sg13g2 \
      --layout layout/analog_pads/$f.gds -o $R/$S-native-drc-$(basename $f).json
done
```

The native runs exit 3, for the findings below. `analog_pad_cap.py` runs one
corner in one local `ngspice -b` and needs the PDK's OSDI models.

### What the records show

[`analog_pads/records/`](analog_pads/records/), taken 2026-12-29.

- The corrected layout record supersedes `20261229T121909Z-analog-pads.json`,
  which omitted the bus transfers. At each side seam the only conductors are
  the four `TopMetal1` rail bands. For each cell, and for it with `io_fill_05` abutted on
  both sides ([`analog_pads/fixtures/`](analog_pads/fixtures/)): curated DRC
  `clean`, LVS `match` with sizes compared, `klt extract` six nets
  (`PAD A VDD VSS VDDIO VSSIO`), none merged, and `klt components` six pieces
  of metal, one per name. Four planted references per cell return `mismatch`;
  a cut filler rail, a `PAD`-`VDDIO` short and a `VDD`-`VSS` short are each
  caught. No `Activ` within 11.2 µm of the opening (the lowest is at y = 97)
  and no `TopVia2` under it. [Layout record](analog_pads/records/20261229T131937Z-analog-pads.json)
- **LU.3:** every point of every diode finger is within 1.6 µm of a tie of its
  own kind, against the 10 µm target. No latch-up immunity is claimed (LU.4).
- `*-native-drc-*.json`: the PDK's decks report **`violations`** on all four
  layouts: 227 table rules clean, 2 violations, 1 not checked.

| Finding | Disposition |
|---|---|
| `AFil.g`, `GFil.g` | Chip-level minimum `Activ` and `GatPoly` density. Left to chip-level fill. |
| `M1.j` to `M5.j` (outside the table) | Chip-level minimum `Metal1` to `Metal5` density. Left to chip-level fill. |
| `Seal.l` | **Not checked**: no seal ring is drawn. |

### `PAD` capacitance (TB.7 extraction boundary)

The corrected TB.7 record supersedes `20261229T121909Z-capacitance.json`, in
which each DUT's substrate floated at AC. The rerun grounds the extracted global `vsubs` at all
three biases. It uses the `klt extract --parasitics` netlist (bond pad, both
diode stages, resistor, lumped interconnect through unloaded `A`) in ngspice-47
at `tt_25C_nn`, 1 MHz, 10 mV. [TB.7 record](analog_pads/records/20261229T131233Z-capacitance.json)

| Cell | 0 V | `VDDIO`/2 | `VDDIO` | GE.8 limit | Outcome | Margin | Capacitors removed (largest) |
|---|---|---|---|---|---|---|---|
| `io_ana` | 218.431 fF | 204.532 fF | 218.670 fF | 350 fF | **pass** | 131.330 fF | 107.963 fF |
| `io_ana_lc` | 136.200 fF | 129.149 fF | 136.681 fF | 150 fF | **pass** | 13.319 fF | 56.463 fF |

The resistor extracts as 586.9 Ω. Adding 100 fF from `PAD` to `vsubs` inside
the DUT raises the reading by 100 fF at all six points. Removing the extracted
capacitors gives the schematic figures. [Schematic measurements](../sim/analog-cap/README.md)

**The pass is against the extraction model, not silicon.** It omits coupling
between non-adjacent metal levels (such as the `TopMetal2` strap over the rail
buses), same-layer coupling beyond the deck's lookback distance, and anything
to passivation, package or neighbouring cells. It charges every conductor's
substrate capacitance in full, even where other metal shields it. The deck's
coefficients are nominal and uncalibrated, and the diode models typical-only.
The extraction uncertainty is unquantified. The `io_ana_lc` model margin is 13.319 fF.

## `VDDIO` rail clamp cell (exploratory)

`io_clamp_vddio`, in [`clamp/cells/`](clamp/cells/), written by
[`clamp.py`](clamp.py) from
[`design/io_clamp_vddio.spice`](../design/io_clamp_vddio.spice).
**Exploratory: the sizing is still proposed.** The powered benches on the
earlier single-plate schematic failed (TB.3 0 of 9, TB.4 0 of 27, ESD.6 gate limits,
[record](../sim/clamp-vddio/README.md)), so it may change. The CELL and LU rows
are proposed, nothing is ratified and nothing here is signoff. No bench was run
on this layout or on a netlist extracted from it.

**Size: 200 x 250 µm, 0.05 mm².** The width is what ten NMOS groups need,
rounded up to 5 µm (CELL.14). The four rails follow [`rails.py`](rails.py).
There is no bond pad.

| Where | What |
|---|---|
| Under `VSSIO` and `VDDIO` (y = 149 to 206) | `XClamp`: 80 fingers of 50 µm in ten groups of 8, a `pSD` tie strip between groups. Source strips rise into `VSSIO`, drain strips into `VDDIO`, through `TopVia1`. |
| y = 87 to 148 | `XPdrv` in its n-well, `XTimer` as a folded `rppd`, `XNdrv` |
| y = 3 to 86 | `XCTimer_0` and `XCTimer_1` at 82 × 41 µm each, `XCff` at 58 × 58 µm |

`VDD` and `VSS` pass through and touch no device. No `Activ` is closer than
6 µm to a side seam, so a neighbouring pad opening (10 µm inside its cell) is
more than 11.2 µm away (CELL.6). The estimate in `design/README.md` that the
cell fits the 55 µm between the pad zone and the rails did not hold: the
capacitors alone are taller.

**Timer geometry.** Each schematic timer instance produces one MIM rectangle
and one card in each sized LVS reference. The two plates connect in parallel
between `NTRI` and `VSSIO`. Each occupies 3,362 µm² and meets the 5,625 µm²
MIM.g limit. Their combined area equals the earlier schematic square's
6,724 µm². The extra 164 µm of perimeter adds 6.56 fF (0.065%) at `cap_typ`.
[Design calculation](../design/README.md#io_clamp_vddio-topology-and-sizing).

**Guard rings, and how LU.2 is read.** LU.2 is written for devices tied to a
pad; this cell has none. It is read as: a closed `pSD` ring to `VSSIO` around
every NMOS diffusion (the tie strips and two bars), a closed n+ ring to `VDDIO`
around the PMOS, and so both rings between the n-channel and p-channel devices.
There is no further ring between these devices and the passives.

**The folded resistor.** Its two port legs are the full 48 µm the extractor
measures, giving the model's effective length for `b = 7`. The bottom bends
start 0.2 µm above the port edges so that `SalBlock` covers them (`Sal.c`), so
the six inner legs are 0.2 µm shorter than the model assumes (about 0.3 % of
the path).

**LVS reference.** [`clamp/reference/`](clamp/reference/), `subckt-call` form,
with `compare_mos_flavour`: MOS total width, length and HV flavour, capacitor
area and perimeter, resistor effective length and width.
`check_mini_ring.py` uses the plain-element form and does not apply to it.

**Not checked.** Electromigration and on-resistance of the clamp's own
strips, parasitics, and any ESD layout practice beyond the netlist (no drain
ballast or salicide block is drawn).
[The `VDDIO` drop estimate](#vddio-rail-resistance-and-clamp-spacing) assumes
an ideal clamp at one point; this one spreads its current over 187 µm of rail.

### Rerunning

```
K="uvx --from <klt_install> klt"
S=$(date -u +%Y%m%dT%H%M%SZ); R=layout/clamp/records
python3 layout/clamp.py --klt "$K"
python3 layout/check_clamp.py --klt "$K" -o $R/$S-clamp.json
for f in cells/io_clamp_vddio fixtures/fix_io_clamp_vddio; do
  python3 layout/run_native_drc.py check --klt "$K" --pdk-dir <pdk>/ihp-sg13g2 \
      --layout layout/clamp/$f.gds -o $R/$S-native-drc-$(basename $f).json
done
```

The native runs exit 3, for the findings below.

### What the records show

The [2026-12-30 clamp check](clamp/records/20261230T023742Z-clamp.json)
records each extracted plate's nets, area and perimeter for the cell and
fixture. Both regenerated streams and both references reproduce the bytes
checked on 2026-12-29. The [native DRC records](clamp/records/) are from that run.

- On the cell and on the fixture (corner, `io_fill_05`, `io_pad_vddio`, clamp,
  `io_pad_vssio`, `io_fill_05`, `io_pad_vdd`, `io_pad_vss`): curated DRC
  `clean`; LVS `match` with sizes compared; `klt extract` six nets, the four
  rails and two internal, none of the rails merged; `klt components` six
  connected pieces, four of them one rail each.
- Nine planted references and three layouts with a wrong device (one resistor
  leg removed, a capacitor 1 µm small, two clamp fingers removed) return LVS
  `mismatch`. A 0.1 µm `Metal2` sliver fails curated DRC. A cut filler rail and
  a `VDD`-`VSS` short are caught.
- **LU.2 / LU.3:** all twelve MOS diffusions are ringed. Every point of each is
  within 8.8 µm of a tie of the opposite type connected to its rail, against
  the 10 µm target. No latch-up immunity is claimed (LU.4).
- `*-native-drc-*.json`: the PDK's decks report **`violations`** on both
  layouts, with no local geometry violation: 226 table rules clean, 3
  violations, 1 not checked.

| Finding | Disposition |
|---|---|
| `AFil.g`, `GFil.g` | Chip-level minimum `Activ` and `GatPoly` density. Left to chip-level fill. |
| `TM2.c` | Chip-level minimum `TopMetal2` density. Left to chip-level fill. |
| `M1.j` to `M5.j` (outside the table) | Chip-level minimum `Metal1` to `Metal5` density. Left to chip-level fill. |
| `Seal.l` | **Not checked**: no seal ring is drawn. |

## Record freshness gate

Two PRs can each pass CI and still combine into a stale tree: one changes a
checker or generator, the other adds a record taken before that change
(`c25fdce` + `6707547` gave `17a5b0a`, issue #118).
[`check_record_freshness.py`](check_record_freshness.py) takes the newest
combined checker record of each of the six families (analog pads, analog
capacitance, clamp, passive ring, ring cells, supply pads) and compares every
`source_sha256` entry with the file in the tree. Each entry must name a file
inside `layout/`, and a combined record not named `<UTC stamp>-<kind>.json` is
refused. Older records and the native
DRC records are not read. It needs no klt and no PDK and regenerates nothing:

```sh
python3 layout/check_record_freshness.py --root .
```

It runs in two places:

- in the layout tests, so on every PR, merge group and push to `main`;
- as a `merge.treeChecks` entry in [`.loom/config.json`](../.loom/config.json)
  ([how that gate works](../.loom/docs/merge-tree-checks.md)), where
  `merge-pr.sh` runs it on the current base merged with the PR head, and
  refuses before the merge call if it fails. An earlier green PR run does not
  count. The command list is read from the merging checkout, so that checkout
  has to hold this config.

**When the base moves.** Each `merge-pr.sh` run fetches the base and builds the
tree again, so a refused or deferred PR is judged against the base of its next
attempt. With tree checks declared, `merge-pr.sh` makes one merge attempt: on
"Base branch was modified" it does not retry but holds (exit 5, re-queue), and the
next run checks the new base. The merge is also pinned to the head that was
checked: a push after the check is refused (exit 8), as with `--expected-head`.
Before its first write it reads the PR's target branch again, and holds (exit 5) if
that is no longer the branch the check used. A pending `--release-hold` is written
after that read, so a PR held this way keeps its Champion hold, and `--dry-run`
reports the hold. On "Merge already in progress" it
does not write again: it waits for that merge, and holds (exit 5) if it is still
pending.
A stale record is still a refusal (exit 1). That is a local patch to the installed
[`merge-pr.sh`](../.loom/scripts/merge-pr.sh), pinned in
[`.loom/resync-ignore`](../.loom/resync-ignore) until 2AMLogic/loom#18111 ships;
while pinned, the script gets no Loom updates.
[`test_record_freshness.py`](tests/test_record_freshness.py) fails if the patch
is lost.

The gate does not lock the base. A merge that lands between this check and the
first merge call is not re-checked if the forge accepts the call. Neither is a
merge made without `merge-pr.sh`. For those, the same check in the push run on `main` is what
reports the stale tree, after the fact. Closing that window needs a forge
setting that requires branches to be up to date (or a merge queue), which this
repository does not have.

To fix a refusal, update the branch from `main`, run the named record's checker
with the pinned klt and commit the new record. Do not edit an old one.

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
- `test_run_native_drc.py` -- the native-deck runner against a fake klt, a
  fake KLayout binary and a throwaway PDK: what it refuses before any deck
  runs, when a deck run fails closed, how each rule status is read, and the
  controls' verdicts.
- `test_native_drc_data.py` -- the committed table, listing, pin and controls
  as data: every unmodelled rule is in the table exactly once, each row's deck
  declares its rule, the listing was taken on the pinned build, and the
  controls cover the four families.
- `test_native_drc_record.py` -- the committed controls records: complete,
  partitioning the table on every layout, and the latest one passing every
  control on the pinned tools.
- `test_supply_pads.py` -- the supply pad geometry, EM and net judgements, each
  broken one way at a time, and the latest record against the committed streams.
- `test_ring_cells.py` -- the composer and vertex reader, the corner's widths
  and gaps, the geometry, conductor and net judgements broken one way at a
  time, and the latest record against the committed streams.
- `test_passive_ring.py` -- the ring's placements, a byte-identical
  recomposition of the committed streams, the component and net judgements
  broken one way at a time, and the latest records against the committed
  streams.
- `test_rail_resistance.py` -- the committed drop record, a narrowed rail,
  unequal current paths and rejection of unsupported geometry.
- `test_analog_pads.py` -- the analog pad netlist reading, geometry, tie
  distance, net, component and capacitance judgements, broken one way at a
  time, and the latest records against the committed streams.
- `test_clamp.py` -- the clamp's netlist reading, resize and refusal, geometry,
  guard rings and tap distance (failing when a tie is removed), and the latest
  records against the committed streams.
- `test_record_freshness.py` -- every `source_sha256` entry of the newest
  records, each altered in a copy, and the two-branch sequence in a throwaway
  git repository.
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
- the simulation tests under `sim/tests/`;
- `python3 layout/toolchain_pin.py --pinned`, the pin validated against the
  command list of the very build it installs.

Each is its own step, so any failure fails the workflow. The tests need
neither a PDK nor a klt installation; only the last step fetches klt, into a
throwaway `uvx` environment.

The native decks themselves are not run in CI: the workflow installs neither
a PDK nor a standalone KLayout. What CI holds instead is the data they
produced: a pin bump that does not re-derive `deck_listing.json` fails
`test_native_drc_data.py`, a table that loses or repeats a rule fails it too,
and a latest controls record that is not `pass` on the pinned tools fails
`test_native_drc_record.py`.
