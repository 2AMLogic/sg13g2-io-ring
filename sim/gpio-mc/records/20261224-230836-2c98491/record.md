# 20261224-230836-2c98491

**Status**: FAIL (exploratory: limits are proposed)
**Experiment**: Mismatch Monte Carlo of `io_gpio` (spec/io-ring.md section 7.1: MC.1-MC.7, NC.5) on rows GE.3, GE.4, GE.6 and GE.7
**Started (UTC)**: 2026-12-24T23:08:36+00:00
**Spec revision**: `spec/io-ring.md` at `bc94762` (limits proposed; DR-0001 partial ratification for stimuli and methods)
**Design netlist**: `design/io_gpio.spice` sha256 `3b4488363eceb1c5c29c6de7475498b27fc6417a496cb3abeb69d9df42651248`
**Repo commit**: `2c98491`; klt `0.10.0`; engine `47`; PDK `{"release": "0.3.0", "root": "/opt/pdk", "stamp": "store:0.3.0", "variant": "ihp-sg13g2"}`


**Claim**: met at every draw: GE.3 and GE.4 at `ss_125C_ll`, GE.3 and GE.4 at `tt_25C_nn`, GE.7 at `ff_125C_hh`, `res_typ`, GE.7 at `ff_125C_hh`, `res_wcs`, GE.7 at `ss_125C_ll`, `res_bcs`, GE.7 at `ss_125C_ll`, `res_typ`, GE.7 at `ss_125C_ll`, `res_wcs`, GE.7 at `tt_25C_nn`, `res_typ`, GE.7 at `tt_25C_nn`, `res_wcs`; FAILED: GE.3 and GE.4 at `ff_125C_hh`, GE.3 and GE.4 at `ff_m40C_hh`, GE.6 at `ff_125C_hh`, GE.6 at `tt_25C_nn`, GE.7 at `ff_125C_hh`, `res_bcs`, GE.7 at `ff_m40C_hh`, `res_bcs`, GE.7 at `ff_m40C_hh`, `res_typ`, GE.7 at `ff_m40C_hh`, `res_wcs`, GE.7 at `tt_25C_nn`, `res_bcs`.

**Completeness**: 21600 of 21600 mismatch draws came back; 6 over a limit; 2402 came back without a complete result; 0 not run.

**Collected at**: `f3e2865` (the decks were generated and submitted at the repo commit above; the collector changed in between and touches no deck).

## Plan and method

- Seed base `20261225` (seed = base + draw, 1200 draws per point and resistor corner, MC.4-MC.5); replay and plain control at draws 7, 603.
- Sections (MC.2): `mos_<p>_mismatch` of both MOS libraries and the `_mismatch` section of the point's resistor corner; `cap_typ` and the diodes stay typical (section 6.1).
- Seeding: `setseed <seed>` then `reset` before each solve; on ngspice-47 the re-parse is what pins the instance-parameter `agauss` draws (`sim/clamp-vddio/README.md`, "Seeding").
- Witnesses (MC.7): one fixed-bias copy per family, with the geometry of a DUT instance: HV NMOS (`XMNPD` of the pull-down) and HV PMOS (`XMP_PAD` of a driver slice) at VDS = VGS = 3.30 V (PMOS VSD = VSG = 3.30 V); LV NMOS and LV PMOS (`XLV_N`, `XLV_P` of the down-shifter) at 1.20 V; `rppd` (`XRPD` of the pull-down) with 1.0 V across it.
- Each witness is one device (`m = 1`). `XMP_PAD` has `m = 10` in the DUT and mismatch sigma scales as 1/sqrt(m*l*w), so the `hvp` witness sigma is sqrt(10) (about 3.2) times that instance's; the other four DUT instances have `m = 1`.

## Commands

