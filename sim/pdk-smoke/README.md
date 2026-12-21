# pdk-smoke

The first simulation under `sim/`, and the evidence that the simulation pin
([`../pdk.json`](../pdk.json), [`../toolchain.json`](../toolchain.json)) and
the SG13G2 model loading work. It has no cell in it, and no specification
row depends on it.

## What it runs

One operating point per process corner, `tt` then `ff`, with every bias and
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

For each drain current, `corner_pair_spread` compares `tt` and `ff` at the
same temperature and supply. Both corners must be present, even when the
run includes other corners. A family that stays at its typical section has
zero spread. The floor of 0.001 % is well below the 19.1 % LV spread and
12.0 % HV spread in the first record.

- The record **passes** when both currents change between `mos_tt` and
  `mos_ff`.
- It **fails**, naming the current, when either stays at its typical value,
  even if the other switches. The harness's generic selftest alone cannot
  see that: it passes as soon as any one measurement moves.
- `i_rppd_a` is measured and not limited. It is read as the control that the
  passive section did not move: its process spread is in the record's
  Summary, and the passive sections named on the record's Process line are
  the same at both corners.

`sim/tests/test_pdk_smoke.py` runs this same check, from the manifest,
against synthetic results for both faults.

## Running it

From `sim/`:

```
python3 -m harness.cli selftest pdk-smoke
python3 -m harness.cli run pdk-smoke --corners tt,ff \
    --subset-reason "PDK model-loading smoke test at fixed bias and temperature"
```

The selftest runs the pin preflight and then the all-typical negative
control; it writes no record. `--subset-reason` is required for a recorded
run: one temperature, one supply and two corners are a subset of the
mandated PVT matrix by design, because the matrix belongs to the cell
benches and this experiment isolates model selection.

## Reading a record

Records are in `records/<record-id>.md`, append-only.

- **Corner matrix run** names, on its Process line, the section of every
  device family at each corner: the two MOS families differ between `tt`
  and `ff`, `res` and `cap` do not.
- **Evidence** states each device's terminal biases and the common
  temperature.
- **Environment** names the PDK release and the marker file it was read
  from, the ngspice version, every OSDI file loaded and the toolchain pin
  verdict.
- **Summary** gives each current's minimum and maximum with the corner id
  each was taken at.
- **Raw evidence** points into `corners/<record-id>/`: each point's composed
  deck and ngspice log, and `frozen/`, the exact manifest and netlist
  fragment the decks include.

`netlist-snapshots/<record-id>.spice` is the fragment as the record took it.
`_build/` and `_selftest/` are scratch workspaces, kept for diagnosis and
not committed.

## Layout

| Path | What it is |
|---|---|
| `testbench/tb.json` | The manifest: devices' sizes, biases as parameters, the measurements, the two checks and the evidence fields. |
| `testbench/pdk-smoke.spice` | The netlist fragment: the three devices and their sources. The harness supplies models, `.temp` and the control block. |
| `records/` | The records. |
| `corners/<record-id>/` | Per-record evidence bundles. |
| `netlist-snapshots/` | Per-record copies of the fragment. |
