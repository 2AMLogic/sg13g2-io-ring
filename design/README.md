# design

`io_gpio.spice` is the transistor-level netlist of `io_gpio` ([`spec/io-ring.md`](../spec/io-ring.md) §1, §3).
It is a schematic netlist for ngspice with the SG13G2 models; there is no layout and no schematic capture yet.
Simulation evidence is under [`sim/`](../sim/README.md); the first bench is [`sim/gpio-dc`](../sim/gpio-dc/README.md).

## Pins

`io_gpio PAD DIN DOUT OE PD DRV VDD VSS VDDIO VSSIO`. `OE` high drives `PAD`; `PD` high with `OE` low
enables the weak pull-down; `DRV` high selects both driver slices (8 mA), low one (4 mA). `DIN` follows
`PAD`. Body ties: HV NMOS to `VSSIO`, HV PMOS to `VDDIO`, LV NMOS to `VSS`, LV PMOS to `VDD`. The two
grounds are one substrate and are not shorted in the netlist (SUP.6).

## Blocks and sizing

Every subcircuit takes its sizes as parameters, so a bench can seed a fault (NC.4 divides `wpd` by 4).

| Subcircuit | Devices | Size | What it does |
|---|---|---|---|
| `io_gpio_upshift` | `XMPD_A`, `XMPD_B` `sg13_hv_nmos` | 10 / 0.6 µm | HV pull-downs whose gates are the core input and its inverse (`XMIN_N/P`, LV 1.0 / 1.5 µm, L 0.13 µm): the pull-down gates never leave the core domain |
| | `XMPL_A`, `XMPL_B` `sg13_hv_pmos` | 0.42 / 3.0 µm | cross-coupled latch; no static current once flipped |
| | `XMO_N/P` `sg13_hv_*` | 10 / 0.6, 13 / 0.5 µm | output inverter, rail to rail in `VDDIO` |
| `io_gpio_downshift` | `XD_N/P` `sg13_hv_*` | 2.0 / 0.6, 3.0 / 0.5 µm | thick-oxide inverter powered from `VDD`, gates take the full `VDDIO` swing, output is a 1.2 V level; `XLV_N/P` (LV 1.0 / 1.5 µm) restore it |
| `io_gpio_hyst` | `XI1_N/P`, `XI2_N/P` `sg13_hv_*` | 4.0 / 0.6, 6.6 / 0.5 µm | non-inverting hysteretic buffer: inverter, inverter, and a weak third inverter `XF_N/P` (0.70 / 0.6, 1.15 / 0.5 µm) feeding back into the first node |
| `io_gpio_receiver` | `XRIN` `rppd` | 1 × 2 µm, about 565 Ω | `PAD` → `rxi`; secondary `dpantenna` `rxi` → `VDDIO` and `dantenna` `VSSIO` → `rxi` (5 × 2 µm each), both returning to the I/O rails (ESD.1, DR-0001 disposition 3) |
| `io_gpio_driver_slice` | `XMN_PAD` `sg13_hv_nmos` | 10 × 10 / 0.6 µm | source `VSSIO`, drain `PAD` (LU.1) |
| | `XMP_PAD` `sg13_hv_pmos` | 10 × 13 / 0.5 µm | source `VDDIO`, drain `PAD` |
| `io_gpio_pulldown` | `XRPD` `rppd`, `XMNPD` `sg13_hv_nmos` | 0.5 × 69 µm (about 35 kΩ), 5 / 0.6 µm | resistor from `PAD`, switch to `VSSIO` |
| `io_gpio_inv`, `_nand2`, `_nand3`, `_nor2` | `sg13_lv_*` | L 0.13 µm, W 1–2 µm | core logic |
| cell | `XDPU` `dpantenna` PAD → `VDDIO`, `XDPL` `dantenna` `VSSIO` → `PAD` | 7 × 10 µm each | primary ESD stage |

Shifter connections (non-inverting): `pgate_a = NAND(DOUT, OE)`, `ngate_a = NOR(DOUT, !OE)`,
`pgate_b = NAND(DOUT, OE, DRV)`, `ngate_b = NOR(DOUT, !(OE · DRV))`, `pull_h = PD · !OE`. With `OE` low
both driver gates are off and the pull-down alone is enabled by `PD`.

Diode polarity: `dpantenna` has its anode (PSD) on the pad-facing node and its cathode (n-well) on
`VDDIO`; `dantenna` has its anode (substrate) on `VSSIO` and its cathode on the pad-facing node.
The models are reverse-bias models with no corner and no statistics (§6.1).

## Measured at one point (`tt_25C_nn`, `sim/gpio-dc` bring-up probes)