```
# gen (2026-12-24T23:07Z, repo commit 2c98491)
python3 sim/gpio-mc/mc_bench.py gen <gen>
# submit: klt sim --backend batch --submit-only, --wait-for-capacity 600, --max-concurrent-jobs 12, one request per group
klt sim <gen>/ge34.request.json --backend batch --submit-only --wait-for-capacity 600 --max-units-per-job 1200 -o <out>/ge34 --format json   # 23:09Z, four slices
klt sim <gen>/ge6.request.json --backend batch --submit-only --wait-for-capacity 600 --max-units-per-job 2400 -o <out>/ge6 --format json   # 23:10Z
klt sim <gen>/ctl.request.json --backend batch --submit-only --wait-for-capacity 600 -o <out>/ctl --format json   # 23:11Z
klt sim <gen>/ge7.request.json --backend batch --submit-only --wait-for-capacity 600 --max-units-per-job 2400 -o <out>/ge7 --format json   # 23:12Z, six slices; three waited on the shared vCPU budget (batch_no_capacity), the longest 56 s
# attach and collect the envelopes (23:16Z to 23:26Z)
klt sim <gen>/<group>.request.json --backend batch --attach <out>/<group>/batch-shards.json | klt-sim-<id> -o <out>/<group> --report-out <record>/klt/<group>.report.json.gz --format json
```


## Environment

- klt: `0.10.0`; backend: batch (`klt sim` deck lists)
- ngspice: `47`; PDK: `{"release": "0.3.0", "root": "/opt/pdk", "stamp": "store:0.3.0", "variant": "ihp-sg13g2"}`
- pin: `sim/pdk.json` release `0.3.0`; OSDI files `psp103.osdi, psp103_nqs.osdi, r3_cmc.osdi, mosvar.osdi`
- repo commit `2c98491`; design sha256 `3b4488363eceb1c5c29c6de7475498b27fc6417a496cb3abeb69d9df42651248`
- Fleet jobs: 12, on `c7i.4xlarge` (runner klt `0.10.0`, pool of `16` workers, PDK stamp not reported); states done. Capacity waits: 3 job(s) re-launched, longest wait 56 s of the 600 s asked. Job ids: `klt-sim-308feb88d1d0`, `klt-sim-a365681abeb1`, `klt-sim-9698070ab619`, `klt-sim-e4f03a90f726`, `klt-sim-ac144b10baca`, `klt-sim-d6f42e8f7b61`, `klt-sim-f571478bb570`, `klt-sim-90ea56c69988`, `klt-sim-5f3150b797d3`, `klt-sim-150037cbefa2`, `klt-sim-d74aa36843c1`, `klt-sim-0d8f9cdd9af5`.


## Digests

### GE.3 and GE.4: receiver ramp (TB.6)

| Point | Res | Draws back / ran / passing | VIH mean / sigma / min / max (V) | VIL mean / sigma / min / max (V) | Hyst mean / sigma / min / max (V) | Verdict |
|---|---|---|---|---|---|---|
| `ff_125C_hh` | `res_typ` | 1200 / 1199 / 1199 | 1.8388 / 0.0055 / 1.8207 / 1.8570 | 1.4561 / 0.0058 / 1.4375 / 1.4740 | 0.3827 / 0.0045 / 0.3673 / 0.3977 | FAIL |
| `ff_m40C_hh` | `res_typ` | 1200 / 1199 / 1199 | 1.7531 / 0.0050 / 1.7372 / 1.7698 | 1.3687 / 0.0051 / 1.3509 / 1.3867 | 0.3844 / 0.0041 / 0.3699 / 0.3959 | FAIL |
| `ss_125C_ll` | `res_typ` | 1200 / 1200 / 1200 | 1.5257 / 0.0043 / 1.5105 / 1.5384 | 1.1831 / 0.0047 / 1.1697 / 1.1977 | 0.3426 / 0.0040 / 0.3284 / 0.3551 | pass |
| `tt_25C_nn` | `res_typ` | 1200 / 1200 / 1200 | 1.6350 / 0.0046 / 1.6189 / 1.6485 | 1.2712 / 0.0049 / 1.2540 / 1.2870 | 0.3639 / 0.0041 / 0.3484 / 0.3747 | pass |

### GE.6: tri-state leakage (TB.5)

| Point | Res | Draws back / ran / passing | Limit (A) | I(0) mean / sigma / max | I(mid) mean / sigma / max | I(VDDIO) mean / sigma / max (A) | Verdict |
|---|---|---|---|---|---|---|---|
| `ff_125C_hh` | `res_typ` | 1200 / 0 / 0 | 1e-06 | — | — | — | FAIL |
| `tt_25C_nn` | `res_typ` | 1200 / 0 / 0 | 1e-07 | — | — | — | FAIL |

### GE.7: pull resistance (TB.5)

