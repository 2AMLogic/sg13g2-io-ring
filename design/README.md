# design

Schematics (xschem) and the transistor-level netlists of the cells. The
first cell is the `VDDIO` rail clamp, drawn as a hand-written ngspice
subcircuit (issue #8, exploratory).

| File | Cell | Status |
|---|---|---|
| [`io_clamp_vddio.spice`](io_clamp_vddio.spice) | `io_clamp_vddio`, the self-triggered RC rail clamp between `VDDIO` and `VSSIO` ([`spec/io-ring.md`](../spec/io-ring.md) ESD.2) | Transistor-level netlist, schematic simulation only ([`sim/clamp-vddio/`](../sim/clamp-vddio/README.md)). No schematic drawn, no layout, nothing ratified. |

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
