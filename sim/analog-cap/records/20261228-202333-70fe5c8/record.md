# Analog pad capacitance and leakage: schematic, pre-layout (exploratory)

**Exploratory.** GE.8 and TB.7 are proposed and are defined on the extracted layout, which does
not exist. Nothing below is a GE.8 verdict or an ESD claim. No limit was changed.

- Spec: `spec/io-ring.md` sha256 `dfd8bc98dd7c0f5303f23f57abc4a5fe379941a7d188724d0164835793398ca0`; repository commit `70fe5c80f12451685307cbe5835698fb161f87af`.
- Netlist: `design/io_ana.spice` sha256 `6b1a3bbb555f21b76957fcf900105c3635633c041a4633872fa271d0b03696de`.
- Netlist: `design/io_ana_lc.spice` sha256 `dc982a246f8d822f25df0ba8fb343c45abab1d6ab5cb025dd37d297f65a254f6`.
- Run: ngspice 47, klt 0.10.0, batch job `klt-sim-df412db2bb0f`; PDK release 0.3.0.
- **Diode process spread is not covered**: `dantenna` / `dpantenna` are typical-only models
  intended for reverse bias, with no corner and no mismatch (spec 6.1, PVT.5). The process letter
  of a point selects MOS sections only and these cells have no MOS device; only temperature, supply
  and the `rppd` resistor corner can move a number.
- Fixture: rails are ideal sources (AC ground), `VSS` = `VSSIO` = 0 V, `A` unloaded, 10 mV AC at `PAD`.
  The bond pad is not in the netlist (`sg13g2_bondpad` is a placeholder).

## GE.8 comparison (schematic only, pre-layout)

Pad-plate estimate: 66 x 66 um `TopMetal2` plate (CELL.4) x 13 aF/um2 (`[PS]` 2.17, over a full `TopMetal1` plane) = 56.63 fF. It has no fringe term, and the plane under the pad is an assumption.
Device capacitance is the largest of the three biases at 1 MHz. **Missing: all unextracted
interconnect** (pad-to-diode and diode-to-rail metal, the route to `A`), so a sum under the
limit is provisional.

| Cell | Device, `tt_25C_nn` (fF) | Plate est. (fF) | Sum (fF) | Worst sum over points (fF) | Limit (fF) | Margin, worst (fF) | Outcome |
|---|---|---|---|---|---|---|---|
| `io_ana` | 107.96 | 56.63 | 164.59 | 175.11 (`tt_125C_ll_res_typ`) | 350.00 | 174.89 | under the limit, provisional |
| `io_ana_lc` | 56.46 | 56.63 | 113.09 | 118.84 (`tt_125C_ll_res_typ`) | 150.00 | 31.16 | under the limit, provisional |

## Control

A copy of each cell with 100.00 fF from `PAD` to AC ground must read 100.00 +/- 0.1 fF above the plain copy, at every point, bias and frequency. A failure voids the comparison above.

- `io_ana`: 108 of 108 pass; rise 100.0000 to 100.0000 fF.
- `io_ana_lc`: 108 of 108 pass; rise 100.0000 to 100.0000 fF.

## Device capacitance at `PAD` (fF)

`Im(I/V)/omega`, nothing de-embedded. TB.7 is 1 MHz; 100 MHz and 1 GHz are extra. The diode
models' series resistance lowers the high-frequency reading; that term is not validated.
`R` is the `PAD`-`A` `rppd` at 0.1 V.