| Point | Res | Draws back / ran / passing | R mean (kΩ) | sigma (kΩ) | min (kΩ) | max (kΩ) | Limit | Verdict |
|---|---|---|---|---|---|---|---|---|
| `ff_125C_hh` | `res_bcs` | 1200 / 1200 / 1199 | 32.79 | 0.1098 | 32.48 | 33.11 | 20 to 60 kΩ | FAIL |
| `ff_125C_hh` | `res_typ` | 1200 / 1200 / 1200 | 36.37 | 0.1221 | 36.02 | 36.72 | 20 to 60 kΩ | pass |
| `ff_125C_hh` | `res_wcs` | 1200 / 1200 / 1200 | 39.95 | 0.1344 | 39.57 | 40.34 | 20 to 60 kΩ | pass |
| `ff_m40C_hh` | `res_bcs` | 1200 / 1200 / 1199 | 31.65 | 0.1066 | 31.35 | 31.96 | 20 to 60 kΩ | FAIL |
| `ff_m40C_hh` | `res_typ` | 1200 / 1200 / 1199 | 35.13 | 0.1184 | 34.79 | 35.47 | 20 to 60 kΩ | FAIL |
| `ff_m40C_hh` | `res_wcs` | 1200 / 1200 / 1198 | 38.6 | 0.1304 | 38.23 | 38.97 | 20 to 60 kΩ | FAIL |
| `ss_125C_ll` | `res_bcs` | 1200 / 1200 / 1200 | 32.93 | 0.1099 | 32.62 | 33.25 | 20 to 60 kΩ | pass |
| `ss_125C_ll` | `res_typ` | 1200 / 1200 / 1200 | 36.51 | 0.1221 | 36.16 | 36.87 | 20 to 60 kΩ | pass |
| `ss_125C_ll` | `res_wcs` | 1200 / 1200 / 1200 | 40.09 | 0.1343 | 39.7 | 40.48 | 20 to 60 kΩ | pass |
| `tt_25C_nn` | `res_bcs` | 1200 / 1200 / 1199 | 32.05 | 0.1076 | 31.75 | 32.36 | 20 to 60 kΩ | FAIL |
| `tt_25C_nn` | `res_typ` | 1200 / 1200 / 1200 | 35.56 | 0.1196 | 35.22 | 35.9 | 20 to 60 kΩ | pass |
| `tt_25C_nn` | `res_wcs` | 1200 / 1200 / 1200 | 39.06 | 0.1315 | 38.69 | 39.44 | 20 to 60 kΩ | pass |

### Witnesses (MC.7), mean / sigma / min / max over the passing mismatch draws

