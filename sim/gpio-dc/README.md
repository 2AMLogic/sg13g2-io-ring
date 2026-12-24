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
circuit bodies, `klt/<name>/report.json`, `results.tsv`). Every row gives the
worst measured value, the proposed limit, the margin and the binding corner. A
missed limit is a failure with a proposed correction; a point that did not run
is "not run", never a pass.

**The latest record,
[`20261224-165429-a91b663`](records/20261224-165429-a91b663.md), is INCOMPLETE
and holds no measurement.** The batch fleet accepted all 11 multi-corner jobs
and launched none within the 600 s wait (`not_launched`, transcript in its
bundle; the jobs were then cancelled), and neither local single point completed
on the loaded host. It supersedes
[`20261224-163423-b54b000`](records/20261224-163423-b54b000.md) as the bench
setup only: the measurements described next are still the only ones.

**Record [`20261224-163423-b54b000`](records/20261224-163423-b54b000.md) is
also INCOMPLETE.** It supersedes
[`20261224-155737-21844e4`](records/20261224-155737-21844e4.md), whose GE.9
fixture tied the load slice's I/O supply to the core rail and read one pair of
supply currents for both shifters. That record in turn superseded
[`20261224-171500-6715710`](records/20261224-171500-6715710.md), whose collector
did not grade most devices or GE.6 and whose probes ran an earlier netlist; that
record is kept as written. Its id sorts later than its successor's because the
stamp in it (`171500`) does not match its own start time (15:40:07 UTC). No multi-corner request has a report: the batch fleet
refused the launch for the earlier record (`batch_no_capacity`), and the grid is
not run on the launching host. So GE.1, GE.2, GE.6, GE.7, the 75-point GE.9 sweep
and the device stress rows are all "not run". What the record holds:

- the NC.4 pair at `sf_m40C_hl`, run locally. The healthy shifters meet GE.9 and
  so does the seeded fault (pull-down width / 4), so **the control is void for
  this sizing** and, under §8.1, the healthy evidence at that point is not
  accepted.
- `probes/`: single-corner bring-up runs at `tt_25C_nn` against the netlist the
  record pins (`drive`: `VOL` 0.075 V at 4 mA and 8 mA, `VOH` 3.111 V = 0.943
  `VDDIO`; `force_nn`: tri-state pad current at or below 1 nA at all three
  biases, pull resistance 35.5 kΩ; `ge9_nn`: both shifters at the rails with nA
  supply currents). They are not graded as a row result.

That record predates two bench corrections and keeps its own requests: its GE.7
table row has no label cell, so those cells sit one column left, and its single
`drive` request held the core inputs at 1.2 V for every supply code (no
multi-corner `drive` run exists).

Not in this bench: TB.6 (GE.3, GE.4, GE.5), the mismatch Monte Carlo and TB.2.
