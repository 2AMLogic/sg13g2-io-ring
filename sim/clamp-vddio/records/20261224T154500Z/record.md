# 20261224T154500Z: io_clamp_vddio exploratory benches (issue #8)

**Status**: EXPLORATORY. Measured against the proposed rows of `spec/io-ring.md` under the operator ruling of 2026-12-24 on #17 (design and simulation may start on the proposed rows; nothing is accepted until #17 ratifies them). Pre-silicon simulation only: no cell is ESD-rated or qualified, no HBM level and no CDM target is claimed (ESD.10, section 6.1).

**Completeness**: INCOMPLETE. Units received by kind: {"tb1": "2 of 135", "nc3": "1 of 3", "tb1long": "1 of 1", "nc2_unpowered": "1 of 1", "tb3": "1 of 9", "nc2": "1 of 9", "nc2open": "1 of 1", "tb3_nocff": "1 of 9", "tb4": "1 of 27", "tb4_stretch": "1 of 27", "esd9": "3 of 3"}, Monte Carlo 5 of 7218. 7424 planned unit(s) did not come back. Units that came back without a passing status, a measurement or a trace: none. Per the issue, a missing point, trace or control fails the milestone; the tables below hold what was measured.

**Evidence class**: LOCAL SINGLE-UNIT DEBUG PROBES. No fleet job is part of this record: every unit below is one `klt sim --backend local` run of one deck kind on the dispatch host (ngspice-47, IHP-Open-PDK 0.3.0). They exercise the decks and the record path and show the design's order of magnitude; they are not a grid and not evidence for #17.

**Fleet submits** (`klt sim --backend batch --submit-only --wait-for-capacity`): tb1: no submit log; tb3: 3 submit attempt(s), 17 capacity refusals, not admitted; tb4: no submit log; esd9: no submit log; mc: no submit log. The refusal is `batch_no_capacity`: launch reservations in flight exceeded the fleet's shared vCPU budget (`BATCH_MAX_VCPU=224`) for the whole run window. The full logs are `klt/<group>.submit.txt`.

| Bench | Units | Every check met | Over a proposed limit |
|---|---|---|---|
| TB.1 esd_rail, unpowered clamp | 2 | 2 | 0 |
| TB.3 esd_rail_powered, recovery | 1 | 0 | 1 |
| TB.4 pwr_ramp, false trigger | 1 | 0 | 1 |
| ESD.9 standby | 3 | 3 | 0 |
| ESD.9 mismatch Monte Carlo | 5 | 5 | see the Monte Carlo section |

## Identification