| Point | Res | w_hvn | w_hvp | w_lvn | w_lvp | w_rp |
|---|---|---|---|---|---|---|
| `ff_125C_hh` | `res_typ` | 2.0041e-03 / 1.14e-05 / 1.9677e-03 / 2.0367e-03 | 2.2573e-03 / 1.72e-05 / 2.2009e-03 / 2.3133e-03 | 4.4311e-04 / 1.07e-05 / 4.1001e-04 / 4.7847e-04 | 3.9483e-04 / 1.29e-05 / 3.5588e-04 / 4.3699e-04 | 2.7859e-05 / 9.45e-08 / 2.7532e-05 / 2.8125e-05 |
| `ff_m40C_hh` | `res_typ` | 3.0334e-03 / 1.13e-05 / 3.0030e-03 / 3.0676e-03 | 3.0895e-03 / 2.10e-05 / 3.0199e-03 / 3.1576e-03 | 5.1227e-04 / 1.41e-05 / 4.7095e-04 / 5.5773e-04 | 4.2552e-04 / 1.31e-05 / 3.8518e-04 / 4.6932e-04 | 2.8684e-05 / 9.72e-08 / 2.8348e-05 / 2.8958e-05 |
| `ss_125C_ll` | `res_typ` | 1.5965e-03 / 8.92e-06 / 1.5683e-03 / 1.6218e-03 | 1.6610e-03 / 1.03e-05 / 1.6269e-03 / 1.6943e-03 | 2.8988e-04 / 7.61e-06 / 2.6751e-04 / 3.1480e-04 | 2.4304e-04 / 5.65e-06 / 2.2431e-04 / 2.6218e-04 | 2.7859e-05 / 9.45e-08 / 2.7532e-05 / 2.8125e-05 |
| `tt_25C_nn` | `res_typ` | 2.2778e-03 / 1.05e-05 / 2.2462e-03 / 2.3080e-03 | 2.3372e-03 / 1.52e-05 / 2.2867e-03 / 2.3864e-03 | 4.0072e-04 / 1.10e-05 / 3.6913e-04 / 4.3647e-04 | 3.1559e-04 / 8.74e-06 / 2.8807e-04 / 3.4518e-04 | 2.8427e-05 / 9.64e-08 / 2.8093e-05 / 2.8698e-05 |
| `ff_125C_hh` | `res_typ` | — | — | — | — | — |
| `tt_25C_nn` | `res_typ` | — | — | — | — | — |
| `ff_125C_hh` | `res_bcs` | 2.0041e-03 / 1.14e-05 / 1.9677e-03 / 2.0367e-03 | 2.2573e-03 / 1.72e-05 / 2.2009e-03 / 2.3133e-03 | 4.4312e-04 / 1.07e-05 / 4.1001e-04 / 4.7847e-04 | 3.9483e-04 / 1.29e-05 / 3.5588e-04 / 4.3699e-04 | 3.0942e-05 / 1.05e-07 / 3.0579e-05 / 3.1238e-05 |
| `ff_125C_hh` | `res_typ` | 2.0041e-03 / 1.14e-05 / 1.9677e-03 / 2.0367e-03 | 2.2573e-03 / 1.72e-05 / 2.2009e-03 / 2.3133e-03 | 4.4312e-04 / 1.07e-05 / 4.1001e-04 / 4.7847e-04 | 3.9483e-04 / 1.29e-05 / 3.5588e-04 / 4.3699e-04 | 2.7859e-05 / 9.45e-08 / 2.7532e-05 / 2.8125e-05 |
| `ff_125C_hh` | `res_wcs` | 2.0041e-03 / 1.14e-05 / 1.9677e-03 / 2.0367e-03 | 2.2573e-03 / 1.72e-05 / 2.2009e-03 / 2.3133e-03 | 4.4312e-04 / 1.07e-05 / 4.1001e-04 / 4.7847e-04 | 3.9483e-04 / 1.29e-05 / 3.5588e-04 / 4.3699e-04 | 2.5334e-05 / 8.60e-08 / 2.5037e-05 / 2.5576e-05 |
| `ff_m40C_hh` | `res_bcs` | 3.0334e-03 / 1.13e-05 / 3.0030e-03 / 3.0676e-03 | 3.0895e-03 / 2.10e-05 / 3.0199e-03 / 3.1576e-03 | 5.1225e-04 / 1.41e-05 / 4.7095e-04 / 5.5773e-04 | 4.2551e-04 / 1.31e-05 / 3.8518e-04 / 4.6932e-04 | 3.1856e-05 / 1.08e-07 / 3.1483e-05 / 3.2160e-05 |
| `ff_m40C_hh` | `res_typ` | 3.0334e-03 / 1.13e-05 / 3.0030e-03 / 3.0676e-03 | 3.0895e-03 / 2.10e-05 / 3.0199e-03 / 3.1576e-03 | 5.1226e-04 / 1.41e-05 / 4.7095e-04 / 5.5773e-04 | 4.2552e-04 / 1.31e-05 / 3.8518e-04 / 4.6932e-04 | 2.8684e-05 / 9.73e-08 / 2.8348e-05 / 2.8958e-05 |
| `ff_m40C_hh` | `res_wcs` | 3.0334e-03 / 1.13e-05 / 3.0030e-03 / 3.0676e-03 | 3.0894e-03 / 2.10e-05 / 3.0199e-03 / 3.1576e-03 | 5.1228e-04 / 1.41e-05 / 4.7095e-04 / 5.5773e-04 | 4.2552e-04 / 1.31e-05 / 3.8518e-04 / 4.6932e-04 | 2.6087e-05 / 8.86e-08 / 2.5780e-05 / 2.6336e-05 |
| `ss_125C_ll` | `res_bcs` | 1.5965e-03 / 8.92e-06 / 1.5683e-03 / 1.6218e-03 | 1.6610e-03 / 1.03e-05 / 1.6269e-03 / 1.6943e-03 | 2.8988e-04 / 7.61e-06 / 2.6751e-04 / 3.1480e-04 | 2.4304e-04 / 5.65e-06 / 2.2431e-04 / 2.6218e-04 | 3.0942e-05 / 1.05e-07 / 3.0579e-05 / 3.1238e-05 |
| `ss_125C_ll` | `res_typ` | 1.5965e-03 / 8.92e-06 / 1.5683e-03 / 1.6218e-03 | 1.6610e-03 / 1.03e-05 / 1.6269e-03 / 1.6943e-03 | 2.8988e-04 / 7.61e-06 / 2.6751e-04 / 3.1480e-04 | 2.4304e-04 / 5.65e-06 / 2.2431e-04 / 2.6218e-04 | 2.7859e-05 / 9.45e-08 / 2.7532e-05 / 2.8125e-05 |
| `ss_125C_ll` | `res_wcs` | 1.5965e-03 / 8.92e-06 / 1.5683e-03 / 1.6218e-03 | 1.6610e-03 / 1.03e-05 / 1.6269e-03 / 1.6943e-03 | 2.8988e-04 / 7.61e-06 / 2.6751e-04 / 3.1480e-04 | 2.4304e-04 / 5.65e-06 / 2.2431e-04 / 2.6218e-04 | 2.5334e-05 / 8.60e-08 / 2.5037e-05 / 2.5576e-05 |
| `tt_25C_nn` | `res_bcs` | 2.2778e-03 / 1.05e-05 / 2.2462e-03 / 2.3080e-03 | 2.3372e-03 / 1.52e-05 / 2.2867e-03 / 2.3864e-03 | 4.0072e-04 / 1.10e-05 / 3.6913e-04 / 4.3647e-04 | 3.1559e-04 / 8.74e-06 / 2.8807e-04 / 3.4518e-04 | 3.1572e-05 / 1.07e-07 / 3.1201e-05 / 3.1873e-05 |
| `tt_25C_nn` | `res_typ` | 2.2778e-03 / 1.05e-05 / 2.2462e-03 / 2.3080e-03 | 2.3372e-03 / 1.52e-05 / 2.2867e-03 / 2.3864e-03 | 4.0072e-04 / 1.10e-05 / 3.6913e-04 / 4.3647e-04 | 3.1559e-04 / 8.74e-06 / 2.8807e-04 / 3.4518e-04 | 2.8427e-05 / 9.64e-08 / 2.8093e-05 / 2.8698e-05 |
| `tt_25C_nn` | `res_wcs` | 2.2778e-03 / 1.05e-05 / 2.2462e-03 / 2.3080e-03 | 2.3372e-03 / 1.52e-05 / 2.2867e-03 / 2.3864e-03 | 4.0072e-04 / 1.10e-05 / 3.6913e-04 / 4.3647e-04 | 3.1559e-04 / 8.74e-06 / 2.8807e-04 / 3.4518e-04 | 2.5852e-05 / 8.77e-08 / 2.5548e-05 / 2.6099e-05 |

