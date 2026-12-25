# Roadmap

This repository is building a dual-voltage 1.2 V / 3.3 V I/O pad ring and ESD
cell family on the IHP SG13G2 open PDK: a bidirectional GPIO, two analog
pass-through pads, four supply pads, a self-triggered `VDDIO` rail clamp,
fillers and a corner cell that abut into a ring ([`spec/io-ring.md`](spec/io-ring.md) §1).
It is driving toward every cell, and an abutted 4-side mini-ring, passing
`klt drc` and `klt lvs` with `VDD`, `VSS`, `VDDIO` and `VSSIO` continuous, and
toward recorded pre-silicon evidence for each row of the specification under
the conditions that row names. As a canary it also reports every gap it meets
in klayout-tools to that tool's tracker ([`CLAUDE.md`](CLAUDE.md)).

The 45 PVT corners are the paired-rail matrix: five process corners, three
temperatures and three supply codes in which `VDD` and `VDDIO` move together
([`spec/io-ring.md`](spec/io-ring.md) §7, PVT.3). They are not every row's
conditions. For example, GE.9 runs at 75 points, the 45 plus the 30
cross-supply cases; GE.5 runs at the single `ss_125C_ll` corner; and TB.8 is
one physical assembly. Plan each row from the row itself and from its bench
in §8, not from the matrix.

Status as of 2026-12-21, `main` @ `3e08cb0`. This file orders the work. It is
not evidence and it sets no limit: the targets live in
[`spec/io-ring.md`](spec/io-ring.md), the decisions in
[`spec/decision-records/`](spec/decision-records/), the results under `sim/`
and `layout/`, and the stage of record in the `Design stage` line of
[`README.md`](README.md). `WORK_PLAN.md` is a generated snapshot of the
tracker, not direction.

## Where it stands

`README.md` reports `Design stage: spec` and `Area (measured, post-layout):
not yet measured`. Nothing is designed, laid out or measured.

Done and on `main`:

