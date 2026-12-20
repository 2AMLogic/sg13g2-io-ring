# sg13g2 I/O ring target specification

**Status: RATIFIED on merge for the simulation stimuli and statistical methods
listed below.** Circuit topology, device limits and performance targets
remain proposed pending evidence. All other cells, rows and layout
requirements remain proposed. The SUP.2 high rail defines a simulation
stimulus, with operating feasibility open under ESD.6. Use the target
column for characterization and report the margin to each proposed bound.
Fallback and stretch values require a separate decision before they can
replace a target.

| Applies to | Ratified on merge | Proposed pending circuit evidence |
|---|---|---|
| GPIO (#7) | Shared stimuli and methods below | §1 `io_gpio` schematic topology, SUP.4–SUP.7, GF.1–GF.5, GE.1–GE.7, GE.9, LU.1, ESD.1 and the GPIO application of ESD.2–ESD.3, ESD.5–ESD.8 and ESD.11 in TB.2 with the standalone clamp. TB.2, TB.5–TB.6 (including ESD.6–ESD.8 in the powered GPIO benches) and NC.3–NC.5. |
| Standalone clamp (#8) | Shared stimuli and methods below | §1 `io_clamp_vddio` schematic topology, applicable SUP.4–SUP.6, ESD.2–ESD.3, ESD.5–ESD.9, TB.1, TB.3–TB.4 and NC.2–NC.3, NC.5. SUP.5 and ESD.8 apply to any LV devices present. |
| Both | SUP.1–SUP.3 as simulation stimuli, ESD.4 pulse, ESD.10 and §6.1 model limitations, PVT.1–PVT.3 and PVT.5–PVT.6, MC.1–MC.4 and MC.6–MC.7 as statistical methods including the §7.1 point selection | PVT.4 passive-corner coverage, MC.5 seed procedure pending simulator replay, §7.1 numerical limits and row-specific passive corners, §8 fixtures, measurement and pass limits, and §8.1 paired-control fixtures and criteria. |

The status takes effect when the independently reviewed and operator-ratified
head merges with a passing `2am/ratification` check. For the dispositions
and questions left open, see [DR-0001](decision-records/DR-0001-target-spec.md#partial-ratification-for-issues-7-and-8).
The implementation evidence and subsequent review sequence are defined in
[the evidence handoff](decision-records/DR-0001-target-spec.md#evidence-handoff-for-issues-7-and-8).

Every number here is a **design target**, not a result and not a rating. **No
cell is ESD-rated or qualified, and none will be called so before measured
silicon.**

## How to read a row

Each row gives **target / fallback / stretch** with a rationale. "—" means the
column is intentionally empty. Every limit names its measurement conditions.
The **basis** column says where the number comes from, one of:

- **PDK** — a requirement, rating or limit published in the PDK documents or
  models, cited by revision and section.
- **published** — a published comparison: the PDK's own I/O library or a
  sibling canary's ratified or proposed spec. It justifies the choice; it is
  not a requirement on this design.
- **target** — a design target chosen here. No published source was found for
  the number inside the PDK; the rationale says why it is what it is.

A row whose basis is a mixture names each part. A target marked
**provisional** uses a numerical budget for which the PDK supplies no
transient rating. Ratifying a budget makes it a simulation acceptance
criterion. Its source basis stays provisional. ESD.5, the pulse allowance
in ESD.6 and ESD.11 remain proposed in this amendment.

## Sources

| Tag | Source |
|---|---|
| `[PS]` | IHP SG13G2 open source Process Specification Rev. 1.2 (2023-12-20), `libs.doc/doc/SG13G2_os_process_spec.pdf`, sha256 `974d505886ee62932a50c52c22fbc290db4a70d8a7ce129c0ca8d7934aee160e` |
| `[LR]` | IHP SG13G2 open source Layout Rules Rev. 0.4 (2024-12-19), `libs.doc/doc/SG13G2_os_layout_rules.pdf`, sha256 `66125e97386dd88ed058b50f4f8e8814c9633069e4060c2b19459d3e3e6450a2` |
| `[MODEL]` | ngspice model libraries of the same PDK: `libs.tech/ngspice/models/` (`cornerMOSlv.lib`, `cornerMOShv.lib`, `cornerRES.lib`, `cornerCAP.lib`, `capacitors_mod.lib`, `cornerDIO.lib`, `diodes.lib`, `sg13g2_esd.lib`, `sg13g2_bondpad.lib`, `sg13g2_mos*_mismatch.lib`) |
| `[IO]` | The PDK's own I/O library `libs.ref/sg13g2_io` (generated from c4m-pdk-ihpsg13g2 v0.0.4, plus contributed Liberty files): `lef/sg13g2_io.lef`, `cdl/sg13g2_io.cdl`, `lib/sg13g2_io_*.lib`, `doc/DriveStrengthSim.html`, `doc/InputPerformance.html` |
| `[KLT]` | `klt deck info` and `klt deck rules` for deck `sg13g2`, run 2026-12-19 on the pinned klt `c3e630d2` (`layout/toolchain.json`); deck content hash `sha256:bcfa8067d9f73bdf8a5918df39d0209799a1b422e7191274f401bd5e8b01d208` |
| `[SIB]` | `2AMLogic/sky130-io-ring` `spec/io-ring.md` at `9f40317`; `2AMLogic/gf180-io-ring` `spec/` at `fb081ed` (DR-0002, DR-0003, DR-0006, DR-0008); `2AMLogic/sg13g2-bandgap` `sim/closed-loop-vref-mc/README.md` at `922088e1` |
| `[HARNESS]` | This repository: `sim/harness/` (issue #5's `extract_esd.py`) and `layout/check_mini_ring.py` (issue #6) |

**PDK inspected:** IHP-Open-PDK release v0.3.0, commit `5cccb161f7492697cfa52eb14dc03beb00bdca9e`
(`.fetched-version` 0.3.0; the same commit klt's deck provenance names).
`[PS]`, `[LR]` and `[MODEL]` were read from that tree on 2026-12-19; `[IO]`
was read from the same tree. Device characterization and layout verification
belong to the implementation benches.
The PDK pin for this repository's simulation is a separate issue.

## 1. Cell family

| Cell | Function | Pad | Rails passed | Devices |
|---|---|---|---|---|
| `io_gpio` | Bidirectional digital GPIO. Core-side pins `DOUT`, `OE`, `DIN`, `PD`, `DRV` (1.2 V); bond pad `PAD` (3.3 V domain) | 60 × 60 µm opening | `VSSIO`, `VDDIO`, `VSS`, `VDD` | Primary and secondary ESD stages (ESD.1); `sg13_hv` on every pad-facing node; `sg13_lv` only on the core side of the level shifters |
| `io_ana` | Passive analog pass-through from `PAD` through a series resistor to core-side pin `A` | 60 × 60 µm opening | all four | Primary diodes at `PAD` and secondary diodes at `A` (ESD.1) |
| `io_ana_lc` | Lower-capacitance variant with the same connectivity as `io_ana` | 60 × 60 µm opening | all four | Both ESD stages (ESD.1), sized for the tighter GE.8 budget |
| `io_pad_vddio`, `io_pad_vssio` | I/O supply pads: pad plate strapped to the named rail | 60 × 60 µm opening | all four | none: no pad-protection diodes (ESD.1 does not apply) |
| `io_pad_vdd`, `io_pad_vss` | Core supply pads: pad plate strapped to the named rail | 60 × 60 µm opening | all four | none: no pad-protection diodes (ESD.1 does not apply) |
| `io_clamp_vddio` | Active RC-triggered rail clamp between `VDDIO` and `VSSIO`; self-triggered, no trigger bus; width a positive multiple of 5 µm (CELL.14) | none | all four | `sg13_hv` |
| `io_fill_05`, `io_fill_10`, `io_fill_20`, `io_fill_50` | Spacer / filler cells 5, 10, 20 and 50 µm wide; rails only | none | all four | none (well and substrate ties allowed) |
| `io_corner` | 90-degree corner, 250 × 250 µm; turns all four rails; no pad | none | all four | none (ties allowed) |

Decisions behind this table, with the alternatives, are in DR-0001. Two of
them fix the table's shape: the rail clamp is its own pad-less cell, so its
number follows the rail budget (row `RAIL.1`) rather than the number of
supply pads; and every clamp triggers itself, so the ring has **no trigger
bus**. The four rails are the only nets that cross a cell seam.

The schematic fixtures for #7 and #8 omit a core `VDD`–`VSS` clamp.
Core-rail protection for a complete chip remains an integration decision.
ESD.10 defines the scope of the ESD evidence.

## 2. Supplies and devices

| id | parameter | target | fallback | stretch | basis | rationale |
|---|---|---|---|---|---|---|
| SUP.1 | Core supply `VDD` | 1.2 V ± 10 %: 1.08 / 1.20 / 1.32 V | — | — | PDK | `[PS]` §1: a thin gate oxide for the 1.2 V digital logic. `[IO]` Liberty `voltage_map (vdd, 1.2)`, corners at 1.08 V and 1.32 V. README draft row. |
| SUP.2 | I/O supply `VDDIO` | 3.3 V ± 10 % at the rail terminals, 2.97 / 3.30 / 3.63 V. Check each HV gate differential separately per ESD.6. The 3.63 V level is a stimulus pending device-bias evidence | — | — | PDK, published, target | `[PS]` §1 specifies the 3.3 V supply. `[IO]` Liberty has 3.0 V and 3.6 V corners. The wider ±10 % rail range is the README design target. |
| SUP.3 | Operating temperature | −40 °C to 125 °C | — | — | PDK | `[PS]` §1.2: coefficients are extracted for −40 °C < T < 125 °C. |
| SUP.4 | Pad-facing devices | `sg13_hv_nmos` with L ≥ 0.6 µm and `sg13_hv_pmos` with L ≥ 0.5 µm on every node that can see `PAD` or `VDDIO` | — | — | PDK | `[PS]` §2.4 states the 3.3 V maximum gate voltage for HV-NMOS "for LG ≥ 0,6 µm" and §2.5 for HV-PMOS "for LG ≥ 0,5 µm". `[LR]` §6.8 recommends I/O MOS channel length ≥ 0.36 µm; the drawn minimum is `Gat.a3` 0.45 µm and `Gat.a4` 0.40 µm (`[LR]` §5.8). The longer of each pair is kept. |
| SUP.5 | Core-side devices | `sg13_lv_nmos`, `sg13_lv_pmos` behind the level shifter, magnitudes of gate-source and gate-drain voltages ≤ 1.65 V in every bench of §8 | — | — | PDK, target | `[PS]` §2.1, §2.2: "VGS ≤ 1,65 V @ 125°C" for both 1.2 V devices. The VGD limit and extension across the temperature matrix are design targets. |
| SUP.6 | Ground nets | `VSS` and `VSSIO` are two rail nets, each with its own pad cell and bus strip; inside the ring cells they are joined only through the common p-substrate | One ground net | — | target | README draft and issue #1 name four rails, and `check_mini_ring.py` checks all four. The substrate is common (`[LR]` §8.2), so the two are not isolated; whether they are bonded together is the integrator's choice. For powered GPIO benches reference both supplies to 0 V at their respective ground pins. TB.2 uses the unpowered fixture in §8. |
| SUP.7 | ESD diodes | Pad to `VDDIO`: `dpantenna`. `VSSIO` to pad: `dantenna`. Both drawn as those device primitives | `sg13g2_esd.lib` `diodevdd_*` / `diodevss_*` | — | PDK | `[MODEL]` `diodes.lib` defines `dantenna` and `dpantenna` with `l`, `w` parameters. `[KLT]` lists exactly `dantenna` and `dpantenna` as device classes, so those two extract and compare; the `sg13g2_esd.lib` diodes have no layout class (klayout-tools#3854, since closed; the deck still exposes no diode layout class beyond those two). |

## 3. GPIO function

| id | parameter | target | fallback | stretch | basis | rationale |
|---|---|---|---|---|---|---|
| GF.1 | Output enable | `OE` high enables the driver; `OE` low leaves `PAD` high-impedance | — | — | target | README: bidirectional. |
| GF.2 | Drive strength | Two settings, `4 mA` and `8 mA`, selected by a core-side pin `DRV` | Fixed 4 mA only | — | target | README draft: "±4 mA / ±8 mA programmable". |
| GF.3 | Receiver | Always enabled; `DIN` follows `PAD` through a Schmitt receiver | — | — | target | No input-enable pin in the README draft. |
| GF.4 | Pull | One weak pull-down, on when `PD` is high and `OE` is low | — | Selectable pull-up and pull-down; slew control | target | README draft stretch: "Programmable slew & pull-up/pull-down". The target keeps the single "pull-control" pin the issue names. |
| GF.5 | Level shifting | 1.2 V to 3.3 V on the output path and 3.3 V to 1.2 V on the input path, inside the cell | — | — | PDK | Follows from SUP.1, SUP.2 and SUP.5: no `sg13_lv` gate may see `VDDIO`. `[IO]` `LevelUp` / `LevelDown` do the same. |

## 4. GPIO and analog electrical targets

Corners are named in §7. "All 45 corners" means every point of the 45-corner
matrix passes.

| id | parameter | target | fallback | stretch | basis | rationale and measurement |
|---|---|---|---|---|---|---|
| GE.1 | Output low level | `VOL` ≤ 0.4 V at `IOL` = 4 mA (weak) and 8 mA (strong), all 45 corners | 2 mA at the same levels | — | target | README draft. Measurement: current forced into `PAD`, supplies at the corner, voltage read after 1 µs. Slow, hot, low supplies is the worst case. `[IO]` `DriveStrengthSim.html` is the published comparison, in a different convention: its 4 mA cell sinks 4.0 mA in the NOM corner and 2.3 mA in SLOW with the pad held at the full I/O rail, a saturation current. This row fixes the current at `VOL` = 0.4 V instead, in the linear region, where the same device carries a few times less (DR-0001, departure 2). |
| GE.2 | Output high level | `VOH` ≥ 0.8 · `VDDIO` at `IOH` = −4 mA (weak) and −8 mA (strong), all 45 corners | −2 mA at the same level | — | target | README draft. Measurement as GE.1. 0.8 · 3.3 V = 2.64 V; at the low corner 2.376 V. |
| GE.3 | Input thresholds | `VIH` ≤ 2.0 V and `VIL` ≥ 0.8 V, all 45 corners | — | — | target | README draft. Measurement: `PAD` ramped 0 → `VDDIO` → 0 over 1 ms; thresholds at the 50 % crossings of `DIN`; `VIH` is the largest and `VIL` the smallest over the corners. Statistical (MC.1). `[SIB]` sky130-io-ring uses 0.3 / 0.7 · VDDIO instead, which is looser here: 0.7 · 3.3 V = 2.31 V. |
| GE.4 | Input hysteresis | `VIH` − `VIL` ≥ 200 mV at each of the 45 corners | — | — | target | README draft. Measurement as GE.3; the smallest difference over the corners is the result. Statistical (MC.1). |
| GE.5 | Maximum toggle rate | 50 MHz into 20 pF, output path (`DOUT` to `PAD`) and input path (`PAD` to `DIN`), at `ss_125C_ll` | 25 MHz | 100 MHz | target, published | Apply the edge-by-edge measurement below. `[IO]` `InputPerformance.html` simulates its input path at 10 to 200 MHz into 10 fF. |
| GE.6 | Tri-state leakage | `OE` low, `PD` low, `PAD` forced to 0, `VDDIO` / 2 and `VDDIO`: \|I_PAD\| ≤ 100 nA at `tt_25C_nn` and ≤ 1 µA at `ff_125C_hh` | ≤ 1 µA at `tt_25C_nn` | — | target, published | The issue names tri-state leakage; the README draft has no row. Numbers as `[SIB]` sky130-io-ring GE.6. Statistical (MC.1). |
| GE.7 | Pull resistance | 20 kΩ to 60 kΩ with `PAD` at `VDDIO` / 2, `OE` low and `PD` high, all 45 corners, at `res_typ`, `res_bcs` and `res_wcs` | 10 kΩ to 100 kΩ | — | target, published | Needed to make GF.4 checkable. Numbers as `[SIB]` sky130-io-ring GE.10. Statistical (MC.1). |
| GE.8 | Analog pass-through capacitance | Total input capacitance at `PAD` with the extracted bond pad and both ESD stages fitted (TB.7) is ≤ 350 fF for `io_ana` and ≤ 150 fF for `io_ana_lc` | — | ≤ 100 fF | target, published | README draft and issue #1. `[IO]` Liberty gives 0.189 pF for the `pad` pin of its 4 mA bidirectional cell. At 13 aF/µm² (`[PS]` §2.17), a 66 × 66 µm `TopMetal2` plate over a full `TopMetal1` plane contributes about 57 fF. TB.7 measures the complete cell with its interconnect and bias-dependent diode capacitance. |
| GE.9 | Level-shifter logic and contention | For both paths in GF.5, a low input must give an output ≤ 0.1 · Vdest and a high input an output ≥ 0.9 · Vdest. In either state each supply must deliver ≤ 1 mA in magnitude to the shifter under test | — | — | target | Drive the input from ground to its source rail and back. Read the functional output relative to its local ground and the shifter's supply currents 1 µs after each transition, with its normal gate load and no external DC load. Vdest is `VDDIO` on the output path and `VDD` on the receiver path. The 1 mA static budget detects a pull-up fighting a pull-down (NC.4). Run all 75 points of §7. |

**GE.5 toggle measurement.** Use a 50 MHz square wave with 50 % duty cycle
and connect 20 pF from `PAD` to `VSSIO`. At `ss_125C_ll`, `VDDIO` is
2.97 V and `VDD` is 1.08 V. In each direction, time the stimulus edges
at 50 % of the source rail. After 20 complete periods, check 80 consecutive
periods. The destination must cross up to at least 90 % of its supply
after each rising stimulus edge and before the next falling edge. It must
cross down to at most 10 % after each falling stimulus edge and before the
next rising edge. A missing crossing in either half-cycle fails the run.

- **Output path.** Set `OE` high and select the strong `DRV` setting. Drive
  `DOUT` from `VSS` to `VDD` with rise and fall times ≤ 1 ns between the
  10 % and 90 % levels. Check `PAD` relative to `VSSIO` against 2.673 V
  high and 0.297 V low.
- **Input path.** Set `OE` and `PD` low. Drive `PAD` from `VSSIO` to
  `VDDIO` with rise and fall times ≤ 2 ns between the 10 % and 90 %
  levels, with the 20 pF attached. Check `DIN` relative to `VSS` against
  0.972 V high and 0.108 V low, with no external load on `DIN`.

## 5. Ring geometry and abutment

Coordinates are in µm in the **cell frame**: the origin is the cell's corner
at the die edge, x runs along the ring (the pitch), y runs from the die edge
(y = 0) toward the core (y = cell height). Cells on other edges are rotated
copies of the same frame, never mirrored.

| id | parameter | target | fallback | stretch | basis | rationale |
|---|---|---|---|---|---|---|
| CELL.1 | Pad pitch | 80 µm for every pad cell | 100 µm | 60 µm, which needs a revised abutment contract: with CELL.4 the openings touch and the 66 µm plates overlap by 6 µm | published | `[IO]` LEF: every pad cell is `SIZE 80.000 BY 180.000`. `[SIB]` sky130-io-ring CELL.2 is 80 µm, gf180-io-ring 75 µm. |
| CELL.2 | Cell height | ≤ 250 µm | ≤ 300 µm | ≤ 200 µm, which needs a revised abutment contract: the CELL.8 `VDD` band at y = 235–245 µm lies outside the cell | target, published | `target`: no source fixes it. `[IO]` reaches 180 µm with its rails interleaved between pads, which is why 200 µm is the stretch. `[SIB]` sky130-io-ring: ≤ 200 µm target, ≤ 250 µm fallback. |
| CELL.3 | Cell area | 0.020 mm² per pad cell at the target pitch and height (80 × 250 µm) | — | 0.016 mm² | target | Follows from CELL.1 and CELL.2. `README.md`'s status line reports the as-built area once a layout exists; this row is its bound. `[IO]` is 0.0144 mm². |
| CELL.4 | Bond-pad opening | Square 60 × 60 µm passivation opening in `TopMetal2`; `TopMetal2` plate 66 × 66 µm (3 µm enclosure) | 50 × 50 µm | — | PDK, target | Size is a `target`. Limits are PDK: `Pad.aR` 30 µm minimum recommended width and `Pad.a1` 150 µm maximum (`[LR]` §6.9); `Pas.c` 2.10 µm minimum `TopMetal2` enclosure of `Passiv` (`[LR]` §5.27). |
| CELL.5 | Pad spacing | 20 µm between openings of neighbouring pad cells | — | — | PDK, target | Value is a `target` (pitch minus opening). Limits: `Pad.bR` 8.40 µm minimum recommended pad space, `Pas.b` 3.50 µm minimum `Passiv` space (`[LR]` §6.9, §5.27). |
| CELL.6 | Pad keep-out | No `Activ` within 11.2 µm of the opening; no device and no `TopVia2` under the opening | — | — | PDK | `Pad.d1R`, `Pad.jR`, `Pad.kR` are the PDK's recommended rules (`[LR]` §6.9): components under a pad are damaged by mechanical stress, and `TopVia2` may be damaged in packaging. |
| CELL.7 | Rail layer and widths | All four rails on `TopMetal1`, spanning x = 0 to the cell width: `VSSIO` 30 µm, `VDDIO` 30 µm, `VSS` 10 µm, `VDD` 10 µm | `VSS` and `VDD` on `Metal5` | Rails also on `TopMetal2` | PDK, target | Widths are `target`s. 30 µm is the widest metal that needs no slit (`Slt.c`, `[LR]` §7.3). Limits: `TM1.a` 1.64 µm minimum width, `TM1.b` 1.64 µm minimum space (`[LR]` §5.22). Electromigration: 15 mA/µm for `TopMetal1`, 11 years at 105 °C (`[PS]` §2.15), so 450 mA and 150 mA. `[IO]` runs 18 µm `TopMetal1` core rails. |
| CELL.8 | Rail bands | `VSSIO` y = 150 to 180, `VDDIO` y = 185 to 215, `VSS` y = 220 to 230, `VDD` y = 235 to 245; pad zone y = 0 to 95; circuit zone y = 95 to 150; core-side signal pins y = 245 to 250 | — | — | target | The abutment contract. The same bands in every cell, at both edges of every seam, is what makes abutting cells one conductor. 5 µm gaps exceed `TM1.b`. |
| CELL.9 | Seam rule | Each rail rectangle runs to x = 0 and to x = cell width in every cell, on the same layer and the same band, with no gap and no overlap; only the four rails cross a seam | — | — | target | Continuity is by abutment on `TopMetal1`; no seam via. |
| CELL.10 | Corner cell | 250 × 250 µm. Each rail enters on one edge at its band offset from the die edge and leaves on the perpendicular edge at the same offset, joined by a 45-degree mitre | — | — | PDK, target | Band offsets are the same on both edges, so a corner closes every rail. 45-degree mitres are allowed: metals may use 90, 135, 180, 225 and 270 degrees and no acute angle under 87 degrees (`[LR]` §3.1). |
| CELL.11 | Grid | Cell edges, rail bands and pad centres on the 0.005 µm grid; pitch, heights and band edges whole µm | — | — | PDK | All features are on a 5 nm grid (`[LR]` §3.1). |
| CELL.12 | Filler widths | 5, 10, 20 and 50 µm | 5 and 20 µm | — | published, PDK | `[IO]` offers 5, 10, 20 and 50 µm fillers (and 1 and 2 µm). A cell narrower than 1.64 µm cannot hold a `TopMetal1` rail that passes `TM1.a` on its own, and every cell here passes DRC alone. Any side that is a multiple of 5 µm fills. |
| CELL.13 | Core-side connection | Signal pins reach the core edge y = 250 on `Metal2`; rails connect to the core through `TopVia1` (0.42 µm, 0.10 µm `Metal5` enclosure, 0.42 µm `TopMetal1` enclosure) | — | — | PDK | `TV1.a`, `TV1.c`, `TV1.d` (`[LR]` §5.21). |
| CELL.14 | Clamp width | `io_clamp_vddio` is a positive multiple of 5 µm wide; the final width stays open for clamp sizing | — | — | target | Pad cells (CELL.1) and the 250 µm corners (CELL.10) are multiples of 5 µm, and the CELL.12 fillers are 5, 10, 20 and 50 µm. A clamp width that is a multiple of 5 µm keeps both sides of TB.8 closable by fillers; a width such as 81 µm would leave a gap (for example 39 µm on a 200 µm span) that no combination of fillers can fill. Whole-µm pitches (CELL.11) alone do not guarantee this. |

A rail's DC current capacity and its voltage drop under the ESD pulse are
separate concerns; the second has its own row:

| id | parameter | target | fallback | stretch | basis | rationale and measurement |
|---|---|---|---|---|---|---|
| RAIL.1 | Rail drop under the ESD pulse | ≤ 0.5 V on `VDDIO` between the cell's endpoint and the nearest `io_clamp_vddio`, at 1.3 A. Endpoint: for `io_gpio`, `io_ana` and `io_ana_lc`, the `VDDIO` terminal of the upper pad diode; for `io_pad_vddio`, the point where the pad-plate strap meets the `VDDIO` rail. Not applicable to `io_pad_vssio`, `io_pad_vdd` and `io_pad_vss`, which inject nothing onto `VDDIO` | — | — | target | `TopMetal1` is 21 mΩ/sq at most (`[PS]` §2.13), so a 30 µm rail is 0.7 Ω/mm and drops 0.9 V per mm at 1.3 A. Measurement: ring assembly bench, §8. It sets how many clamp cells a ring needs; DR-0001 (open question 5) records the arithmetic: at most 0.55 mm to the nearest clamp, one clamp per 1.1 mm of ring. |
| RAIL.2 | Rail continuity | `VDD`, `VSS`, `VDDIO`, `VSSIO` each one net through the abutted 4-side mini-ring | — | — | target | README draft row. Measurement: `check_mini_ring.py ring` (§8). |

## 6. ESD network

| id | parameter | target | fallback | stretch | basis | rationale |
|---|---|---|---|---|---|---|
| ESD.1 | Pad protection | Each signal pad has a primary `dpantenna` from `PAD` to `VDDIO` and a primary `dantenna` from `VSSIO` to `PAD`. In `io_gpio`, a series resistor connects `PAD` to the receiver-gate node, with a secondary `dpantenna` from that node to `VDDIO` and a secondary `dantenna` from `VSSIO` to that node. The driver drain connects directly to `PAD`. In each of `io_ana` and `io_ana_lc`, an on-cell `rppd` connects `PAD` to the protected pin `A`. Each cell includes a secondary `dpantenna` from `A` to `VDDIO` and a secondary `dantenna` from `VSSIO` to `A`. The four supply pads strap the pad plate to their named rail as in §1. | Primary stage only on `io_gpio` | — | PDK, published, target | See §6.1 for the limits of the diode models under forward bias. `[LR]` §7.2.1 rule 2 gives the direct connection for the output drain. `[IO]` provides the primary diode precedent and uses 586.9 Ω of `rppd` plus diodes in `SecondaryProtection`, instantiated with `iovss` and `iovdd` in its CDL. The GPIO uses those I/O-domain returns and includes no secondary diode to core `VDD`. The analog topology is a design target. Choose the resistor and diode areas during implementation and evaluate the resulting cell against GE.8 and TB.2. |
| ESD.2 | Rail clamp | `io_clamp_vddio`: RC-triggered `sg13_hv_nmos` with L ≥ 0.6 µm between `VDDIO` and `VSSIO`, an `rppd` timer resistor and an inverter driving the discharge gate, one RC discriminator per cell | Clamp inside `io_pad_vddio` | — | PDK, published | `[PS]` §2.4 for the length. `[IO]`: each of its `IOPadIOVdd` and `IOPadVdd` cells carries one RC-triggered clamp (26 series `rppd` segments of 5.239 kΩ, 172 `sg13_hv_nmos` of 0.6 µm). A grounded-gate clamp relies on snapback, which the models do not represent. |
| ESD.3 | Trigger time constant | Choose the RC in the clamp design so that TB.1 and TB.4 both pass: far above the 110 ns pulse and far below the 100 µs power ramp. Propose `cap_cmim` for the timing capacitor and sweep its model extremes per PVT.4 | — | — | target | The two benches bound it from both sides. `[IO]`'s clamp uses 136.2 kΩ (26 × 5.239 kΩ) and a MOS gate as its capacitor and publishes no time constant. The implemented capacitor type, model, sizing and RC timing evidence are required for ratification. |
| ESD.4 | Pulse | Current forced into the clamped node: linear rise to 1.3 A in 10 ns, linear fall to 0 in 100 ns. Stress window 0 to 110 ns. | — | — | target | README draft: "1.3 A 100 ns HBM-equivalent pulse". Same waveform as `[HARNESS]` `extract_esd.py` (`HBM_PEAK_A` 1.3, `HBM_RISE_S` 10 ns, `HBM_DECAY_S` 100 ns). By arithmetic only, 2 kV across the 1.5 kΩ HBM network is 1.33 A; that is not a claim of any HBM level. |
| ESD.5 | Ceiling, clamped rail | Peak \|V(`VDDIO`) − V(`VSSIO`)\| ≤ 4.0 V at the clamp terminals in TB.1 and positive TB.2 | — | — | provisional | **Provisional budget, not a rating.** `[PS]` publishes no transient rating. 4.0 V rounds 1.2 × 3.3 V (3.96 V), using the headroom ratio `gf180-io-ring` assumed for its own 5 V rail (DR-0003 Amendment 1) and its operator chose for its 3.3 V rail (DR-0008). |
| ESD.6 | Ceiling, `sg13_hv` gates | On every HV MOS, both peak \|VGS\| and peak \|VGD\| ≤ 3.30 V in normal operation, including DC, switching, standby and the entire power ramp. The 0–110 ns ESD.4 pulse window in TB.1–TB.3 has a provisional 4.0 V ceiling. Use 3.30 V outside that window. | — | — | PDK, target, provisional | `[PS]` §2.4–2.5 specify maximum VGS of 3.3 V at 27 °C for the SUP.4 lengths. Applying its magnitude to both differentials across the matrix is a design target. The 4.0 V pulse budget has the ESD.5 basis. |
| ESD.7 | Ceiling, `sg13_hv` drain | \|VDS\| ≤ 5.3 V on every `sg13_hv` device. Exceeding this design bound fails the bench | — | — | PDK | Minimum drain breakdown of the HV-NMOS is 5.3 V and of the HV-PMOS −5.3 V (`[PS]` §2.4, §2.5, measured at 100 pA/µm). It is a process-control figure, not a transient rating; nothing may exceed it at all. |
| ESD.8 | Ceiling, `sg13_lv` gates | Peak \|VGS\| and \|VGD\| ≤ 1.65 V on every `sg13_lv` gate, in every bench of §8 | — | — | PDK, target | `[PS]` §2.1, §2.2: "VGS ≤ 1,65 V @ 125°C". Published for VGS at 125 °C only; applying it to VGD and to every bench temperature is a design target. |
| ESD.11 | Ceiling, struck pad | Peak V(`PAD`) − V(`VSSIO`) in the stress window of TB.2: ≤ +5.0 V for positive stress and ≥ −2.0 V for negative stress | — | — | provisional | **Provisional budget, not a rating.** Positive: ESD.5's 4.0 V at the clamp plus about 1 V of forward drop across the upper primary diode. The negative budget allows for the forward drop of the lower primary diode at high current and its return resistance to `VSSIO`. It bounds the pad voltage that ESD.5–ESD.8 leave open when the path charge is met through a resistive diode return (a synthetic fixture moved the negative peak from −0.85 V at 0.1 Ω to −13.72 V at 10 Ω with the same charge). Restores the README draft's peak pad voltage target (DR-0001, departure 3). |
| ESD.9 | Standby leakage | Current from `VDDIO` to `VSSIO` through one `io_clamp_vddio` at nominal supplies, untriggered, `tt_25C_nn`: ≤ 100 nA | — | ≤ 20 nA | target | README draft row. Measurement: operating point after 100 µs. Statistical (MC.1). |
| ESD.10 | HBM, CDM | No HBM level and no CDM target is claimed for any cell | — | — | target | README draft: a silicon property that pre-silicon evidence does not establish. |

### 6.1 What pre-silicon evidence can and cannot show

The `sg13_hv` models describe normal operation and forward conduction. They do
not reproduce snapback, second breakdown or thermal failure. The benches in §8
can therefore show that the clamp turns on, that the current takes the intended
path, that node voltages stay inside the ceilings for one pulse, and that the
clamp lets go afterwards. They cannot show a failure current, an HBM or CDM
pass level, or latch-up immunity under a JESD78 test. The "hold-on" of NC.2 is
an electrical latch of the RC trigger, not the parasitic thyristor.

The models themselves have limits that every record must state:

- **ESD diodes have no corner and no mismatch model.** `[MODEL]` `diodes.lib`
  and `sg13g2_esd.lib` are typical-only; `cornerDIO.lib` covers only the
  Schottky diode. A corner result says nothing about diode process spread.
- **Forward diode behavior during a pad strike has limited model coverage.**
  IHP describes `dantenna` and `dpantenna` as models intended for reverse
  bias. The upper `dpantenna` model omits forward bipolar action. TB.2
  forward-biases that diode on a positive strike. The resulting current
  division and struck-pad peak are model estimates without high-current
  validation. Report this limitation with the pad-strike results.
  [Pinned IHP diode models](https://github.com/IHP-GmbH/IHP-Open-PDK/blob/5cccb161f7492697cfa52eb14dc03beb00bdca9e/ihp-sg13g2/libs.tech/ngspice/models/diodes.lib)
- **The bond pad has no model.** `sg13g2_bondpad.lib` says of itself that it is
  "a placeholder for a bondpad model". Pad capacitance comes from extraction
  only (GE.8), never from that subcircuit.
- **Breakdown voltages are process-control parameters.** `[PS]` §1.2
  recommends designing on pass/fail parameters only; ESD.7 uses the published
  minimum as a hard bound and nothing else.

## 7. PVT corners

| id | parameter | target | fallback | stretch | basis | rationale |
|---|---|---|---|---|---|---|
| PVT.1 | Process | `tt`, `ff`, `ss`, `fs`, `sf`. Each applies the same-named `.LIB mos_<p>` section of **both** `cornerMOSlv.lib` and `cornerMOShv.lib` | — | — | PDK | `[MODEL]`: both files define `mos_tt`, `mos_ss`, `mos_ff`, `mos_sf`, `mos_fs`, and their HV parameters differ per corner (for example `sg13g2_hv_nmos_mueo` is 1.0780 at `tt`, 1.1670 at `ss`, 0.9662 at `ff`). The first letter is NMOS, the second PMOS. |
| PVT.2 | Temperature | −40 °C, 25 °C, 125 °C | — | — | target, published | Range is `[PS]` §1.2. The nominal point is 25 °C because the README draft states its leakage limits there and `[IO]` is characterised at 25 °C (`nom_temperature : 25`). The models' reference temperature is 27 °C (`tnom = 27`), so 25 °C is an ordinary temperature point. |
| PVT.3 | Supply codes | Rails paired, three codes: `ll` (`VDD` 1.08 V, `VDDIO` 2.97 V), `nn` (1.20 V, 3.30 V), `hh` (1.32 V, 3.63 V) | — | — | target | README draft: 45 corners. 5 × 3 × 3 = 45 needs the two rails to move together. |
| PVT.4 | Resistor and capacitor corners | Use `res_typ` and `cap_typ` at each required point. At each required GE.7 and ESD.9 standby point, also run `res_bcs` and `res_wcs` with `cap_typ`. At every TB.1–TB.4 point, cross `res_typ`, `res_bcs`, `res_wcs` with `cap_typ`, `cap_bcs`, `cap_wcs` for the proposed MIM timer (ESD.3). Use the row-specific mismatch matrix in §7.1 for DC criteria. | — | — | PDK, target | `[MODEL]` `cornerRES.lib` gives `rsh_rppd` of 260 Ω/sq typical, 234 at `res_bcs` and 286 at `res_wcs`. The MIM corners scale the capacitance area coefficient by ±10 % with a fixed perimeter coefficient. Multiplying the two ±10 % factors gives a first-order estimate of 0.81–1.21× nominal RC. Use the full nine-pair sweep to measure the timing range for the chosen geometry, process, temperature and supplies. |
| PVT.5 | Diodes | Typical only | — | — | PDK | No corner section exists (§6.1). Every ESD record states it. |
| PVT.6 | Corner name | `<process>_<temperature>C_<code>`, for example `ss_125C_ll` | — | — | target | Same form as the harness's `corner_id` (`tt_27c_3.30v`) shortened by the supply code. |

For a different timing capacitor, #8 must document the selected device,
model, sizing and voltage-dependent capacitance as applicable. Identify and
exercise the available capacitance extremes at each applicable resistor
corner, or justify a typical-only model with a quantified coverage limit.
The revised passive matrix and its run counts require review before
PVT.4 is ratified. The cap_typ-only GE.7 and ESD.9 DC points and §7.1
mismatch matrix establish no statistical coverage of RC timing. Record
settling before the standby measurement.

**The 45 corners.** Each entry is a corner name; its supplies are those of
its column (PVT.3), its process those of its row and its temperature those of
its column group.

| process | −40 °C | | | 25 °C | | | 125 °C | | |
|---|---|---|---|---|---|---|---|---|---|
| | `ll` | `nn` | `hh` | `ll` | `nn` | `hh` | `ll` | `nn` | `hh` |
| `tt` | `tt_m40C_ll` | `tt_m40C_nn` | `tt_m40C_hh` | `tt_25C_ll` | `tt_25C_nn` | `tt_25C_hh` | `tt_125C_ll` | `tt_125C_nn` | `tt_125C_hh` |
| `ff` | `ff_m40C_ll` | `ff_m40C_nn` | `ff_m40C_hh` | `ff_25C_ll` | `ff_25C_nn` | `ff_25C_hh` | `ff_125C_ll` | `ff_125C_nn` | `ff_125C_hh` |
| `ss` | `ss_m40C_ll` | `ss_m40C_nn` | `ss_m40C_hh` | `ss_25C_ll` | `ss_25C_nn` | `ss_25C_hh` | `ss_125C_ll` | `ss_125C_nn` | `ss_125C_hh` |
| `fs` | `fs_m40C_ll` | `fs_m40C_nn` | `fs_m40C_hh` | `fs_25C_ll` | `fs_25C_nn` | `fs_25C_hh` | `fs_125C_ll` | `fs_125C_nn` | `fs_125C_hh` |
| `sf` | `sf_m40C_ll` | `sf_m40C_nn` | `sf_m40C_hh` | `sf_25C_ll` | `sf_25C_nn` | `sf_25C_hh` | `sf_125C_ll` | `sf_125C_nn` | `sf_125C_hh` |

**Rail pairing and the cross-supply codes.** Pairing the rails is what keeps
the evidence matrix at 45. It never stresses the level shifter, whose worst
cases are the two codes where the rails move apart: `hl` (`VDDIO` 3.63 V,
`VDD` 1.08 V) and `lh` (`VDDIO` 2.97 V, `VDD` 1.32 V). GE.9 therefore runs
at 75 points, the 45 plus the two cross codes at every process and temperature.
At the cold `sf_m40C_hl` point of that sweep, record the healthy GE.9
logic and current margins and repeat with the NC.4 fault. The high I/O
supply is a rail stimulus. ESD.6 still limits each HV gate differential
to 3.30 V. `[SIB]` sky130-io-ring PVT.5 uses the same five codes as its
75-corner set.

The simulation harness has one supply axis and defaults to 27 °C
(`[HARNESS]` `corners.py`); two paired rails and the 25 °C point are its
block-specific extension, to be added when the first testbench lands.

### 7.1 Mismatch Monte Carlo

| id | parameter | target | fallback | stretch | basis | rationale |
|---|---|---|---|---|---|---|
| MC.1 | Statistical rows | GE.3, GE.4, GE.6, GE.7, ESD.9 | — | — | target | A corner matrix moves devices together; it cannot show an offset between two devices on one die. |
| MC.2 | Model sections | `mos_<p>_mismatch` of both MOS libraries and the `_mismatch` section of the selected resistor corner, at the point's process, temperature and supplies | — | — | PDK | `[MODEL]`: `delvto = agauss(0, delvto_mm/sqrt(m*l*w*1e12), (mm_ok != 1 ? 0 : 1))` with `delvto_mm` 3.9 mV·µm (LV NMOS), 2.2 (LV PMOS), 7.0 (HV NMOS), 4.5 (HV PMOS); `mm_ok` defaults to 1. The corner files are skewed means, not samples of a process distribution (`cornerMOShv.lib` header), so process and mismatch are never drawn together. |
| MC.3 | Points | Use the row-specific matrix below | For GE.3, GE.4 and GE.7 only, omit `ff_125C_hh` | — | target | Thresholds, hysteresis and pull resistance cover nominal and three extremes. Leakage has limits at the points specified in GE.6 and ESD.9. |
| MC.4 | Sample count | N = 1200 independent draws per applicable PVT point and resistor corner. Count each planned seed once. Exclude replays and plain-model controls | — | — | published | `[SIB]` sg13g2-bandgap ran 300 draws per point and its 3-sigma lower bound at 95 % confidence fell short; 1200 cleared it. With the seed procedure verified and MC.7 passing, zero failures in 1200 independent draws gives a per-point upper failure bound below 0.25 % at 95 % confidence. |
| MC.5 | Seed policy | For draw `i` = 0 … N−1 use `seed = SEED_BASE + i`. Record one `SEED_BASE` per record. In ngspice, run `setseed <seed>` before sourcing the deck that loads the selected model libraries. Reparse the full deck for every draw and replay | — | — | target | This procedure remains proposed until a committed replay supplies the deck, commands, simulator, PDK and OSDI revisions, and measured outputs for MC.7. Use a new record for a new `SEED_BASE` and evaluate each record separately. |
| MC.6 | Pass criterion | Every draw meets every applicable limit at every bias in its matrix entry. One failing draw fails the point; a draw that does not converge fails | Mean ± 3 sigma inside the limit | — | target | Stated before any result exists. The record also reports N, number passing, mean, sigma, minimum and maximum, so a later record can revise the criterion with data. |
| MC.7 | Monte Carlo control | At each applicable point and resistor corner, record a separate fixed-bias witness that isolates each device family credited with mismatch in the row. For each witness, select two planned seeds that give distinct values with mismatch enabled. Reparse and replay each selected seed and reproduce all witnesses and measured outputs for that seed. Repeat the planned seeds with only the selected MOS and resistor sections changed to their matching plain sections. Every witness and measured output must then be invariant across seeds at each fixed bias | — | — | target | Missing or repeated seeds in the counted sample, any missing or constant enabled witness, a failed replay or spread in the plain control invalidates the point. |

| Row | Required mismatch points | Limits for each draw under the row's measurement conditions |
|---|---|---|
| `GE.3` | `tt_25C_nn`, `ff_m40C_hh`, `ss_125C_ll`, `ff_125C_hh` | Rising threshold ≤ 2.0 V and falling threshold ≥ 0.8 V |
| `GE.4` | Same four points as GE.3 | Rising minus falling threshold ≥ 200 mV in the same draw |
| `GE.6` | `tt_25C_nn`, `ff_125C_hh` | At all three pad biases, absolute pad current ≤ 100 nA at nominal and ≤ 1 µA at fast-hot-high |
| `GE.7` | Same four points as GE.3 | 20–60 kΩ at midrail with the pull enabled and the driver off |
| `ESD.9` | `tt_25C_nn` | Untriggered whole-clamp standby current ≤ 100 nA after 100 µs at nominal supplies |

Use `res_typ` for GE.3, GE.4 and GE.6. Run GE.7 and ESD.9 at each of
`res_typ`, `res_bcs` and `res_wcs` per PVT.4, selecting the corresponding
mismatch sections for MC.2. At all three corners ESD.9 requires both
clamp MOS and trigger-resistor witnesses. Measure drain current at fixed
terminal voltages for each credited MOS family. Separately, measure the
trigger `rppd` current at fixed terminal voltages with a nonzero drop
across the resistor. Derive each witness from the corresponding DUT
instance, using its resolved model section, geometry and mismatch
settings (including `mm_ok`).
Apply the witness biases in a separate measurement so the whole-clamp
standby current retains its specified operating conditions. Pad diodes
remain typical in every draw and pulse run (§6.1). Use the per-draw limits
in the table above. Check device voltages in the deterministic §8 benches.

Records commit the digest (N, number passing, mean, sigma, minimum and
maximum) and one representative deck and log per point and resistor corner,
following the `[SIB]` sg13g2-bandgap convention. Identify each witness by
device family, DUT instance and terminal biases. Save its values by seed
for the mismatch and plain runs, plus all witness values and measured
outputs for each selected seed and its replay.

## 8. Test benches

Each bench names its cell, its stimulus, what it watches, and its pass rule.
Use `[HARNESS]` `extract_esd.py` for stress-window peaks and recovery leakage.
The bench must also evaluate the discharge currents in TB.1/TB.2 and the
in-ramp current in TB.4.

In the schematic benches, record the peak absolute gate-source and gate-drain
voltage for each HV device over the intervals in ESD.6, including the
high-rail cases in TB.4 and TB.5. Check LV gate and HV drain differentials
against ESD.8 and ESD.7. A functional pass also requires the applicable
terminal checks to pass. Record terminal potentials at the ESD.9 standby
measurement as well. For GE.6 at `ff_125C_hh`, explicitly report each
off output device's gate, drain, source and body potentials with the pad
forced to both rails, and its |VGS|, |VGD| and |VDS| margins. In TB.5, TB.6
and TB.4, save those terminal traces through bias changes, switching and
the power ramp. A grounded-source NMOS with a 0 V gate and 3.63 V drain
has |VGD| = 3.63 V, exceeding the proposed ESD.6 normal limit by 0.33 V.
The GPIO candidate must demonstrate a bias or protection solution while
meeting the high-impedance current limit. The clamp candidate must also
meet ESD.6 through its ramp and standby states. Record failures against the
proposed limits and retain them for review.

**Unpowered fixture (TB.1 and TB.2).** Start each run with all nodes at 0 V
and capacitors discharged. During the transient only `VSSIO` is grounded.
Leave `VDDIO`, `VDD` and `VSS` high impedance at the fixture, retaining the
DUT's substrate connections and parasitics. In the GPIO/clamp fixture omit
external ground straps and any ideal clamp or voltage source on the floating
core rails. Save `VDD` relative to `VSS` to expose core-rail charging.
Tie GPIO control inputs low to local `VSS` and leave `DIN` unloaded. Leave analog pin `A`
unloaded. Connect the two-terminal ESD.4 current source between `VSSIO` and
the struck pin. Positive stress drives current **into** that pin. Negative
pad stress draws current **out of** `PAD` into `VSSIO` through the source.

In the 0–110 ns stress window integrate the signed conduction current in
the intended return path, oriented as listed in the bench row. For the
discharge NMOS use the PSP103 channel currents (`ids` plus `idedge`,
with drain/source orientation) summed over the devices. Use this same
channel trace for TB.4. The pulse delivers ½ × 1.3 A × 110 ns = 71.5 nC.
The minimum of 35.75 nC requires the designated protection path
to carry at least half that charge, allowing for parallel conduction.
Exclude capacitive current from the integral. Record the struck-pin
voltage, delivered pulse and path charge for each polarity. Include the
forward-diode caveat from §6.1 when reporting TB.2 current division and pad
peaks. An absent required path, missing trace or incomplete transient fails
the bench.

| id | bench | Stimulus | Watched nodes | Pass rule | Points |
|---|---|---|---|---|---|
| TB.1 | `esd_rail` — unpowered clamp | One `io_clamp_vddio`, positive pulse at `VDDIO`, simulate to 1 µs | Rail differential, clamp discharge NMOS channel current from `VDDIO` to `VSSIO`, and device terminal voltages | Require the path charge above and ESD.5 in the stress window. Check ESD.6–ESD.8 through the full run, using the ESD.6 pulse allowance only during the stress window | 5 process × 3 temperatures × 3 resistor × 3 capacitor corners (PVT.4), 135 unpowered points for the proposed MIM timer |
| TB.2 | `esd_pad` — unpowered pad and clamp | Connect each complete signal pad (`io_gpio`, `io_ana`, `io_ana_lc`) with both ESD.1 stages to one `io_clamp_vddio` on shared ring rails. Apply each polarity at `PAD` in a separate 1 µs run | Measure `PAD` and the protected node separately relative to `VSSIO`. The protected node is the HV receiver-gate node on `io_gpio` and the secondary side of the series resistor (`A`) on both analog cells. Watch the rail differential at the clamp and MOS terminals in both cells. The positive path runs through the upper primary diode into `VDDIO`, then through the clamp channel to `VSSIO`. The negative path runs from `VSSIO` through the lower primary diode to `PAD` | Require the path charge above through each named element for its polarity. Check ESD.5 on positive stress, ESD.11 on the struck pad for each polarity, and ESD.6–ESD.8 on all applicable MOS terminals through the full run for both polarities, using the ESD.6 pulse allowance only during the stress window. Record the minimum and maximum protected-node voltage during the stress window. For the passive analog pads, the clamp supplies the HV MOS devices to check. Record absent device classes as inapplicable | `tt` at 25 °C, `ss` at 125 °C and `ff` at −40 °C, each at the nine PVT.4 R/C pairs with supplies initially at 0 V (27 runs per cell per polarity for the proposed MIM timer) |
| TB.3 | `esd_rail_powered` — recovery | `io_clamp_vddio`, `VDDIO` at 3.30 V through 50 Ω, `VSSIO` at 0 V, the same pulse injected at the cell's `VDDIO` terminal; simulated to 10 µs | current delivered by the `VDDIO` source; clamp gate | recovery leakage = largest \|current\| in the closed window 5 µs to 6 µs ≤ 100 nA. Record the rail peak for information. Apply ESD.6–ESD.8 at the device terminals, including ESD.6 during the pulse and subsequent recovery | Required at `tt_25C_nn` with each of the nine PVT.4 R/C pairs (9 runs for the proposed MIM timer). Additional process, temperature or supply points may be recorded as informational |
| TB.4 | `pwr_ramp` — false trigger | `io_clamp_vddio`, `VSSIO` grounded, `VDDIO` ramped linearly from 0 to the SUP.2 high rail (3.63 V) in 100 µs then held to 130 µs (issues #3 and #8) | Sum of discharge NMOS channel currents across all fingers, clamp gate and whole-cell supply current | Both maxima must pass. During 0–100 µs, absolute discharge-channel current ≤ 100 µA. During 120–130 µs, absolute supply current ≤ 100 nA. The first is a turn-on detection threshold on conduction alone, excluding normal capacitive and trigger-network charging. Save solver steps across the ramp with maximum step 1 ns to resolve a 10 ns trigger event | Required at `tt` at 25 °C, `ff` at −40 °C and `ss` at 125 °C, each with the nine PVT.4 R/C pairs (27 runs for the proposed MIM timer). Report the 10 µs stretch ramp separately at the same points |
| TB.5 | `gpio_dc` — levels and leakage | GE.1, GE.2, GE.6, GE.7, GE.9 | `PAD`, `DIN`, level-shifter outputs and shifter supply currents | As their rows, including GE.9 voltage and static current in each state | Per row (GE.9 at 75 points); NC.4 at `sf_m40C_hl` |
| TB.6 | `gpio_tran` — receiver and toggle | GE.3 and GE.4 receiver ramp, plus separate GE.5 toggle runs in each direction | `PAD`, `DIN` for the receiver ramp. For GE.5 use `DOUT` and `PAD` for the output path and `PAD` and `DIN` for the input path | Apply GE.3 and GE.4 to the ramp. Apply the GE.5 crossing rule to every input half-cycle in the 80-period window | All 45 corners for GE.3 and GE.4. GE.5 at `ss_125C_ll` in both directions |
| TB.7 | `cap_pad` — capacitance | Excite `PAD` relative to `VSSIO` at 1 MHz and 10 mV AC at each DC bias (0 V, `VDDIO` / 2, `VDDIO`). Use the complete extracted layout of each analog variant as described below | AC voltage and current into `PAD` | Compute the input capacitance at each bias. The largest value must meet that variant's GE.8 limit | `tt_25C_nn`, with supply rails AC grounded and `VSS` and `VSSIO` at 0 V |
| TB.8 | `ring_assembly` — mini-ring | One top cell: four `io_corner`, one of each pad cell, one `io_clamp_vddio`, fillers to close; reference netlist with the four rails as ports | DRC and LVS reports; rail resistance from each RAIL.1 endpoint to the nearest clamp | RAIL.2: `check_mini_ring.py ring` passes. RAIL.1 at 1.3 A with 21 mΩ/sq rails. Rule classes the deck does not check are listed "not checked" | one assembly |

**TB.7 extraction boundary.** Check the extracted connectivity against
ESD.1 before measuring. Keep the `TopMetal2` bond pad, both diode pairs
with their junction capacitances, the `PAD`–`A` series resistor and the
extracted interconnect parasitics through the `A` pin. Leave `A` unloaded
externally. Compute the capacitance seen at `PAD` from the imaginary part
of its input admittance, `Im(I_PAD / V_AC) / (2π · 1 MHz)`, using current
positive into the cell. This includes the secondary stage's contribution
through the series resistor. Report the resistor value and the capacitance
at each bias for each variant.

### 8.1 Negative controls

Keep the healthy and faulted runs paired at the same conditions. For NC.1–NC.4,
accept the healthy run as evidence only if it meets its limits and the seeded
fault fails the named check. An unrelated error or a fault that escapes
detection invalidates the evidence. NC.5 applies the MC.7 per-family
spread, replay and plain-model checks to each statistical run. Record
the control outcome alongside the healthy result.

| id | control | Seeded fault | Bench and what it measures | Result that must fail |
|---|---|---|---|---|
| NC.1 | Broken rail continuity | Place a filler on each side of `io_ana` in TB.8, with the only clamp on the other arc. Open a 2 µm full-width gap in `VDDIO` at **both** pad-facing filler seams, leaving the other rails intact. Label both islands for extraction. Keep the LVS reference intact. In the ring's SPICE twin open the same two links, giving the pad-side `VDDIO` island its own net name | TB.8 compares the damaged layout to the intact reference. In the twin apply positive TB.2 at the isolated pad and measure the charge carried by the remote clamp | TB.8 must report `VDDIO` fragmented or an LVS mismatch attributable to the split. The twin must fail the 35.75 nC clamp-path check |
| NC.2 | Clamp hold-on | The trigger resistor is multiplied by 100, so the clamp gate stays high long after the pulse | TB.3: largest \|supply current\| in 5 µs to 6 µs | the recovery-leakage check: the current stays far above 100 nA, a clamp that has not released |
| NC.3 | Oxide overvoltage under the pulse | The clamp NMOS width is divided by 10, so the clamped rail rises further and drives the trigger inverter's output and the pad diodes' return above their ceilings | TB.1 (and TB.2): peak rail voltage and gate voltages on the stress window | the voltage check: peak rail voltage above 4.0 V (ESD.5) or a gate above its ceiling |
| NC.4 | Cold-corner level-shifter contention | The output level shifter's pull-down is weakened (its `sg13_hv_nmos` width divided by 4) at `sf_m40C_hl`: slow NMOS against fast PMOS, `VDDIO` at its high limit against `VDD` at its low limit, cold. The pull-down's gate drive is 1.08 V against a threshold of up to 0.77 V at 27 °C (`[PS]` §2.4), and less margin when cold | TB.5 (GE.9): settled level-shifter outputs in both input states, and the output shifter's `VDDIO` current 1 µs after each transition | GE.9 fails the expected low or high for the applied input, or the shifter draws more than 1 mA in either settled state |
| NC.5 | Mismatch control | Use matching plain sections for the disabled-mismatch reference | Apply MC.7 at every MC.3 matrix entry and required resistor corner. Check each credited family separately, including the MOS and `rppd` witnesses for ESD.9. Replay the seeds selected for each witness and use the full planned seed set for the plain reference | fails if any required witness is missing or constant with mismatch enabled, any fixed-seed replay differs, or any plain-model observable or witness varies across seeds |

`[HARNESS]` `corners.py` already carries its own control, `sabotage()`, which
forces every corner to typical so a self-test can prove that switching corners
changes the result. It stays in force for TB.1 to TB.6 and is not restated
here.

## 9. Latch-up and guard rings

| id | parameter | target | fallback | stretch | basis | rationale |
|---|---|---|---|---|---|---|
| LU.1 | Output devices | Source of every NMOS tied to a pad to `VSSIO`; source of every PMOS tied to a pad to `VDDIO`; drain directly to the pad | — | — | PDK | `[LR]` §7.2.1 rules 1 and 2. |
| LU.2 | Guard rings | A closed P+ tap ring to `VSSIO` around every NMOS tied to a pad; a closed N+ tap ring to `VDDIO` around every PMOS tied to a pad; double guard rings between the n-channel and p-channel output devices, and between the output devices and the rest of the cell | Single rings | — | PDK | `[LR]` §7.2.1 rules 3 to 5 (the document words 4 and 5 as "should"). Ring dimensions are a design choice made with the driver. |
| LU.3 | Tap distance | Every P+ `Activ` inside `NWell` within 10 µm of an `NWell` tie; every N+ `Activ` inside `PWell` within 10 µm of a substrate tie | 20 µm | — | PDK, target | The PDK maximum is 20 µm (`LU.a`, `LU.b`, `[LR]` §7.2.2); 10 µm is half of it, a `target` margin. `LU.a` is in the deck's not-enforced list and `LU.b` is neither modelled nor disclosed (`[KLT]`), so nothing checks this today. |
| LU.4 | Latch-up immunity | Not claimed. A JESD78 test is a silicon test | — | — | target | Pre-silicon evidence is LU.1 to LU.3 only. |

## 10. Signoff

| id | parameter | target | fallback | stretch | basis | rationale |
|---|---|---|---|---|---|---|
| SIGN.1 | DRC | Zero violations from `klt drc --deck sg13g2` on every cell and on the mini-ring; `clean`, not `clean_partial` | — | — | PDK | `[KLT]` at the pinned klt: 68 rules enforced. Rule classes the deck neither models nor discloses are reported "not checked", never "clean": `Passiv` (`Pas.a` to `Pas.c`), seal ring, metal slits, antenna, `ThickGateOxide`, HV gate length (`Gat.a3`, `Gat.a4`), densities. klayout-tools#9998 asks for them to be modelled or disclosed. |
| SIGN.2 | LVS | `klt lvs --deck sg13g2` status `match` against the schematic netlist, with `VDD`, `VSS`, `VDDIO`, `VSSIO` as supply nets and no `net.supply_fragmented` finding | — | — | PDK | `[KLT]` device classes include `nfet`, `pfet`, `resistor`, `dantenna`, `dpantenna`, `cap_cmim`. ESD devices must therefore be drawn as SUP.7 says. |
| SIGN.3 | Rules not checked by the deck | `LU.a`, `LU.c`, `LU.c1`, `LU.d`, `LU.d1`, `Pad.a1`, `Pad.aR`, `Pad.bR`, `Pad.d`, `Pad.d1R`, `Pad.dR`, `Pad.gR`, `Pad.jR`, `Pad.kR` and the 32 via and metal rules the deck lists with them: checked by a written procedure and recorded with the deck hash | — | — | PDK | The deck's own not-enforced list (46 rules, `[KLT]`). A cell is not signed off while any of them is unchecked. |
| SIGN.4 | Evidence record | Every record names the PDK release and commit, the klt commit and the deck content hash; records are append-only | — | — | target | README: a result is superseded by a later record that says why. |

## 11. Open questions

[DR-0001](decision-records/DR-0001-target-spec.md#partial-ratification-for-issues-7-and-8)
records the unresolved supply, gate-bias and pulse budgets, the GPIO fixture
assumptions, the passive-corner proposal, and the evidence required from #7
and #8 before ratifying their remaining rows. Ring clamp spacing,
layout area and physical signoff remain open. The PDK supplies no transient
SOA, diode spread or bond-pad model for these checks.