## NC.5: replay and plain control

| Row | Point | Res | Selected seeds distinct | Replays identical | Plain control invariant | Witness | Verdict |
|---|---|---|---|---|---|---|---|
| GE.3 and GE.4 | `ff_125C_hh` | `res_typ` | yes | yes | yes (2 of 2 ran) | all vary | pass |
| GE.3 and GE.4 | `ff_m40C_hh` | `res_typ` | yes | yes | yes (2 of 2 ran) | all vary | pass |
| GE.3 and GE.4 | `ss_125C_ll` | `res_typ` | yes | yes | yes (2 of 2 ran) | all vary | pass |
| GE.3 and GE.4 | `tt_25C_nn` | `res_typ` | yes | yes | yes (2 of 2 ran) | all vary | pass |
| GE.6 | `ff_125C_hh` | `res_typ` | NO | NO | NO (0 of 2 ran) | constant: w_hvn, w_hvp, w_lvn, w_lvp, w_rp | INVALID |
| GE.6 | `tt_25C_nn` | `res_typ` | NO | NO | NO (0 of 2 ran) | constant: w_hvn, w_hvp, w_lvn, w_lvp, w_rp | INVALID |
| GE.7 | `ff_125C_hh` | `res_bcs` | yes | yes | yes (2 of 2 ran) | all vary | pass |
| GE.7 | `ff_125C_hh` | `res_typ` | yes | yes | yes (2 of 2 ran) | all vary | pass |
| GE.7 | `ff_125C_hh` | `res_wcs` | yes | yes | yes (2 of 2 ran) | all vary | pass |
| GE.7 | `ff_m40C_hh` | `res_bcs` | yes | yes | yes (2 of 2 ran) | all vary | pass |
| GE.7 | `ff_m40C_hh` | `res_typ` | yes | yes | yes (2 of 2 ran) | all vary | pass |
| GE.7 | `ff_m40C_hh` | `res_wcs` | yes | yes | yes (2 of 2 ran) | all vary | pass |
| GE.7 | `ss_125C_ll` | `res_bcs` | yes | yes | yes (2 of 2 ran) | all vary | pass |
| GE.7 | `ss_125C_ll` | `res_typ` | yes | yes | yes (2 of 2 ran) | all vary | pass |
| GE.7 | `ss_125C_ll` | `res_wcs` | yes | yes | yes (2 of 2 ran) | all vary | pass |
| GE.7 | `tt_25C_nn` | `res_bcs` | yes | yes | yes (2 of 2 ran) | all vary | pass |
| GE.7 | `tt_25C_nn` | `res_typ` | yes | yes | yes (2 of 2 ran) | all vary | pass |
| GE.7 | `tt_25C_nn` | `res_wcs` | yes | yes | yes (2 of 2 ran) | all vary | pass |