| Point | Cell | R (ohm) | 1meg zero | 1meg half | 1meg full | 100meg zero | 100meg half | 100meg full | 1g zero | 1g half | 1g full |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `tt_25C_nn_res_typ` | `io_ana` | 583.8 | 107.72 | 93.82 | 107.96 | 106.53 | 93.30 | 107.23 | 58.33 | 61.76 | 65.38 |
| `tt_25C_nn_res_typ` | `io_ana_lc` | 583.8 | 55.98 | 48.93 | 56.46 | 55.36 | 48.66 | 56.08 | 30.52 | 32.31 | 34.23 |
| `tt_25C_nn_res_bcs` | `io_ana` | 532.4 | 107.72 | 93.82 | 107.96 | 106.53 | 93.30 | 107.23 | 58.33 | 61.76 | 65.39 |
| `tt_25C_nn_res_bcs` | `io_ana_lc` | 532.4 | 55.98 | 48.93 | 56.46 | 55.36 | 48.66 | 56.08 | 30.53 | 32.32 | 34.23 |
| `tt_25C_nn_res_wcs` | `io_ana` | 635.2 | 107.72 | 93.82 | 107.96 | 106.53 | 93.30 | 107.23 | 58.33 | 61.76 | 65.38 |
| `tt_25C_nn_res_wcs` | `io_ana_lc` | 635.2 | 55.98 | 48.93 | 56.46 | 55.36 | 48.66 | 56.08 | 30.52 | 32.31 | 34.22 |
| `tt_m40C_ll_res_typ` | `io_ana` | 583.4 | 103.59 | 92.73 | 102.94 | 102.58 | 92.22 | 102.31 | 58.66 | 61.53 | 64.79 |
| `tt_m40C_ll_res_typ` | `io_ana_lc` | 583.4 | 53.85 | 48.33 | 53.74 | 53.34 | 48.07 | 53.41 | 30.69 | 32.19 | 33.91 |
| `tt_m40C_hh_res_typ` | `io_ana` | 583.4 | 101.79 | 89.13 | 101.14 | 100.80 | 88.68 | 100.54 | 57.76 | 60.70 | 64.46 |
| `tt_m40C_hh_res_typ` | `io_ana_lc` | 583.4 | 52.92 | 46.47 | 52.83 | 52.41 | 46.24 | 52.52 | 30.22 | 31.76 | 33.74 |
| `tt_125C_ll_res_typ` | `io_ana` | 587.9 | 115.65 | 98.65 | 118.48 | 114.09 | 98.02 | 117.49 | 58.20 | 62.49 | 66.16 |
| `tt_125C_ll_res_typ` | `io_ana_lc` | 587.9 | 60.06 | 51.56 | 62.22 | 59.26 | 51.23 | 61.69 | 30.46 | 32.69 | 34.61 |
| `tt_125C_nn_res_typ` | `io_ana` | 587.9 | 114.58 | 96.45 | 117.93 | 113.03 | 95.87 | 116.95 | 57.70 | 62.06 | 66.06 |
| `tt_125C_nn_res_typ` | `io_ana_lc` | 587.9 | 59.50 | 50.44 | 62.02 | 58.71 | 50.13 | 61.49 | 30.20 | 32.46 | 34.55 |
| `tt_125C_hh_res_typ` | `io_ana` | 587.9 | 113.63 | 94.50 | 117.62 | 112.08 | 93.95 | 116.63 | 57.23 | 61.65 | 65.96 |
| `tt_125C_hh_res_typ` | `io_ana_lc` | 587.9 | 59.01 | 49.44 | 61.97 | 58.21 | 49.15 | 61.43 | 29.95 | 32.25 | 34.49 |
| `ff_m40C_hh_res_bcs` | `io_ana` | 532.5 | 101.79 | 89.13 | 101.14 | 100.80 | 88.68 | 100.54 | 57.76 | 60.70 | 64.46 |
| `ff_m40C_hh_res_bcs` | `io_ana_lc` | 532.5 | 52.92 | 46.47 | 52.83 | 52.41 | 46.24 | 52.52 | 30.22 | 31.76 | 33.75 |
| `ff_125C_hh_res_bcs` | `io_ana` | 535.4 | 113.63 | 94.50 | 117.62 | 112.08 | 93.95 | 116.63 | 57.23 | 61.65 | 65.96 |
| `ff_125C_hh_res_bcs` | `io_ana_lc` | 535.4 | 59.01 | 49.44 | 61.97 | 58.21 | 49.15 | 61.43 | 29.96 | 32.25 | 34.49 |
| `ss_m40C_ll_res_wcs` | `io_ana` | 634.3 | 103.59 | 92.73 | 102.94 | 102.58 | 92.22 | 102.31 | 58.65 | 61.53 | 64.79 |
| `ss_m40C_ll_res_wcs` | `io_ana_lc` | 634.3 | 53.85 | 48.33 | 53.74 | 53.34 | 48.07 | 53.41 | 30.69 | 32.19 | 33.91 |
| `ss_125C_ll_res_wcs` | `io_ana` | 640.3 | 115.65 | 98.65 | 118.48 | 114.09 | 98.02 | 117.49 | 58.20 | 62.48 | 66.16 |
| `ss_125C_ll_res_wcs` | `io_ana_lc` | 640.3 | 60.06 | 51.56 | 62.22 | 59.26 | 51.23 | 61.69 | 30.46 | 32.68 | 34.61 |

