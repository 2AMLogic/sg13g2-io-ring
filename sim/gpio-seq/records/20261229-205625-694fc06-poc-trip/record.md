# 20261229-205625-694fc06-poc-trip

**Experiment**: trip point of `io_gpio_poc` against VDD (exploratory, issue #91; no spec row)
**Design netlist**: sha256 `3dfc17b79892feccd5c7863813c413dccb937804923373d4672457c15565f4c3` (copy in `decks/io_gpio.spice`)
**Fleet receipt**: `{"capacity": "spot", "capacity_wait": {"attempts": 0, "requested_s": 900.0, "source": "flag", "waited_s": 0.0}, "client_collected_at": "2026-12-29T20:56:11.298990Z", "client_klt_version": "0.10.16.dev394+g486bb4ea5402", "client_launched_at": "2026-12-29T20:55:24.259942Z", "client_status_terminal_at": "2026-12-29T20:56:01.032176Z", "client_submitted_at": "2026-12-29T20:40:43.209195Z", "concurrency": "1", "elapsed_seconds": 12, "exit_code": "0", "image_profile": "sim", "instance_type": "c7i.4xlarge", "job_ceiling": {"basis": "conservative_serial_bound", "check": "warn", "exceeds_ceiling": false, "image_profile": "sim", "job_bound_s": 1920.0, "job_unit_count": 30, "max_job_seconds": 3600.0, "max_job_seconds_source": "fleet_config", "max_units_per_job": 58, "overhead_s": 120.0, "per_unit_timeout_s": 60.0, "recommended_hosts": 1, "unit_count": 30}, "job_id": "klt-sim-484f02248d91", "lifecycle": "spot", "models_lib_comparison": {"reason": "runner_hash_unavailable", "status": "not_comparable"}, "physical_cores": "8", "provider": "aws-batch-fleet", "region": "us-east-1", "runner_compatibility": "match", "runner_klt_version": "0.10.9", "runner_model_inputs": null, "runner_request_features": {"missing": [], "required": ["decks"], "status": "supported"}, "spot": true, "state": "done", "worker_environment": {"capture": "ok", "cpu_model": "Intel(R) Xeon(R) Platinum 8488C", "diagnostics": ["pdk stamp unreadable: FileNotFoundError"], "image_manifest": null, "model_inputs": null, "model_inputs_closure": null, "ngspice_init": {"lines": ["set num_threads=1"], "sha256": "sha256:2ef8c1ce0b4d65b62053c99e75b2bad1d1158582c6ca6cfc19b1e255c84ecfbc", "source": "thread_pin"}, "omp_num_threads": null, "pdk": {"install": {"sha256": "db6e037261ae9fa06b4c4e55f68e11ade71d1adf43c3a02e9c8be6bedd415342", "synced": null, "version": "0.3.0", "via": null}, "models_staged": false, "root": "/opt/pdk", "stamp_scheme": "store-version-sha256", "stamp_scope": "image", "stamp_sha256": "550613537fc488f3b372af74a4001879f012c8465b816f1b85c6d3446b2cfb49", "stamp_text": "store:0.3.0", "store_layout": "flat", "variant": "ihp-sg13g2"}, "pdk_stamp_comparison": {"status": "match"}, "simulator": {"binary_kind": "binary", "binary_sha256": "8b94cdad49b3cf0e3ff5ce20421ac44e9051e6aa4f1756d1d6144542ac3aaa3c", "binary_source": "PATH", "requested_binary": "ngspice", "selected_path": "/usr/local/bin/ngspice", "version_banner": "******\n** ngspice-47 : Circuit level simulation program\n** Compiled with KLU Direct Linear Solver\n** The U. C. Berkeley CAD Group\n** Copyright 1985-1994, Regents of the University of California.\n** Copyright 2001-2026, The ngspice team.\n** Please get your ngspice manual from https://ngspice.sourceforge.io/docs.html\n** Please file your bug-reports at http://ngspice.sourceforge.net/bugrep.html\n** Creation Date: Sat Dec 26 16:39:28 UTC 2026\n******\n", "version_probe": "ok"}, "threads_per_worker": 1}}`
**Command**: see `sim/gpio-seq/poc_trip.py`

30 of 30 points measured. Trip 0.417 .. 0.705 V; VDDIO current with VDD up 2.57e-07 .. 8.8e-07 A.

| Point | Trip VDD (V) | IVDDIO at nominal VDD (A) |
|---|---|---|
| `tt_m40C_ll` | 0.639 | 4.51e-07 |
| `tt_25C_ll` | 0.579 | 3.66e-07 |
| `tt_125C_ll` | 0.467 | 2.88e-07 |
| `ff_m40C_ll` | 0.587 | 5.09e-07 |
| `ff_25C_ll` | 0.529 | 4.11e-07 |
| `ff_125C_ll` | 0.417 | 3.22e-07 |
| `ss_m40C_ll` | 0.687 | 3.97e-07 |
| `ss_25C_ll` | 0.627 | 3.24e-07 |
| `ss_125C_ll` | 0.513 | 2.57e-07 |
| `fs_m40C_ll` | 0.611 | 4.23e-07 |
| `fs_25C_ll` | 0.551 | 3.44e-07 |
| `fs_125C_ll` | 0.439 | 2.72e-07 |
| `sf_m40C_ll` | 0.665 | 4.8e-07 |
| `sf_25C_ll` | 0.607 | 3.88e-07 |
| `sf_125C_ll` | 0.493 | 3.05e-07 |
| `tt_m40C_hh` | 0.655 | 7.99e-07 |
| `tt_25C_hh` | 0.599 | 6.39e-07 |
| `tt_125C_hh` | 0.489 | 4.86e-07 |
| `ff_m40C_hh` | 0.603 | 8.8e-07 |
| `ff_25C_hh` | 0.547 | 7.03e-07 |
| `ff_125C_hh` | 0.439 | 5.33e-07 |
| `ss_m40C_hh` | 0.705 | 7.2e-07 |
| `ss_25C_hh` | 0.647 | 5.77e-07 |
| `ss_125C_hh` | 0.537 | 4.41e-07 |
| `fs_m40C_hh` | 0.627 | 7.59e-07 |
| `fs_25C_hh` | 0.571 | 6.07e-07 |
| `fs_125C_hh` | 0.461 | 4.63e-07 |
| `sf_m40C_hh` | 0.681 | 8.39e-07 |
| `sf_25C_hh` | 0.625 | 6.7e-07 |
| `sf_125C_hh` | 0.517 | 5.09e-07 |