## Findings

- **Recorded as a failure under MC.6 (a draw that does not converge fails)** at GE.3 and GE.4 at `ff_125C_hh`: 1 of 1200 draws came back without a complete result (klt status `pass`; first error: ['din_hi', 'din_lo', 'hyst', 'vih', 'vil']). Proposed correction for #17: the receiver's switching-point abort is the event the TB.6 record `cae604e` has at `sf_m40C_hh`; it needs a diagnosed deck or a simulation-model decision record before the point can meet MC.6, and it is not a mismatch outcome.
- **Recorded as a failure under MC.6 (a draw that does not converge fails)** at GE.3 and GE.4 at `ff_m40C_hh`: 1 of 1200 draws came back without a complete result (klt status `pass`; first error: ['din_hi', 'din_lo', 'hyst', 'vih', 'vil']). Proposed correction for #17: the receiver's switching-point abort is the event the TB.6 record `cae604e` has at `sf_m40C_hh`; it needs a diagnosed deck or a simulation-model decision record before the point can meet MC.6, and it is not a mismatch outcome.
- **Recorded as a failure under MC.6 (a draw that does not converge fails)** at GE.6 at `ff_125C_hh`: 1200 of 1200 draws came back without a complete result (klt status `pass`; first error: ['leak0', 'leakm']). Proposed correction: diagnose the abort (deck, solver options) before the point can meet MC.6; it is not a mismatch outcome.
- NC.5 is invalid at GE.6 at `ff_125C_hh`: replays identical False, plain control invariant False, every witness varies False, selected seeds distinct False. The point is not counted either way.
- **Recorded as a failure under MC.6 (a draw that does not converge fails)** at GE.6 at `tt_25C_nn`: 1200 of 1200 draws came back without a complete result (klt status `pass`; first error: ['leak0', 'leakm']). Proposed correction: diagnose the abort (deck, solver options) before the point can meet MC.6; it is not a mismatch outcome.
- NC.5 is invalid at GE.6 at `tt_25C_nn`: replays identical False, plain control invariant False, every witness varies False, selected seeds distinct False. The point is not counted either way.
- **Recorded as a failure of the GE.7 per-draw limit** at GE.7 at `ff_125C_hh`, `res_bcs`: `GE.7 pull resistance, low` measured 2.39696 against the limit 20000 (seed 20261392); 1 of 1200 draws fail the point. Proposed correction: a sizing or topology change of the devices this row measures, or a decision record on the limit for #17; nothing here relaxes the limit.
- **Recorded as a failure of the GE.7 per-draw limit** at GE.7 at `ff_m40C_hh`, `res_bcs`: `GE.7 pull resistance, low` measured 2.35017 against the limit 20000 (seed 20262047); 1 of 1200 draws fail the point. Proposed correction: a sizing or topology change of the devices this row measures, or a decision record on the limit for #17; nothing here relaxes the limit.
- **Recorded as a failure of the GE.7 per-draw limit** at GE.7 at `ff_m40C_hh`, `res_typ`: `GE.7 pull resistance, low` measured 2.61333 against the limit 20000 (seed 20261786); 1 of 1200 draws fail the point. Proposed correction: a sizing or topology change of the devices this row measures, or a decision record on the limit for #17; nothing here relaxes the limit.
- **Recorded as a failure of the GE.7 per-draw limit** at GE.7 at `ff_m40C_hh`, `res_wcs`: `GE.7 pull resistance, low` measured 2.85825 against the limit 20000 (seed 20261607); 2 of 1200 draws fail the point. Proposed correction: a sizing or topology change of the devices this row measures, or a decision record on the limit for #17; nothing here relaxes the limit.
- **Recorded as a failure of the GE.7 per-draw limit** at GE.7 at `tt_25C_nn`, `res_bcs`: `GE.7 pull resistance, low` measured 2.15468 against the limit 20000 (seed 20261305); 1 of 1200 draws fail the point. Proposed correction: a sizing or topology change of the devices this row measures, or a decision record on the limit for #17; nothing here relaxes the limit.

