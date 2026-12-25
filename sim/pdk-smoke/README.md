# pdk-smoke

The first simulation under `sim/`, and the evidence that the simulation pin
([`../pdk.json`](../pdk.json), [`../toolchain.json`](../toolchain.json)) and
the SG13G2 model loading work. It has no cell in it, and no specification
row depends on it.

## What it runs

One `klt sim` operating point per process corner, `tt` then `ff`, with every bias and
the temperature the same at both corners. Only the MOS sections switch.

| Device | Model | Bias | Size |
|---|---|---|---|
| LV NMOS | `sg13_lv_nmos`; `mos_<p>` of `cornerMOSlv.lib` | VGS = VDS = 1.20 V, VBS = 0 V | W/L = 10/0.13 µm |
| HV NMOS | `sg13_hv_nmos`; `mos_<p>` of `cornerMOShv.lib` | VGS = VDS = 3.30 V, VBS = 0 V | W/L = 10/0.5 µm |
| Poly resistor | `rppd`; `res_typ` of `cornerRES.lib` | 1.20 V across it, bulk at 0 V | 2 × 2 µm |

The temperature is 27 °C for every device, the models' reference
temperature. `cap_typ` of `cornerCAP.lib` is loaded at both corners; no
capacitor is instantiated.

| Measurement | Expression | Meaning |
|---|---|---|
| `id_lv_a` | `-@vdlv[i]` | LV NMOS drain current, in amperes |
| `id_hv_a` | `-@vdhv[i]` | HV NMOS drain current, in amperes |
| `i_rppd_a` | `-@vrppd[i]` | current through the resistor, in amperes |

## The comparison

A drain current must differ between `tt` and `ff` by at least 0.001 %, well
below the 19.1 % LV and 12.0 % HV spreads in the records. A family that stays at
its typical section has zero spread.

- The run **passes** when both currents move and every planted fault fails as
  it should.
- It **fails**, naming the current, when either stays at its typical value,
  even if the other switches.
- `i_rppd_a` is measured and not limited: the control that the passive section
  did not move.

The planted faults hold `mos_lv`, `mos_hv`, then both, at `mos_tt` in the `ff`
bundle; each run must fail naming exactly the families held.
`sim/tests/test_pdk_smoke.py` runs the same grading against synthetic results.

## Running it

From the repository root:

```
python3 sim/pdk-smoke/run.py check    # host check, no record
python3 sim/pdk-smoke/run.py record   # the same, then a record
```

To run with the pinned klt build instead of the installed one, prefix
`uvx --from <klt_install of ../../layout/toolchain.json>`. What a drifted host
gets is in [`../README.md`](../README.md).

Both points are single-corner requests run with `--backend local`, because the
experiment tests the host it runs on. The matrix is fixed; `run.py` has no
corner selection.

## Reading a record

Records are in `records/<record-id>.md`, append-only. Each names the PDK
release, the ngspice version, the klt commit and the OSDI digests, gives both
points' currents and the planted-fault outcomes, and points into
`corners/<record-id>/`: per point the request, the frozen netlist body, the
`klt sim` report, the composed deck and the ngspice log.

`20261221-183329-e56c534` was taken with the removed in-repo runner. Its
`corners/` bundle and `netlist-snapshots/` copy are kept as they were.

`_build/` is a scratch workspace and is not committed.

## Layout

| Path | What it is |
|---|---|
| `run.py` | Writes the requests, runs `klt sim`, grades, records. |
| `testbench/pdk-smoke.spice` | The circuit body: the three devices, their sources and sizes. |
| `records/` | The records. |
| `corners/<record-id>/` | Per-record evidence bundles. |