`VOL` 0.075 V at 4 mA and 8 mA; `VOH` 3.111 V (0.943 `VDDIO`) at −4 mA and −8 mA; tri-state pad
current at or below 1 nA with the pad at 0, 1.65 V and 3.3 V; pull resistance 35.5 kΩ; both shifters at
the rails with supply currents below 5 nA. At `sf_m40C_hl` the healthy shifters meet GE.9 and the NC.4
fault (pull-down width / 4) also meets it; single-point runs place the shifter's dynamic failure
boundary at that corner between a pull-down width of 0.2 µm and 0.5 µm. The 45-corner and 75-point
records are not run yet ([`sim/gpio-dc`](../sim/gpio-dc/README.md)).

Receiver thresholds from single-point DC sweeps (ramp up, ramp down), not a TB.6 record:

| Corner | `VIH` | `VIL` | hysteresis |
|---|---|---|---|
| `tt_25C_nn` | 1.635 V | 1.275 V | 0.360 V |
| `ss_125C_ll` | 1.530 V | 1.185 V | 0.345 V |
| `ss_m40C_ll` | 1.465 V | 1.105 V | 0.360 V |
| `ff_m40C_hh` | 1.755 V | 1.370 V | 0.385 V |
| `ff_125C_hh` | 1.840 V | 1.460 V | 0.380 V |
| `sf_m40C_hl` | 1.820 V | 1.435 V | 0.385 V |

## Output bias and device stress (ESD.6–ESD.8)

The driver drains connect directly to `PAD` (ESD.1). The output devices are therefore off with `PAD` at
`VDDIO`: `XMN_PAD` has gate 0 V, drain `VDDIO`, source and body `VSSIO`, so |VGD| = `VDDIO`; `XMP_PAD`
off with `PAD` at 0 has |VGS| = `VDDIO`. Every I/O-domain gate that swings rail to rail (the driver
gates, the shifters' output inverters, the receiver's pad-facing gates and its feedback inverter) sees
|VGS| or |VGD| = `VDDIO` in one of its states.

| State (`XMN_PAD` / `XMP_PAD`) | gate | drain | source | body | max differential |
|---|---|---|---|---|---|
| `PAD` high, tri-state | 0 / `VDDIO` | `VDDIO` | `VSSIO` / `VDDIO` | `VSSIO` / `VDDIO` | 3.63 V at `hh`: \|VGD\| of `XMN_PAD`, \|VGS\| of `XMP_PAD` |
| `PAD` low, tri-state | 0 / `VDDIO` | 0 | same | same | 3.63 V at `hh`: \|VGD\| of `XMP_PAD` (gate `VDDIO`, drain 0) |
| driving low / high | 3.63 / 0 V at `hh` | ≈ 0 / ≈ 3.63 V | same | same | 3.63 V at `hh`: \|VGS\| of the on device |
| standby (`OE` low, `DOUT` high, pad high) | as tri-state | | | | as tri-state |

Against ESD.6's 3.30 V normal-operation ceiling this is a **failure at the `hh` corner** (3.63 V,
margin −0.33 V) and exactly 3.30 V (margin 0) at `nn`; at `ll` (2.97 V) the margin is +0.33 V. No
topology tried avoids it: a grounded-source output NMOS whose drain must reach `PAD` has |VGD| = `VDDIO`
when off, and a rail-to-rail I/O gate must reach `VDDIO` to switch its device fully off. Holding the
gate 0.33 V above ground when off would add leakage against GE.6, a series element large enough to drop
0.33 V breaks the 50 Ω that GE.1 allows at 8 mA, and a cascode only moves the differential to the
device below it unless its middle node is clamped below 3.30 V. Proposed correction for #17 (a spec
change by decision record, DR-0001 disposition 1 and open question 1): ratify the ESD.6 steady-state
gate bound of the pad-facing and output-gate devices as `VDDIO` at the SUP.2 high rail, which is the
3.6 V the PDK's own I/O library is characterised at, or reduce the SUP.2 high rail. The per-device
extrema over the seven operating points of every corner are produced by `sim/gpio-dc/collect.py` once
the `force_*` requests have run.

`sg13_lv` gates stay within `VDD` (1.65 V ceiling, ESD.8). HV drains stay within `VDDIO`, below the 5.3 V
of ESD.7. Switching extrema (TB.6) and the ESD pulse (TB.2, with the clamp from #8) are not measured yet.

## Open items

- NC.4 as specified is void for this sizing: the pull-down has more than 4× margin at `sf_m40C_hl`.
  Either the shifter is re-sized to a smaller margin or the fault factor is changed by decision record.
- Switching (GE.5) has not been simulated; the 10 µm pull-down at a 1.08 V gate drive may bound it.