## Limitations (as the specification states them)

- The models are skewed-mean corner sections; process and mismatch are never drawn together (`cornerMOShv.lib` header). The Monte Carlo is local mismatch only.
- ESD diodes have no corner and no mismatch model: `diodes.lib` and `sg13g2_esd.lib` are typical-only (section 6.1). A draw says nothing about diode spread.
- Limits are the proposed values of section 7.1; results are exploratory under the operator ruling of 2026-12-24 on #17.

## Fleet

- **Superseded by `20261224-233048-e95a663`.** This attempt is the first submission of the whole plan (23:09Z to 23:16Z on 2026-12-24, repo commit `2c98491`, 12 fleet jobs, every unit back). It is kept because the evidence is append-only, and it shows two bench defects that the next record's decks correct.
- The GE.6 deck printed its three leakage values after the last of its three operating points, by which time the plot holding the first two had been replaced: every `ge6` unit printed `leakh` alone, so all 2400 leakage draws have no complete result here. The value that did print is sound (0.927 nA at `tt_25C_nn`).
- The operating-point decks had no `.nodeset` on the up-shifters' latch nodes: 6 of 14,400 pull draws converged to a latch's unstable equilibrium with a driver gate conducting, and read 2.2 Ω to 2.9 Ω at `tt_25C_nn` `res_bcs` (1 draw), `ff_m40C_hh` at `res_typ` (1), `res_bcs` (1) and `res_wcs` (2), and `ff_125C_hh` `res_bcs` (1). With the nodeset the same seeds read 31.8 to 38.6 kΩ (record `20261224-233048-e95a663`); the seed of the `tt_25C_nn` `res_bcs` draw was re-run locally without and with it: 2.1546844686 Ω on the fleet and locally, 32.149262138 kΩ with the nodeset.
- The two ramp draws that abort at the receiver's switching point are the same two as in the superseding record: that record keeps this attempt's `ge34` group unchanged.
- The units' engine output of `ge6`, `ge7` and `ctl` was overwritten on the collecting host by the later attach and is not kept; `results.json` carries every unit that did not pass with the error lines that were read at collection.
- The nodeset bullet above first gave 5 draws and a 2.4 Ω floor; corrected on 2026-12-25 to the 6 draws (2.2 Ω to 2.9 Ω) that this record's `results.json` and `draws.tsv.gz` hold.
- `draws.tsv.gz` was rewritten on 2026-12-25: the first copy had empty measurement cells (a column-lookup defect in `draws_tsv()`). The values were read back by attaching to the same fleet jobs, with nothing re-run; every unit's status and pass flag equals the first copy's. `results.json` lists 8 of the 2416 units that did not pass (the `ge6` ones are not listed), not every one as stated above; `draws.tsv.gz` has all of them.

## Files

- `klt/`: the requests as submitted (gzip) and the `klt sim` envelopes; `decks/`: one deck per kind and the DUT.
- `draws.tsv.gz`: every unit's status, pass flag, measured values and witnesses by seed (mismatch, replay and plain).
- `logs/`: the engine output of one unit per point, resistor corner and kind (draw 7, a selected seed).
- `results.json`: the digests, the NC.5 outcomes, the environment, and every unit that did not pass.
- `manifest.json.gz`: the DUT and spec digests, git head, seed base and every deck's sha256.