Biases: `zero` = 0 V, `half` = `VDDIO`/2, `full` = `VDDIO` of the point's supply code.

## Pad leakage at 125 C

DC current into `PAD`, positive into the cell, at `gmin` 1e-15 S; the value at ngspice's default
1e-12 S is beside it to show how much of a reading is solver conductance. Typical-only diode
models. **No spec row limits analog-pad leakage: no pass or fail is claimed.**

| Point | Cell | zero (A), gmin 1e-15 | half (A), gmin 1e-15 | full (A), gmin 1e-15 | zero (A), gmin 1e-12 | half (A), gmin 1e-12 | full (A), gmin 1e-12 |
|---|---|---|---|---|---|---|---|
| `tt_125C_ll_res_typ` | `io_ana` | -1.328e-12 | 2.587e-09 | 6.271e-09 | -2.803e-11 | 2.587e-09 | 6.298e-09 |
| `tt_125C_ll_res_typ` | `io_ana_lc` | -7.076e-13 | 1.724e-09 | 4.180e-09 | -1.851e-11 | 1.724e-09 | 4.198e-09 |
| `tt_125C_nn_res_typ` | `io_ana` | -1.331e-12 | 2.854e-09 | 7.634e-09 | -3.100e-11 | 2.854e-09 | 7.664e-09 |
| `tt_125C_nn_res_typ` | `io_ana_lc` | -7.096e-13 | 1.903e-09 | 5.088e-09 | -2.049e-11 | 1.903e-09 | 5.108e-09 |
| `tt_125C_hh_res_typ` | `io_ana` | -1.334e-12 | 3.149e-09 | 9.293e-09 | -3.397e-11 | 3.149e-09 | 9.326e-09 |
| `tt_125C_hh_res_typ` | `io_ana_lc` | -7.116e-13 | 2.099e-09 | 6.194e-09 | -2.247e-11 | 2.099e-09 | 6.216e-09 |
| `ff_125C_hh_res_bcs` | `io_ana` | -1.334e-12 | 3.149e-09 | 9.293e-09 | -3.397e-11 | 3.149e-09 | 9.326e-09 |
| `ff_125C_hh_res_bcs` | `io_ana_lc` | -7.116e-13 | 2.099e-09 | 6.194e-09 | -2.247e-11 | 2.099e-09 | 6.216e-09 |
| `ss_125C_ll_res_wcs` | `io_ana` | -1.328e-12 | 2.587e-09 | 6.271e-09 | -2.803e-11 | 2.587e-09 | 6.298e-09 |
| `ss_125C_ll_res_wcs` | `io_ana_lc` | -7.076e-13 | 1.724e-09 | 4.180e-09 | -1.851e-11 | 1.724e-09 | 4.198e-09 |

## Sizing trade-off and ESD

Each `io_ana` primary diode is two fingers of 1.26 x 27.78 um (the PDK's `sg13g2_IOPadAnalog`);
`io_ana_lc` keeps one, halving the primary diode area. **ESD adequacy of either cell is
unverified**: TB.2 was not run for the analog pads, and the pinned diode models are not validated
in forward conduction (`sim/gpio-esd/README.md`).
