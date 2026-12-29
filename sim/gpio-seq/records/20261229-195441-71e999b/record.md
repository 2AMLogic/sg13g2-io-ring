# 20261229-195441-71e999b

**Status**: INCOMPLETE (exploratory bench criteria of issue #91; no spec row)
**Experiment**: gpio-seq (power sequencing of `io_gpio`), corrected netlist (core-supply detector and latch set/clr)
**Design netlist**: sha256 `3dfc17b79892feccd5c7863813c413dccb937804923373d4672457c15565f4c3` (copy in `decks/io_gpio.spice`)
**Repo commit**: `71e999b`; klt `klt 0.10.16.dev346+g0863f12a16ff`; engine `47`; PDK `ihp-sg13g2` pin `0.3.0`
**Fleet receipt**: `{"capacity": "spot", "client_collected_at": "2026-12-29T19:54:36.202043Z", "client_klt_version": "0.10.16.dev346+g0863f12a16ff", "client_launched_at": null, "client_status_terminal_at": "2026-12-29T19:53:29.263627Z", "client_submitted_at": null, "concurrency": "1", "elapsed_seconds": 226, "exit_code": "4", "image_profile": "sim", "instance_type": "c6i.4xlarge", "job_id": "klt-sim-823f975f7b6c", "lifecycle": "spot", "models_lib_comparison": {"reason": "runner_hash_unavailable", "status": "not_comparable"}, "physical_cores": "8", "provider": "aws-batch-fleet", "region": "us-east-1", "runner_compatibility": "match", "runner_klt_version": "0.10.9", "runner_model_inputs": null, "runner_request_features": {"missing": [], "required": ["decks"], "status": "supported"}, "spot": true, "state": "failed", "worker_environment": {"capture": "ok", "cpu_model": "Intel(R) Xeon(R) Platinum 8375C CPU @ 2.90GHz", "diagnostics": ["pdk stamp unreadable: FileNotFoundError"], "image_manifest": null, "model_inputs": null, "model_inputs_closure": null, "ngspice_init": {"lines": ["set num_threads=1"], "sha256": "sha256:2ef8c1ce0b4d65b62053c99e75b2bad1d1158582c6ca6cfc19b1e255c84ecfbc", "source": "thread_pin"}, "omp_num_threads": null, "pdk": {"install": {"sha256": "db6e037261ae9fa06b4c4e55f68e11ade71d1adf43c3a02e9c8be6bedd415342", "synced": null, "version": "0.3.0", "via": null}, "models_staged": false, "root": "/opt/pdk", "stamp_scheme": "store-version-sha256", "stamp_scope": "image", "stamp_sha256": "550613537fc488f3b372af74a4001879f012c8465b816f1b85c6d3446b2cfb49", "stamp_text": "store:0.3.0", "store_layout": "flat", "variant": "ihp-sg13g2"}, "pdk_stamp_comparison": {"status": "match"}, "simulator": {"binary_kind": "binary", "binary_sha256": "8b94cdad49b3cf0e3ff5ce20421ac44e9051e6aa4f1756d1d6144542ac3aaa3c", "binary_source": "PATH", "requested_binary": "ngspice", "selected_path": "/usr/local/bin/ngspice", "version_banner": "******\n** ngspice-47 : Circuit level simulation program\n** Compiled with KLU Direct Linear Solver\n** The U. C. Berkeley CAD Group\n** Copyright 1985-1994, Regents of the University of California.\n** Copyright 2001-2026, The ngspice team.\n** Please get your ngspice manual from https://ngspice.sourceforge.io/docs.html\n** Please file your bug-reports at http://ngspice.sourceforge.net/bugrep.html\n** Creation Date: Sat Dec 26 16:39:28 UTC 2026\n******\n", "version_probe": "ok"}, "threads_per_worker": 1}}`
**Criteria**: `{"gate_off_v": 0.3, "ivddio_flag_a": 0.001, "over_bound_max_s": 1e-07, "pad_bound_a": 1e-06, "vdd_cutoff_v": 0.3, "vddio_up_frac": 0.9}`

## Commands

```
python3 sim/gpio-seq/seq_bench.py gen <gen> [--netlist <netlist>]
klt sim <gen>/seq.request.json --backend batch --submit-only --wait-for-capacity 600 -o <out>
klt sim <gen>/seq.request.json --backend batch --attach <job> -o <out> --format json --report-out <report>
python3 sim/gpio-seq/seq_bench.py collect <gen> <report> <out> sim/gpio-seq/records/<id>
```

## Coverage

419 of 420 units ran and were measured; 1 missing; 0 of those measured miss a criterion.

Missing units:

- `vdd_first_drive_lo__fs_25C_ll`: error ['engine_exit', 'engine_output_tail']

## Cases

VDD-off columns cover VDD below the cutoff with VDDIO up (kick window excluded). `vdd_first` never has VDD off with VDDIO up, so its current and duration columns cover the whole sequence, where a driving core state against the forced pad is expected drive, not contention.

| Case | Ran | Seed latched | Points with a device on, VDD off | Points with opposite devices on | Peak IVDDIO (A) | Peak \|IPAD\| (A) | Longest IVDDIO > 1 mA (µs) | Longest \|IPAD\| > 1 µA (µs) | Meet criteria |
|---|---|---|---|---|---|---|---|---|---|
| `vddio_first_contend` | 30/30 | 0/30 | 0 | 0 | 0.000966 `tt_m40C_hh` | 7.54e-07 `fs_125C_ll` | 0 | 0 | 30/30 |
| `vddio_first_safe` | 30/30 | 30/30 | 0 | 0 | 0.000966 `tt_m40C_hh` | 6.84e-06 `fs_125C_ll` | 0 | 0.000801 | 30/30 |
| `vddio_first_up` | 30/30 | 0/30 | 0 | 0 | 0.000897 `sf_m40C_hh` | 1.09e-05 `fs_125C_ll` | 0 | 0.000737 | 30/30 |
| `vddio_first_down` | 30/30 | 0/30 | 0 | 0 | 0.000897 `sf_m40C_hh` | 8.17e-06 `fs_125C_ll` | 0 | 0.000595 | 30/30 |
| `vddio_first_cross` | 30/30 | 0/30 | 0 | 0 | 0.000897 `sf_m40C_hh` | 9.37e-06 `ss_m40C_ll` | 0 | 0.000536 | 30/30 |
| `vddio_first_contend_core_hi` | 30/30 | 0/30 | 0 | 0 | 0.000966 `tt_m40C_hh` | 7.54e-07 `fs_125C_ll` | 0 | 0 | 30/30 |
| `vdd_first_hiz` | 30/30 | — | n/a | 0 | 0.000864 `sf_m40C_hh` | 1.79e-05 `ff_25C_hh` | 0 | n/a | 30/30 |
| `vdd_first_drive_hi` | 30/30 | — | n/a | 0 | 0.0749 `ff_m40C_hh` | 0.0749 `ff_m40C_hh` | 22 | n/a | 30/30 |
| `vdd_first_drive_lo` | 29/30 | — | n/a | 0 | 0.000865 `sf_m40C_hh` | 0.14 `ff_m40C_hh` | 0 | n/a | 29/30 |
| `vdd_first_pull` | 30/30 | — | n/a | 0 | 0.000864 `sf_m40C_hh` | 0.000105 `ff_m40C_hh` | 0 | n/a | 30/30 |
| `removal_hiz` | 30/30 | — | 0 | 0 | 0.000966 `tt_m40C_hh` | 2.5e-08 `ff_125C_hh` | 0 | 0 | 30/30 |
| `removal_drive_hi` | 30/30 | — | 0 | 0 | 0.00101 `sf_m40C_hh` | 2.5e-08 `ff_125C_hh` | 0.00011 | 0 | 30/30 |
| `removal_drive_lo` | 30/30 | — | 0 | 0 | 0.000987 `fs_m40C_hh` | 2.5e-08 `ff_125C_hh` | 0 | 0 | 30/30 |
| `removal_pull` | 30/30 | — | 0 | 0 | 0.0011 `sf_m40C_hh` | 2.5e-08 `ff_125C_hh` | 0.0004 | 0 | 30/30 |

## Baseline, same stimuli

| Case | Ran | Seed latched | Points with a device on, VDD off | Points with opposite devices on | Peak IVDDIO (A) | Peak \|IPAD\| (A) | Longest IVDDIO > 1 mA (µs) | Longest \|IPAD\| > 1 µA (µs) | Meet criteria |
|---|---|---|---|---|---|---|---|---|---|
| `vddio_first_contend` | 30/30 | 30/30 | 30 | 30 | 0.0749 `ff_m40C_hh` | 0.141 `ff_m40C_hh` | 41.8 | 44.8 | 0/30 |
| `vddio_first_safe` | 30/30 | 30/30 | 30 | 0 | 0.0652 `ff_m40C_hh` | 0.0648 `ff_m40C_hh` | 2 | 2 | 0/30 |
| `vddio_first_up` | 30/30 | 30/30 | 30 | 0 | 0.0749 `ff_m40C_hh` | 0.0749 `ff_m40C_hh` | 41.8 | 36.3 | 0/30 |
| `vddio_first_down` | 30/30 | 30/30 | 30 | 0 | 0.0652 `ff_m40C_hh` | 0.141 `ff_m40C_hh` | 2 | 36.3 | 0/30 |
| `vddio_first_cross` | 30/30 | 30/30 | 30 | 30 | 0.0652 `ff_m40C_hh` | 0.0702 `ff_m40C_hh` | 41.7 | 44.8 | 0/30 |
| `vddio_first_contend_core_hi` | 30/30 | 30/30 | 30 | 30 | 0.0749 `ff_m40C_hh` | 0.141 `ff_m40C_hh` | 41.8 | 44.8 | 0/30 |
| `vdd_first_hiz` | 30/30 | — | n/a | 0 | 0.000745 `sf_m40C_hh` | 1.84e-05 `ss_m40C_hh` | 0 | n/a | 30/30 |
| `vdd_first_drive_hi` | 30/30 | — | n/a | 0 | 0.0749 `ff_m40C_hh` | 0.0749 `ff_m40C_hh` | 22 | n/a | 30/30 |
| `vdd_first_drive_lo` | 30/30 | — | n/a | 0 | 0.000864 `sf_m40C_hh` | 0.14 `ff_m40C_hh` | 0 | n/a | 30/30 |
| `vdd_first_pull` | 30/30 | — | n/a | 0 | 0.000864 `sf_m40C_hh` | 0.000105 `ff_m40C_hh` | 0 | n/a | 30/30 |
| `removal_hiz` | 30/30 | — | 0 | 0 | 0.000933 `ff_m40C_hh` | 2.5e-08 `ff_125C_hh` | 0 | 0 | 30/30 |
| `removal_drive_hi` | 30/30 | — | 30 | 0 | 0.0749 `ff_m40C_hh` | 0.0749 `ff_m40C_hh` | 33.8 | 29.8 | 0/30 |
| `removal_drive_lo` | 30/30 | — | 30 | 0 | 0.000933 `ff_m40C_hh` | 0.14 `ff_m40C_hh` | 0 | 29.8 | 0/30 |
| `removal_pull` | 30/30 | — | 30 | 0 | 0.000933 `ff_m40C_hh` | 0.000103 `ff_m40C_hh` | 0 | 29.8 | 0/30 |

## VDDIO ramp below "up" with VDD off (reported, not graded)

`vddio_first` cases, VDD off and VDDIO at or below 0.9 of its final value: peak |IPAD| 0.00108 `sf_m40C_hh` A; longest time above 1 µA 0.984 µs.

## Worst gate levels with VDD off and VDDIO up

| Quantity | Worst (V), point |
|---|---|
| VDDIO - pgate_a | 2.64e-05 `ss_125C_hh` |
| VDDIO - pgate_b | 2.64e-05 `ss_125C_hh` |
| ngate_a | 1.84e-05 `ss_125C_hh` |
| ngate_b | 1.84e-05 `ss_125C_hh` |
| pull_h | 2.28e-06 `sf_125C_hh` |

## Settled currents

Each cell is the range over the points that ran. IVDDIO is the current out of the VDDIO source; with PAD at VDDIO/2 it includes the receiver's crossover current.

| Case | Read | PAD bias | Core inputs high (at VDD) | Baseline IVDDIO (A) | Baseline \|IPAD\| (A) | IVDDIO (A) | \|IPAD\| (A) |
|---|---|---|---|---|---|---|---|
| `vddio_first_contend` | off_0 | 0 | none | 0.0271 .. 0.0749 | 0.0271 .. 0.0749 | 8.69e-11 .. 3.51e-08 | 1.78e-11 .. 2.5e-08 |
| `vddio_first_contend` | off_mid | VDDIO/2 | none | 0.0236 .. 0.0652 | 0.0213 .. 0.0728 | 0.000138 .. 0.000864 | 2.08e-11 .. 1.18e-08 |
| `vddio_first_contend` | off_hi | VDDIO | none | -4.24e-12 .. 8.83e-09 | 0.0535 .. 0.141 | 4.03e-11 .. 1.02e-08 | 1.13e-10 .. 1.16e-08 |
| `vddio_first_contend` | on_mid | VDDIO/2 | none | 0.00013 .. 0.000391 | 2.08e-11 .. 1.18e-08 | 0.00013 .. 0.000391 | 2.08e-11 .. 1.18e-08 |
| `vddio_first_contend` | on_0 | 0 | none | 3.28e-11 .. 3.37e-08 | 1.78e-11 .. 2.5e-08 | 2.62e-07 .. 8.81e-07 | 1.78e-11 .. 2.5e-08 |
| `vddio_first_contend` | on_hi | VDDIO | none | 1.49e-11 .. 8.77e-09 | 1.13e-10 .. 1.16e-08 | 2.58e-07 .. 8.81e-07 | 1.13e-10 .. 1.16e-08 |
| `vddio_first_safe` | off_0 | 0 | none | 3.96e-11 .. 3.4e-08 | 1.78e-11 .. 2.5e-08 | 6.79e-11 .. 3.51e-08 | 1.78e-11 .. 2.5e-08 |
| `vddio_first_safe` | off_mid | VDDIO/2 | none | 0.000138 .. 0.000864 | 2.08e-11 .. 1.18e-08 | 0.000138 .. 0.000864 | 2.08e-11 .. 1.18e-08 |
| `vddio_first_safe` | off_hi | VDDIO | none | 2.32e-12 .. 9.45e-09 | 1.13e-10 .. 1.16e-08 | 2.39e-11 .. 1.02e-08 | 1.13e-10 .. 1.16e-08 |
| `vddio_first_safe` | on_mid | VDDIO/2 | none | 0.00013 .. 0.000391 | 2.08e-11 .. 1.18e-08 | 0.00013 .. 0.000391 | 2.08e-11 .. 1.18e-08 |
| `vddio_first_safe` | on_0 | 0 | none | 1.79e-11 .. 3.37e-08 | 1.78e-11 .. 2.5e-08 | 2.62e-07 .. 8.81e-07 | 1.78e-11 .. 2.5e-08 |
| `vddio_first_safe` | on_hi | VDDIO | none | 8.57e-14 .. 8.76e-09 | 1.13e-10 .. 1.16e-08 | 2.58e-07 .. 8.81e-07 | 1.13e-10 .. 1.16e-08 |
| `vddio_first_up` | off_0 | 0 | none | 0.0271 .. 0.0749 | 0.0271 .. 0.0749 | 7.61e-11 .. 3.51e-08 | 1.78e-11 .. 2.5e-08 |
| `vddio_first_up` | off_mid | VDDIO/2 | none | 0.0236 .. 0.0652 | 0.0233 .. 0.0648 | 0.000138 .. 0.000864 | 2.08e-11 .. 1.18e-08 |
| `vddio_first_up` | off_hi | VDDIO | none | 2.37e-11 .. 1.07e-08 | 1.13e-10 .. 1.16e-08 | 3.05e-11 .. 1.02e-08 | 1.13e-10 .. 1.16e-08 |
| `vddio_first_up` | on_mid | VDDIO/2 | none | 0.00013 .. 0.000391 | 2.08e-11 .. 1.18e-08 | 0.00013 .. 0.000391 | 2.08e-11 .. 1.18e-08 |
| `vddio_first_up` | on_0 | 0 | none | 2.39e-11 .. 3.37e-08 | 1.78e-11 .. 2.5e-08 | 2.62e-07 .. 8.81e-07 | 1.78e-11 .. 2.5e-08 |
| `vddio_first_up` | on_hi | VDDIO | none | 6.03e-12 .. 8.76e-09 | 1.13e-10 .. 1.16e-08 | 2.58e-07 .. 8.81e-07 | 1.13e-10 .. 1.16e-08 |
| `vddio_first_down` | off_0 | 0 | none | -1.34e-11 .. 3.15e-08 | 1.78e-11 .. 2.5e-08 | 7.87e-11 .. 3.51e-08 | 1.78e-11 .. 2.5e-08 |
| `vddio_first_down` | off_mid | VDDIO/2 | none | 0.000138 .. 0.000864 | 0.0483 .. 0.13 | 0.000138 .. 0.000864 | 2.08e-11 .. 1.18e-08 |
| `vddio_first_down` | off_hi | VDDIO | none | -3.12e-11 .. 7.59e-09 | 0.0535 .. 0.141 | 3.39e-11 .. 1.02e-08 | 1.13e-10 .. 1.16e-08 |
| `vddio_first_down` | on_mid | VDDIO/2 | none | 0.00013 .. 0.000391 | 2.08e-11 .. 1.18e-08 | 0.00013 .. 0.000391 | 2.08e-11 .. 1.18e-08 |
| `vddio_first_down` | on_0 | 0 | none | 2.68e-11 .. 3.37e-08 | 1.78e-11 .. 2.5e-08 | 2.62e-07 .. 8.81e-07 | 1.78e-11 .. 2.5e-08 |
| `vddio_first_down` | on_hi | VDDIO | none | 9e-12 .. 8.77e-09 | 1.13e-10 .. 1.16e-08 | 2.58e-07 .. 8.81e-07 | 1.13e-10 .. 1.16e-08 |
| `vddio_first_cross` | off_0 | 0 | none | 0.0135 .. 0.0374 | 0.0135 .. 0.0374 | 7.55e-11 .. 3.51e-08 | 1.78e-11 .. 2.5e-08 |
| `vddio_first_cross` | off_mid | VDDIO/2 | none | 0.0119 .. 0.0328 | 0.0106 .. 0.0364 | 0.000138 .. 0.000864 | 2.08e-11 .. 1.18e-08 |
| `vddio_first_cross` | off_hi | VDDIO | none | 6.29e-12 .. 9.45e-09 | 0.0267 .. 0.0702 | 3.06e-11 .. 1.02e-08 | 1.13e-10 .. 1.16e-08 |
| `vddio_first_cross` | on_mid | VDDIO/2 | none | 0.00013 .. 0.000391 | 2.08e-11 .. 1.18e-08 | 0.00013 .. 0.000391 | 2.08e-11 .. 1.18e-08 |
| `vddio_first_cross` | on_0 | 0 | none | 2.39e-11 .. 3.37e-08 | 1.78e-11 .. 2.5e-08 | 2.62e-07 .. 8.81e-07 | 1.78e-11 .. 2.5e-08 |
| `vddio_first_cross` | on_hi | VDDIO | none | 6.03e-12 .. 8.76e-09 | 1.13e-10 .. 1.16e-08 | 2.58e-07 .. 8.81e-07 | 1.13e-10 .. 1.16e-08 |
| `vddio_first_contend_core_hi` | off_0 | 0 | dout,oe,drv | 0.0271 .. 0.0749 | 0.0271 .. 0.0749 | 8.69e-11 .. 3.51e-08 | 1.78e-11 .. 2.5e-08 |
| `vddio_first_contend_core_hi` | off_mid | VDDIO/2 | dout,oe,drv | 0.0236 .. 0.0652 | 0.0213 .. 0.0728 | 0.000138 .. 0.000864 | 2.08e-11 .. 1.18e-08 |
| `vddio_first_contend_core_hi` | off_hi | VDDIO | dout,oe,drv | -4.24e-12 .. 8.83e-09 | 0.0535 .. 0.141 | 4.03e-11 .. 1.02e-08 | 1.13e-10 .. 1.16e-08 |
| `vddio_first_contend_core_hi` | on_mid | VDDIO/2 | dout,oe,drv | 0.0235 .. 0.0652 | 0.0233 .. 0.0648 | 0.0235 .. 0.0652 | 0.0233 .. 0.0648 |
| `vddio_first_contend_core_hi` | on_0 | 0 | dout,oe,drv | 0.0271 .. 0.0749 | 0.0271 .. 0.0749 | 0.0271 .. 0.0749 | 0.0271 .. 0.0749 |
| `vddio_first_contend_core_hi` | on_hi | VDDIO | dout,oe,drv | 8.99e-12 .. 1.07e-08 | 1.13e-10 .. 1.16e-08 | 2.59e-07 .. 8.81e-07 | 1.13e-10 .. 1.16e-08 |
| `vdd_first_hiz` | on_mid | VDDIO/2 | none | 0.000134 .. 0.00059 | 2.08e-11 .. 1.18e-08 | 0.000134 .. 0.000864 | 2.08e-11 .. 1.18e-08 |
| `vdd_first_hiz` | on_0 | 0 | none | 1.79e-11 .. 3.37e-08 | 1.78e-11 .. 2.5e-08 | 2.62e-07 .. 8.81e-07 | 1.78e-11 .. 2.5e-08 |
| `vdd_first_hiz` | on_hi | VDDIO | none | 8.56e-14 .. 8.76e-09 | 1.13e-10 .. 1.16e-08 | 2.58e-07 .. 8.81e-07 | 1.13e-10 .. 1.16e-08 |
| `vdd_first_drive_hi` | on_mid | VDDIO/2 | dout,oe,drv | 0.0236 .. 0.0652 | 0.0233 .. 0.0648 | 0.0236 .. 0.0652 | 0.0233 .. 0.0648 |
| `vdd_first_drive_hi` | on_0 | 0 | dout,oe,drv | 0.0271 .. 0.0749 | 0.0271 .. 0.0749 | 0.0271 .. 0.0749 | 0.0271 .. 0.0749 |
| `vdd_first_drive_hi` | on_hi | VDDIO | dout,oe,drv | 8.11e-14 .. 1.07e-08 | 1.13e-10 .. 1.16e-08 | 2.59e-07 .. 8.81e-07 | 1.13e-10 .. 1.16e-08 |
| `vdd_first_drive_lo` | on_mid | VDDIO/2 | oe,drv | 0.000134 .. 0.000864 | 0.0482 .. 0.13 | 0.000134 .. 0.000864 | 0.0482 .. 0.13 |
| `vdd_first_drive_lo` | on_0 | 0 | oe,drv | 1.79e-11 .. 3.17e-08 | 1.78e-11 .. 2.5e-08 | 2.62e-07 .. 8.81e-07 | 1.78e-11 .. 2.5e-08 |
| `vdd_first_drive_lo` | on_hi | VDDIO | oe,drv | 8.3e-14 .. 6.78e-09 | 0.0534 .. 0.14 | 2.58e-07 .. 8.81e-07 | 0.0534 .. 0.14 |
| `vdd_first_pull` | on_mid | VDDIO/2 | pd | 0.000134 .. 0.000864 | 4.07e-05 .. 5.17e-05 | 0.000134 .. 0.000864 | 4.07e-05 .. 5.17e-05 |
| `vdd_first_pull` | on_0 | 0 | pd | 1.79e-11 .. 3.27e-08 | 1.78e-11 .. 2.5e-08 | 2.62e-07 .. 8.81e-07 | 1.78e-11 .. 2.5e-08 |
| `vdd_first_pull` | on_hi | VDDIO | pd | 8.67e-14 .. 7.77e-09 | 8.14e-05 .. 0.000103 | 2.58e-07 .. 8.81e-07 | 8.14e-05 .. 0.000103 |
| `removal_hiz` | on_mid | VDDIO/2 | none | 0.00013 .. 0.000864 | 2.08e-11 .. 1.18e-08 | 0.00013 .. 0.000479 | 2.08e-11 .. 1.18e-08 |
| `removal_hiz` | on_0 | 0 | none | 1.79e-11 .. 3.37e-08 | 1.78e-11 .. 2.5e-08 | 2.62e-07 .. 8.81e-07 | 1.78e-11 .. 2.5e-08 |
| `removal_hiz` | on_hi | VDDIO | none | 8.56e-14 .. 8.76e-09 | 1.13e-10 .. 1.16e-08 | 2.58e-07 .. 8.81e-07 | 1.13e-10 .. 1.16e-08 |
| `removal_hiz` | off_mid | VDDIO/2 | none | 0.00013 .. 0.000391 | 2.08e-11 .. 1.18e-08 | 0.00013 .. 0.000391 | 2.08e-11 .. 1.18e-08 |
| `removal_hiz` | off_0 | 0 | none | 3.05e-11 .. 3.39e-08 | 1.78e-11 .. 2.5e-08 | 1.55e-11 .. 3.51e-08 | 1.78e-11 .. 2.5e-08 |
| `removal_hiz` | off_mid2 | VDDIO/2 | none | 0.000138 .. 0.000864 | 2.08e-11 .. 1.18e-08 | 0.000138 .. 0.000864 | 2.08e-11 .. 1.18e-08 |
| `removal_hiz` | off_hi | VDDIO | none | 8.25e-13 .. 9.44e-09 | 1.13e-10 .. 1.16e-08 | -9.68e-13 .. 1.02e-08 | 1.13e-10 .. 1.16e-08 |
| `removal_drive_hi` | on_mid | VDDIO/2 | dout,oe,drv | 0.0235 .. 0.0652 | 0.0233 .. 0.0648 | 0.0235 .. 0.0652 | 0.0233 .. 0.0648 |
| `removal_drive_hi` | on_0 | 0 | dout,oe,drv | 0.0271 .. 0.0749 | 0.0271 .. 0.0749 | 0.0271 .. 0.0749 | 0.0271 .. 0.0749 |
| `removal_drive_hi` | on_hi | VDDIO | dout,oe,drv | 8.11e-14 .. 1.07e-08 | 1.13e-10 .. 1.16e-08 | 2.59e-07 .. 8.81e-07 | 1.13e-10 .. 1.16e-08 |
| `removal_drive_hi` | off_mid | VDDIO/2 | dout,oe,drv | 0.0235 .. 0.0652 | 0.0233 .. 0.0648 | 0.00013 .. 0.000391 | 2.08e-11 .. 1.18e-08 |
| `removal_drive_hi` | off_0 | 0 | dout,oe,drv | 0.0271 .. 0.0749 | 0.0271 .. 0.0749 | 3.27e-11 .. 3.51e-08 | 1.78e-11 .. 2.5e-08 |
| `removal_drive_hi` | off_mid2 | VDDIO/2 | dout,oe,drv | 0.0236 .. 0.0652 | 0.0233 .. 0.0648 | 0.000138 .. 0.000864 | 2.08e-11 .. 1.18e-08 |
| `removal_drive_hi` | off_hi | VDDIO | dout,oe,drv | -3.98e-12 .. 1.07e-08 | 1.13e-10 .. 1.16e-08 | 6.52e-12 .. 1.02e-08 | 1.13e-10 .. 1.16e-08 |
| `removal_drive_lo` | on_mid | VDDIO/2 | oe,drv | 0.00013 .. 0.000864 | 0.0482 .. 0.13 | 0.00013 .. 0.000864 | 0.0482 .. 0.13 |
| `removal_drive_lo` | on_0 | 0 | oe,drv | 1.79e-11 .. 3.17e-08 | 1.78e-11 .. 2.5e-08 | 2.62e-07 .. 8.81e-07 | 1.78e-11 .. 2.5e-08 |
| `removal_drive_lo` | on_hi | VDDIO | oe,drv | 8.31e-14 .. 6.78e-09 | 0.0534 .. 0.14 | 2.58e-07 .. 8.81e-07 | 0.0534 .. 0.14 |
| `removal_drive_lo` | off_mid | VDDIO/2 | oe,drv | 0.00013 .. 0.000391 | 0.0482 .. 0.13 | 0.00013 .. 0.000391 | 2.08e-11 .. 1.18e-08 |
| `removal_drive_lo` | off_0 | 0 | oe,drv | 4.08e-11 .. 3.23e-08 | 1.78e-11 .. 2.5e-08 | 3.2e-11 .. 3.51e-08 | 1.78e-11 .. 2.5e-08 |
| `removal_drive_lo` | off_mid2 | VDDIO/2 | oe,drv | 0.000138 .. 0.000864 | 0.0482 .. 0.13 | 0.000138 .. 0.000864 | 2.08e-11 .. 1.18e-08 |
| `removal_drive_lo` | off_hi | VDDIO | oe,drv | 6.94e-12 .. 8.18e-09 | 0.0534 .. 0.14 | 7.3e-12 .. 1.02e-08 | 1.13e-10 .. 1.16e-08 |
| `removal_pull` | on_mid | VDDIO/2 | pd | 0.00013 .. 0.000864 | 4.07e-05 .. 5.17e-05 | 0.00013 .. 0.000601 | 4.07e-05 .. 5.17e-05 |
| `removal_pull` | on_0 | 0 | pd | 1.79e-11 .. 3.27e-08 | 1.78e-11 .. 2.5e-08 | 2.62e-07 .. 8.81e-07 | 1.78e-11 .. 2.5e-08 |
| `removal_pull` | on_hi | VDDIO | pd | 8.67e-14 .. 7.77e-09 | 8.14e-05 .. 0.000103 | 2.58e-07 .. 8.81e-07 | 8.14e-05 .. 0.000103 |
| `removal_pull` | off_mid | VDDIO/2 | pd | 0.00013 .. 0.000391 | 4.07e-05 .. 5.17e-05 | 0.00013 .. 0.000391 | 2.08e-11 .. 1.18e-08 |
| `removal_pull` | off_0 | 0 | pd | 3.51e-11 .. 3.31e-08 | 1.78e-11 .. 2.5e-08 | 2.33e-11 .. 3.51e-08 | 1.78e-11 .. 2.5e-08 |
| `removal_pull` | off_mid2 | VDDIO/2 | pd | 0.000138 .. 0.000864 | 4.07e-05 .. 5.17e-05 | 0.000138 .. 0.000864 | 2.08e-11 .. 1.18e-08 |
| `removal_pull` | off_hi | VDDIO | pd | 3.57e-12 .. 8.81e-09 | 8.14e-05 .. 0.000103 | 2.98e-12 .. 1.02e-08 | 1.13e-10 .. 1.16e-08 |
