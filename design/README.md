# design

Schematics (xschem) and the transistor-level netlists of the cells. The netlists so far are
hand-written ngspice subcircuits for the SG13G2 models; no schematic is drawn yet. Only `io_ana` and
`io_ana_lc` have a layout ([exploratory](../layout/README.md#analog-pad-cells-exploratory)).
Simulation evidence is under [`sim/`](../sim/README.md).

| File | Cell | Status |
|---|---|---|
| [`io_clamp_vddio.spice`](io_clamp_vddio.spice) | `io_clamp_vddio`, the self-triggered RC rail clamp between `VDDIO` and `VSSIO` ([`spec/io-ring.md`](../spec/io-ring.md) ESD.2) | Transistor-level netlist, schematic simulation only ([`sim/clamp-vddio/`](../sim/clamp-vddio/README.md)). No schematic drawn; an exploratory [layout](../layout/README.md#vddio-rail-clamp-cell-exploratory). Nothing ratified. |
| [`io_gpio.spice`](io_gpio.spice) | `io_gpio`, the GPIO pad cell ([`spec/io-ring.md`](../spec/io-ring.md) §1, §3) | Transistor-level netlist, schematic simulation only ([`sim/gpio-dc/`](../sim/gpio-dc/README.md), [`sim/gpio-tran/`](../sim/gpio-tran/README.md)). |
| [`io_ana.spice`](io_ana.spice) | `io_ana`, the analog pass-through pad ([`spec/io-ring.md`](../spec/io-ring.md) §1, ESD.1) | [Schematic capacitance](../sim/analog-cap/README.md) and [exploratory layout](../layout/README.md#analog-pad-cells-exploratory) generated from this netlist. For TB.2 see the [unpowered pulse bench](../sim/gpio-esd/README.md). |
| [`io_ana_lc.spice`](io_ana_lc.spice) | `io_ana_lc`, the lower-capacitance variant | As `io_ana`. |

## `io_clamp_vddio`: topology and sizing

```
VDDIO ──XTimer (rppd, 101 kΩ)──┬── XCTimer_0 ∥ XCTimer_1 (10.1 pF total) ── VSSIO
                               │
                               └── gates of XPdrv (PMOS, 400 µm) and XNdrv (NMOS, 5 µm)
VDDIO ── XPdrv ──┬── GCL ── XNdrv ── VSSIO
                 │
VDDIO ── XCff (cap_cmim, 5.1 pF) ──┘        (VDDIO to GCL)
VDDIO ── XClamp (sg13_hv_nmos, 4000 µm / 0.6 µm) ── VSSIO, gate GCL
```

Pins `VDDIO VSSIO VDD VSS`: the cell passes all four rails and uses two.
`VDD` and `VSS` have no connection inside the clamp.

| Instance | Device | Size | Why |
|---|---|---|---|
| `XClamp` | `sg13_hv_nmos` | W = 4000 µm in 80 fingers of 50 µm, L = 0.6 µm | L meets SUP.4. W sets the TB.1 peak: in single-corner probes the rail settles at 2.78 V (`tt`, 25 °C) and 3.39 V (`ss`, 125 °C) when the channel carries 1.3 A at VGS ≈ VDS. |
| `XPdrv` | `sg13_hv_pmos` | W = 400 µm in 8 fingers, L = 0.5 µm | Charges the 11 pF gate of `XClamp` in under 0.5 ns when the timer node lags. L meets SUP.4. |
| `XNdrv` | `sg13_hv_nmos` | W = 5 µm, L = 0.6 µm | Pulls `GCL` down in standby. Narrow on purpose: on a powered rail the clamp triggers when the rail rises about 1.3 V above the timer node (W = 20 µm needed 1.7 V and a 5.0 V peak). |
| `XTimer` | `rppd` | 1 µm wide, 8 legs of 48 µm (`b = 7`) | 101 kΩ at `res_typ` (the model gives 9.904 µA at 1.0 V). A serpentine as it would be drawn. |
| `XCTimer_0`, `XCTimer_1` | `cap_cmim` | Two parallel 82 × 41 µm plates from `NTRI` to `VSSIO` | 10.1 pF total at `cap_typ`. RC ≈ 1.02 µs, about 9 times the 110 ns pulse and a hundredth of the 100 µs ramp (ESD.3). At `res_wcs` × `cap_wcs` it is about 1.23 µs, at `res_bcs` × `cap_bcs` 0.83 µs. |
| `XCff` | `cap_cmim` | 58 µm × 58 µm | 5.1 pF from `VDDIO` to `GCL`. A builder addition, not in the ESD.2 text: it couples the fast edge onto the discharge gate and loads the rail, which keeps the powered TB.3 peak at 4.67 V instead of 5.0 V. It costs in-ramp current in TB.4 (0.33 µA with it). #17 ratifies or rejects it. |

**Bodies.** `XClamp` and `XNdrv` have source and body at `VSSIO` (the
p-substrate). `XPdrv` has source and body at `VDDIO` (its n-well). The
`rppd` bulk is `VSSIO`. No device in the cell is `sg13_lv`, so ESD.8 and
SUP.5 do not apply.

**How it triggers.** `VDDIO` rising faster than the timer can follow leaves
`NTRI` low against the rail, the PMOS turns on, and `GCL` follows the rail:
the discharge device is on with VGS ≈ VDS. The clamp releases when `NTRI`
reaches the driver's trip point. On a rail that is already powered the timer
node starts at the standby voltage, so the clamp triggers only once the rail
has risen about 1.3 V above it, and it releases as soon as the rail returns
to standby, whatever the timer (this is why the proposed NC.2 does not hold
the clamp on; see the record).

**The `open_pulldown` hook.** `open_pulldown=1` on the instance removes
`XNdrv`. The cell is 0. The TB.3 record uses it as the hold-on fault it
proposes in place of NC.2.

**Sizes are exploratory.** They come from single-corner probes on ngspice-47
and the full benches under `sim/clamp-vddio/records/`. The
[exploratory layout](../layout/README.md#vddio-rail-clamp-cell-exploratory) is
200 × 250 µm and extends beyond the 55 µm circuit zone.

Each timer plate is `ct` wide and `ct/2` long. At the default `ct=82u`, each
occupies 3,362 µm², below the PDK's MIM.g limit of 5,625 µm² per device.
The earlier single square and the two parallel plates both occupy 6,724 µm².
Their total perimeter increases from 328 to 492 µm. At the pinned model's
nominal temperature, 1.5 fF/µm² of area and 40 aF/µm of perimeter give
10.10568 pF for the pair, up 6.56 fF (0.065%) from 10.09912 pF for the square.
[IHP v0.3.0 capacitor model](https://github.com/IHP-GmbH/IHP-Open-PDK/blob/5cccb161f7492697cfa52eb14dc03beb00bdca9e/ihp-sg13g2/libs.tech/ngspice/models/capacitors_mod.lib#L45-L63)
and [typical corner](https://github.com/IHP-GmbH/IHP-Open-PDK/blob/5cccb161f7492697cfa52eb14dc03beb00bdca9e/ihp-sg13g2/libs.tech/ngspice/models/cornerCAP.lib#L20-L26).

## `io_gpio`: pins, sizing and stress

### Pins

`io_gpio PAD DIN DOUT OE PD DRV VDD VSS VDDIO VSSIO`. `OE` high drives `PAD`; `PD` high with `OE` low
enables the weak pull-down; `DRV` high selects both driver slices (8 mA), low one (4 mA). `DIN` follows
`PAD`. Body ties: HV NMOS to `VSSIO`, HV PMOS to `VDDIO`, LV NMOS to `VSS`, LV PMOS to `VDD`. The two
grounds are one substrate and are not shorted in the netlist (SUP.6).

### Blocks and sizing

Every subcircuit takes its sizes as parameters, so a bench can seed a fault (NC.4 divides `wpd` by 4).

| Subcircuit | Devices | Size | What it does |
|---|---|---|---|
| `io_gpio_upshift` | `XMPD_A`, `XMPD_B` `sg13_hv_nmos` | 20 / 0.6 µm | HV pull-downs whose gates are the core input and its inverse (`XMIN_N/P`, LV 1.0 / 1.5 µm, L 0.13 µm): the pull-down gates never leave the core domain |
| | `XMPL_A`, `XMPL_B` `sg13_hv_pmos` | 1.75 / 0.5 µm | cross-coupled latch; no static current once flipped. Its pull-up is the slow edge of the output path, so its W/L sets the GE.5 delay |
| | `XMO_N/P` `sg13_hv_*` | 10 / 0.6, 13 / 0.5 µm | output inverter, rail to rail in `VDDIO` |
| | `XMR_SET`, `XMR_CLR` `sg13_hv_nmos` | 5 / 0.6 µm | pull the latch nodes `lb` and `la` down while `VDD` is off; `set` forces the output high, `clr` low |
| `io_gpio_poc` | `XDN`, `XDP` `sg13_hv_*`, then `XB1`, `XB2` | 10 / 0.6, 0.3 / 20 µm | core-supply detector in the `VDDIO` domain: `poc` is high while `VDD` is down |
| `io_gpio_downshift` | `XD_N/P` `sg13_hv_*` | 2.0 / 0.6, 3.0 / 0.5 µm | thick-oxide inverter powered from `VDD`, gates take the full `VDDIO` swing, output is a 1.2 V level; `XLV_N/P` (LV 1.0 / 1.5 µm) restore it |
| `io_gpio_hyst` | `XI1_N/P`, `XI2_N/P` `sg13_hv_*` | 4.0 / 0.6, 6.6 / 0.5 µm | non-inverting hysteretic buffer: inverter, inverter, and a weak third inverter `XF_N/P` (0.70 / 0.6, 1.15 / 0.5 µm) feeding back into the first node |
| `io_gpio_receiver` | `XRIN` `rppd` | 1 × 2 µm, about 565 Ω | `PAD` → `rxi`; secondary `dpantenna` `rxi` → `VDDIO` and `dantenna` `VSSIO` → `rxi` (5 × 2 µm each), both returning to the I/O rails (ESD.1, DR-0001 disposition 3) |
| `io_gpio_driver_slice` | `XMN_PAD` `sg13_hv_nmos` | 10 × 10 / 0.6 µm | source `VSSIO`, drain `PAD` (LU.1) |
| | `XMP_PAD` `sg13_hv_pmos` | 10 × 13 / 0.5 µm | source `VDDIO`, drain `PAD` |
| `io_gpio_pulldown` | `XRPD` `rppd`, `XMNPD` `sg13_hv_nmos` | 0.5 × 69 µm (about 35 kΩ), 5 / 0.6 µm | resistor from `PAD`, switch to `VSSIO` |
| `io_gpio_inv`, `_nand2`, `_nand3`, `_nor2` | `sg13_lv_*` | L 0.13 µm, W 1–2 µm | core logic |
| cell | `XDPU` `dpantenna` PAD → `VDDIO`, `XDPL` `dantenna` `VSSIO` → `PAD` | 7 × 10 µm each | primary ESD stage |

**Up-shifter sizing.** The output inverter hangs off the latch node that a latch PMOS
pulls up, so the latch's W/L, not the pull-down's, sets how fast a driver gate moves. The
pull-down must still win against a fully on latch PMOS at `sf_m40C_hl`, where the HV PMOS at
|VGS| = 3.63 V carries about 11 times the current per W/L of the HV NMOS at `VGS` = 1.08 V
(single-device probes). The pull-down-to-latch W/L ratio is 9.5 (20 / 0.6 against 1.75 / 0.5).
In single-corner probes of the shifter alone at `sf_m40C_hl` the flip fails between ratios 4
and 6: it fails at 4.0 and completes at 6.0, so the healthy ratio has 1.6 to 2.4 times the
margin, and the NC.4 fault (pull-down width / 4, ratio 2.4) is below it. The same probes flip
at `sf_125C_hl`, `sf_25C_hl`, `fs_m40C_hl`, `ff_m40C_hl`, `ff_m40C_lh` and `ss_125C_ll`. The
first sizing (pull-down 10 / 0.6 µm, latch 0.42 / 3.0 µm, ratio 119) left `PAD` frozen at
`ss_125C_ll` and let the /4 fault flip; both are in the superseded records named below.

Shifter connections (non-inverting): `pgate_a = NAND(DOUT, OE)`, `ngate_a = NOR(DOUT, !OE)`,
`pgate_b = NAND(DOUT, OE, DRV)`, `ngate_b = NOR(DOUT, !(OE · DRV))`, `pull_h = PD · !OE`. With `OE` low
both driver gates are off and the pull-down alone is enabled by `PD`.

With `VDD` off, `poc` drives `set` on the two PMOS-gate shifters and `clr` on the two NMOS-gate
shifters and on the pull-down shifter, so both slices and the pull-down are off and `PAD` is high
impedance whatever the latches held (see "Power sequencing").

Diode polarity: `dpantenna` has its anode (PSD) on the pad-facing node and its cathode (n-well) on
`VDDIO`; `dantenna` has its anode (substrate) on `VSSIO` and its cathode on the pad-facing node.
The models are reverse-bias models with no corner and no statistics (§6.1).

### Measured (exploratory; `sim/gpio-dc` and `sim/gpio-tran`)

Limits are the proposed values. Records are append-only under `sim/`; the two cited here are
[`sim/gpio-dc/records/20261224-213625-cae604e`](../sim/gpio-dc/records/20261224-213625-cae604e.md)
(TB.5, the whole grid) and
[`sim/gpio-tran/records/20261224-213626-cae604e`](../sim/gpio-tran/records/20261224-213626-cae604e.md)
(TB.6), both on the netlist above. They supersede `3e936aa` and `a09b59e`, taken on the first
sizing. The mismatch Monte Carlo of §7.1 is
[`sim/gpio-mc/records/20261224-233048-e95a663`](../sim/gpio-mc/records/20261224-233048-e95a663/record.md),
21,600 seeded draws on the same netlist with the NC.5 control passing at all 18 points.

| Row | Result | Worst point |
|---|---|---|
| GE.1 `VOL` at 4 and 8 mA | 0.123 V against 0.4 V, all 45 corners | `ss_125C_ll` |
| GE.2 `VOH` at −4 and −8 mA | 0.894 `VDDIO` against 0.8, all 45 corners | `ss_125C_ll` |
| GE.3 `VIH` / `VIL` | 1.897 V against 2.0 V; 1.051 V against 0.8 V, 44 of 45 corners: `sf_m40C_hh` aborted (see "Open items") | `sf_125C_hh`, `fs_m40C_ll` |
| GE.4 hysteresis | 337 mV against 200 mV, the same 44 corners | `ff_125C_ll` |
| GE.5 output path, 50 MHz into 20 pF | passes at `sf_m40C_hl` with 5.34 ns to spare (slowest crossing 4.66 ns of the 10 ns half-cycle; 0.73 ns on the first sizing). **Not run at `ss_125C_ll`**: the deck stalls the solver there (see "Open items") | `ss_125C_ll` |
| GE.5 input path | passes at `sf_m40C_hl` (slowest crossing 1.05 ns). Not run at `ss_125C_ll`, same stall | `ss_125C_ll` |
| GE.6 tri-state leakage | 0.93 nA against 100 nA at `tt_25C_nn`; 25 nA against 1 µA at `ff_125C_hh` | |
| GE.7 pull resistance | 31.6 to 40.1 kΩ against 20 to 60 kΩ, at `res_typ`, `res_bcs` and `res_wcs` | |
| GE.9 shifter logic and current | both paths at the rails, supply currents below 22 nA against 1 mA, all 75 points | |
| NC.4 at `sf_m40C_hl` | **the control bites**: the healthy shifter meets GE.9; with the pull-down width / 4 the output stays at 0 Vdest for a high input and the shifter draws 114 µA, so the fault fails GE.9 | |
| ESD.6, ESD.7, ESD.8 | see the next section | |
| GE.3, GE.4 mismatch (1200 draws at the four §7.1 points) | `VIH` at most 1.857 V and `VIL` at least 1.170 V; hysteresis 328 to 398 mV in every draw that ran. **GE.3 and GE.4 fail MC.6 at `ff_m40C_hh` and `ff_125C_hh`**: one draw in 1200 at each aborts at the receiver's switching point (see "Open items") | `ff_125C_hh`, `ss_125C_ll` |
| GE.6 mismatch (1200 draws at `tt_25C_nn`, `ff_125C_hh`) | largest pad current 0.927 nA against 100 nA, 25.7 nA against 1 µA | |
| GE.7 mismatch (1200 draws at the four points × three resistor corners) | 31.35 to 40.48 kΩ against 20 to 60 kΩ | `ff_m40C_hh` `res_bcs`, `ss_125C_ll` `res_wcs` |

In the exploratory deck that clears the 125 °C stall (the `dantenna` models' transit time at
1 ps instead of the PDK's 700 ns; [`sim/gpio-tran/repro`](../sim/gpio-tran/repro/README.md)),
both GE.5 paths cross every half-cycle of the 80 checked periods at `ss_125C_ll`: `PAD` 90 %
5.27 ns after each `DOUT` rise and 10 % 3.71 ns after each fall (4.73 ns to spare), `DIN` 90 %
0.58 ns and 10 % 1.28 ns after the `PAD` edges (8.72 ns to spare). That is a model alteration
and not a record; it says the sizing meets the row, not that the row is met.

### Power sequencing (exploratory; `sim/gpio-seq`)

The bench ([`sim/gpio-seq`](../sim/gpio-seq/README.md)) runs 14 startup and `VDD`-removal cases at
30 points. Its cutoff (`VDD` below 0.30 V with `VDDIO` above 0.9 of its value) and pad-current bound
(1 µA) are bench criteria of issue #91, not spec rows.

- **Before the fix** (record
  [`20261229-191757-71e999b-baseline`](../sim/gpio-seq/records/20261229-191757-71e999b-baseline/record.md),
  420 of 420 units): the suspected behaviour reproduces. With opposite latch states both output
  devices conduct, up to 74.9 mA from `VDDIO` for up to 41.8 µs, the length of the `VDD`-off window.
  On `VDD` removal while driving or pulling, the driver or pull-down stays on. 270 units miss.
- **With the detector and set/clr devices** (record
  [`20261229-195441-71e999b`](../sim/gpio-seq/records/20261229-195441-71e999b/record.md)): 419 units
  ran and all meet the criteria. Both slices and the pull-down stay off with `VDD` off.
  `vdd_first_drive_lo__fs_25C_ll` stops with `timestep too small` on a receiver diode; the same
  deck with a 10 ns maximum step meets
  ([`20261229-202758-694fc06`](../sim/gpio-seq/records/20261229-202758-694fc06/record.md)).
- **While `VDDIO` itself is still ramping** (below 0.9, not graded) the pad current still peaks at
  1.08 mA and stays above 1 µA for up to 0.98 µs (baseline: 52.8 mA, 7.72 µs).
- **Detector trip.** `poc` falls through `VDDIO`/2 at `VDD` = 0.42 to 0.71 V over the 30 points
  ([`20261229-205625-694fc06-poc-trip`](../sim/gpio-seq/records/20261229-205625-694fc06-poc-trip/record.md)),
  above the 0.30 V cutoff and below the 1.08 V lowest core rail. The 0.45 to 0.73 V in the netlist
  comment was an estimate made before this record; the record's figures apply.
- **Added standby current.** With both rails on and `PAD` at 0 or `VDDIO`, `VDDIO` current rises
  from at most 34 nA to 0.26–0.88 µA: the detector's long PMOS.

**Powered behaviour after the change** (TB.5, TB.6):

- GE.6 ([`sim/gpio-dc/records/20261229-205505-694fc06`](../sim/gpio-dc/records/20261229-205505-694fc06.md)):
  0.93 nA at `tt_25C_nn` against 100 nA, 25 nA at `ff_125C_hh` against 1 µA.
- GE.9, same record: **15 of 75 points** (the `hh` supply code) ran and meet the limits, with supply
  currents below 22 nA. The other 60 points are **not run**: the fleet refused or never started the
  launches. GE.1, GE.2 and GE.7 are not run on the new netlist either.
- GE.5 ([`sim/gpio-tran/records/20261229-190747-71e999b`](../sim/gpio-tran/records/20261229-190747-71e999b.md)):
  at `sf_m40C_hl` the output path's slowest crossing is 4.77 ns (5.23 ns to spare; 4.66 ns before)
  and the input path's 1.05 ns. At `ss_125C_ll` both are **not run**: the output deck stops with
  `timestep too small` at 14.7 ns and the input deck is killed at its 600 s limit.
- ESD.6 still fails for HV devices that swing with the `hh` rail, the detector's among them
  (3.63 V against 3.30 V), on the same ground as the next section.

The sections below quote the netlist before this change (records `cae604e`).

### Output bias and device stress (ESD.6–ESD.8)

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
3.6 V the PDK's own I/O library is characterised at, or reduce the SUP.2 high rail. The per-device extrema over the seven operating points of every corner are in the TB.5 record:
43 HV devices fail at the `hh` corners, every one of them by exactly the 3.63 V rail.

`sg13_lv` gates stay within `VDD` (1.65 V ceiling, ESD.8). HV drains stay within `VDDIO`, below the 5.3 V
of ESD.7. The ESD pulse (TB.2, with the clamp from #8) is not measured yet.

**Switching extrema (TB.6).** In the 50 MHz toggle the nodes do not stay inside the rails. At
`sf_m40C_hl` the up-shifter's latch nodes overshoot: when a latch flips, the node that is falling
drags the other one below ground through the latch PMOS's gate-drain capacitance, so the largest
gate differential on `XMPL_A` of every up-shifter is 4.11 V (`|VGS|`, `XS_PA`; 4.10 V on the
others), 0.48 V above the rail and 0.81 V above ESD.6, and `|VGD|` on `XMPL_B` reaches 3.90 V.
The receiver's HV gates reach 3.69 V. The `sg13_lv` gates of the down-shifter reach 1.61 V against
the 1.65 V of ESD.8 at that point (`nxl` overshoots when `rxh` switches), a margin of 40 mV; on
the two runs that completed they pass, and because the two 125 °C runs did not run, ESD.8
(switching) is graded over two of the four toggle runs and stays "incomplete". The ESD pulse
(TB.2, with the clamp from #8) is not measured yet.

### Open items

- **TB.2 has a bench and no record** ([`sim/gpio-esd`](../sim/gpio-esd/README.md)). Single-corner
  probes there predict failures of the path charge through the primary diodes, ESD.6, ESD.7 and
  ESD.11 with the pinned diode models, whose series resistance comes to kilohms in forward bias.
  The row stays "not run" until the grid runs.
- **Power sequencing is exploratory and partly covered.** See "Power sequencing" above. Not covered:
  `VDD` held between the 0.30 V bench cutoff and the functional core supply (below the detector's
  trip `PAD` is released, above it the latches hold what they held), ramp rates other than 10 µs, a
  floating core rail, mismatch of the detector, resistor corners and layout parasitics. One of the
  420 units does not converge at the bench's time step.
- NC.4 bites on this sizing: the healthy shifter meets GE.9 at `sf_m40C_hl` and the /4 fault fails
  it (record `cae604e`). The fault factor is left as specified; no change is proposed to #17.
- **GE.5 at `ss_125C_ll` cannot be recorded with the pinned models in ngspice-47.** From 120 °C
  up the deck stalls the solver on the receiver-gate node's secondary `dantenna`, on both toggle
  paths and at every process probed; the stall is in the diode model's transit-time, series-
  resistance and breakdown terms together, and no solver option moves it. The reproducer, the
  variants that name those parameters and the exploratory run that clears them are in
  [`sim/gpio-tran/repro`](../sim/gpio-tran/repro/README.md). Proposed correction for #17: a
  simulation-model decision record that pins a simulator whose diode model does not stall, or
  sets the `dantenna` transit time to the `dpantenna` value for the TB.6 decks. Until then the
  row stays "not run" at its corner.
- **GE.3 and GE.4 do not meet MC.6 at `ff_m40C_hh` and `ff_125C_hh`.** In the mismatch Monte Carlo
  ([`sim/gpio-mc`](../sim/gpio-mc/README.md)) one draw in 1200 at each of these two points stops the
  solver with `timestep too small` at the receiver's switching point (0.242 ms and 0.254 ms), the
  same event as the `sf_m40C_hh` abort below; the other 1199 draws at each are far inside the limits.
  A draw that does not converge fails its point, so both are recorded as failures. Proposed
  correction for #17: the receiver's switching-point abort needs a diagnosed deck (the regenerative
  switching of `io_gpio_hyst`) or a simulation-model decision record, as the 125 °C stall does.
- **An operating-point solve can land on a latch's unstable equilibrium.** Without a `.nodeset` on
  the up-shifters' latch nodes, 6 of 14,400 pull draws read a driver slice instead of the pull
  (2.2 Ω to 2.9 Ω); with it every draw reads the pull. The nodeset is in every operating-point Monte Carlo
  deck; the TB.5 `force` request has no such hint and has not shown the event in its 135 points.
- **The receiver ramp aborts at `sf_m40C_hh`** (`timestep too small` at 0.25 ms, the switching
  point, on node `xdut.xrx.xhy.n1`), so GE.3 and GE.4 are graded over 44 of 45 corners in record
  `cae604e`. The receiver did not change and the same point ran in the superseded record
  `a09b59e`; the abort is a numerical event of the hysteretic stage's regenerative switching at
  that corner and is not diagnosed.

## `io_ana` and `io_ana_lc`: connectivity and sizing

Pins `PAD A VDD VSS VDDIO VSSIO`. `PAD` -`rppd`- `A`; `dpantenna` to `VDDIO` and `dantenna` from
`VSSIO` at both `PAD` and `A` (ESD.1). No MOS device; `VDD` and `VSS` pass through. The `rppd` bulk is
`VSSIO`.

| Device | `io_ana` | `io_ana_lc` | Basis |
|---|---|---|---|
| Primary `dpantenna`, `dantenna` | 2 × 1.26 × 27.78 µm each (70 µm²) | 1 × 1.26 × 27.78 µm each (35 µm²) | The PDK's `sg13g2_IOPadAnalog` uses two such fingers (`sg13g2_DCNDiode`, `sg13g2_DCPDiode` in `sg13g2_io.cdl`). `io_ana_lc` keeps one, for GE.8's 150 fF. |
| Series `rppd` | 1 × 2 µm | same | `sg13g2_SecondaryProtection` (the CDL states 586.9 Ω; the model's value is in the record) |
| Secondary `dpantenna` | 0.64 × 4.98 µm | same | `sg13g2_SecondaryProtection` |
| Secondary `dantenna` | 0.64 × 3.1 µm | same | `sg13g2_SecondaryProtection` |

The PDK cell also has MOS clamps on the pad; ESD.1 does not, so they are not copied, and the PDK
cell is a precedent for the diode sizes, not evidence that this smaller circuit survives a strike.

**Trade-off.** Halving the primary diodes is what buys `io_ana_lc` its capacitance. The [TB.2 bench](../sim/gpio-esd/README.md) measures
how much pulse charge each primary diode carries and how far `PAD` and `A` move with the clamp
on the shared rails. `io_ana` has a
[TB.2 record](../sim/gpio-esd/records/io_ana/20261229-193648-f14bffe/record.md): FAIL on ESD.11, with most runs
incomplete and no negative-polarity result. `io_ana_lc` has a
[TB.2 record](../sim/gpio-esd/records/io_ana_lc/20261231-133820-ea38b9d/record.md): FAIL on ESD.11 and on the
upper primary diode's charge floor (35.51 nC against 35.75 nC), with 18 of 54 healthy runs complete,
no negative-polarity result and NC.3 not demonstrated. The pinned diode models lack
validation in high-current forward conduction.
