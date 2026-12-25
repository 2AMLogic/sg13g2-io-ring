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
| `drive_ll`, `drive_nn`, `drive_hh` | GE.1 `VOL` and GE.2 `VOH` at 4 mA and 8 mA; the pad is loaded by a current source | 15 each, 45 paired |
| `force_ll`, `force_nn`, `force_hh` | GE.6 at three pad biases, GE.7 at `VDDIO` / 2, receiver levels, standby and both drive states; every node of the cell is read in each of the seven operating points, which is how the collector reports each device's `VGS`, `VGD` and `VDS` against ESD.6–ESD.8 | 45 each: five processes × three resistor corners × three temperatures |
| `ge9_ll`, `ge9_nn`, `ge9_hh`, `ge9_hl`, `ge9_lh` | GE.9 on the two shifters alone, one transient driving each input ground → rail → ground, read 1 µs after each edge; each shifter has its own supply sense sources, and the up-shifter drives one driver-slice pull-up gate | 15 each, 75 in all |
| `ctl4_hl`, `nc4_hl` | NC.4 at `sf_m40C_hl`: the healthy point and the same point with the output shifter's pull-down width divided by 4 | one each, run locally |

A `corners.supply_v` key takes literal numbers, so every quantity that must
follow the corner's rails (a pad bias of `VDDIO` / 2, a core high of `VDD`)
is written as a literal and the supply code is split over requests. The two
single-point requests are the only ones that run on the launching host.

## Records

`records/<id>.md` is append-only; its bundle is `corners/<id>/` (requests,
circuit bodies, `klt/<name>/report.json.gz`, `results.tsv`). Every row gives the
worst measured value, the proposed limit, the margin and the binding corner. A
missed limit is a failure with a proposed correction; a point that did not run
is "not run", never a pass.

**The latest record, [`20261224-213625-cae604e`](records/20261224-213625-cae604e.md),
is the whole grid on the re-sized up-shifter** (`design/io_gpio.spice` sha256 `3b448836…`:
all 11 fleet requests and both local points ran). It supersedes
[`20261224-181034-3e936aa`](records/20261224-181034-3e936aa.md), the first complete run,
which was taken on the first sizing. Its verdicts:

- GE.1, GE.2, GE.6, GE.7 and GE.9 at its 75 points pass at every point. The
  binding values: `VOL` 0.123 V at `ss_125C_ll` (4 mA and 8 mA), `VOH` 0.894
  `VDDIO`, tri-state leakage 0.93 nA at `tt_25C_nn` and 25 nA at `ff_125C_hh`,
  pull resistance 31.6 to 40.1 kΩ over the three resistor corners, and shifter
  supply currents below 22 nA at every point. The driver, the receiver and the
  pull-down did not change, so these are the superseded record's values.
- **ESD.6 fails** on every rail-to-rail HV gate at the `hh` corner (3.63 V
  against 3.30 V, margin −0.33 V; 43 devices), as the bias analysis in
  `design/README.md` predicted. Recorded as a failure with its proposed
  correction for #17; the record's Status is FAIL for that reason.
- **NC.4 bites.** At `sf_m40C_hl` the healthy shifter meets GE.9 and the fault
  (pull-down width / 4) fails it: the output stays at 0 Vdest for a high input
  and the shifter draws 114 µA. The control is no longer void.

The first fleet submission reports five requests as `not_launched`, and its
transcript is kept as `klt/set-report.first-attempt.json`. Four of them
(`drive_hh`, `drive_nn`, `ge9_hl`, `ge9_ll`) were accepted as jobs that had not
launched within the capacity wait; `ge9_nn` was never submitted, because the
set stopped submitting while an abandoned job was still pending. `drive_hh`,
`ge9_ll`, `ge9_nn` and `ge9_hl` were re-submitted on their own
(`klt/set-report.json`). `drive_nn` was not: its graded report is that of its
first-attempt job, `klt-sim-7c0141ad172f`, which launched late and completed
(`klt/drive_nn/batch-receipt.json`). The record was then collected again. No
grid ran on the launching host.

The superseded chain is kept as written: `20261224-181034-3e936aa` (the first
sizing, NC.4 void),
[`20261224-165429-a91b663`](records/20261224-165429-a91b663.md) (no
measurement), [`20261224-163423-b54b000`](records/20261224-163423-b54b000.md)
(the NC.4 pair and the bring-up probes of the same netlist),
[`20261224-155737-21844e4`](records/20261224-155737-21844e4.md) and
[`20261224-171500-6715710`](records/20261224-171500-6715710.md), each with the
bench defect its successor names.

That record predates two bench corrections and keeps its own requests: its GE.7
table row has no label cell, so those cells sit one column left, and its single
`drive` request held the core inputs at 1.2 V for every supply code (no
multi-corner `drive` run exists).

Not in this bench: TB.6 (GE.3, GE.4, GE.5, in [`../gpio-tran`](../gpio-tran/README.md)), the
mismatch Monte Carlo of §7.1 (in [`../gpio-mc`](../gpio-mc/README.md)) and TB.2.