- **A proposed specification.** [`spec/io-ring.md`](spec/io-ring.md) and
  [DR-0001](spec/decision-records/DR-0001-target-spec.md) (#1, PR #14). Both
  read **Status: proposed**; no row is ratified.
- **Measurement extractors with tests.** The TLP/HBM clamp transient extractor
  with planted-fault controls (#5) and the pad DC, switching and
  AC-capacitance extractors (#4), sharing one waveform validation (#20), in
  [`sim/harness/`](sim/harness/README.md). Simulation runs through `klt sim`;
  the in-repo ngspice runner was removed (#29).
- **The layout toolchain pin and the mini-ring template.**
  [`layout/toolchain.json`](layout/toolchain.json), the one shared pin check,
  and `check_mini_ring.py` (#6, #11), described in
  [`layout/README.md`](layout/README.md). The template has never run on this
  repository's geometry, because no cell layout exists.
- **CI** for the layout tests, the simulation tests, `reuse-check.py` and the
  pin ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)).

Not on `main`: any schematic or netlist under `design/`, any testbench or
simulation record under `sim/`, any layout, any extraction, and a PDK or
toolchain pin for simulation (`sim/pdk.json` and `sim/toolchain.json` are
absent; `spec/io-ring.md` says the simulation PDK pin "is a separate issue",
and no open issue tracks it).

## Now

- **Ratify the specification rows the two active cells need (#17).** PR #19
  proposes a partial ratification: the supply stimuli, the pulse waveform, the
  model limitations, the deterministic corner definitions and the statistical
  methods. By its own account the circuit topology, the electrical limits,
  the passive-corner coverage, the MC.5 seed procedure and the cell-specific
  benches and controls stay proposed, and #17 stays open for them.
  Ratification follows [`CLAUDE.md`](CLAUDE.md): an EE review and a market
  review on the status-bearing head, then the operator, then
  `2am/ratification` green.

## Next

Both are parts of #3 and are labelled `loom:important`; both are held on #17.

- **Design and simulate the bidirectional GPIO cell (#7):** level shifter,
  tri-state driver at both drive settings, Schmitt receiver, primary and
  secondary pad protection; transistor-level netlist and sizing notes under
  `design/`, append-only records under `sim/`.
- **Design and simulate the RC-triggered `VDDIO` rail clamp (#8):** the
  standalone `io_clamp_vddio`, against the pulse, recovery and power-ramp
  benches (TB.1, TB.3, TB.4) and the standby leakage row (ESD.9).

When both have recorded evidence, #3 closes and the `Design stage` line can
move to `schematic-sim`.

## Later

The specification defines this work; no issue tracks it yet.

- **The remaining cells:** `io_ana`, `io_ana_lc`, the four supply pads, the
  fillers and `io_corner` ([`spec/io-ring.md`](spec/io-ring.md) §1, §5).
- **Layout of every cell to the abutment contract** (CELL.1–CELL.14), then
  DRC and LVS per cell (SIGN.1, SIGN.2) and the written procedure for the
  rules the deck does not check (SIGN.3).
- **The abutted mini-ring** (TB.8): rail continuity (RAIL.2) through
  `check_mini_ring.py ring`, the rail-drop budget (RAIL.1) and the
  broken-rail negative control (NC.1). `CLAUDE.md` requires the abutted
  assembly, not isolated cells alone.
- **Extracted pad capacitance** for both analog variants (GE.8, TB.7), from
  extraction only: the PDK's bond-pad model is a placeholder.
- **The measured area** in `README.md`'s status line, once a DRC-clean,
  LVS-matched layout exists (bound: CELL.3).

## Blocked and waiting

- **#7 and #8** wait on #17, which waits on the reviews and the operator's
  ratification of PR #19 and on a later ratification of the electrical limits.
- **The 3.63 V corner** (DR-0001, open question 1). `VDDIO` + 10 % exceeds the
  published 3.3 V `sg13_hv` gate maximum. `SUP.2` and `ESD.6` change together
  or not at all. The EE review assesses whether the published maximum is an
  operating recommendation or a reliability limit. It does not settle the
  rows: keeping or changing them is a ratification of specification bounds,
  so it takes the procedure under Now, an EE review and a market review by
  distinct reviewers on the status-bearing head, then the operator.
- **The provisional ceilings** (`ESD.5`, `ESD.6`, `ESD.11`; DR-0001, open
  question 4). No stress result is read against them until they are ratified
  as they stand, replaced, or backed by a sourced transient rating. The EE
  review assesses which of the three applies. None takes effect on an EE
  review alone: each is a bound, ratified by the same procedure.
- **Full DRC signoff** waits on this repository, not on an upstream answer.
  klayout-tools#9998 closed on 2026-12-20 when klayout-tools#10003 merged.
  That change discloses the rule families SIGN.1 names (`Passiv`, seal ring,
  metal slits, antenna, `ThickGateOxide`, HV gate length, densities) in the
  deck's not-checked list. It adds no check. As of 2026-12-24 the pin in
  [`layout/toolchain.json`](layout/toolchain.json) is `14ac9485`, past that
  merge (#31): `klt deck info` reports 68 rules enforced and 230 not
  enforced, and names every one of those families, so a `clean` report now
  says which rules it says nothing about. The 230 are checked by machine:
  [`layout/run_native_drc.py`](layout/run_native_drc.py) runs the PDK's own
  four decks on a layout and reports each rule clean, violations or not
  checked; its table maps every rule to the deck and switch that hold it, and
  its negative controls flag one latch-up, one pad, one metal-slit and one
  passivation rule each on a planted fault
  ([`layout/README.md`](layout/README.md)). The runner has run on nothing but
  those controls. What remains, and no issue tracks it yet:
  - **A cell to run it on.** No cell layout exists. When one does, the
    runner's `not checked` list is what SIGN.3 still owes: a rule the decks
    open only on geometry the cell does not draw (`Seal.l` without a seal
    ring), and the global density minima, which are chip-level rules and fire
    on any cell-sized layout. A cell is not signed off while any of them is
    unchecked.
  - **The spec rows.** SIGN.1 and SIGN.3 and the `[KLT]` source still
    describe the previous pin's 46-rule list and a written procedure. Moving
    them to the runner's record is a change to specification rows: it takes a
    decision record and the ratification procedure under Now.

## Not planned

- Multi-gigabit matched CML SerDes pads and 60 GHz RF GSG launch pads
  ([`README.md`](README.md)).
- Silicon TLP/HBM tester qualification (`README.md`). No HBM level, no CDM
  target and no latch-up immunity is claimed for any cell before measured
  silicon (ESD.10, LU.4, §6.1).
- A shared trigger bus: every clamp triggers itself (DR-0001, alternatives).
- Relaxing a ratified row to make a result pass. A change to a row is a new
  decision record ([`spec/README.md`](spec/README.md)).

## Open direction questions

1. PR #19 asks the operator to authorize staged characterization in #7 and #8
   ahead of ratified electrical limits, while #7's recorded `ratify-first`
   choice says it was auto-selected and is not an operator ruling. Do #7 and
   #8 start on the partially ratified stimuli and methods, or wait until the
   electrical limits are ratified too?
2. May layout of the cells with no active circuit (supply pads, fillers,
   `io_corner`) and the mini-ring rail fixture start in parallel with #7 and
   #8, or does all layout wait until the two active cells reach
   `schematic-sim`?
3. DR-0001 leaves two questions about the family's shape undecided: whether
   `VSS` and `VSSIO` stay two nets (open question 2), and whether a core
   `VDD`-`VSS` rail clamp belongs to this family or to the integrator (open
   question 3). Should they be decided before layout starts, and by whom?
4. `spec/io-ring.md` says the PDK pin for simulation "is a separate issue",
   and none is open. Should that pin be filed and landed before #7 and #8
   record their first results?
5. Is `extracted-verified` where this repository stops, or is a tape-out
   planned? `measurements/` is "empty until tape-out" and the stage ladder
   ends at `silicon`, but nothing here says whether or when silicon follows.
