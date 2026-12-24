# design

Schematics (xschem) and the transistor-level netlists of the cells. The netlists so far are
hand-written ngspice subcircuits for the SG13G2 models; there is no layout and no schematic drawn yet.
Simulation evidence is under [`sim/`](../sim/README.md).

| File | Cell | Status |
|---|---|---|
| [`io_clamp_vddio.spice`](io_clamp_vddio.spice) | `io_clamp_vddio`, the self-triggered RC rail clamp between `VDDIO` and `VSSIO` ([`spec/io-ring.md`](../spec/io-ring.md) ESD.2) | Transistor-level netlist, schematic simulation only ([`sim/clamp-vddio/`](../sim/clamp-vddio/README.md)). No schematic drawn, no layout, nothing ratified. |
| [`io_gpio.spice`](io_gpio.spice) | `io_gpio`, the GPIO pad cell ([`spec/io-ring.md`](../spec/io-ring.md) §1, §3) | Transistor-level netlist, schematic simulation only ([`sim/gpio-dc/`](../sim/gpio-dc/README.md), [`sim/gpio-tran/`](../sim/gpio-tran/README.md)). |

## `io_clamp_vddio`: topology and sizing

```
VDDIO ──XTimer (rppd, 101 kΩ)──┬── XCTimer (cap_cmim, 10.1 pF) ── VSSIO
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
| `XCTimer` | `cap_cmim` | 82 µm × 82 µm | 10.1 pF at `cap_typ` (1.5 fF/µm² plus the perimeter term). RC ≈ 1.02 µs: 9 times the 110 ns pulse and a hundredth of the 100 µs ramp (ESD.3). At `res_wcs` × `cap_wcs` it is 1.23 µs, at `res_bcs` × `cap_bcs` 0.83 µs. |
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
and the full benches under `sim/clamp-vddio/records/`. Nothing is laid out:
the two capacitors, the resistor and the 4000 µm device are estimated to fit
a 150 µm wide cell (a multiple of 5 µm, CELL.14) in the 55 µm circuit zone.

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

Diode polarity: `dpantenna` has its anode (PSD) on the pad-facing node and its cathode (n-well) on
`VDDIO`; `dantenna` has its anode (substrate) on `VSSIO` and its cathode on the pad-facing node.
The models are reverse-bias models with no corner and no statistics (§6.1).

### Measured (exploratory; `sim/gpio-dc` and `sim/gpio-tran`)

Limits are the proposed values. Records are append-only under `sim/`; the two cited here are
[`sim/gpio-dc/records/20261224-181034-3e936aa`](../sim/gpio-dc/records/20261224-181034-3e936aa.md)
(TB.5, the whole grid) and
[`sim/gpio-tran/records/20261224-182621-a09b59e`](../sim/gpio-tran/records/20261224-182621-a09b59e.md)
(TB.6).

| Row | Result | Worst point |
|---|---|---|
| GE.1 `VOL` at 4 and 8 mA | 0.123 V against 0.4 V, all 45 corners | `ss_125C_ll` |
| GE.2 `VOH` at −4 and −8 mA | 0.894 `VDDIO` against 0.8, all 45 corners | `ss_125C_ll` |
| GE.3 `VIH` / `VIL` | 1.897 V against 2.0 V; 1.051 V against 0.8 V, all 45 corners | `sf_125C_hh`, `fs_m40C_ll` |
| GE.4 hysteresis | 337 mV against 200 mV, all 45 corners | `ff_125C_ll` |
| GE.5 output path, 50 MHz into 20 pF | **fails at `ss_125C_ll`**: `PAD` does not move. Passes at `sf_m40C_hl` with 0.73 ns to spare (slowest crossing 9.27 ns of the 10 ns half-cycle) | see "Open items" |
| GE.5 input path | passes at `sf_m40C_hl` (slowest crossing 1.05 ns). **Not measured at `ss_125C_ll`**: ngspice did not finish that run in 1800 s, twice, nor a 60 ns cut of the same deck in 900 s, on a loaded host; the same deck runs in 38 s at `sf_m40C_hl` | `ss_125C_ll` |
| GE.6 tri-state leakage | 0.93 nA against 100 nA at `tt_25C_nn`; 25 nA against 1 µA at `ff_125C_hh` | |
| GE.7 pull resistance | 31.6 to 40.1 kΩ against 20 to 60 kΩ, at `res_typ`, `res_bcs` and `res_wcs` | |
| GE.9 shifter logic and current | both paths at the rails, supply currents below 22 nA against 1 mA, all 75 points | |
| ESD.6, ESD.7, ESD.8 | see the next section | |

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
40 HV devices fail at the `hh` corners, every one of them by exactly the 3.63 V rail.

`sg13_lv` gates stay within `VDD` (1.65 V ceiling, ESD.8). HV drains stay within `VDDIO`, below the 5.3 V
of ESD.7. The ESD pulse (TB.2, with the clamp from #8) is not measured yet.

**Switching extrema (TB.6).** In the 50 MHz toggle the nodes do not stay inside the rails. At
`sf_m40C_hl` the up-shifter's latch nodes overshoot: when a latch flips, the node that is falling
drags the other one below ground through the latch PMOS's gate-drain capacitance, so the largest
gate differential on `XMPL_A` of every up-shifter is 4.09 V (`|VGS|`), 0.46 V above the rail and
0.79 V above ESD.6, and `|VGD|` on `XMPL_B` reaches 3.96 V. The receiver's HV gates reach 3.66 V.
The `sg13_lv` gates of the down-shifter reach 1.61 V against the 1.65 V of ESD.8 at that point
(`nxl` overshoots when `rxh` switches), a margin of 40 mV; they pass. The ESD pulse (TB.2, with the
clamp from #8) is not measured yet.

### Open items

- `io_gpio_upshift` has no defined state with `VDD` down and `VDDIO` up: both HV pull-downs are off and
  the latch holds an arbitrary value, so both driver gates can be asserted. ESD.6 includes the whole
  power ramp; the sequencing behaviour is neither designed for nor simulated.
- NC.4 as specified is void for this sizing: the fault (pull-down width / 4) still meets GE.9 at `sf_m40C_hl`.
  Either the shifter is re-sized to a smaller margin or the fault factor is changed by decision record.
- **GE.5 fails on the output path at `ss_125C_ll`, and the cause is the latch pull-up, not the
  pull-down.** The 10 µm pull-down flips its latch node within 0.6 ns of the `DOUT` edge at
  `ss_25C_ll`, but the cross-coupled `XMPL` pair (0.42 / 3.0 µm, W/L 0.14) then charges the other
  latch node at about 0.15 V/ns: 8.2 ns after the edge it has reached 1.0 V and never reaches the
  output inverter's trip point before `DOUT` falls again, so the driver gates stay off and `PAD`
  does not move. At `sf_m40C_hl` the fast PMOS and the 3.63 V rail make the same flip in time, with
  0.73 ns to spare. Scaling the latch's width alone does not fix it (its own gate area grows with
  it): in single-corner probes at `ss_25C_ll` with the pull-down at 40 µm and the latch at
  1.68 / 3.0 µm or 3.36 / 3.0 µm, `PAD` still reached 90 % more than 10 ns after the edge. Shortening
  the latch channel does: with the pull-down at 40 µm and the latch at 0.7 / 1.0 µm or 1.4 / 1.0 µm,
  `PAD` reached 90 % 7.7 ns and 6.3 ns after the edge; with the pull-down at 20 µm and the latch at
  0.7 / 1.0 µm, 6.6 ns. These are probes of a modified copy of the netlist at 25 °C, not a record.
  Proposed correction for the next increment: re-size the up-shifter that way, then re-run TB.5 and
  TB.6 in full. A stronger latch is also what NC.4 needs to bite: today the /4 fault still flips the
  latch, so the control is void, and it should be re-judged on the re-sized shifter before any
  fault-factor change is proposed to #17.
- **The GE.5 input path does not simulate at `ss_125C_ll` in this deck.** The same request
  completes in 38 s at `sf_m40C_hl`, but at `ss_125C_ll` (slow devices, 125 °C, `VDDIO` 2.97 V)
  ngspice did not finish 2.04 µs in 1800 s, twice, nor the first 60 ns in 900 s: the solver's
  step collapses there, so it is the deck or the corner, not the run length. The receiver does
  switch at that corner on the slow ramp (GE.3 and GE.4 are measured at `ss_125C_ll`), so the
  fast `PAD` edge into the receiver is the likely trigger. Not yet diagnosed; the row stays
  "not run" at that point until it is.
