# DR-0001: Target specification for the SG13G2 1.2 V / 3.3 V I/O ring

- **Status: RATIFIED on merge for the stimuli and statistical methods listed in the #17 amendment.**
  Circuit topology, electrical limits, passive-corner coverage, the MC.5
  seed procedure and bench controls retain proposed status.
- **Date:** 2026-12-19 proposal (#1, merged in PR #14), amended 2026-12-20 (#17).
- **Classification:** spec targets and bounds. The ratifying PR must carry this
  status before review. The EE and market reviewers use the centrally pinned
  instructions, must be distinct, and neither may have authored the PR or
  the design. The operator approves the same head after both reviews.
  Merge requires a passing `2am/ratification` on that head. Pushing a change
  requires fresh reviews and operator approval. The PR holds that evidence.

## Partial ratification for issues 7 and 8

| Applies to | Ratified on merge | Proposed pending circuit evidence |
|---|---|---|
| GPIO (#7) | Shared stimuli and methods below | §1 `io_gpio` schematic topology, SUP.4–SUP.7, GF.1–GF.5, GE.1–GE.7, GE.9, LU.1, ESD.1 and the GPIO application of ESD.2–ESD.3, ESD.5–ESD.8 and ESD.11 in TB.2 with the standalone clamp. TB.2, TB.5–TB.6 (including ESD.6–ESD.8 in the powered GPIO benches) and NC.3–NC.5. |
| Standalone clamp (#8) | Shared stimuli and methods below | §1 `io_clamp_vddio` schematic topology, applicable SUP.4–SUP.6, ESD.2–ESD.3, ESD.5–ESD.9, TB.1, TB.3–TB.4 and NC.2–NC.3, NC.5. SUP.5 and ESD.8 apply to any LV devices present. |
| Both | SUP.1–SUP.3 as simulation stimuli, ESD.4 pulse, ESD.10 and §6.1 model limitations, PVT.1–PVT.3 and PVT.5–PVT.6, MC.1–MC.4 and MC.6–MC.7 as statistical methods including the §7.1 point selection | PVT.4 passive-corner coverage, MC.5 seed procedure pending simulator replay, §7.1 numerical limits and row-specific passive corners, §8 fixtures, measurement and pass limits, and §8.1 paired-control fixtures and criteria. |

The amendment retains the proposed numerical performance limits and records
candidate supply, terminal-stress, fixture and timer decisions in the
[dispositions below](#disposition-of-the-proposals-open-questions). The row
status reflects the EE findings F1–F7 and Judge's changes request on
`8857b92`. The market review at that head found the targets adequate for
catalog use and requested margin and trace evidence.
[EE review](https://github.com/2AMLogic/sg13g2-io-ring/pull/19#issuecomment-7879794820),
[Judge review](https://github.com/2AMLogic/sg13g2-io-ring/pull/19#issuecomment-7879832545),
[market review](https://github.com/2AMLogic/sg13g2-io-ring/pull/19#issuecomment-7879865379).
The next EE review identified the forward-diode model gap and the need for
seed replay and a positive mismatch control. This amendment adds the §6.1
caveat and MC.7 checks, and keeps MC.5 proposed until a reproducible replay
is committed. Fresh EE and market reviews and operator approval are required
for this amendment's head. [EE review on `093d385`](https://github.com/2AMLogic/sg13g2-io-ring/pull/19#issuecomment-7880020066)

## Context

`README.md` carries a target table marked DRAFT, unchanged from `b31f3d6`
(the commit the issue names) to `1e05616` (main when this record was
written). Issue #1 asks for that table to become an evidence-backed
specification: every cell of the family, the abutment rails, the PVT, Monte
Carlo and ESD test conditions, area and pitch targets, and explicit negative
controls.

The specification is [`../io-ring.md`](../io-ring.md). This record is its
founding decision: what the PDK audit found, what was decided, where the
specification departs from the README draft, and what is still open.

## What the PDK audit found

Read from IHP-Open-PDK release v0.3.0, commit `5cccb161`, on 2026-12-19.
Tags are those of the specification's Sources table.

### Limits the PDK publishes

| Subject | Value | Where |
|---|---|---|
| Gate oxides | thin oxide for 1.2 V logic, thick oxide for 3.3 V | `[PS]` §1 |
| Temperature range of the extracted coefficients | −40 °C to 125 °C | `[PS]` §1.2 |
| 1.2 V NMOS and PMOS gate voltage | ≤ 1.65 V at 125 °C | `[PS]` §2.1, §2.2 |
| HV-NMOS gate voltage | ≤ 3.3 V (maximum) at 27 °C, for L ≥ 0.6 µm | `[PS]` §2.4 |
| HV-PMOS gate voltage | ≤ 3.3 V (maximum) at 27 °C, for L ≥ 0.5 µm | `[PS]` §2.5 |
| HV-NMOS drain breakdown | 5.3 V minimum, 6.1 V target, at 100 pA/µm | `[PS]` §2.4, `BVDSSNHV045` |
| HV-PMOS drain breakdown | −5.3 V minimum magnitude, at 100 pA/µm | `[PS]` §2.5, `BVDSSPHV04` |
| HV-NMOS saturation current | 480 / 560 / 640 µA/µm at `VDS` = `VGS` = 3.3 V, L = 0.45 µm | `[PS]` §2.4, `IDSNHV045` |
| Electromigration, 11 years at 105 °C | `TopMetal1` 15 mA/µm, `TopMetal2` 16 mA/µm, contact 0.3 mA, `Via1` to `Via4` 0.4 mA, `TopVia1` 1.4 mA, `TopVia2` 10 mA | `[PS]` §2.15 |
| Sheet resistance | `TopMetal1` 15 / 18 / 21 mΩ/sq, `TopMetal2` 7.5 / 11 / 14.5 mΩ/sq | `[PS]` §2.13 |
| Area capacitance | `TopMetal1` to `Metal5` 42.5 aF/µm², `TopMetal2` to `TopMetal1` 13 aF/µm² | `[PS]` §2.17 |
| Grid | 5 nm; no acute angle under 87 degrees; metals only at 90, 135, 180, 225, 270 degrees | `[LR]` §3.1 |
| `TopMetal1` | width and space 1.64 µm; density 25 % to 70 % | `[LR]` §5.22, `TM1.a` to `TM1.d` |
| `TopVia1`, `TopVia2` | 0.42 µm and 0.90 µm; enclosures 0.10 / 0.42 µm and 0.50 / 0.50 µm | `[LR]` §5.21, §5.24 |
| `Passiv` | width 2.10 µm; space 3.50 µm; `TopMetal2` enclosure 2.10 µm | `[LR]` §5.27, `Pas.a` to `Pas.c` |
| Pad | 30 µm minimum recommended width, 150 µm maximum; 8.40 µm minimum recommended space; 11.2 µm recommended space to `Activ`; no device and no `TopVia2` under the pad (recommended) | `[LR]` §6.9, `Pad.aR`, `Pad.a1`, `Pad.bR`, `Pad.d1R`, `Pad.jR`, `Pad.kR` |
| Gate length of 3.3 V devices | 0.45 µm (NFET), 0.40 µm (PFET); I/O MOS recommended ≥ 0.36 µm | `[LR]` §5.8 `Gat.a3`, `Gat.a4`; §6.8 |
| Metal slits | none required up to 30 µm width; none on pads | `[LR]` §7.3, `Slt.c`, `Slt.e` |
| Latch-up | guard rings around every device tied to a pad, double rings between the n-channel and p-channel output devices and toward the internal circuit; tap distance 20 µm maximum (`LU.a`, `LU.b`) | `[LR]` §7.2.1, §7.2.2 |
| ESD layout devices | `nmoscl_2`, `nmoscl_4`, `scr1`, recognised by a text label in `Recog:esd` | `[LR]` §6.8 |

`[LR]` §4.1 sorts its rules into critical (checked at tape-in, no waivers),
standard and recommended. The pad width and space values this specification
uses are recommended rules; the `Passiv` and `TopMetal2` values are standard.

### Devices and models

- **ESD diodes.** `[MODEL]` `diodes.lib` defines two parameterised diodes,
  `dantenna` (N+ to substrate) and `dpantenna` (P+ to NWell). `sg13g2_esd.lib`
  adds fixed-size `diodevdd_*` and `diodevss_*` subcircuits. `[KLT]` recognises
  exactly `dantenna` and `dpantenna` as layout device classes, so those are the
  ones a layout can extract and compare (row `SUP.7`).
- **Rail clamp precedent.** `[IO]` gives every `VDD` and `VDDIO` supply pad
  its own RC-triggered clamp: 26 series `rppd` resistors of 5.239 kΩ, an
  inverter driver, and 172 `sg13_hv_nmos` of 0.6 µm length.
- **Corner sections.** `cornerMOSlv.lib` and `cornerMOShv.lib` each define
  `mos_tt`, `mos_ss`, `mos_ff`, `mos_sf`, `mos_fs`, with `_mismatch` forms.
  `cornerRES.lib` and `cornerCAP.lib` define `typ`, `bcs` and `wcs`. The diodes
  have no corner and no mismatch section.
- **Mismatch.** Local mismatch is in the models (`delvto_mm`, `factuo_mm`,
  `dw_mm`, `dl_mm` per device, drawn through `agauss` behind an `mm_ok`
  switch). Process corner files are skewed means; their header says to use
  the typical file only for Monte Carlo of process tolerance.
- **The bond pad model is a placeholder.** `sg13g2_bondpad.lib` says so.

### The PDK's own I/O library, as a comparison

`[IO]` `sg13g2_io` is a 3.3 V / 1.2 V I/O library in the same PDK: pad cells
80 × 180 µm, a 180 × 180 µm corner, fillers of 1, 2, 5, 10, 20 and 50 µm,
rails `iovdd`, `iovss`, `vdd`, `vss` on `Metal3` to `TopMetal2`. Its Liberty
files are characterised at 1.2 V / 3.3 V / 25 °C with fast 1.32 V / 3.6 V at
−40 °C and slow 1.08 V / 3.0 V at 125 °C. They carry timing and capacitance
(`pad` pin 0.189 pF on the 4 mA bidirectional cell) and no `VOH`, `VOL`,
`VIH` or `VIL` tables. `doc/DriveStrengthSim.html` reports sink and source
currents with the pad at the opposite rail: 4.0 mA (NOM) and 2.3 mA (SLOW)
for the 4 mA cell, 17.4 mA (SLOW) for the 30 mA cell. `doc/InputPerformance.html`
simulates the input path at 10 to 200 MHz into 10 fF. It is a comparison,
not a requirement, and none of it is adopted as a limit.

### What the PDK does not publish

1. A transient safe-operating area, an absolute-maximum rating, or a failure
   current for any device.
2. Any statement that the 3.3 V devices may be run above the 3.3 V gate
   maximum, although its own I/O library is characterised to 3.6 V.
3. A capacitance or model of the bond pad.
4. Corner or mismatch models for the ESD diodes.
5. I/O electrical levels: no `VOH`, `VOL`, `VIH`, `VIL` or hysteresis figure.

Where a limit depends on one of these, the specification says so and marks
the row provisional or target.

### What the layout deck checks

`[KLT]` deck `sg13g2` at the pinned klt enforces 68 rules, among them
`TM1.a`, `TM1.b`, `TM2.a`, `TM2.b`, the `TopVia` rules, `Gat.a`, `Gat.b` and
the well rules. It declares 46 rules not enforced (`LU.a`, `LU.c`, `LU.c1`,
`LU.d`, `LU.d1`, nine `Pad` rules and 32 via and metal rules). It neither
models nor discloses `Passiv`, seal ring, metal slits, antenna,
`ThickGateOxide`, the 3.3 V gate lengths or the density rules
(klayout-tools#9998, filed 2026-12-19 from this audit). Rows `SIGN.1` and
`SIGN.3` turn that into the signoff rule: unchecked is never "clean".

## Founding proposal (PR #14)

1. **Adopt** `spec/io-ring.md` as the proposed target specification of the
   cell family: `io_gpio`, `io_ana`, `io_ana_lc`, four supply pad cells,
   `io_clamp_vddio`, four fillers and `io_corner`.
2. **45 corners with the rails paired.** Process `tt`, `ff`, `ss`, `fs`,
   `sf`; temperature −40, 25, 125 °C; three supply codes `ll`, `nn`, `hh`.
   GE.9 adds `hl` and `lh` for 75 points. Both input states are judged
   against the destination rail, `VDDIO` for the up-shifter and `VDD` for
   the down-shifter. The 1 mA settled supply-current budget applies to the
   healthy shifters and to the cold up-shifter fault in NC.4. The receiver
   thresholds and hysteresis use all 45 corners. GE.5 runs in both directions
   at `ss_125C_ll` and requires the destination to reach the expected level
   in the half-cycle following each input edge.
3. **Nominal temperature 25 °C**, the point the README draft and `[IO]` use.
4. **Mismatch Monte Carlo.** Use 1200 draws per applicable PVT point and
   resistor corner, seeded by base + draw index. GE.3, GE.4 and GE.7 use
   the four MC.3 points. GE.6 uses its nominal and fast-hot-high limits.
   ESD.9 uses the 100 nA nominal limit on the whole clamp, with its MOS
   and resistor mismatch. Diode spread is unmodelled. Every draw must
   meet its row limits. A varying MOS current alone could mask a disabled
   trigger-resistor mismatch model. MC.7 therefore requires a separate
   fixed-bias witness for each credited device family. At each ESD.9 resistor
   corner, the MOS drain currents and the trigger `rppd` current must each
   vary across enabled seeds, reproduce on replay and show zero spread in
   the matching plain control. MC.5 specifies the proposed seed-before-parse
   procedure and the replay evidence needed for ratification.
   [EE review on `e918c6c`](https://github.com/2AMLogic/sg13g2-io-ring/pull/19#issuecomment-7880198475),
   [pinned `rppd` mismatch model](https://github.com/IHP-GmbH/IHP-Open-PDK/blob/5cccb161f7492697cfa52eb14dc03beb00bdca9e/ihp-sg13g2/libs.tech/ngspice/models/resistors_mod_mismatch.lib#L169-L197).
5. **Stress waveform:** 1.3 A, 10 ns linear rise, 100 ns linear fall, stress
   window 0 to 110 ns, the waveform `extract_esd.py` already carries.
   TB.1 and TB.2 start discharged with only `VSSIO` grounded. The pad bench
   includes the separate rail clamp. To distinguish conduction from an
   unpowered rail simply charging up, require the designated return path
   to carry at least half the 71.5 nC pulse. This fraction is a proposed
   bench target. On negative pad stress the return device is the lower pad
   diode.
6. **Ceilings for the stress benches:** 4.0 V on the clamped rail and on
   `sg13_hv` gates (provisional budgets), 5.3 V on `sg13_hv` drains (the
   published minimum breakdown, a hard bound), 1.65 V on `sg13_lv` gates (the
   published maximum).
7. **Recovery and false-trigger checks** on a powered clamp: the clamp must
   let go after the pulse (TB.3) and must not fire on a 100 µs power ramp
   (TB.4). During the ramp the proposed 100 µA maximum on discharge NMOS
   channel current excludes normal charging of the timer and parasitics.
   It detects a brief turn-on even if the clamp subsequently meets the
   separate 100 nA whole-cell leakage limit at 120–130 µs. PVT.4 requires
   `res_typ`, `res_bcs` and `res_wcs` at every required point in both
   benches. Recovery has three required runs at `tt_25C_nn` and any
   additional points are informational. The 100 µs ramp has nine required
   runs across the three specified process and temperature pairs.
8. **Ring structure:** four rail nets on `TopMetal1` in fixed bands, no
   trigger bus, the rail clamp as its own pad-less cell, the four rails as the
   only nets that cross a seam.
9. **Negative controls.** A healthy pass counts only when its paired control
   gives the specified result. NC.1 opens both rail seams beside the analog
   pad in the layout and the SPICE twin, isolating it from the clamp on the
   opposite arc. The layout must detect the split and the twin must lose
   the positive discharge path. NC.2–NC.4 must also fail their designated
   checks. NC.5 applies the MC.7 enabled, replay and plain checks to every
   credited family's witness.
10. **Both analog variants include secondary protection.** The series
    `rppd` limits current from `PAD` into the secondary diodes at the
    protected pin `A`, which TB.2 monitors separately. Keep the same
    topology in `io_ana_lc` and size its devices for the tighter GE.8
    limit. Issue #1 budgets the bond pad and both ESD stages together. TB.7
    measures the complete extracted cell at `PAD` with the integrator's
    load disconnected from `A`. It records the series resistance with
    the input capacitance because the resistance also affects signal
    bandwidth into the integrator's load.

## Departures from the README draft

The README draft stays the source of every target it states. Where this
specification says more, or says something else, it is listed here.

| # | README draft | This specification | Why |
|---|---|---|---|
| 1 | "across 45 PVT corners" | 5 process × 3 temperature × 3 supply codes with `VDD` and `VDDIO` paired; 75 points on the level-shifter rows | 45 is only reachable by pairing the rails. The paired codes never stress the level shifter, so the two cross codes are added where that is the failure mode (NC.4). |
| 2 | "`V_OH` / `V_OL` at `±4 mA` / `±8 mA`" | The current is defined at the limit voltage: 4 mA or 8 mA with `VOL` ≤ 0.4 V, at every corner including `ss_125C_ll` | The README states no convention. `[IO]` names its cells by the current with the pad at the opposite rail, which is larger. By a square-law estimate, the same device carries about 0.3 times as much at `VDS` = 0.4 V as at full rail, so a 4 mA cell here is roughly what `[IO]` calls a 16 mA to 30 mA cell, and the 8 mA setting at the slow corner needs more output device than `[IO]`'s largest cell. This is an estimate, not a design; it is listed so the area target is read with it. The levels are not relaxed. |
| 3 | "Peak pad/internal gate voltage stays below `sg13_hv` transient SOA ceiling" | Explicit ceilings: 4.0 V (provisional budget) on the rail and on `sg13_hv` gates, +5.0 V / −2.0 V (provisional budget, ESD.11) on the struck pad, 5.3 V on `sg13_hv` drains, 1.65 V on `sg13_lv` gates | The PDK publishes no transient SOA. A ceiling with a number and a named basis can be checked; the phrase cannot. Disposition 4 gives the basis and scope of the provisional 4.0 V, +5.0 V and −2.0 V pulse budgets. The pad-voltage half of the README phrase is kept as ESD.11, not removed. |
| 4 | "`1.3 A` 100 ns HBM-equivalent pulse" | Rise 10 ns, fall 100 ns, peak 1.3 A, window 110 ns | "100 ns" alone does not fix a waveform. The triangular shape is what the committed extractor uses (`HBM_PEAK_A`, `HBM_RISE_S`, `HBM_DECAY_S`). `[SIB]` gf180-io-ring uses a 100 ns plateau after a 10 ns rise instead; the two are different stimuli and their records are not comparable. |
| 5 | "DC leakage ≤ 100 nA at `25 °C`" | The untriggered current from `VDDIO` to `VSSIO` through one `io_clamp_vddio`, including its trigger inverter, at `tt_25C_nn` | The row needs a cell and a pair of nodes to be measurable. |
| 6 | Rails "`VDD`, `VSS`, `VDDIO`, `VSSIO` continuous" | The same four, as four distinct nets; no trigger bus | Kept as written. Disposition 2 defines the ground returns for schematic evidence. |
| 7 | No cell for the clamp | `io_clamp_vddio` is a pad-less cell; the fallback puts it inside `io_pad_vddio` | The clamp's number follows the rail budget (`RAIL.1`), which does not follow the number of supply pads. |
| 8 | "Programmable slew & pull-up/pull-down" as stretch | One pull-down pin `PD` in the target; selectable pull and slew as stretch | The issue names a single "pull-control" pin for the target. |
| 9 | "low-cap RF/high-speed variant ≤ 150 fF documented" | `io_ana` and `io_ana_lc` have 350 fF and 150 fF budgets respectively, measured on the complete extracted cells with both protection stages | The measurement includes the secondary devices' load through the series resistor, as required by issue #1. |
| 10 | Input receiver "`V_IH <= 2.0 V`, `V_IL >= 0.8 V`" | Unchanged | Not a departure. Noted because it is stricter than `[SIB]` sky130-io-ring's 0.3 / 0.7 · `VDDIO` (0.99 V and 2.31 V at 3.3 V), and no PDK or library source was found for 0.8 V / 2.0 V. It stays a design target. |
| 11 | No geometry numbers | Pitch 80 µm, height ≤ 250 µm, opening 60 × 60 µm, rail bands | The issue asks for abutment coordinates and area and pitch targets. The values are targets or `[IO]` comparisons; the PDK limits they sit inside are cited per row. |
| 12 | No tri-state leakage, pull resistance, level-shifter level, rail drop, tap distance or signoff rows | Added (`GE.6`, `GE.7`, `GE.9`, `RAIL.1`, `LU`, `SIGN`) | The issue names tri-state leakage, and its review checklist asks that each limit carry its measurement conditions. Each added row names its basis; where a sibling has the same number, it is a published comparison. |

No README target is weakened. Two README phrases are made numeric, and those
numbers (4.0 V, +5.0 V and −2.0 V) are the ones marked provisional.

## Alternatives considered

- **75 corners on every row.** Rejected: it adds 30 runs (about 67% more)
  to the 45-point matrix of every bench, for 30 points that only matter where
  two devices of different rails contend. The cross codes are run on those rows.
- **27 °C as the nominal temperature,** the models' `tnom` and the harness
  default. Rejected: the README's leakage limits are stated at 25 °C and
  `[IO]` is characterised at 25 °C; a row whose stated condition is not a
  grid point cannot be checked on the grid.
- **A 100 ns plateau waveform,** as `gf180-io-ring`. Rejected: it would
  invalidate the extractor committed in issue #5 and the conditions written
  in issues #3 and #8.
- **The clamp inside the supply pad,** as `[IO]` does. Kept as the fallback:
  it ties the clamp count to the supply-pad count.
- **A shared trigger bus.** Rejected: it adds a fifth ring-wide net whose
  interruption would silently disable every clamp downstream of the break,
  and it is the kind of fault the ring continuity check exists to catch.
- **Three-sigma Monte Carlo criterion** (mean ± 3 sigma inside the limit).
  Kept as the fallback. The zero-failure rule is stricter and can be stated
  before any result exists; the record carries the statistics a later
  revision would need.
- **300 Monte Carlo draws.** Rejected: `sg13g2-bandgap` found 300 too few
  for a 95 % confidence statement about three sigma.
- **One ground net,** as `sky130-io-ring` decided. The #17 amendment
  retains two pins for the schematic fixtures (disposition 2).
- **`sg13g2_esd.lib` diodes as the pad diodes.** Rejected as the target: the
  layout deck cannot recognise them, so a layout using them would not compare.
  Kept as the fallback.
- **Fixing the trigger time constant here.** Rejected: two benches bound it,
  and a number without a design behind it would be invented.

## Disposition of the proposal's open questions

1. **High supply and gate bias (SUP.2, ESD.6).** Retain the README's
   3.63 V external I/O corner for #7 and #8. The PDK publishes a 3.3 V VGS
   maximum at 27 °C for the SUP.4 lengths. The 3.6 V Liberty corner in
   `[IO]` supplies no higher device rating. Replace the proposal's
   all-bench 4.0 V HV gate allowance with a **3.30 V normal-operation**
   bound on both |VGS| and |VGD| at every temperature, still proposed.
   At `ff_125C_hh` in GE.6, a ground-referenced off output NMOS with
   drain at 3.63 V has VGS = 0 V and VGD = −3.63 V. The latter exceeds
   3.30 V by 0.33 V. Similarly, a clamp inverter powered directly from
   3.63 V can impose the full rail differential on a device. The current
   topology has no demonstrated bias or isolation circuit to resolve either
   case. #7 and #8 must document the actual bias/protection implementation
   and per-device differential extrema in all applicable operating states,
   including pad forced high, switching, standby and the 3.63 V ramp.
   The gate limit, direct-drain topology and related performance rows
   remain proposed until that evidence receives EE review. Ratify SUP.2
   only as a stimulus definition.

   PVT.3 retains its three paired codes. GE.5 still requires 50 MHz into
   20 pF in both directions at `ss_125C_ll` (1.08 V core, 2.97 V I/O).
   GE.9 uses all 75 points including `hl` and `lh`. Its cold contention
   control NC.4 uses `sf_m40C_hl` (1.08 V core, 3.63 V I/O) and checks
   settled logic level and current after 1 µs. TB.4 ramps to 3.63 V under
   the normal gate limit. Reducing the external range would remove coverage
   that #7 requests and would require revising these conditions together.
2. **Ground returns (SUP.6).** Keep distinct `VSS` and `VSSIO` pins and
   common-substrate coupling in the cell. Both powered GPIO bench references
   sit at 0 V. Only `VSSIO` is driven in TB.1/TB.2, so the fixture cannot
   return pulse current through an artificial ground strap. Package bonding
   remains an integrator decision.
3. **GPIO secondary protection and core rail (ESD.1, TB.2).** Use a
   resistor to the HV receiver gate and a local diode pair returning to
   the I/O rails. `[IO]` CDL instantiates `SecondaryProtection` with
   `iovss` and `iovdd`. The protected node and the struck pad are measured
   separately. Omit a core-rail clamp in this fixture and record the floating
   core supply differential. Device stress in the receiver still counts
   against ESD.6–ESD.8. Whole-chip core-rail protection remains open.
4. **Provisional pulse budgets (ESD.5, ESD.6, ESD.11).** Retain 4.0 V
   at the clamp terminals for TB.1 and positive TB.2, and 4.0 V on HV
   gate differentials only during the ESD.4 pulse in TB.1–TB.3. The
   sibling-derived factor 1.2 × 3.3 V rounds to 4.0 V. For the TB.2 struck
   pad, retain +5.0 V for a positive strike (rail budget plus one diode
   drop) and −2.0 V for a negative strike (lower diode and return drop).
   These candidate simulation budgets remain proposed. The PDK supplies no
   transient SOA, and the diode voltage depends on conduction current,
   device area and return resistance. The positive TB.2 strike drives
   the upper `dpantenna` in forward bias. Its model omits forward bipolar
   action, so current division and pad peaks lack high-current validation
   (§6.1). #7 and #8 must supply the modeled pulse traces before the
   budgets can be ratified. ESD.7 uses the 5.3 V process-control breakdown
   magnitude as a design bound. ESD.8 extends the published LV VGS limit at
   125 °C to both gate differentials across the benches. For TB.3, the rail peak is
   informational. A TB.3 pass requires both the 5–6 µs recovery-current
   check and the device-terminal checks. Report the row and measured
   excursion for a failure, including which limits have a provisional
   basis. Passing these checks supports only the modeled waveform and
   fixture (§6.1, ESD.10).
5. **The rail drop budget** (`RAIL.1`, 0.5 V). It sets how many clamp cells a
   ring needs. Arithmetic from `RAIL.1`: a 30 µm `TopMetal1` rail at 21 mΩ/sq
   is 0.70 Ω/mm and drops 0.91 V/mm at 1.3 A, so the 0.5 V budget allows at
   most 0.55 mm between a pad's ESD diode and the nearest clamp. If the
   farthest pad sits half a clamp spacing from its clamp, that is one clamp
   per 1.1 mm of ring. This assumes the whole pulse current flows one way
   along one rail; splitting it both ways around a closed ring would relax it,
   and no row claims that. A wider or stacked rail changes the arithmetic.
6. **Drive strength and area** (departure 2). If the 8 mA setting proves too
   large for the 80 × 250 µm target cell at the slow corner, the choice is
   between a taller cell and a weaker strong setting; that is a spec change
   by decision record, never a silent one.
7. **Rules no deck checks** (`SIGN.1`, `SIGN.3`): a written procedure is the
   proposed stand-in until the deck models or discloses them.
8. **Diode spread.** The ESD diodes are typical-only in the models, so no ESD
   record can speak to diode process spread.

9. **Timer capacitor coverage (PVT.4, EE F5).** The founding matrix varied
   R with `cap_typ` fixed, even though RC controls the trigger. Propose
   `cap_cmim` for the timing device in ESD.3 and cross all three resistor
   sections with all three capacitor sections at each TB.1–TB.4 point.
   Multiplying the two ±10 % factors gives a first-order estimate of
   0.81–1.21× nominal RC. The pinned MIM model scales the area coefficient
   and holds the perimeter coefficient fixed, so the capacitance range
   depends on device geometry. [Pinned IHP capacitor model](https://github.com/IHP-GmbH/IHP-Open-PDK/blob/5cccb161f7492697cfa52eb14dc03beb00bdca9e/ihp-sg13g2/libs.tech/ngspice/models/capacitors_mod.lib#L45-L61)

   Use the nine model pairs for the timing sweep. The proposed MIM matrix
   calls for 135 TB.1 runs, 27 TB.2 runs per polarity
   per pad cell, 9 TB.3 runs and 27 TB.4 runs. The original counts (45,
   9 per polarity per cell, 3 and 9) belong to the founding proposal.
   #8 must name the actual capacitor, model and dimensions and provide the
   full applicable timing sweep. For a different device, document the model's
   capacitance extremes and coverage or justify typical-only capacitance
   and state its coverage limit. Keep PVT.4 proposed pending that evidence.

Questions 5–7 remain for physical implementation. #7 must characterize both
drive settings in schematic simulation, and #8 tests one clamp at its
terminals. Neither bench establishes clamp spacing or layout signoff.
For question 8, both issues report the typical-only diode assumption.
There is no silicon ESD qualification or statistical coverage of diode
spread. Cite the merged stimuli/methods revision in characterization and
cite the later evidence-backed ratification before accepting the cells.

## Evidence handoff for issues 7 and 8

#17 owns ratification of the simulation stimuli and methods and of the
remaining evidence-dependent rows. The partial ratification is one
increment of #17. It stays open through the follow-up ratification.

1. Merge the partial ratification of stimuli and methods after the EE and
   market keys and operator approve the same head. #17 records the
   remaining row statuses in both specification tables.
2. Use the merged stimuli and methods and the listed proposed topology and
   performance targets for exploratory implementation and simulation in #7
   and #8, subject to the operator's decision on their staged acceptance.
   The existing #7 operator decision and #8 dependency need to reflect
   this sequence. Their initial evidence milestone depends on the merged
   partial ratification and operator authorization. Final acceptance
   depends on the subsequent evidence-based ratification tracked by #17.
   #8 supplies the clamp netlist for the combined GPIO TB.2 bench in #7.
   Merge the initial netlist and evidence PRs with non-closing links to
   these issues so they remain open through the later ratification and
   acceptance steps. If proposed limits fail, record the failure and the proposed
   correction for review.
3. Commit the following evidence with the design issues. Each record
   identifies the DUT netlist hash, simulator/OSDI and PDK revisions,
   runnable deck and commands, corner selections, measured values, failures
   and paired controls. Record device dimensions, body ties, diode polarity,
   receiver returns and shifter connections (EE F1, F7).

   - **#7 (EE F1–F4, F6–F7).** Document the output-bias/protection solution
     and gate/drain/source/body potentials, including GE.6 pad forced high.
     Report DC drive at both currents (8 mA and 0.4 V imply at most 50 Ω
     effective sink resistance), Schmitt ramps, leakage, pull resistance,
     both GE.5 directions at `ss_125C_ll`, and the 75-point GE.9 sweep in
     both states including NC.4. Run TB.2 in both polarities with the
     clamp from #8 and record charge, rail/pad/terminal extrema and NC.3.
     Apply the §6.1 forward-diode limitation when reporting TB.2 results.
     Run the GE.3/GE.4/GE.6/GE.7 row-specific 1200-draw matrix and NC.5.
   - **#8 (EE F1–F2, F4–F7).** Document the transistor-level bias and
     protection, timer capacitor and RC sizing. Run TB.1 path-charge and
     voltage checks, TB.3 pulse/recovery and TB.4 ramp traces and ESD.9
     standby, with the applicable PVT.4 R/C cross, NC.2 and NC.3. Include
     the ESD.9 1200-draw matrix per required resistor corner and NC.5.
   - **Market evidence (#19 market review F1–F6).** At the low rail,
     proposed GE.2 gives 2.376 V at −8 mA. For a receiver with the proposed
     GE.3 2.0 V high threshold, this implies 0.376 V high-level margin;
     record the measured margin and identify any intended external
     receiver's VIH requirement separately. Document the always-on input,
     pull-down-only control, 20–60 kΩ midrail resistance and 200 mV
     hysteresis target as the proposed feature and noise-margin tradeoffs.
     Publish both 50 MHz paths separately from the cold contention check,
     4/8 mA loaded levels with gate margins, pulse voltage traces and
     standby current. Retain ESD.10 and §6.1 for qualification scope.
   - **Seed replay (EE review on `093d385`, F2–F3).** Commit the deck,
     commands, model and toolchain pins and measurement outputs required
     by MC.5. At each point and resistor corner, record the DUT instance,
     fixed biases and per-seed values for every MC.7 family witness,
     including the trigger `rppd` for ESD.9. Include the fixed-seed
     replays and matching plain-model controls.
4. Use #17 to track the evidence-backed ratification of the remaining rows.
   Cite the committed evidence in the ratifying PRs. Record revised targets,
   with EE review, market review and operator approval on each status-bearing
   head and a passing `2am/ratification`. Final acceptance of #7 and #8
   requires the applicable merged ratified rows and passing evidence
   against those rows. Add evidence if the approved conditions change.
   Close #17 after the remaining applicable rows are ratified.

## Consequences

- `spec/io-ring.md` is the reference for the cell family, the rail contract,
  the corner set, the Monte Carlo policy, the benches and the negative
  controls. A change to any row is a new decision record or a marked
  amendment of this one.
- The simulation harness gains a block-specific extension when the first
  testbench lands: two paired supply rails, the 25 °C point, the resistor
  and capacitor corners, and seeded Monte Carlo. These are block-specific
  additions in the cell benches.
- `layout/check_mini_ring.py ring` is the bench for `RAIL.2` and `NC.1` once
  the cells exist; its reference netlist must declare all four rails.
- The deck-coverage gap is recorded upstream as klayout-tools#9998. Until it
  is answered, signoff carries a "not checked" list.
- PR #14 closed #1 with the founding proposal. The partial ratification
  of stimuli and methods for #7 and #8 takes effect when its PR merges.
  #17 remains open for the remaining rows in the evidence handoff above.

## PDK-independent part

The row structure (target, fallback, stretch, basis, measurement); the cell
family's functions; four rails as the only seam-crossing nets with fixed bands
and rotations only; rails paired in the evidence matrix with cross codes on
the level-shifter rows; the Monte Carlo policy; the bench set and the five
negative controls; the rule that unchecked is never clean.

## PDK-specific part

Every voltage, length, current density, rule identifier and corner name; the
device choices (`sg13_hv`, `sg13_lv`, `dantenna`, `dpantenna`); the two
provisional ceilings, which are tied to the 3.3 V nominal; and every cited
limit in the table above.