- **Record id**: 20261224T154500Z
- **Specification revision**: `spec/io-ring.md` sha256 `dfd8bc98dd7c0f5303f23f57abc4a5fe379941a7d188724d0164835793398ca0` at `6715710602bd1e16f8268994a438de75068ae918` (PR #19 partial ratification merged; circuit topology, electrical limits, passive-corner coverage, MC.5, the section 8 fixtures and limits and the section 8.1 controls proposed).
- **DUT netlist**: `design/io_clamp_vddio.spice` sha256 `2d74972a9da25b0622a9f348f18c57fbb4b7977e7db3535cf0bdccc32c21d594`; every deck's sha256 is in `manifest.json`, and one deck per kind is under `decks/`.
- **Simulator**: ngspice 47 with `num_threads=1`, run through `klt sim` 0.10.11.dev1179+g480134872dfc deck-list requests; the worker pool was 1 unit(s) wide.
- **PDK**: IHP-Open-PDK release 0.3.0 (commit 5cccb161f7492697cfa52eb14dc03beb00bdca9e, `sim/pdk.json`), variant `ihp-sg13g2`, model files cornerMOSlv.lib, cornerMOShv.lib, cornerRES.lib, cornerCAP.lib. The fleet worker observed null (stamp comparison null).
- **OSDI**: `psp103.osdi`, `psp103_nqs.osdi`, `r3_cmc.osdi`, `mosvar.osdi` of the pinned release, loaded by `pre_osdi` in every deck (the four files of the PDK's own `.spiceinit`).
- **Fleet jobs**: []
- **Seed base**: 20261224 (seed = SEED_BASE + draw index, MC.5); 1200 draws per resistor corner.

## Commands

```
sim/clamp-vddio/run.sh gen
klt sim <gen>/tb1.request.json  --backend batch --submit-only --wait-for-capacity 600 -o <out>/tb1
klt sim <gen>/tb3.request.json  --backend batch --submit-only --wait-for-capacity 600 -o <out>/tb3
klt sim <gen>/tb4.request.json  --backend batch --submit-only --wait-for-capacity 600 -o <out>/tb4
klt sim <gen>/esd9.request.json --backend batch --submit-only --wait-for-capacity 600 -o <out>/esd9
klt sim <gen>/mc.request.json   --backend batch --submit-only --wait-for-capacity 600 \
    --max-units-per-job 1805 -o <out>/mc
klt sim <gen>/<group>.request.json --backend batch --attach <out>/<group>/batch-shards.json \
    -o <out>/<group> --report-out records/<id>/klt/<group>.report.json.gz
python3 sim/clamp-vddio/clamp_bench.py collect <gen> records/<id> <out>/<group>=records/<id>/klt/<group>.report.json.gz ...
python3 sim/clamp-vddio/clamp_bench.py record records/<id>
```

## TB.1 esd_rail, unpowered clamp

135 points (5 process x 3 temperatures x 3 resistor x 3 capacitor corners, PVT.4) and the paired NC.3 runs at the three named process-temperature points with res_typ / cap_typ.

2 of 2 healthy units meet every check.

| check | limit | worst | at | pass / total | failing points |
|---|---|---|---|---|---|
| path charge 0-110 ns (discharge NMOS channel) | >= 35.75 nC | 71.49 nC | `tb1_ss_125C_typ_typ` | 2 / 2 |  |
| ESD.5 rail peak 0-110 ns | <= 4 V | 3.393 V | `tb1_ss_125C_typ_typ` | 2 / 2 |  |
| ESD.6 clamp \|VGS\| w | <= 4 V | 3.352 V | `tb1_ss_125C_typ_typ` | 2 / 2 |  |
| ESD.6 clamp \|VGS\| p | <= 3.3 V | 648.4 mV | `tb1_tt_25C_typ_typ` | 2 / 2 |  |
| ESD.6 clamp \|VGD\| w | <= 4 V | 498.3 mV | `tb1_ss_125C_typ_typ` | 2 / 2 |  |
| ESD.6 clamp \|VGD\| p | <= 3.3 V | 419.5 mV | `tb1_ss_125C_typ_typ` | 2 / 2 |  |
| ESD.7 clamp \|VDS\| | <= 5.3 V | 3.393 V | `tb1_ss_125C_typ_typ` | 2 / 2 |  |
| ESD.6 pdrv \|VGS\| w | <= 4 V | 3.121 V | `tb1_ss_125C_typ_typ` | 2 / 2 |  |
| ESD.6 pdrv \|VGS\| p | <= 3.3 V | 179.4 mV | `tb1_ss_125C_typ_typ` | 2 / 2 |  |
| ESD.6 pdrv \|VGD\| w | <= 4 V | 3.08 V | `tb1_ss_125C_typ_typ` | 2 / 2 |  |
| ESD.6 pdrv \|VGD\| p | <= 3.3 V | 455.4 mV | `tb1_tt_25C_typ_typ` | 2 / 2 |  |
| ESD.7 pdrv \|VDS\| | <= 5.3 V | 498.3 mV | `tb1_ss_125C_typ_typ` | 2 / 2 |  |
| ESD.6 ndrv \|VGS\| w | <= 4 V | 294.4 mV | `tb1_ss_125C_typ_typ` | 2 / 2 |  |
| ESD.6 ndrv \|VGS\| p | <= 3.3 V | 218.8 mV | `tb1_ss_125C_typ_typ` | 2 / 2 |  |
| ESD.6 ndrv \|VGD\| w | <= 4 V | 3.08 V | `tb1_ss_125C_typ_typ` | 2 / 2 |  |
| ESD.6 ndrv \|VGD\| p | <= 3.3 V | 455.4 mV | `tb1_tt_25C_typ_typ` | 2 / 2 |  |
| ESD.7 ndrv \|VDS\| | <= 5.3 V | 3.352 V | `tb1_ss_125C_typ_typ` | 2 / 2 |  |

## TB.3 esd_rail_powered, recovery

tt_25C_nn with each of the nine PVT.4 R/C pairs, each paired with its NC.2 run (timer resistor x 100); one run with the feed-forward capacitor reduced to a nominal 24 fF (tb3_nocff) per pair, and one NC.2 run with the driver pulldown open (nc2open).

0 of 1 healthy units meet every check.

| check | limit | worst | at | pass / total | failing points |
|---|---|---|---|---|---|
| recovery leakage, largest \|supply current\| 5-6 us | <= 100 nA | 10.01 nA | `tb3_tt_25C_typ_typ` | 1 / 1 |  |
| path charge 0-110 ns (discharge NMOS channel) | >= 35.75 nC | 63.48 nC | `tb3_tt_25C_typ_typ` | 1 / 1 |  |
| ESD.6 clamp \|VGS\| w | <= 4 V | 2.387 V | `tb3_tt_25C_typ_typ` | 1 / 1 |  |
| ESD.6 clamp \|VGS\| p | <= 3.3 V | 58.93 mV | `tb3_tt_25C_typ_typ` | 1 / 1 |  |
| ESD.6 clamp \|VGD\| w | <= 4 V | 3.751 V | `tb3_tt_25C_typ_typ` | 1 / 1 |  |
| ESD.6 clamp \|VGD\| p | <= 3.3 V | 3.45 V | `tb3_tt_25C_typ_typ` | 0 / 1 | `tb3_tt_25C_typ_typ` |
| ESD.7 clamp \|VDS\| | <= 5.3 V | 4.668 V | `tb3_tt_25C_typ_typ` | 1 / 1 |  |
| ESD.6 pdrv \|VGS\| w | <= 4 V | 1.3 V | `tb3_tt_25C_typ_typ` | 1 / 1 |  |
| ESD.6 pdrv \|VGS\| p | <= 3.3 V | 101.1 mV | `tb3_tt_25C_typ_typ` | 1 / 1 |  |
| ESD.6 pdrv \|VGD\| w | <= 4 V | 3.431 V | `tb3_tt_25C_typ_typ` | 1 / 1 |  |
| ESD.6 pdrv \|VGD\| p | <= 3.3 V | 3.463 V | `tb3_tt_25C_typ_typ` | 0 / 1 | `tb3_tt_25C_typ_typ` |
| ESD.7 pdrv \|VDS\| | <= 5.3 V | 3.751 V | `tb3_tt_25C_typ_typ` | 1 / 1 |  |
| ESD.6 ndrv \|VGS\| w | <= 4 V | 3.454 V | `tb3_tt_25C_typ_typ` | 1 / 1 |  |
| ESD.6 ndrv \|VGS\| p | <= 3.3 V | 3.407 V | `tb3_tt_25C_typ_typ` | 0 / 1 | `tb3_tt_25C_typ_typ` |
| ESD.6 ndrv \|VGD\| w | <= 4 V | 3.431 V | `tb3_tt_25C_typ_typ` | 1 / 1 |  |
| ESD.6 ndrv \|VGD\| p | <= 3.3 V | 3.463 V | `tb3_tt_25C_typ_typ` | 0 / 1 | `tb3_tt_25C_typ_typ` |
| ESD.7 ndrv \|VDS\| | <= 5.3 V | 2.387 V | `tb3_tt_25C_typ_typ` | 1 / 1 |  |

## TB.4 pwr_ramp, false trigger

tt at 25 C, ff at -40 C and ss at 125 C, each with the nine PVT.4 R/C pairs: the 100 us ramp (tb4) and, reported separately, the 10 us stretch ramp (tb4_stretch).

0 of 1 healthy units meet every check.

| check | limit | worst | at | pass / total | failing points |
|---|---|---|---|---|---|
| in-ramp \|discharge-channel current\| 0-100 us | <= 100 uA | 329.2 nA | `tb4_tt_25C_typ_typ_100u` | 1 / 1 |  |
| late \|supply current\| 120-130 us | <= 100 nA | 204.5 pA | `tb4_tt_25C_typ_typ_100u` | 1 / 1 |  |
| ESD.6 clamp \|VGS\| r | <= 3.3 V | 364.4 mV | `tb4_tt_25C_typ_typ_100u` | 1 / 1 |  |
| ESD.6 clamp \|VGS\| h | <= 3.3 V | 76.96 uV | `tb4_tt_25C_typ_typ_100u` | 1 / 1 |  |
| ESD.6 clamp \|VGD\| r | <= 3.3 V | 3.63 V | `tb4_tt_25C_typ_typ_100u` | 0 / 1 | `tb4_tt_25C_typ_typ_100u` |
| ESD.6 clamp \|VGD\| h | <= 3.3 V | 3.63 V | `tb4_tt_25C_typ_typ_100u` | 0 / 1 | `tb4_tt_25C_typ_typ_100u` |
| ESD.7 clamp \|VDS\| | <= 5.3 V | 3.63 V | `tb4_tt_25C_typ_typ_100u` | 1 / 1 |  |
| ESD.6 pdrv \|VGS\| r | <= 3.3 V | 38.44 mV | `tb4_tt_25C_typ_typ_100u` | 1 / 1 |  |
| ESD.6 pdrv \|VGS\| h | <= 3.3 V | 37.42 mV | `tb4_tt_25C_typ_typ_100u` | 1 / 1 |  |
| ESD.6 pdrv \|VGD\| r | <= 3.3 V | 3.592 V | `tb4_tt_25C_typ_typ_100u` | 0 / 1 | `tb4_tt_25C_typ_typ_100u` |
| ESD.6 pdrv \|VGD\| h | <= 3.3 V | 3.63 V | `tb4_tt_25C_typ_typ_100u` | 0 / 1 | `tb4_tt_25C_typ_typ_100u` |
| ESD.7 pdrv \|VDS\| | <= 5.3 V | 3.63 V | `tb4_tt_25C_typ_typ_100u` | 1 / 1 |  |
| ESD.6 ndrv \|VGS\| r | <= 3.3 V | 3.593 V | `tb4_tt_25C_typ_typ_100u` | 0 / 1 | `tb4_tt_25C_typ_typ_100u` |
| ESD.6 ndrv \|VGS\| h | <= 3.3 V | 3.63 V | `tb4_tt_25C_typ_typ_100u` | 0 / 1 | `tb4_tt_25C_typ_typ_100u` |
| ESD.6 ndrv \|VGD\| r | <= 3.3 V | 3.592 V | `tb4_tt_25C_typ_typ_100u` | 0 / 1 | `tb4_tt_25C_typ_typ_100u` |
| ESD.6 ndrv \|VGD\| h | <= 3.3 V | 3.63 V | `tb4_tt_25C_typ_typ_100u` | 0 / 1 | `tb4_tt_25C_typ_typ_100u` |
| ESD.7 ndrv \|VDS\| | <= 5.3 V | 364.4 mV | `tb4_tt_25C_typ_typ_100u` | 1 / 1 |  |

## ESD.9 standby

tt_25C_nn at res_typ, res_bcs and res_wcs with cap_typ, plain sections, after 100 us.

3 of 3 healthy units meet every check.

| check | limit | worst | at | pass / total | failing points |
|---|---|---|---|---|---|
| ESD.9 standby current after 100 us | <= 100 nA | 115.3 pA | `esd9_tt_25C_bcs` | 3 / 3 |  |
| ESD.6 clamp \|VGS\| standby | <= 3.3 V | 29.99 nV | `esd9_tt_25C_typ` | 3 / 3 |  |
| ESD.6 clamp \|VGD\| standby | <= 3.3 V | 3.3 V | `esd9_tt_25C_bcs` | 3 / 3 |  |
| ESD.7 clamp \|VDS\| standby | <= 5.3 V | 3.3 V | `esd9_tt_25C_bcs` | 3 / 3 |  |
| ESD.6 pdrv \|VGS\| standby | <= 3.3 V | 236.4 pV | `esd9_tt_25C_wcs` | 3 / 3 |  |
| ESD.6 pdrv \|VGD\| standby | <= 3.3 V | 3.3 V | `esd9_tt_25C_bcs` | 3 / 3 |  |
| ESD.7 pdrv \|VDS\| standby | <= 5.3 V | 3.3 V | `esd9_tt_25C_bcs` | 3 / 3 |  |
| ESD.6 ndrv \|VGS\| standby | <= 3.3 V | 3.3 V | `esd9_tt_25C_bcs` | 3 / 3 |  |
| ESD.6 ndrv \|VGD\| standby | <= 3.3 V | 3.3 V | `esd9_tt_25C_bcs` | 3 / 3 |  |
| ESD.7 ndrv \|VDS\| standby | <= 5.3 V | 29.99 nV | `esd9_tt_25C_typ` | 3 / 3 |  |

### TB.4 stretch: the 10 us ramp, reported separately

The same 27 points with the ramp compressed to 10 us. No limit of its own is proposed for it; the 100 us limits are shown for scale.

| check | limit | worst | at | pass / total | failing points |
|---|---|---|---|---|---|
| in-ramp \|discharge-channel current\| 0-100 us | <= 100 uA | 478.2 uA | `tb4_tt_25C_typ_typ_10u` | 0 / 1 | `tb4_tt_25C_typ_typ_10u` |
| late \|supply current\| 120-130 us | <= 100 nA | 204.5 pA | `tb4_tt_25C_typ_typ_10u` | 1 / 1 |  |

## ESD.9 mismatch Monte Carlo (MC.1-MC.7) and NC.5

Sections per MC.2: `mos_tt_mismatch` of both MOS libraries and `res_<corner>_mismatch`; `cap_typ` stays plain. Witness biases: each MOS copy at VDS = VGS = 3.30 V (PMOS VSD = VSG = 3.30 V), body at its rail; the trigger `rppd` with 1.0 V across it. Each unit solves the whole-clamp standby transient to 100 us and, separately, the witnesses at a fixed operating point, both after `setseed <seed>` and `reset` (the re-parse that pins the draws on ngspice-47).

| corner | mode | draws | all within 100 nA | standby current mean / sigma / max | witnesses min != max | replays identical |
|---|---|---|---|---|---|---|
| res_typ | mm | 3 | 3 | 114.8 pA / 905.2 fA / 115.4 pA | True | no result (0 of 3 replays) |
| res_typ | plain | 2 | 2 | 115.3 pA / 0A / 115.3 pA | False | no result (0 of 3 replays) |
| res_bcs | mm | 0 | 0 | n/a | no result (0 draws) | no result (0 of 3 replays) |
| res_bcs | plain | 0 | 0 | n/a | no result (0 draws) | no result (0 of 3 replays) |
| res_wcs | mm | 0 | 0 | n/a | no result (0 draws) | no result (0 of 3 replays) |
| res_wcs | plain | 0 | 0 | n/a | no result (0 draws) | no result (0 of 3 replays) |

| corner | NC.5 plain, every seed identical | mm witnesses all vary | replays identical | point |
|---|---|---|---|---|
| res_typ | no result (2 of 1200 draws) | True | no result (0 of 3 replays) | NOT met |
| res_bcs | no result (0 of 1200 draws) | no result (0 draws) | no result (0 of 3 replays) | NOT met |
| res_wcs | no result (0 of 1200 draws) | no result (0 draws) | no result (0 of 3 replays) | NOT met |

Witness digests (mean / sigma / min / max over the draws that met the limit):

- res_typ w_ndrv: 2.28 mA / 4.738 uA / 2.274 mA / 2.283 mA
- res_typ w_clamp: 1.844 A / 5.65 mA / 1.84 A / 1.851 A
- res_typ w_pdrv: 70.77 mA / 231.7 uA / 70.56 mA / 71.02 mA
- res_typ w_rppd: 9.895 uA / 3.512 nA / 9.891 uA / 9.898 uA


Per-draw values, witnesses and the replays are in `results.json`.

## Negative controls (section 8.1)

A control counts only on the check section 8.1 names for it. A fault that trips another check, or none, has escaped the check it was seeded for; that is recorded as such.

| control | seeded fault | the check it must fail | faulted | healthy pair | outcome |
|---|---|---|---|---|---|
| nc3 `nc3_tt_25C_typ_typ` | clamp width / 10 | NC.3 ESD.5 rail peak 0-110 ns | 10.58 V against 4 V | 2.777 V, met | fault detected |
| nc3 `nc3_ff_m40C_typ_typ` | clamp width / 10 | NC.3 ESD.5 rail peak 0-110 ns | no result | - | INVALID |
| nc3 `nc3_ss_125C_typ_typ` | clamp width / 10 | NC.3 ESD.5 rail peak 0-110 ns | no result | - | INVALID |
| nc2_unpowered `tb1long_nc2_tt_25C_typ_typ` | timer resistor x 100, unpowered, to 10 us (information) | none: the gate at 6 us | 284.1 mV | 304.1 mV in the healthy run | the timer does not set the hold time |
| nc2 `nc2_tt_25C_typ_typ` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | 37.28 pA against 100 nA | 10.01 nA, met, but the healthy run is over another proposed limit | fault NOT detected (the healthy pair is over another proposed limit, so it is not accepted as evidence) |
| nc2open `nc2open_tt_25C_typ_typ` | driver pulldown open | NC.2 (pulldown open) recovery leakage, largest \|supply current\| 5-6 us | 49.91 mA against 100 nA | 10.01 nA, met, but the healthy run is over another proposed limit | fault detected (the healthy pair is over another proposed limit, so it is not accepted as evidence) |
| nc2 `nc2_tt_25C_typ_bcs` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | no result | - | INVALID |
| nc2 `nc2_tt_25C_typ_wcs` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | no result | - | INVALID |
| nc2 `nc2_tt_25C_bcs_typ` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | no result | - | INVALID |
| nc2 `nc2_tt_25C_bcs_bcs` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | no result | - | INVALID |
| nc2 `nc2_tt_25C_bcs_wcs` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | no result | - | INVALID |
| nc2 `nc2_tt_25C_wcs_typ` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | no result | - | INVALID |
| nc2 `nc2_tt_25C_wcs_bcs` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | no result | - | INVALID |
| nc2 `nc2_tt_25C_wcs_wcs` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | no result | - | INVALID |
| NC.5 | mismatch sections replaced by plain | every seed identical | no result for 3607 planned unit(s) | - | INVALID |

## Measured failures against proposed limits, and proposed corrections

- **TB.3, ESD.6 after the pulse window**: ESD.6 clamp \|VGD\| p up to 3.45 V; ESD.6 pdrv \|VGD\| p up to 3.463 V; ESD.6 ndrv \|VGS\| p up to 3.407 V; ESD.6 ndrv \|VGD\| p up to 3.463 V, against 3.3 V, in 1 of 1 runs. The window ends at 110 ns while the rail is still at its pulse peak and the timer node, charged through the timer resistor during the pulse, sits above standby for a few RC (about 1 us) afterwards; the driver's NMOS gate is that node. Proposed correction: let the ESD.6 pulse allowance cover the trigger network's recovery, a few RC after the pulse, or give the timer node a post-window limit of its own.
- **TB.4, ESD.6 on a differential that equals the rail**: ESD.6 clamp \|VGD\| r 3.63 V; ESD.6 clamp \|VGD\| h 3.63 V; ESD.6 pdrv \|VGD\| h 3.63 V; ESD.6 ndrv \|VGS\| h 3.63 V; ESD.6 ndrv \|VGD\| h 3.63 V, against 3.3 V, in 1 of 1 runs. The ramp holds the rail at the 3.63 V stimulus of SUP.2, so every gate differential that equals the rail exceeds 3.30 V by up to 0.33 V: the discharge NMOS gate-to-drain, the driver PMOS gate-to-drain and the driver NMOS gate-to-source. No rail clamp avoids it without a cascode in the discharge path. Proposed correction: exempt from ESD.6 a differential that equals the terminal voltage of the device's own supply rail, or cap the SUP.2 high rail at 3.30 V for the ramp.
- **TB.4 ESD.6 pdrv \|VGD\| r**: 3.592 V.
- **TB.4 ESD.6 ndrv \|VGS\| r**: 3.593 V.
- **TB.4 ESD.6 ndrv \|VGD\| r**: 3.592 V.
- **NC.2 as proposed (timer resistor x 100) is not detected by TB.3**: the 5-6 us supply current is 37.28 pA in every faulted run, against 10.01 nA in the healthy pairs. On a powered rail the clamp releases when the rail returns to its standby voltage, whatever the timer: the driver's NMOS gate is the timer node, which sits at that voltage. Proposed correction: seed the hold-on as a release failure, not a timer failure.
  In the unpowered fixture the rail's own charge is gone within 0.2 us of the pulse, so no timer value holds the clamp on there either (tb1long_nc2: gate 284.1 mV at 6 us, healthy 304.1 mV).
  With the driver pulldown open (nc2open) the 5-6 us current is 49.91 mA.

- **Feed-forward capacitor (a builder addition to ESD.2)**: with it reduced to a nominal 24 fF the TB.3 rail peaks at 5.138 V (worst of 1), against 4.668 V with the 5.1 pF capacitor of the cell. ESD.2 names a resistor, a capacitor and an inverter; the record puts the second capacitor to #17 to ratify or reject.

## Model limitations (section 6.1, PVT.5, ESD.10)

- The `sg13_hv` models describe normal operation and forward conduction. They do not reproduce snapback, second breakdown or thermal failure, so nothing here is a failure current, an HBM or CDM pass level, or latch-up immunity under a JESD78 test (ESD.10, LU.4). The benches show that the clamp turns on, that the current takes the intended path, that the node voltages stay inside the ceilings for one pulse, and that the clamp lets go afterwards.
- The discharge NMOS carries 1.3 A in saturation at about 3 V for 110 ns. The model has no transient safe-operating area; ESD.5 and the pulse allowance of ESD.6 are provisional budgets.
- The models are skewed-mean corner sections; process and mismatch are never drawn together (`cornerMOShv.lib` header). The Monte Carlo here is local mismatch only.
- The ESD diodes have no corner and no mismatch model; the clamp has none, so no corner result speaks to diode spread (PVT.5). The bond pad has no model; the clamp cell has no pad.
- Breakdown voltages are process-control parameters; ESD.7 uses the published minimum as a design bound and nothing else.

## Tool and harness findings

- **Seeding (MC.5).** On ngspice-47 a `setseed` in `.spiceinit`, an `.options seed=` card and a control-block `setseed` without a re-parse all leave the instance-parameter `agauss` draws of the `_mismatch` sections unseeded (three runs of one seed gave three values). `setseed <seed>` followed by `reset` is the committed procedure. This record does not show that for the full plan: see the Monte Carlo section for the replays and plain controls it holds. `setseed` followed by `source` of the deck, the wording of MC.5, cannot load the PDK libraries on this build: a deck sourced from a control block resolves models before the subcircuit bodies that define them.
- **Voltage-source currents.** `save all` keeps node voltages only; a deck that reads `i(vsense)` must list `vsense#branch` in its `.save` card, and a source named like `V1` loses its branch vector altogether.
- **`cap_cmim` corners.** The pinned `cornerCAP.lib` scales both the area and the perimeter coefficient (`cap_carea` and `cap_cpara`, 0.9 / 1.1); PVT.4's rationale says the perimeter coefficient is fixed. `cap_cmim` reads `cap_carea` through `cmim_core` and nothing else, so the capacitor itself moves by the stated +/-10 %.

## Raw evidence

- `manifest.json`: the DUT and spec digests, git head, seed base and every deck's sha256. `results.json` holds its sha256 and header fields, not a second copy.
- `results.json`: every unit's point, status, measurements, per-check outcomes and the harness extractor values from its returned trace; the Monte Carlo digests.
- `klt/<group>.report.json.gz`: the `klt sim` envelopes (unit status, deck digests, worker environment, job ids).
- `klt/<group>.request.json[.gz]`: the deck-list requests as submitted.
- `decks/`: one deck per kind and the DUT file as run.
- `traces/`: the returned resampled trace of one representative unit per kind (columns: time, then each vector's real and imaginary part).

