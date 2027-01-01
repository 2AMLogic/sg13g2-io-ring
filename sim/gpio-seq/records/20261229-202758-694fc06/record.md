# 20261229-202758-694fc06

**Status**: pass (exploratory bench criteria of issue #91; no spec row)
**Experiment**: gpio-seq (power sequencing of `io_gpio`), one-unit rerun of `vdd_first_drive_lo__fs_25C_ll`, missing from record 20261229-195441-71e999b, run locally with a 10 ns maximum step instead of 20 ns
**Design netlist**: sha256 `3dfc17b79892feccd5c7863813c413dccb937804923373d4672457c15565f4c3` (copy in `decks/io_gpio.spice`)
**Repo commit**: `694fc06`; klt `klt 0.10.16.dev394+g486bb4ea5402`; engine `47`; PDK `ihp-sg13g2` pin `0.3.0`
**Fleet receipt**: `null`
**Criteria**: `{"gate_off_v": 0.3, "ivddio_flag_a": 0.001, "over_bound_max_s": 1e-07, "pad_bound_a": 1e-06, "vdd_cutoff_v": 0.3, "vddio_up_frac": 0.9}`

## Why this record exists

`vdd_first_drive_lo__fs_25C_ll` stopped in record `20261229-195441-71e999b` and again
in a local run of the same deck: `TRAN: Timestep too small; time = 4.02675e-05`,
trouble with a `dparea` diode instance of `xdut.xrx.xdsu.d1` (receiver). This run is
the same deck with `tran` maximum step 10n in place of 20n (the deck is in `decks/`).
It is not the bench's stimulus definition, so the earlier record stays INCOMPLETE.
The cause of the abort was not diagnosed.

## Commands

```
python3 sim/gpio-seq/seq_bench.py gen <gen> --points fs_25C_ll
# keep the one unit in manifest.json and seq.request.json; edit its `tran` line to 10n and its deck_sha256
klt sim <gen>/seq.request.json --backend local -o <out> --format json --report-out <report>
python3 sim/gpio-seq/seq_bench.py collect <gen> <report> <out> sim/gpio-seq/records/<id>
```

A single corner, so it ran on the launching host.

## Coverage

1 of 1 units ran and were measured; 0 missing; 0 of those measured miss a criterion.

## Cases

VDD-off columns cover VDD below the cutoff with VDDIO up (kick window excluded). `vdd_first` never has VDD off with VDDIO up, so its current and duration columns cover the whole sequence, where a driving core state against the forced pad is expected drive, not contention.

| Case | Ran | Seed latched | Points with a device on, VDD off | Points with opposite devices on | Peak IVDDIO (A) | Peak \|IPAD\| (A) | Longest IVDDIO > 1 mA (µs) | Longest \|IPAD\| > 1 µA (µs) | Meet criteria |
|---|---|---|---|---|---|---|---|---|---|
| `vddio_first_contend` | 0/0 | — | 0 | 0 | — | — | 0 | 0 | 0/0 |
| `vddio_first_safe` | 0/0 | — | 0 | 0 | — | — | 0 | 0 | 0/0 |
| `vddio_first_up` | 0/0 | — | 0 | 0 | — | — | 0 | 0 | 0/0 |
| `vddio_first_down` | 0/0 | — | 0 | 0 | — | — | 0 | 0 | 0/0 |
| `vddio_first_cross` | 0/0 | — | 0 | 0 | — | — | 0 | 0 | 0/0 |
| `vddio_first_contend_core_hi` | 0/0 | — | 0 | 0 | — | — | 0 | 0 | 0/0 |
| `vdd_first_hiz` | 0/0 | — | n/a | 0 | — | — | 0 | n/a | 0/0 |
| `vdd_first_drive_hi` | 0/0 | — | n/a | 0 | — | — | 0 | n/a | 0/0 |
| `vdd_first_drive_lo` | 1/1 | — | n/a | 0 | 0.000349 `fs_25C_ll` | 0.0815 `fs_25C_ll` | 0 | n/a | 1/1 |
| `vdd_first_pull` | 0/0 | — | n/a | 0 | — | — | 0 | n/a | 0/0 |
| `removal_hiz` | 0/0 | — | 0 | 0 | — | — | 0 | 0 | 0/0 |
| `removal_drive_hi` | 0/0 | — | 0 | 0 | — | — | 0 | 0 | 0/0 |
| `removal_drive_lo` | 0/0 | — | 0 | 0 | — | — | 0 | 0 | 0/0 |
| `removal_pull` | 0/0 | — | 0 | 0 | — | — | 0 | 0 | 0/0 |

## VDDIO ramp below "up" with VDD off (reported, not graded)

`vddio_first` cases, VDD off and VDDIO at or below 0.9 of its final value: peak |IPAD| — A; longest time above 1 µA 0 µs.

## Worst gate levels with VDD off and VDDIO up

| Quantity | Worst (V), point |
|---|---|
| VDDIO - pgate_a | — |
| VDDIO - pgate_b | — |
| ngate_a | — |
| ngate_b | — |
| pull_h | — |

## Settled currents

Each cell is the range over the points that ran. IVDDIO is the current out of the VDDIO source; with PAD at VDDIO/2 it includes the receiver's crossover current.

| Case | Read | PAD bias | Core inputs high (at VDD) | IVDDIO (A) | \|IPAD\| (A) |
|---|---|---|---|---|---|
| `vddio_first_contend` | off_0 | 0 | none | — | — |
| `vddio_first_contend` | off_mid | VDDIO/2 | none | — | — |
| `vddio_first_contend` | off_hi | VDDIO | none | — | — |
| `vddio_first_contend` | on_mid | VDDIO/2 | none | — | — |
| `vddio_first_contend` | on_0 | 0 | none | — | — |
| `vddio_first_contend` | on_hi | VDDIO | none | — | — |
| `vddio_first_safe` | off_0 | 0 | none | — | — |
| `vddio_first_safe` | off_mid | VDDIO/2 | none | — | — |
| `vddio_first_safe` | off_hi | VDDIO | none | — | — |
| `vddio_first_safe` | on_mid | VDDIO/2 | none | — | — |
| `vddio_first_safe` | on_0 | 0 | none | — | — |
| `vddio_first_safe` | on_hi | VDDIO | none | — | — |
| `vddio_first_up` | off_0 | 0 | none | — | — |
| `vddio_first_up` | off_mid | VDDIO/2 | none | — | — |
| `vddio_first_up` | off_hi | VDDIO | none | — | — |
| `vddio_first_up` | on_mid | VDDIO/2 | none | — | — |
| `vddio_first_up` | on_0 | 0 | none | — | — |
| `vddio_first_up` | on_hi | VDDIO | none | — | — |
| `vddio_first_down` | off_0 | 0 | none | — | — |
| `vddio_first_down` | off_mid | VDDIO/2 | none | — | — |
| `vddio_first_down` | off_hi | VDDIO | none | — | — |
| `vddio_first_down` | on_mid | VDDIO/2 | none | — | — |
| `vddio_first_down` | on_0 | 0 | none | — | — |
| `vddio_first_down` | on_hi | VDDIO | none | — | — |
| `vddio_first_cross` | off_0 | 0 | none | — | — |
| `vddio_first_cross` | off_mid | VDDIO/2 | none | — | — |
| `vddio_first_cross` | off_hi | VDDIO | none | — | — |
| `vddio_first_cross` | on_mid | VDDIO/2 | none | — | — |
| `vddio_first_cross` | on_0 | 0 | none | — | — |
| `vddio_first_cross` | on_hi | VDDIO | none | — | — |
| `vddio_first_contend_core_hi` | off_0 | 0 | dout,oe,drv | — | — |
| `vddio_first_contend_core_hi` | off_mid | VDDIO/2 | dout,oe,drv | — | — |
| `vddio_first_contend_core_hi` | off_hi | VDDIO | dout,oe,drv | — | — |
| `vddio_first_contend_core_hi` | on_mid | VDDIO/2 | dout,oe,drv | — | — |
| `vddio_first_contend_core_hi` | on_0 | 0 | dout,oe,drv | — | — |
| `vddio_first_contend_core_hi` | on_hi | VDDIO | dout,oe,drv | — | — |
| `vdd_first_hiz` | on_mid | VDDIO/2 | none | — | — |
| `vdd_first_hiz` | on_0 | 0 | none | — | — |
| `vdd_first_hiz` | on_hi | VDDIO | none | — | — |
| `vdd_first_drive_hi` | on_mid | VDDIO/2 | dout,oe,drv | — | — |
| `vdd_first_drive_hi` | on_0 | 0 | dout,oe,drv | — | — |
| `vdd_first_drive_hi` | on_hi | VDDIO | dout,oe,drv | — | — |
| `vdd_first_drive_lo` | on_mid | VDDIO/2 | oe,drv | 0.000148 .. 0.000148 | 0.0744 .. 0.0744 |
| `vdd_first_drive_lo` | on_0 | 0 | oe,drv | 3.44e-07 .. 3.44e-07 | 2.39e-11 .. 2.39e-11 |
| `vdd_first_drive_lo` | on_hi | VDDIO | oe,drv | 3.44e-07 .. 3.44e-07 | 0.0815 .. 0.0815 |
| `vdd_first_pull` | on_mid | VDDIO/2 | pd | — | — |
| `vdd_first_pull` | on_0 | 0 | pd | — | — |
| `vdd_first_pull` | on_hi | VDDIO | pd | — | — |
| `removal_hiz` | on_mid | VDDIO/2 | none | — | — |
| `removal_hiz` | on_0 | 0 | none | — | — |
| `removal_hiz` | on_hi | VDDIO | none | — | — |
| `removal_hiz` | off_mid | VDDIO/2 | none | — | — |
| `removal_hiz` | off_0 | 0 | none | — | — |
| `removal_hiz` | off_mid2 | VDDIO/2 | none | — | — |
| `removal_hiz` | off_hi | VDDIO | none | — | — |
| `removal_drive_hi` | on_mid | VDDIO/2 | dout,oe,drv | — | — |
| `removal_drive_hi` | on_0 | 0 | dout,oe,drv | — | — |
| `removal_drive_hi` | on_hi | VDDIO | dout,oe,drv | — | — |
| `removal_drive_hi` | off_mid | VDDIO/2 | dout,oe,drv | — | — |
| `removal_drive_hi` | off_0 | 0 | dout,oe,drv | — | — |
| `removal_drive_hi` | off_mid2 | VDDIO/2 | dout,oe,drv | — | — |
| `removal_drive_hi` | off_hi | VDDIO | dout,oe,drv | — | — |
| `removal_drive_lo` | on_mid | VDDIO/2 | oe,drv | — | — |
| `removal_drive_lo` | on_0 | 0 | oe,drv | — | — |
| `removal_drive_lo` | on_hi | VDDIO | oe,drv | — | — |
| `removal_drive_lo` | off_mid | VDDIO/2 | oe,drv | — | — |
| `removal_drive_lo` | off_0 | 0 | oe,drv | — | — |
| `removal_drive_lo` | off_mid2 | VDDIO/2 | oe,drv | — | — |
| `removal_drive_lo` | off_hi | VDDIO | oe,drv | — | — |
| `removal_pull` | on_mid | VDDIO/2 | pd | — | — |
| `removal_pull` | on_0 | 0 | pd | — | — |
| `removal_pull` | on_hi | VDDIO | pd | — | — |
| `removal_pull` | off_mid | VDDIO/2 | pd | — | — |
| `removal_pull` | off_0 | 0 | pd | — | — |
| `removal_pull` | off_mid2 | VDDIO/2 | pd | — | — |
| `removal_pull` | off_hi | VDDIO | pd | — | — |
