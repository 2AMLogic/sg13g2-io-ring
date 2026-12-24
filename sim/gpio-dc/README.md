# gpio-dc: TB.5 `gpio_dc`, levels and leakage

The DC bench of `design/io_gpio.spice` ([`gen_requests.py`](gen_requests.py) writes
the requests, [run.sh](run.sh) runs them, [`collect.py`](collect.py) grades the
reports). It is a set of `klt sim` requests, not a harness testbench: the in-repo
runner starts one ngspice per point on the launching host, which the dispatch
hosts forbid for a grid, and `klt sim` carries the paired rails, the 25 °C point
and the cross-supply codes that the harness's single supply axis lacks. Issue #29
decides which runner stays; nothing here removes the harness. The model sections,
the OSDI list and the release pin still come from [`../pdk.json`](../pdk.json) and
[`../toolchain.json`](../toolchain.json) through [`../gpio_common.py`](../gpio_common.py).

## Requests

| Request | Rows | Points |
|---|---|---|
| `drive` | GE.1 `VOL` and GE.2 `VOH` at 4 mA and 8 mA; the pad is loaded by a current source | 45 paired |
| `force_ll`, `force_nn`, `force_hh` | GE.6 at three pad biases, GE.7 at `VDDIO` / 2, receiver levels, standby and both drive states; every node of the cell is read in each of the seven operating points, which is how the collector reports each device's `VGS`, `VGD` and `VDS` against ESD.6–ESD.8 | 45 each: five processes × three resistor corners × three temperatures |
| `ge9_ll`, `ge9_nn`, `ge9_hh`, `ge9_hl`, `ge9_lh` | GE.9 on the two shifters alone, one transient driving each input ground → rail → ground, read 1 µs after each edge | 15 each, 75 in all |
| `ctl4_hl`, `nc4_hl` | NC.4 at `sf_m40C_hl`: the healthy point and the same point with the output shifter's pull-down width divided by 4 | one each, run locally |

A `corners.supply_v` key takes literal numbers, so every quantity that must
follow the corner's rails (a pad bias of `VDDIO` / 2, a core high of `VDD`)
is written as a literal and the supply code is split over requests. The two
single-point requests are the only ones that run on the launching host.

## Records

`records/<id>.md` is append-only; its bundle is `corners/<id>/` (requests,
circuit bodies, `klt/<name>/report.json`, `results.tsv`). Every row gives the
worst measured value, the proposed limit, the margin and the binding corner. A
missed limit is a failure with a proposed correction; a point that did not run
is "not run", never a pass.

**Record [`20261224-171500-6715710`](records/20261224-171500-6715710.md) is
INCOMPLETE.** The batch fleet refused every multi-corner launch
(`batch_no_capacity`, shared vCPU budget over-reserved, `--wait-for-capacity 600`
exhausted), so GE.1, GE.2, GE.6, GE.7 and the 75-point GE.9 sweep have no
report yet. What it holds:

- the NC.4 pair at `sf_m40C_hl`, run locally. The healthy shifters meet GE.9
  (output within 1e-4 of the rails, supply currents below 5 nA). The seeded
  fault also meets it: with the pull-down width divided by 4 the output
  shifter still flips within 1 µs. **The control is void for this sizing** and,
  under §8.1, the healthy evidence at that point is not accepted. Single-point
  probes place the dynamic failure boundary between 0.2 µm (fails) and
  0.5 µm (passes); the design uses 10 µm.
- `probes/`: single-corner bring-up runs at `tt_25C_nn` on the launching host
  (`drive`: `VOL` 0.075 V at 4 mA and 8 mA, `VOH` 3.111 V = 0.943 `VDDIO`;
  `force_nn`: tri-state pad current at or below 1 nA at all three biases, pull
  resistance 35.5 kΩ, every node potential read; `ge9_nn`: both shifters at the
  rails with nA supply currents). They are bring-up evidence for one point and
  are not graded as a row result.

Not in this bench: TB.6 (GE.3, GE.4, GE.5), the mismatch Monte Carlo and TB.2.
Single-point DC sweeps of the receiver at seven corners gave `VIH` between
1.47 V and 1.84 V, `VIL` between 1.11 V and 1.55 V and 0.345 V to 0.385 V of
hysteresis ([`../../design/README.md`](../../design/README.md)); those are not
the TB.6 record.
