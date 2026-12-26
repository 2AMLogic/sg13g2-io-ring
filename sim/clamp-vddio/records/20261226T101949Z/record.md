# 20261226T101949Z: io_clamp_vddio exploratory benches (issue #41)

**Status**: EXPLORATORY. Measured against the proposed rows of `spec/io-ring.md` under the operator ruling of 2026-12-24 on #17 (design and simulation may start on the proposed rows; nothing is accepted until #17 ratifies them). Pre-silicon simulation only: no cell is ESD-rated or qualified, no HBM level and no CDM target is claimed (ESD.10, section 6.1).

**Completeness**: every planned point, trace and control came back from the fleet: all 7443 planned units, that is TB.1 135, TB.3 9, TB.4 27 plus 27 stretch, ESD.9 3, Monte Carlo 3600 with its replays and plain controls 3618, and the TB.1 and TB.3 controls and variants 24. A unit passes when every check of its bench passes; a unit over a proposed limit is listed below with its value and a proposed correction.

**Evidence class**: batch-fleet grid. Every unit of this record ran in a fleet job: tb1, tb3 and esd9 in this record's own jobs, and tb4 and mc in the jobs of record `20261226T061128Z`, whose evaluated results are held here as committed there. The job ids are under Identification.

**Fleet submits** (`klt sim --backend batch --submit-only --wait-for-capacity 600`; one attempt per `run.sh submit`, each waiting up to 600 s for capacity), counted from `klt/<group>.submit.txt`: tb1: 3 submit attempt(s), 7 log line(s) reporting `batch_no_capacity`, 1 attempt(s) stopped by the builder before any launch (its `aborted:` line says why), report collected; tb3: 2 submit attempt(s), 8 log line(s) reporting `batch_no_capacity`, report collected; tb4: 1 submit attempt(s), 2 log line(s) reporting `batch_no_capacity`, report collected; the log is record `20261226T061128Z`'s, carried byte for byte, and so are its attempts; esd9: 1 submit attempt(s), 0 log line(s) reporting `batch_no_capacity`, report collected; mc: 3 submit attempt(s), 14 log line(s) reporting `batch_no_capacity`, report collected; the log is record `20261226T061128Z`'s, carried byte for byte, and so are its attempts.

| Bench | Units received | Every check met | Over a proposed limit |
|---|---|---|---|
| TB.1 esd_rail, unpowered clamp | 135 | 135 | 0 |
| TB.3 esd_rail_powered, recovery | 9 | 0 | 9 |
| TB.4 pwr_ramp, false trigger | 27 | 0 | 27 |
| ESD.9 standby | 3 | 3 | 0 |
| ESD.9 mismatch Monte Carlo | 7218 | 7218 | see the Monte Carlo section |

## Identification

- **Record id**: 20261226T101949Z
- **Specification revision**: `spec/io-ring.md` sha256 `dfd8bc98dd7c0f5303f23f57abc4a5fe379941a7d188724d0164835793398ca0` at `3d1821a3f17fcf96b650097fd8461df4b9d2e6c7` (PR #19 partial ratification merged; circuit topology, electrical limits, passive-corner coverage, MC.5, the section 8 fixtures and limits and the section 8.1 controls proposed).
- **DUT netlist**: `design/io_clamp_vddio.spice` sha256 `2d74972a9da25b0622a9f348f18c57fbb4b7977e7db3535cf0bdccc32c21d594`; every deck's sha256 is in `manifest.json`. Representative decks are under `decks/`.
- **Decks as run**: the fleet worker's per-unit deck digest equals `manifest.json` for 7443 unit(s); 0 carry no digest; 0 differ.
- **Simulator**: ngspice 47 with `num_threads=1`, run through `klt sim` 0.10.0 deck-list requests; the worker pool was 16 unit(s) wide.
- **PDK**: IHP-Open-PDK release 0.3.0 (commit 5cccb161f7492697cfa52eb14dc03beb00bdca9e, `sim/pdk.json`), variant `ihp-sg13g2`, model files cornerMOSlv.lib, cornerMOShv.lib, cornerRES.lib, cornerCAP.lib. The fleet worker observed ihp-sg13g2 at `/opt/pdk`, stamp `store:0.3.0` (`550613537fc488f3b372af74a4001879f012c8465b816f1b85c6d3446b2cfb49`), stamp comparison {"status": "match"}; the full block is in `results.json`.
- **OSDI**: `psp103.osdi`, `psp103_nqs.osdi`, `r3_cmc.osdi`, `mosvar.osdi` of the pinned release, loaded by `pre_osdi` in every deck (the four files of the PDK's own `.spiceinit`).
- **Fleet jobs**: `klt-sim-9c3b737ce0b2` (m6i.4xlarge, spot, done, 31 s, runner klt 0.10.0; tb1); `klt-sim-f844e03c691b` (m6i.4xlarge, spot, done, 55 s, runner klt 0.10.0; tb3); `klt-sim-2bc92a7f970a` (m6i.4xlarge, spot, done, 11 s, runner klt 0.10.0; esd9)
- **Job bound**, the `batch` block of each committed request: `tb1` `job_timeout_s` 3480; `tb3` `job_timeout_s` 3480; `tb4` `job_timeout_s` 3480; `esd9` none; `mc` `job_timeout_s` 3480. A group whose serial bound (the sum of its unit timeouts plus 120 s of startup) passes the fleet's whole-job ceiling states that wall bound instead, because its job runs its units concurrently and every bench solves in seconds; the fleet kills a job still running at the bound and reports its units `batch_job_timeout`. No deck is changed by it.
- **Seed base**: 20261224 (seed = SEED_BASE + draw index, MC.5); 1200 draws per resistor corner.
- **Sources**: tb1, tb3 and esd9 ran in this record's own jobs; tb4 and mc (7272 unit(s)) are the evaluated results of record `20261226T061128Z` ([record.md](../20261226T061128Z/record.md)), whose job(s) they ran in: `klt-sim-b69454244c83` (tb4); `klt-sim-be59cf05faab` (mc). Units it did not evaluate, so none of them reused: none.
- **Compatibility of record `20261226T061128Z`**: it planned this plan (the same DUT and spec digests, seed base and draw count; the same unit ids, kinds, points and deck digests in those groups; the same request as submitted); every unit taken was evaluated there from a deck the worker digested as this plan's, and cross-checked on its returned trace where its kind returns one; this code reproduces every check and value of every unit from its stored measurements; its simulator (ngspice 47, klt 0.10.0) and worker PDK (ihp-sg13g2, stamp `store:0.3.0`, comparison match) are equal to this record's own jobs'. Nothing of those groups was re-run or re-evaluated.

## Commands

```
export CLAMP_RECORD=$PWD/sim/clamp-vddio/records/<id>
sim/clamp-vddio/run.sh gen
sim/clamp-vddio/run.sh submit <group>   # tb1 tb3 tb4 esd9 mc
#   klt sim <gen>/<group>.request.json --backend batch --submit-only --wait-for-capacity 600 \
#       -o <out>/<group>      (one fleet job per group; a refused submit is run again)
sim/clamp-vddio/run.sh attach <group>
#   klt sim <gen>/<group>.request.json --backend batch --attach <job id of the submit log> \
#       -o <out>/<group> --report-out records/<id>/klt/<group>.report.json.gz
sim/clamp-vddio/run.sh collect          # parses, evaluates, renders record.md
#   with --reuse records/<source>=<group,...> for tb4, mc: the evaluated units of record `20261226T061128Z`, with the check that it planned this plan and ran on the same simulator and PDK;
#       its klt/<group>.submit.txt, .attach.txt and .report.json.gz and the trace of each representative deck of those groups are carried byte for byte
```

## TB.1 esd_rail, unpowered clamp

135 points (5 process x 3 temperatures x 3 resistor x 3 capacitor corners, PVT.4) and the paired NC.3 runs at the three named process-temperature points with res_typ / cap_typ.

135 of 135 evaluated healthy units meet every check (135 received).

| check | limit | worst | at | pass / total | failing points |
|---|---|---|---|---|---|
| path charge 0-110 ns (discharge NMOS channel) | >= 35.75 nC | 71.49 nC | `tb1_ss_125C_bcs_wcs` | 135 / 135 |  |
| ESD.5 rail peak 0-110 ns | <= 4 V | 3.393 V | `tb1_ss_125C_typ_bcs` | 135 / 135 |  |
| ESD.6 clamp \|VGS\| w | <= 4 V | 3.352 V | `tb1_ss_125C_wcs_wcs` | 135 / 135 |  |
| ESD.6 clamp \|VGS\| p | <= 3.3 V | 743.1 mV | `tb1_ss_m40C_bcs_bcs` | 135 / 135 |  |
| ESD.6 clamp \|VGD\| w | <= 4 V | 528.1 mV | `tb1_ss_125C_bcs_bcs` | 135 / 135 |  |
| ESD.6 clamp \|VGD\| p | <= 3.3 V | 528 mV | `tb1_fs_m40C_bcs_bcs` | 135 / 135 |  |
| ESD.7 clamp \|VDS\| | <= 5.3 V | 3.393 V | `tb1_ss_125C_typ_bcs` | 135 / 135 |  |
| ESD.6 pdrv \|VGS\| w | <= 4 V | 3.145 V | `tb1_ss_125C_wcs_wcs` | 135 / 135 |  |
| ESD.6 pdrv \|VGS\| p | <= 3.3 V | 321.6 mV | `tb1_sf_m40C_wcs_wcs` | 135 / 135 |  |
| ESD.6 pdrv \|VGD\| w | <= 4 V | 3.105 V | `tb1_ss_125C_wcs_wcs` | 135 / 135 |  |
| ESD.6 pdrv \|VGD\| p | <= 3.3 V | 570.5 mV | `tb1_ss_m40C_wcs_wcs` | 135 / 135 |  |
| ESD.7 pdrv \|VDS\| | <= 5.3 V | 528.1 mV | `tb1_ss_125C_bcs_bcs` | 135 / 135 |  |
| ESD.6 ndrv \|VGS\| w | <= 4 V | 338.6 mV | `tb1_sf_125C_bcs_bcs` | 135 / 135 |  |
| ESD.6 ndrv \|VGS\| p | <= 3.3 V | 259.6 mV | `tb1_ss_125C_bcs_bcs` | 135 / 135 |  |
| ESD.6 ndrv \|VGD\| w | <= 4 V | 3.105 V | `tb1_ss_125C_wcs_wcs` | 135 / 135 |  |
| ESD.6 ndrv \|VGD\| p | <= 3.3 V | 570.5 mV | `tb1_ss_m40C_wcs_wcs` | 135 / 135 |  |
| ESD.7 ndrv \|VDS\| | <= 5.3 V | 3.352 V | `tb1_ss_125C_wcs_wcs` | 135 / 135 |  |

## TB.3 esd_rail_powered, recovery

tt_25C_nn with each of the nine PVT.4 R/C pairs, each paired with its NC.2 run (timer resistor x 100); one run with the feed-forward capacitor reduced to a nominal 24 fF (tb3_nocff) per pair, and one NC.2 run with the driver pulldown open (nc2open).

0 of 9 evaluated healthy units meet every check (9 received).

| check | limit | worst | at | pass / total | failing points |
|---|---|---|---|---|---|
| recovery leakage, largest \|supply current\| 5-6 us | <= 100 nA | 16.54 nA | `tb3_tt_25C_wcs_wcs` | 9 / 9 |  |
| path charge 0-110 ns (discharge NMOS channel) | >= 35.75 nC | 63.28 nC | `tb3_tt_25C_bcs_bcs` | 9 / 9 |  |
| ESD.6 clamp \|VGS\| w | <= 4 V | 2.388 V | `tb3_tt_25C_wcs_wcs` | 9 / 9 |  |
| ESD.6 clamp \|VGS\| p | <= 3.3 V | 66.83 mV | `tb3_tt_25C_bcs_wcs` | 9 / 9 |  |
| ESD.6 clamp \|VGD\| w | <= 4 V | 3.78 V | `tb3_tt_25C_bcs_bcs` | 9 / 9 |  |
| ESD.6 clamp \|VGD\| p | <= 3.3 V | 3.459 V | `tb3_tt_25C_bcs_wcs` | 0 / 9 | `tb3_tt_25C_typ_typ`, `tb3_tt_25C_typ_bcs`, `tb3_tt_25C_typ_wcs`, `tb3_tt_25C_bcs_typ`, `tb3_tt_25C_bcs_bcs`, `tb3_tt_25C_bcs_wcs` ... |
| ESD.7 clamp \|VDS\| | <= 5.3 V | 4.694 V | `tb3_tt_25C_bcs_bcs` | 9 / 9 |  |
| ESD.6 pdrv \|VGS\| w | <= 4 V | 1.315 V | `tb3_tt_25C_wcs_bcs` | 9 / 9 |  |
| ESD.6 pdrv \|VGS\| p | <= 3.3 V | 124.2 mV | `tb3_tt_25C_bcs_bcs` | 9 / 9 |  |
| ESD.6 pdrv \|VGD\| w | <= 4 V | 3.465 V | `tb3_tt_25C_bcs_bcs` | 9 / 9 |  |
| ESD.6 pdrv \|VGD\| p | <= 3.3 V | 3.495 V | `tb3_tt_25C_bcs_bcs` | 0 / 9 | `tb3_tt_25C_typ_typ`, `tb3_tt_25C_typ_bcs`, `tb3_tt_25C_typ_wcs`, `tb3_tt_25C_bcs_typ`, `tb3_tt_25C_bcs_bcs`, `tb3_tt_25C_bcs_wcs` ... |
| ESD.7 pdrv \|VDS\| | <= 5.3 V | 3.78 V | `tb3_tt_25C_bcs_bcs` | 9 / 9 |  |
| ESD.6 ndrv \|VGS\| w | <= 4 V | 3.484 V | `tb3_tt_25C_bcs_bcs` | 9 / 9 |  |
| ESD.6 ndrv \|VGS\| p | <= 3.3 V | 3.431 V | `tb3_tt_25C_bcs_bcs` | 0 / 9 | `tb3_tt_25C_typ_typ`, `tb3_tt_25C_typ_bcs`, `tb3_tt_25C_typ_wcs`, `tb3_tt_25C_bcs_typ`, `tb3_tt_25C_bcs_bcs`, `tb3_tt_25C_bcs_wcs` ... |
| ESD.6 ndrv \|VGD\| w | <= 4 V | 3.465 V | `tb3_tt_25C_bcs_bcs` | 9 / 9 |  |
| ESD.6 ndrv \|VGD\| p | <= 3.3 V | 3.495 V | `tb3_tt_25C_bcs_bcs` | 0 / 9 | `tb3_tt_25C_typ_typ`, `tb3_tt_25C_typ_bcs`, `tb3_tt_25C_typ_wcs`, `tb3_tt_25C_bcs_typ`, `tb3_tt_25C_bcs_bcs`, `tb3_tt_25C_bcs_wcs` ... |
| ESD.7 ndrv \|VDS\| | <= 5.3 V | 2.388 V | `tb3_tt_25C_wcs_wcs` | 9 / 9 |  |

## TB.4 pwr_ramp, false trigger

tt at 25 C, ff at -40 C and ss at 125 C, each with the nine PVT.4 R/C pairs: the 100 us ramp (tb4) and, reported separately, the 10 us stretch ramp (tb4_stretch).

0 of 27 evaluated healthy units meet every check (27 received).

| check | limit | worst | at | pass / total | failing points |
|---|---|---|---|---|---|
| \|discharge-channel current\| 0-100 us | <= 100 uA | 3.854 uA | `tb4_ss_125C_wcs_wcs_100u` | 27 / 27 |  |
| late \|supply current\| 120-130 us | <= 100 nA | 17.75 nA | `tb4_ss_125C_wcs_wcs_100u` | 27 / 27 |  |
| ESD.6 clamp \|VGS\| r | <= 3.3 V | 389.6 mV | `tb4_ff_m40C_wcs_wcs_100u` | 27 / 27 |  |
| ESD.6 clamp \|VGS\| h | <= 3.3 V | 131 uV | `tb4_ss_125C_wcs_wcs_100u` | 27 / 27 |  |
| ESD.6 clamp \|VGD\| r | <= 3.3 V | 3.63 V | `tb4_ff_m40C_typ_bcs_100u` | 0 / 27 | `tb4_tt_25C_typ_typ_100u`, `tb4_tt_25C_typ_bcs_100u`, `tb4_tt_25C_typ_wcs_100u`, `tb4_tt_25C_bcs_typ_100u`, `tb4_tt_25C_bcs_bcs_100u`, `tb4_tt_25C_bcs_wcs_100u` ... |
| ESD.6 clamp \|VGD\| h | <= 3.3 V | 3.63 V | `tb4_tt_25C_typ_typ_100u` | 0 / 27 | `tb4_tt_25C_typ_typ_100u`, `tb4_tt_25C_typ_bcs_100u`, `tb4_tt_25C_typ_wcs_100u`, `tb4_tt_25C_bcs_typ_100u`, `tb4_tt_25C_bcs_bcs_100u`, `tb4_tt_25C_bcs_wcs_100u` ... |
| ESD.7 clamp \|VDS\| | <= 5.3 V | 3.63 V | `tb4_tt_25C_typ_typ_100u` | 27 / 27 |  |
| ESD.6 pdrv \|VGS\| r | <= 3.3 V | 46.98 mV | `tb4_ss_125C_wcs_wcs_100u` | 27 / 27 |  |
| ESD.6 pdrv \|VGS\| h | <= 3.3 V | 46.17 mV | `tb4_ss_125C_wcs_wcs_100u` | 27 / 27 |  |
| ESD.6 pdrv \|VGD\| r | <= 3.3 V | 3.6 V | `tb4_ff_m40C_bcs_bcs_100u` | 0 / 27 | `tb4_tt_25C_typ_typ_100u`, `tb4_tt_25C_typ_bcs_100u`, `tb4_tt_25C_typ_wcs_100u`, `tb4_tt_25C_bcs_typ_100u`, `tb4_tt_25C_bcs_bcs_100u`, `tb4_tt_25C_bcs_wcs_100u` ... |
| ESD.6 pdrv \|VGD\| h | <= 3.3 V | 3.63 V | `tb4_tt_25C_typ_typ_100u` | 0 / 27 | `tb4_tt_25C_typ_typ_100u`, `tb4_tt_25C_typ_bcs_100u`, `tb4_tt_25C_typ_wcs_100u`, `tb4_tt_25C_bcs_typ_100u`, `tb4_tt_25C_bcs_bcs_100u`, `tb4_tt_25C_bcs_wcs_100u` ... |
| ESD.7 pdrv \|VDS\| | <= 5.3 V | 3.63 V | `tb4_tt_25C_typ_typ_100u` | 27 / 27 |  |
| ESD.6 ndrv \|VGS\| r | <= 3.3 V | 3.6 V | `tb4_ff_m40C_bcs_bcs_100u` | 0 / 27 | `tb4_tt_25C_typ_typ_100u`, `tb4_tt_25C_typ_bcs_100u`, `tb4_tt_25C_typ_wcs_100u`, `tb4_tt_25C_bcs_typ_100u`, `tb4_tt_25C_bcs_bcs_100u`, `tb4_tt_25C_bcs_wcs_100u` ... |
| ESD.6 ndrv \|VGS\| h | <= 3.3 V | 3.63 V | `tb4_tt_25C_typ_typ_100u` | 0 / 27 | `tb4_tt_25C_typ_typ_100u`, `tb4_tt_25C_typ_bcs_100u`, `tb4_tt_25C_typ_wcs_100u`, `tb4_tt_25C_bcs_typ_100u`, `tb4_tt_25C_bcs_bcs_100u`, `tb4_tt_25C_bcs_wcs_100u` ... |
| ESD.6 ndrv \|VGD\| r | <= 3.3 V | 3.6 V | `tb4_ff_m40C_bcs_bcs_100u` | 0 / 27 | `tb4_tt_25C_typ_typ_100u`, `tb4_tt_25C_typ_bcs_100u`, `tb4_tt_25C_typ_wcs_100u`, `tb4_tt_25C_bcs_typ_100u`, `tb4_tt_25C_bcs_bcs_100u`, `tb4_tt_25C_bcs_wcs_100u` ... |
| ESD.6 ndrv \|VGD\| h | <= 3.3 V | 3.63 V | `tb4_tt_25C_typ_typ_100u` | 0 / 27 | `tb4_tt_25C_typ_typ_100u`, `tb4_tt_25C_typ_bcs_100u`, `tb4_tt_25C_typ_wcs_100u`, `tb4_tt_25C_bcs_typ_100u`, `tb4_tt_25C_bcs_bcs_100u`, `tb4_tt_25C_bcs_wcs_100u` ... |
| ESD.7 ndrv \|VDS\| | <= 5.3 V | 389.6 mV | `tb4_ff_m40C_wcs_wcs_100u` | 27 / 27 |  |

### TB.4 stretch: the 10 us ramp, reported separately

The same 27 of 27 points with the ramp compressed to 10 us. No limit of its own is proposed for it; the 100 us limits are shown for scale.

The 0-100 us window includes the 10 us rise and 90 us at 3.63 V. The peak discharge-channel current exceeds 100 uA at 26 of 27 points. The highest peak is 30.99 mA at `tb4_ss_125C_wcs_wcs_10u`. The window maximum does not locate the crossing within the rise or the hold.

| check | limit | worst | at | pass / total | failing points |
|---|---|---|---|---|---|
| \|discharge-channel current\| 0-100 us | <= 100 uA | 30.99 mA | `tb4_ss_125C_wcs_wcs_10u` | 1 / 27 | `tb4_tt_25C_typ_typ_10u`, `tb4_tt_25C_typ_bcs_10u`, `tb4_tt_25C_typ_wcs_10u`, `tb4_tt_25C_bcs_typ_10u`, `tb4_tt_25C_bcs_bcs_10u`, `tb4_tt_25C_bcs_wcs_10u` ... |
| late \|supply current\| 120-130 us | <= 100 nA | 17.75 nA | `tb4_ss_125C_wcs_wcs_10u` | 27 / 27 |  |

## ESD.9 standby

tt_25C_nn at res_typ, res_bcs and res_wcs with cap_typ, plain sections, after 100 us.

3 of 3 evaluated healthy units meet every check (3 received).

| check | limit | worst | at | pass / total | failing points |
|---|---|---|---|---|---|
| ESD.9 standby current after 100 us | <= 100 nA | 115.3 pA | `esd9_tt_25C_bcs` | 3 / 3 |  |
| ESD.6 clamp \|VGS\| standby | <= 3.3 V | 29.99 nV | `esd9_tt_25C_typ` | 3 / 3 |  |
| ESD.6 clamp \|VGD\| standby | <= 3.3 V | 3.3 V | `esd9_tt_25C_typ` | 3 / 3 |  |
| ESD.7 clamp \|VDS\| standby | <= 5.3 V | 3.3 V | `esd9_tt_25C_typ` | 3 / 3 |  |
| ESD.6 pdrv \|VGS\| standby | <= 3.3 V | 236.4 pV | `esd9_tt_25C_wcs` | 3 / 3 |  |
| ESD.6 pdrv \|VGD\| standby | <= 3.3 V | 3.3 V | `esd9_tt_25C_typ` | 3 / 3 |  |
| ESD.7 pdrv \|VDS\| standby | <= 5.3 V | 3.3 V | `esd9_tt_25C_typ` | 3 / 3 |  |
| ESD.6 ndrv \|VGS\| standby | <= 3.3 V | 3.3 V | `esd9_tt_25C_typ` | 3 / 3 |  |
| ESD.6 ndrv \|VGD\| standby | <= 3.3 V | 3.3 V | `esd9_tt_25C_typ` | 3 / 3 |  |
| ESD.7 ndrv \|VDS\| standby | <= 5.3 V | 29.99 nV | `esd9_tt_25C_typ` | 3 / 3 |  |

## ESD.9 mismatch Monte Carlo (MC.1-MC.7) and NC.5

Sections per MC.2: `mos_tt_mismatch` of both MOS libraries and `res_<corner>_mismatch`; `cap_typ` stays plain. Witness biases: each MOS copy at VDS = VGS = 3.30 V (PMOS VSD = VSG = 3.30 V), body at its rail; the trigger `rppd` with 1.0 V across it. Each unit solves the whole-clamp standby transient to 100 us and, separately, the witnesses at a fixed operating point, both after `setseed <seed>` and `reset` (the re-parse that pins the draws on ngspice-47).

| corner | mode | draws | all within 100 nA | standby current mean / sigma / max | witnesses min != max | replays identical |
|---|---|---|---|---|---|---|
| res_typ | mm | 1200 | 1200 | 115.3 pA / 646.7 fA / 118 pA | True | True |
| res_typ | plain | 1200 | 1200 | 115.3 pA / 0 / 115.3 pA | False | True |
| res_bcs | mm | 1200 | 1200 | 115.3 pA / 646.7 fA / 118 pA | True | True |
| res_bcs | plain | 1200 | 1200 | 115.3 pA / 0 / 115.3 pA | False | True |
| res_wcs | mm | 1200 | 1200 | 115.3 pA / 646.7 fA / 118 pA | True | True |
| res_wcs | plain | 1200 | 1200 | 115.3 pA / 0 / 115.3 pA | False | True |

| corner | NC.5 plain, every seed identical | mm witnesses all vary | mm replays identical | plain replays identical | distinct replayed seeds for every witness | point |
|---|---|---|---|---|---|---|
| res_typ | True | True | True | True | True | met |
| res_bcs | True | True | True | True | True | met |
| res_wcs | True | True | True | True | True | met |

Witness digests (mean / sigma / min / max over evaluated mismatch draws):

- res_typ w_ndrv: 2.277 mA / 10.25 uA / 2.245 mA / 2.311 mA
- res_typ w_clamp: 1.845 A / 5.949 mA / 1.826 A / 1.869 A
- res_typ w_pdrv: 71.11 mA / 449 uA / 69.45 mA / 72.5 mA
- res_typ w_rppd: 9.901 uA / 9.026 nA / 9.872 uA / 9.932 uA
- res_bcs w_ndrv: 2.277 mA / 10.25 uA / 2.245 mA / 2.311 mA
- res_bcs w_clamp: 1.845 A / 5.949 mA / 1.826 A / 1.869 A
- res_bcs w_pdrv: 71.11 mA / 449 uA / 69.45 mA / 72.5 mA
- res_bcs w_rppd: 11 uA / 10.03 nA / 10.97 uA / 11.03 uA
- res_wcs w_ndrv: 2.277 mA / 10.25 uA / 2.245 mA / 2.311 mA
- res_wcs w_clamp: 1.845 A / 5.949 mA / 1.826 A / 1.869 A
- res_wcs w_pdrv: 71.11 mA / 449 uA / 69.45 mA / 72.5 mA
- res_wcs w_rppd: 9.001 uA / 8.206 nA / 8.975 uA / 9.03 uA

MC.7 requires two planned seeds with distinct, reproduced values for each witness. The table gives their draw numbers relative to `SEED_BASE`.

| corner | mismatch replay draws returned | w_ndrv | w_clamp | w_pdrv | w_rppd |
|---|---|---|---|---|---|
| res_typ | 7, 603, 1199 | 7, 603 | 7, 603 | 7, 603 | 7, 603 |
| res_bcs | 7, 603, 1199 | 7, 603 | 7, 603 | 7, 603 | 7, 603 |
| res_wcs | 7, 603, 1199 | 7, 603 | 7, 603 | 7, 603 | 7, 603 |

Per-draw values, witnesses and the replays are in `results.json`.

## Negative controls (section 8.1)

A control counts only on the check section 8.1 names for it. A fault that trips another check, or none, has escaped the check it was seeded for; that is recorded as such.

| control | seeded fault | the check it must fail | faulted | healthy pair | outcome |
|---|---|---|---|---|---|
| nc3 `nc3_tt_25C_typ_typ` | clamp width / 10 | NC.3 ESD.5 rail peak 0-110 ns | 10.58 V against 4 V | 2.777 V, met | fault detected |
| nc3 `nc3_ff_m40C_typ_typ` | clamp width / 10 | NC.3 ESD.5 rail peak 0-110 ns | 9.805 V against 4 V | 2.379 V, met | fault detected |
| nc3 `nc3_ss_125C_typ_typ` | clamp width / 10 | NC.3 ESD.5 rail peak 0-110 ns | 11.34 V against 4 V | 3.393 V, met | fault detected |
| nc2_unpowered `tb1long_nc2_tt_25C_typ_typ` | timer resistor x 100, unpowered, to 10 us (information) | none: the gate at 6 us | 284.1 mV | 304.1 mV in the healthy run | the gate at 6 us is not above twice the healthy run's: the timer does not set the hold time |
| nc2 `nc2_tt_25C_typ_typ` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | 37.28 pA against 100 nA | 10.01 nA, met, but the healthy run is over another proposed limit | fault NOT detected (the healthy pair exceeds a proposed limit, so it is not accepted as evidence) |
| nc2open `nc2open_tt_25C_typ_typ` | driver pulldown open | NC.2 (pulldown open) recovery leakage, largest \|supply current\| 5-6 us | 49.91 mA against 100 nA | 10.01 nA, met, but the healthy run is over another proposed limit | fault detected (the healthy pair exceeds a proposed limit, so it is not accepted as evidence) |
| nc2 `nc2_tt_25C_typ_bcs` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | 31.32 pA against 100 nA | 6.782 nA, met, but the healthy run is over another proposed limit | fault NOT detected (the healthy pair exceeds a proposed limit, so it is not accepted as evidence) |
| nc2 `nc2_tt_25C_typ_wcs` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | 42.44 pA against 100 nA | 13.68 nA, met, but the healthy run is over another proposed limit | fault NOT detected (the healthy pair exceeds a proposed limit, so it is not accepted as evidence) |
| nc2 `nc2_tt_25C_bcs_typ` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | 19.35 pA against 100 nA | 7.414 nA, met, but the healthy run is over another proposed limit | fault NOT detected (the healthy pair exceeds a proposed limit, so it is not accepted as evidence) |
| nc2 `nc2_tt_25C_bcs_bcs` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | 12.08 pA against 100 nA | 4.745 nA, met, but the healthy run is over another proposed limit | fault NOT detected (the healthy pair exceeds a proposed limit, so it is not accepted as evidence) |
| nc2 `nc2_tt_25C_bcs_wcs` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | 25.62 pA against 100 nA | 10.6 nA, met, but the healthy run is over another proposed limit | fault NOT detected (the healthy pair exceeds a proposed limit, so it is not accepted as evidence) |
| nc2 `nc2_tt_25C_wcs_typ` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | 50.62 pA against 100 nA | 12.56 nA, met, but the healthy run is over another proposed limit | fault NOT detected (the healthy pair exceeds a proposed limit, so it is not accepted as evidence) |
| nc2 `nc2_tt_25C_wcs_bcs` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | 45.67 pA against 100 nA | 8.904 nA, met, but the healthy run is over another proposed limit | fault NOT detected (the healthy pair exceeds a proposed limit, so it is not accepted as evidence) |
| nc2 `nc2_tt_25C_wcs_wcs` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | 54.91 pA against 100 nA | 16.54 nA, met, but the healthy run is over another proposed limit | fault NOT detected (the healthy pair exceeds a proposed limit, so it is not accepted as evidence) |
| NC.5 | matching plain sections, res_typ | plain invariance, distinct mismatch witnesses and matched replays (MC.7) | 1200 evaluated plain draws | 1200 evaluated mismatch draws | met |
| NC.5 | matching plain sections, res_bcs | plain invariance, distinct mismatch witnesses and matched replays (MC.7) | 1200 evaluated plain draws | 1200 evaluated mismatch draws | met |
| NC.5 | matching plain sections, res_wcs | plain invariance, distinct mismatch witnesses and matched replays (MC.7) | 1200 evaluated plain draws | 1200 evaluated mismatch draws | met |

## Every value over a proposed limit

All kinds are listed, seeded faults (`nc*`) and the reduced-capacitor variant included. `tb4_stretch` has no limit of its own; its rows are against the 100 us limits, for scale.

| unit | kind | process | temp C | res | cap | check | value | limit |
|---|---|---|---|---|---|---|---|---|
| `nc3_tt_25C_typ_typ` | nc3 | tt | 25 | typ | typ | NC.3 ESD.5 rail peak 0-110 ns | 10.58 V | <= 4 V |
| `nc3_tt_25C_typ_typ` | nc3 | tt | 25 | typ | typ | ESD.6 clamp \|VGS\| w | 10.56 V | <= 4 V |
| `nc3_tt_25C_typ_typ` | nc3 | tt | 25 | typ | typ | ESD.7 clamp \|VDS\| | 10.58 V | <= 5.3 V |
| `nc3_tt_25C_typ_typ` | nc3 | tt | 25 | typ | typ | ESD.6 pdrv \|VGS\| w | 9.632 V | <= 4 V |
| `nc3_tt_25C_typ_typ` | nc3 | tt | 25 | typ | typ | ESD.6 pdrv \|VGD\| w | 9.618 V | <= 4 V |
| `nc3_tt_25C_typ_typ` | nc3 | tt | 25 | typ | typ | ESD.6 ndrv \|VGD\| w | 9.618 V | <= 4 V |
| `nc3_tt_25C_typ_typ` | nc3 | tt | 25 | typ | typ | ESD.7 ndrv \|VDS\| | 10.56 V | <= 5.3 V |
| `nc3_ff_m40C_typ_typ` | nc3 | ff | -40 | typ | typ | NC.3 ESD.5 rail peak 0-110 ns | 9.805 V | <= 4 V |
| `nc3_ff_m40C_typ_typ` | nc3 | ff | -40 | typ | typ | ESD.6 clamp \|VGS\| w | 9.793 V | <= 4 V |
| `nc3_ff_m40C_typ_typ` | nc3 | ff | -40 | typ | typ | ESD.7 clamp \|VDS\| | 9.805 V | <= 5.3 V |
| `nc3_ff_m40C_typ_typ` | nc3 | ff | -40 | typ | typ | ESD.6 pdrv \|VGS\| w | 8.905 V | <= 4 V |
| `nc3_ff_m40C_typ_typ` | nc3 | ff | -40 | typ | typ | ESD.6 pdrv \|VGD\| w | 8.892 V | <= 4 V |
| `nc3_ff_m40C_typ_typ` | nc3 | ff | -40 | typ | typ | ESD.6 ndrv \|VGD\| w | 8.892 V | <= 4 V |
| `nc3_ff_m40C_typ_typ` | nc3 | ff | -40 | typ | typ | ESD.7 ndrv \|VDS\| | 9.793 V | <= 5.3 V |
| `nc3_ss_125C_typ_typ` | nc3 | ss | 125 | typ | typ | NC.3 ESD.5 rail peak 0-110 ns | 11.34 V | <= 4 V |
| `nc3_ss_125C_typ_typ` | nc3 | ss | 125 | typ | typ | ESD.6 clamp \|VGS\| w | 11.31 V | <= 4 V |
| `nc3_ss_125C_typ_typ` | nc3 | ss | 125 | typ | typ | ESD.7 clamp \|VDS\| | 11.34 V | <= 5.3 V |
| `nc3_ss_125C_typ_typ` | nc3 | ss | 125 | typ | typ | ESD.6 pdrv \|VGS\| w | 10.35 V | <= 4 V |
| `nc3_ss_125C_typ_typ` | nc3 | ss | 125 | typ | typ | ESD.6 pdrv \|VGD\| w | 10.33 V | <= 4 V |
| `nc3_ss_125C_typ_typ` | nc3 | ss | 125 | typ | typ | ESD.6 ndrv \|VGD\| w | 10.33 V | <= 4 V |
| `nc3_ss_125C_typ_typ` | nc3 | ss | 125 | typ | typ | ESD.7 ndrv \|VDS\| | 11.31 V | <= 5.3 V |
| `tb3_tt_25C_typ_typ` | tb3 | tt | 25 | typ | typ | ESD.6 clamp \|VGD\| p | 3.45 V | <= 3.3 V |
| `tb3_tt_25C_typ_typ` | tb3 | tt | 25 | typ | typ | ESD.6 pdrv \|VGD\| p | 3.463 V | <= 3.3 V |
| `tb3_tt_25C_typ_typ` | tb3 | tt | 25 | typ | typ | ESD.6 ndrv \|VGS\| p | 3.407 V | <= 3.3 V |
| `tb3_tt_25C_typ_typ` | tb3 | tt | 25 | typ | typ | ESD.6 ndrv \|VGD\| p | 3.463 V | <= 3.3 V |
| `nc2_tt_25C_typ_typ` | nc2 | tt | 25 | typ | typ | ESD.6 clamp \|VGD\| p | 3.395 V | <= 3.3 V |
| `nc2_tt_25C_typ_typ` | nc2 | tt | 25 | typ | typ | ESD.6 pdrv \|VGD\| p | 3.301 V | <= 3.3 V |
| `nc2_tt_25C_typ_typ` | nc2 | tt | 25 | typ | typ | ESD.6 ndrv \|VGS\| p | 3.306 V | <= 3.3 V |
| `nc2_tt_25C_typ_typ` | nc2 | tt | 25 | typ | typ | ESD.6 ndrv \|VGD\| p | 3.301 V | <= 3.3 V |
| `nc2open_tt_25C_typ_typ` | nc2open | tt | 25 | typ | typ | NC.2 (pulldown open) recovery leakage, largest \|supply current\| 5-6 us | 49.91 mA | <= 100 nA |
| `tb3_nocff_tt_25C_typ_typ` | tb3_nocff | tt | 25 | typ | typ | ESD.6 clamp \|VGD\| w | 4.252 V | <= 4 V |
| `tb3_nocff_tt_25C_typ_typ` | tb3_nocff | tt | 25 | typ | typ | ESD.6 clamp \|VGD\| p | 3.3 V | <= 3.3 V |
| `tb3_nocff_tt_25C_typ_typ` | tb3_nocff | tt | 25 | typ | typ | ESD.6 pdrv \|VGD\| p | 3.401 V | <= 3.3 V |
| `tb3_nocff_tt_25C_typ_typ` | tb3_nocff | tt | 25 | typ | typ | ESD.6 ndrv \|VGS\| p | 3.406 V | <= 3.3 V |
| `tb3_nocff_tt_25C_typ_typ` | tb3_nocff | tt | 25 | typ | typ | ESD.6 ndrv \|VGD\| p | 3.401 V | <= 3.3 V |
| `tb3_tt_25C_typ_bcs` | tb3 | tt | 25 | typ | bcs | ESD.6 clamp \|VGD\| p | 3.449 V | <= 3.3 V |
| `tb3_tt_25C_typ_bcs` | tb3 | tt | 25 | typ | bcs | ESD.6 pdrv \|VGD\| p | 3.474 V | <= 3.3 V |
| `tb3_tt_25C_typ_bcs` | tb3 | tt | 25 | typ | bcs | ESD.6 ndrv \|VGS\| p | 3.418 V | <= 3.3 V |
| `tb3_tt_25C_typ_bcs` | tb3 | tt | 25 | typ | bcs | ESD.6 ndrv \|VGD\| p | 3.474 V | <= 3.3 V |
| `nc2_tt_25C_typ_bcs` | nc2 | tt | 25 | typ | bcs | ESD.6 clamp \|VGD\| p | 3.39 V | <= 3.3 V |
| `nc2_tt_25C_typ_bcs` | nc2 | tt | 25 | typ | bcs | ESD.6 pdrv \|VGD\| p | 3.301 V | <= 3.3 V |
| `nc2_tt_25C_typ_bcs` | nc2 | tt | 25 | typ | bcs | ESD.6 ndrv \|VGS\| p | 3.307 V | <= 3.3 V |
| `nc2_tt_25C_typ_bcs` | nc2 | tt | 25 | typ | bcs | ESD.6 ndrv \|VGD\| p | 3.301 V | <= 3.3 V |
| `tb3_nocff_tt_25C_typ_bcs` | tb3_nocff | tt | 25 | typ | bcs | ESD.6 clamp \|VGD\| w | 4.259 V | <= 4 V |
| `tb3_nocff_tt_25C_typ_bcs` | tb3_nocff | tt | 25 | typ | bcs | ESD.6 clamp \|VGD\| p | 3.3 V | <= 3.3 V |
| `tb3_nocff_tt_25C_typ_bcs` | tb3_nocff | tt | 25 | typ | bcs | ESD.6 pdrv \|VGD\| p | 3.412 V | <= 3.3 V |
| `tb3_nocff_tt_25C_typ_bcs` | tb3_nocff | tt | 25 | typ | bcs | ESD.6 ndrv \|VGS\| p | 3.418 V | <= 3.3 V |
| `tb3_nocff_tt_25C_typ_bcs` | tb3_nocff | tt | 25 | typ | bcs | ESD.6 ndrv \|VGD\| p | 3.412 V | <= 3.3 V |
| `tb3_tt_25C_typ_wcs` | tb3 | tt | 25 | typ | wcs | ESD.6 clamp \|VGD\| p | 3.451 V | <= 3.3 V |
| `tb3_tt_25C_typ_wcs` | tb3 | tt | 25 | typ | wcs | ESD.6 pdrv \|VGD\| p | 3.455 V | <= 3.3 V |
| `tb3_tt_25C_typ_wcs` | tb3 | tt | 25 | typ | wcs | ESD.6 ndrv \|VGS\| p | 3.397 V | <= 3.3 V |
| `tb3_tt_25C_typ_wcs` | tb3 | tt | 25 | typ | wcs | ESD.6 ndrv \|VGD\| p | 3.455 V | <= 3.3 V |
| `nc2_tt_25C_typ_wcs` | nc2 | tt | 25 | typ | wcs | ESD.6 clamp \|VGD\| p | 3.4 V | <= 3.3 V |
| `nc2_tt_25C_typ_wcs` | nc2 | tt | 25 | typ | wcs | ESD.6 pdrv \|VGD\| p | 3.302 V | <= 3.3 V |
| `nc2_tt_25C_typ_wcs` | nc2 | tt | 25 | typ | wcs | ESD.6 ndrv \|VGS\| p | 3.306 V | <= 3.3 V |
| `nc2_tt_25C_typ_wcs` | nc2 | tt | 25 | typ | wcs | ESD.6 ndrv \|VGD\| p | 3.302 V | <= 3.3 V |
| `tb3_nocff_tt_25C_typ_wcs` | tb3_nocff | tt | 25 | typ | wcs | ESD.6 clamp \|VGD\| w | 4.246 V | <= 4 V |
| `tb3_nocff_tt_25C_typ_wcs` | tb3_nocff | tt | 25 | typ | wcs | ESD.6 clamp \|VGD\| p | 3.3 V | <= 3.3 V |
| `tb3_nocff_tt_25C_typ_wcs` | tb3_nocff | tt | 25 | typ | wcs | ESD.6 pdrv \|VGD\| p | 3.393 V | <= 3.3 V |
| `tb3_nocff_tt_25C_typ_wcs` | tb3_nocff | tt | 25 | typ | wcs | ESD.6 ndrv \|VGS\| p | 3.397 V | <= 3.3 V |
| `tb3_nocff_tt_25C_typ_wcs` | tb3_nocff | tt | 25 | typ | wcs | ESD.6 ndrv \|VGD\| p | 3.393 V | <= 3.3 V |
| `tb3_tt_25C_bcs_typ` | tb3 | tt | 25 | bcs | typ | ESD.6 clamp \|VGD\| p | 3.458 V | <= 3.3 V |
| `tb3_tt_25C_bcs_typ` | tb3 | tt | 25 | bcs | typ | ESD.6 pdrv \|VGD\| p | 3.482 V | <= 3.3 V |
| `tb3_tt_25C_bcs_typ` | tb3 | tt | 25 | bcs | typ | ESD.6 ndrv \|VGS\| p | 3.418 V | <= 3.3 V |
| `tb3_tt_25C_bcs_typ` | tb3 | tt | 25 | bcs | typ | ESD.6 ndrv \|VGD\| p | 3.482 V | <= 3.3 V |
| `nc2_tt_25C_bcs_typ` | nc2 | tt | 25 | bcs | typ | ESD.6 clamp \|VGD\| p | 3.395 V | <= 3.3 V |
| `nc2_tt_25C_bcs_typ` | nc2 | tt | 25 | bcs | typ | ESD.6 pdrv \|VGD\| p | 3.301 V | <= 3.3 V |
| `nc2_tt_25C_bcs_typ` | nc2 | tt | 25 | bcs | typ | ESD.6 ndrv \|VGS\| p | 3.306 V | <= 3.3 V |
| `nc2_tt_25C_bcs_typ` | nc2 | tt | 25 | bcs | typ | ESD.6 ndrv \|VGD\| p | 3.301 V | <= 3.3 V |
| `tb3_nocff_tt_25C_bcs_typ` | tb3_nocff | tt | 25 | bcs | typ | ESD.6 clamp \|VGD\| w | 4.252 V | <= 4 V |
| `tb3_nocff_tt_25C_bcs_typ` | tb3_nocff | tt | 25 | bcs | typ | ESD.6 clamp \|VGD\| p | 3.3 V | <= 3.3 V |
| `tb3_nocff_tt_25C_bcs_typ` | tb3_nocff | tt | 25 | bcs | typ | ESD.6 pdrv \|VGD\| p | 3.412 V | <= 3.3 V |
| `tb3_nocff_tt_25C_bcs_typ` | tb3_nocff | tt | 25 | bcs | typ | ESD.6 ndrv \|VGS\| p | 3.418 V | <= 3.3 V |
| `tb3_nocff_tt_25C_bcs_typ` | tb3_nocff | tt | 25 | bcs | typ | ESD.6 ndrv \|VGD\| p | 3.412 V | <= 3.3 V |
| `tb3_tt_25C_bcs_bcs` | tb3 | tt | 25 | bcs | bcs | ESD.6 clamp \|VGD\| p | 3.458 V | <= 3.3 V |
| `tb3_tt_25C_bcs_bcs` | tb3 | tt | 25 | bcs | bcs | ESD.6 pdrv \|VGD\| p | 3.495 V | <= 3.3 V |
| `tb3_tt_25C_bcs_bcs` | tb3 | tt | 25 | bcs | bcs | ESD.6 ndrv \|VGS\| p | 3.431 V | <= 3.3 V |
| `tb3_tt_25C_bcs_bcs` | tb3 | tt | 25 | bcs | bcs | ESD.6 ndrv \|VGD\| p | 3.495 V | <= 3.3 V |
| `nc2_tt_25C_bcs_bcs` | nc2 | tt | 25 | bcs | bcs | ESD.6 clamp \|VGD\| p | 3.39 V | <= 3.3 V |
| `nc2_tt_25C_bcs_bcs` | nc2 | tt | 25 | bcs | bcs | ESD.6 pdrv \|VGD\| p | 3.301 V | <= 3.3 V |
| `nc2_tt_25C_bcs_bcs` | nc2 | tt | 25 | bcs | bcs | ESD.6 ndrv \|VGS\| p | 3.307 V | <= 3.3 V |
| `nc2_tt_25C_bcs_bcs` | nc2 | tt | 25 | bcs | bcs | ESD.6 ndrv \|VGD\| p | 3.301 V | <= 3.3 V |
| `tb3_nocff_tt_25C_bcs_bcs` | tb3_nocff | tt | 25 | bcs | bcs | ESD.6 clamp \|VGD\| w | 4.259 V | <= 4 V |
| `tb3_nocff_tt_25C_bcs_bcs` | tb3_nocff | tt | 25 | bcs | bcs | ESD.6 clamp \|VGD\| p | 3.3 V | <= 3.3 V |
| `tb3_nocff_tt_25C_bcs_bcs` | tb3_nocff | tt | 25 | bcs | bcs | ESD.6 pdrv \|VGD\| p | 3.424 V | <= 3.3 V |
| `tb3_nocff_tt_25C_bcs_bcs` | tb3_nocff | tt | 25 | bcs | bcs | ESD.6 ndrv \|VGS\| p | 3.43 V | <= 3.3 V |
| `tb3_nocff_tt_25C_bcs_bcs` | tb3_nocff | tt | 25 | bcs | bcs | ESD.6 ndrv \|VGD\| p | 3.424 V | <= 3.3 V |
| `tb3_tt_25C_bcs_wcs` | tb3 | tt | 25 | bcs | wcs | ESD.6 clamp \|VGD\| p | 3.459 V | <= 3.3 V |
| `tb3_tt_25C_bcs_wcs` | tb3 | tt | 25 | bcs | wcs | ESD.6 pdrv \|VGD\| p | 3.473 V | <= 3.3 V |
| `tb3_tt_25C_bcs_wcs` | tb3 | tt | 25 | bcs | wcs | ESD.6 ndrv \|VGS\| p | 3.408 V | <= 3.3 V |
| `tb3_tt_25C_bcs_wcs` | tb3 | tt | 25 | bcs | wcs | ESD.6 ndrv \|VGD\| p | 3.473 V | <= 3.3 V |
| `nc2_tt_25C_bcs_wcs` | nc2 | tt | 25 | bcs | wcs | ESD.6 clamp \|VGD\| p | 3.4 V | <= 3.3 V |
| `nc2_tt_25C_bcs_wcs` | nc2 | tt | 25 | bcs | wcs | ESD.6 pdrv \|VGD\| p | 3.302 V | <= 3.3 V |
| `nc2_tt_25C_bcs_wcs` | nc2 | tt | 25 | bcs | wcs | ESD.6 ndrv \|VGS\| p | 3.306 V | <= 3.3 V |
| `nc2_tt_25C_bcs_wcs` | nc2 | tt | 25 | bcs | wcs | ESD.6 ndrv \|VGD\| p | 3.302 V | <= 3.3 V |
| `tb3_nocff_tt_25C_bcs_wcs` | tb3_nocff | tt | 25 | bcs | wcs | ESD.6 clamp \|VGD\| w | 4.246 V | <= 4 V |
| `tb3_nocff_tt_25C_bcs_wcs` | tb3_nocff | tt | 25 | bcs | wcs | ESD.6 clamp \|VGD\| p | 3.3 V | <= 3.3 V |
| `tb3_nocff_tt_25C_bcs_wcs` | tb3_nocff | tt | 25 | bcs | wcs | ESD.6 pdrv \|VGD\| p | 3.403 V | <= 3.3 V |
| `tb3_nocff_tt_25C_bcs_wcs` | tb3_nocff | tt | 25 | bcs | wcs | ESD.6 ndrv \|VGS\| p | 3.408 V | <= 3.3 V |
| `tb3_nocff_tt_25C_bcs_wcs` | tb3_nocff | tt | 25 | bcs | wcs | ESD.6 ndrv \|VGD\| p | 3.403 V | <= 3.3 V |
| `tb3_tt_25C_wcs_typ` | tb3 | tt | 25 | wcs | typ | ESD.6 clamp \|VGD\| p | 3.443 V | <= 3.3 V |
| `tb3_tt_25C_wcs_typ` | tb3 | tt | 25 | wcs | typ | ESD.6 pdrv \|VGD\| p | 3.448 V | <= 3.3 V |
| `tb3_tt_25C_wcs_typ` | tb3 | tt | 25 | wcs | typ | ESD.6 ndrv \|VGS\| p | 3.397 V | <= 3.3 V |
| `tb3_tt_25C_wcs_typ` | tb3 | tt | 25 | wcs | typ | ESD.6 ndrv \|VGD\| p | 3.448 V | <= 3.3 V |
| `nc2_tt_25C_wcs_typ` | nc2 | tt | 25 | wcs | typ | ESD.6 clamp \|VGD\| p | 3.395 V | <= 3.3 V |
| `nc2_tt_25C_wcs_typ` | nc2 | tt | 25 | wcs | typ | ESD.6 pdrv \|VGD\| p | 3.301 V | <= 3.3 V |
| `nc2_tt_25C_wcs_typ` | nc2 | tt | 25 | wcs | typ | ESD.6 ndrv \|VGS\| p | 3.306 V | <= 3.3 V |
| `nc2_tt_25C_wcs_typ` | nc2 | tt | 25 | wcs | typ | ESD.6 ndrv \|VGD\| p | 3.301 V | <= 3.3 V |
| `tb3_nocff_tt_25C_wcs_typ` | tb3_nocff | tt | 25 | wcs | typ | ESD.6 clamp \|VGD\| w | 4.252 V | <= 4 V |
| `tb3_nocff_tt_25C_wcs_typ` | tb3_nocff | tt | 25 | wcs | typ | ESD.6 clamp \|VGD\| p | 3.3 V | <= 3.3 V |
| `tb3_nocff_tt_25C_wcs_typ` | tb3_nocff | tt | 25 | wcs | typ | ESD.6 pdrv \|VGD\| p | 3.392 V | <= 3.3 V |
| `tb3_nocff_tt_25C_wcs_typ` | tb3_nocff | tt | 25 | wcs | typ | ESD.6 ndrv \|VGS\| p | 3.397 V | <= 3.3 V |
| `tb3_nocff_tt_25C_wcs_typ` | tb3_nocff | tt | 25 | wcs | typ | ESD.6 ndrv \|VGD\| p | 3.392 V | <= 3.3 V |
| `tb3_tt_25C_wcs_bcs` | tb3 | tt | 25 | wcs | bcs | ESD.6 clamp \|VGD\| p | 3.441 V | <= 3.3 V |
| `tb3_tt_25C_wcs_bcs` | tb3 | tt | 25 | wcs | bcs | ESD.6 pdrv \|VGD\| p | 3.457 V | <= 3.3 V |
| `tb3_tt_25C_wcs_bcs` | tb3 | tt | 25 | wcs | bcs | ESD.6 ndrv \|VGS\| p | 3.408 V | <= 3.3 V |
| `tb3_tt_25C_wcs_bcs` | tb3 | tt | 25 | wcs | bcs | ESD.6 ndrv \|VGD\| p | 3.457 V | <= 3.3 V |
| `nc2_tt_25C_wcs_bcs` | nc2 | tt | 25 | wcs | bcs | ESD.6 clamp \|VGD\| p | 3.39 V | <= 3.3 V |
| `nc2_tt_25C_wcs_bcs` | nc2 | tt | 25 | wcs | bcs | ESD.6 pdrv \|VGD\| p | 3.301 V | <= 3.3 V |
| `nc2_tt_25C_wcs_bcs` | nc2 | tt | 25 | wcs | bcs | ESD.6 ndrv \|VGS\| p | 3.306 V | <= 3.3 V |
| `nc2_tt_25C_wcs_bcs` | nc2 | tt | 25 | wcs | bcs | ESD.6 ndrv \|VGD\| p | 3.301 V | <= 3.3 V |
| `tb3_nocff_tt_25C_wcs_bcs` | tb3_nocff | tt | 25 | wcs | bcs | ESD.6 clamp \|VGD\| w | 4.259 V | <= 4 V |
| `tb3_nocff_tt_25C_wcs_bcs` | tb3_nocff | tt | 25 | wcs | bcs | ESD.6 clamp \|VGD\| p | 3.3 V | <= 3.3 V |
| `tb3_nocff_tt_25C_wcs_bcs` | tb3_nocff | tt | 25 | wcs | bcs | ESD.6 pdrv \|VGD\| p | 3.402 V | <= 3.3 V |
| `tb3_nocff_tt_25C_wcs_bcs` | tb3_nocff | tt | 25 | wcs | bcs | ESD.6 ndrv \|VGS\| p | 3.407 V | <= 3.3 V |
| `tb3_nocff_tt_25C_wcs_bcs` | tb3_nocff | tt | 25 | wcs | bcs | ESD.6 ndrv \|VGD\| p | 3.402 V | <= 3.3 V |
| `tb3_tt_25C_wcs_wcs` | tb3 | tt | 25 | wcs | wcs | ESD.6 clamp \|VGD\| p | 3.444 V | <= 3.3 V |
| `tb3_tt_25C_wcs_wcs` | tb3 | tt | 25 | wcs | wcs | ESD.6 pdrv \|VGD\| p | 3.441 V | <= 3.3 V |
| `tb3_tt_25C_wcs_wcs` | tb3 | tt | 25 | wcs | wcs | ESD.6 ndrv \|VGS\| p | 3.389 V | <= 3.3 V |
| `tb3_tt_25C_wcs_wcs` | tb3 | tt | 25 | wcs | wcs | ESD.6 ndrv \|VGD\| p | 3.441 V | <= 3.3 V |
| `nc2_tt_25C_wcs_wcs` | nc2 | tt | 25 | wcs | wcs | ESD.6 clamp \|VGD\| p | 3.4 V | <= 3.3 V |
| `nc2_tt_25C_wcs_wcs` | nc2 | tt | 25 | wcs | wcs | ESD.6 pdrv \|VGD\| p | 3.302 V | <= 3.3 V |
| `nc2_tt_25C_wcs_wcs` | nc2 | tt | 25 | wcs | wcs | ESD.6 ndrv \|VGS\| p | 3.306 V | <= 3.3 V |
| `nc2_tt_25C_wcs_wcs` | nc2 | tt | 25 | wcs | wcs | ESD.6 ndrv \|VGD\| p | 3.302 V | <= 3.3 V |
| `tb3_nocff_tt_25C_wcs_wcs` | tb3_nocff | tt | 25 | wcs | wcs | ESD.6 clamp \|VGD\| w | 4.246 V | <= 4 V |
| `tb3_nocff_tt_25C_wcs_wcs` | tb3_nocff | tt | 25 | wcs | wcs | ESD.6 clamp \|VGD\| p | 3.3 V | <= 3.3 V |
| `tb3_nocff_tt_25C_wcs_wcs` | tb3_nocff | tt | 25 | wcs | wcs | ESD.6 pdrv \|VGD\| p | 3.384 V | <= 3.3 V |
| `tb3_nocff_tt_25C_wcs_wcs` | tb3_nocff | tt | 25 | wcs | wcs | ESD.6 ndrv \|VGS\| p | 3.389 V | <= 3.3 V |
| `tb3_nocff_tt_25C_wcs_wcs` | tb3_nocff | tt | 25 | wcs | wcs | ESD.6 ndrv \|VGD\| p | 3.384 V | <= 3.3 V |
| `tb4_tt_25C_typ_typ_100u` | tb4 | tt | 25 | typ | typ | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_typ_100u` | tb4 | tt | 25 | typ | typ | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_typ_100u` | tb4 | tt | 25 | typ | typ | ESD.6 pdrv \|VGD\| r | 3.592 V | <= 3.3 V |
| `tb4_tt_25C_typ_typ_100u` | tb4 | tt | 25 | typ | typ | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_typ_100u` | tb4 | tt | 25 | typ | typ | ESD.6 ndrv \|VGS\| r | 3.593 V | <= 3.3 V |
| `tb4_tt_25C_typ_typ_100u` | tb4 | tt | 25 | typ | typ | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_typ_100u` | tb4 | tt | 25 | typ | typ | ESD.6 ndrv \|VGD\| r | 3.592 V | <= 3.3 V |
| `tb4_tt_25C_typ_typ_100u` | tb4 | tt | 25 | typ | typ | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_typ_10u` | tb4_stretch | tt | 25 | typ | typ | \|discharge-channel current\| 0-100 us | 478.2 uA | <= 100 uA |
| `tb4_tt_25C_typ_typ_10u` | tb4_stretch | tt | 25 | typ | typ | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_typ_10u` | tb4_stretch | tt | 25 | typ | typ | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_typ_10u` | tb4_stretch | tt | 25 | typ | typ | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_typ_10u` | tb4_stretch | tt | 25 | typ | typ | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_typ_10u` | tb4_stretch | tt | 25 | typ | typ | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_typ_10u` | tb4_stretch | tt | 25 | typ | typ | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_typ_10u` | tb4_stretch | tt | 25 | typ | typ | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_typ_10u` | tb4_stretch | tt | 25 | typ | typ | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_bcs_100u` | tb4 | tt | 25 | typ | bcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_bcs_100u` | tb4 | tt | 25 | typ | bcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_bcs_100u` | tb4 | tt | 25 | typ | bcs | ESD.6 pdrv \|VGD\| r | 3.596 V | <= 3.3 V |
| `tb4_tt_25C_typ_bcs_100u` | tb4 | tt | 25 | typ | bcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_bcs_100u` | tb4 | tt | 25 | typ | bcs | ESD.6 ndrv \|VGS\| r | 3.596 V | <= 3.3 V |
| `tb4_tt_25C_typ_bcs_100u` | tb4 | tt | 25 | typ | bcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_bcs_100u` | tb4 | tt | 25 | typ | bcs | ESD.6 ndrv \|VGD\| r | 3.596 V | <= 3.3 V |
| `tb4_tt_25C_typ_bcs_100u` | tb4 | tt | 25 | typ | bcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_bcs_10u` | tb4_stretch | tt | 25 | typ | bcs | \|discharge-channel current\| 0-100 us | 171.5 uA | <= 100 uA |
| `tb4_tt_25C_typ_bcs_10u` | tb4_stretch | tt | 25 | typ | bcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_bcs_10u` | tb4_stretch | tt | 25 | typ | bcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_bcs_10u` | tb4_stretch | tt | 25 | typ | bcs | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_bcs_10u` | tb4_stretch | tt | 25 | typ | bcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_bcs_10u` | tb4_stretch | tt | 25 | typ | bcs | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_bcs_10u` | tb4_stretch | tt | 25 | typ | bcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_bcs_10u` | tb4_stretch | tt | 25 | typ | bcs | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_bcs_10u` | tb4_stretch | tt | 25 | typ | bcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_wcs_100u` | tb4 | tt | 25 | typ | wcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_wcs_100u` | tb4 | tt | 25 | typ | wcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_wcs_100u` | tb4 | tt | 25 | typ | wcs | ESD.6 pdrv \|VGD\| r | 3.589 V | <= 3.3 V |
| `tb4_tt_25C_typ_wcs_100u` | tb4 | tt | 25 | typ | wcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_wcs_100u` | tb4 | tt | 25 | typ | wcs | ESD.6 ndrv \|VGS\| r | 3.589 V | <= 3.3 V |
| `tb4_tt_25C_typ_wcs_100u` | tb4 | tt | 25 | typ | wcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_wcs_100u` | tb4 | tt | 25 | typ | wcs | ESD.6 ndrv \|VGD\| r | 3.589 V | <= 3.3 V |
| `tb4_tt_25C_typ_wcs_100u` | tb4 | tt | 25 | typ | wcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_wcs_10u` | tb4_stretch | tt | 25 | typ | wcs | \|discharge-channel current\| 0-100 us | 1.126 mA | <= 100 uA |
| `tb4_tt_25C_typ_wcs_10u` | tb4_stretch | tt | 25 | typ | wcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_wcs_10u` | tb4_stretch | tt | 25 | typ | wcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_wcs_10u` | tb4_stretch | tt | 25 | typ | wcs | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_wcs_10u` | tb4_stretch | tt | 25 | typ | wcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_wcs_10u` | tb4_stretch | tt | 25 | typ | wcs | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_wcs_10u` | tb4_stretch | tt | 25 | typ | wcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_wcs_10u` | tb4_stretch | tt | 25 | typ | wcs | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_typ_wcs_10u` | tb4_stretch | tt | 25 | typ | wcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_typ_100u` | tb4 | tt | 25 | bcs | typ | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_typ_100u` | tb4 | tt | 25 | bcs | typ | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_typ_100u` | tb4 | tt | 25 | bcs | typ | ESD.6 pdrv \|VGD\| r | 3.596 V | <= 3.3 V |
| `tb4_tt_25C_bcs_typ_100u` | tb4 | tt | 25 | bcs | typ | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_typ_100u` | tb4 | tt | 25 | bcs | typ | ESD.6 ndrv \|VGS\| r | 3.596 V | <= 3.3 V |
| `tb4_tt_25C_bcs_typ_100u` | tb4 | tt | 25 | bcs | typ | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_typ_100u` | tb4 | tt | 25 | bcs | typ | ESD.6 ndrv \|VGD\| r | 3.596 V | <= 3.3 V |
| `tb4_tt_25C_bcs_typ_100u` | tb4 | tt | 25 | bcs | typ | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_typ_10u` | tb4_stretch | tt | 25 | bcs | typ | \|discharge-channel current\| 0-100 us | 292.1 uA | <= 100 uA |
| `tb4_tt_25C_bcs_typ_10u` | tb4_stretch | tt | 25 | bcs | typ | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_typ_10u` | tb4_stretch | tt | 25 | bcs | typ | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_typ_10u` | tb4_stretch | tt | 25 | bcs | typ | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_typ_10u` | tb4_stretch | tt | 25 | bcs | typ | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_typ_10u` | tb4_stretch | tt | 25 | bcs | typ | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_typ_10u` | tb4_stretch | tt | 25 | bcs | typ | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_typ_10u` | tb4_stretch | tt | 25 | bcs | typ | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_typ_10u` | tb4_stretch | tt | 25 | bcs | typ | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_bcs_100u` | tb4 | tt | 25 | bcs | bcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_bcs_100u` | tb4 | tt | 25 | bcs | bcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_bcs_100u` | tb4 | tt | 25 | bcs | bcs | ESD.6 pdrv \|VGD\| r | 3.6 V | <= 3.3 V |
| `tb4_tt_25C_bcs_bcs_100u` | tb4 | tt | 25 | bcs | bcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_bcs_100u` | tb4 | tt | 25 | bcs | bcs | ESD.6 ndrv \|VGS\| r | 3.6 V | <= 3.3 V |
| `tb4_tt_25C_bcs_bcs_100u` | tb4 | tt | 25 | bcs | bcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_bcs_100u` | tb4 | tt | 25 | bcs | bcs | ESD.6 ndrv \|VGD\| r | 3.6 V | <= 3.3 V |
| `tb4_tt_25C_bcs_bcs_100u` | tb4 | tt | 25 | bcs | bcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_bcs_10u` | tb4_stretch | tt | 25 | bcs | bcs | \|discharge-channel current\| 0-100 us | 105.3 uA | <= 100 uA |
| `tb4_tt_25C_bcs_bcs_10u` | tb4_stretch | tt | 25 | bcs | bcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_bcs_10u` | tb4_stretch | tt | 25 | bcs | bcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_bcs_10u` | tb4_stretch | tt | 25 | bcs | bcs | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_bcs_10u` | tb4_stretch | tt | 25 | bcs | bcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_bcs_10u` | tb4_stretch | tt | 25 | bcs | bcs | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_bcs_10u` | tb4_stretch | tt | 25 | bcs | bcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_bcs_10u` | tb4_stretch | tt | 25 | bcs | bcs | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_bcs_10u` | tb4_stretch | tt | 25 | bcs | bcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_wcs_100u` | tb4 | tt | 25 | bcs | wcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_wcs_100u` | tb4 | tt | 25 | bcs | wcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_wcs_100u` | tb4 | tt | 25 | bcs | wcs | ESD.6 pdrv \|VGD\| r | 3.593 V | <= 3.3 V |
| `tb4_tt_25C_bcs_wcs_100u` | tb4 | tt | 25 | bcs | wcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_wcs_100u` | tb4 | tt | 25 | bcs | wcs | ESD.6 ndrv \|VGS\| r | 3.593 V | <= 3.3 V |
| `tb4_tt_25C_bcs_wcs_100u` | tb4 | tt | 25 | bcs | wcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_wcs_100u` | tb4 | tt | 25 | bcs | wcs | ESD.6 ndrv \|VGD\| r | 3.593 V | <= 3.3 V |
| `tb4_tt_25C_bcs_wcs_100u` | tb4 | tt | 25 | bcs | wcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_wcs_10u` | tb4_stretch | tt | 25 | bcs | wcs | \|discharge-channel current\| 0-100 us | 695 uA | <= 100 uA |
| `tb4_tt_25C_bcs_wcs_10u` | tb4_stretch | tt | 25 | bcs | wcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_wcs_10u` | tb4_stretch | tt | 25 | bcs | wcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_wcs_10u` | tb4_stretch | tt | 25 | bcs | wcs | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_wcs_10u` | tb4_stretch | tt | 25 | bcs | wcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_wcs_10u` | tb4_stretch | tt | 25 | bcs | wcs | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_wcs_10u` | tb4_stretch | tt | 25 | bcs | wcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_wcs_10u` | tb4_stretch | tt | 25 | bcs | wcs | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_bcs_wcs_10u` | tb4_stretch | tt | 25 | bcs | wcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_typ_100u` | tb4 | tt | 25 | wcs | typ | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_typ_100u` | tb4 | tt | 25 | wcs | typ | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_typ_100u` | tb4 | tt | 25 | wcs | typ | ESD.6 pdrv \|VGD\| r | 3.589 V | <= 3.3 V |
| `tb4_tt_25C_wcs_typ_100u` | tb4 | tt | 25 | wcs | typ | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_typ_100u` | tb4 | tt | 25 | wcs | typ | ESD.6 ndrv \|VGS\| r | 3.589 V | <= 3.3 V |
| `tb4_tt_25C_wcs_typ_100u` | tb4 | tt | 25 | wcs | typ | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_typ_100u` | tb4 | tt | 25 | wcs | typ | ESD.6 ndrv \|VGD\| r | 3.589 V | <= 3.3 V |
| `tb4_tt_25C_wcs_typ_100u` | tb4 | tt | 25 | wcs | typ | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_typ_10u` | tb4_stretch | tt | 25 | wcs | typ | \|discharge-channel current\| 0-100 us | 768.8 uA | <= 100 uA |
| `tb4_tt_25C_wcs_typ_10u` | tb4_stretch | tt | 25 | wcs | typ | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_typ_10u` | tb4_stretch | tt | 25 | wcs | typ | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_typ_10u` | tb4_stretch | tt | 25 | wcs | typ | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_typ_10u` | tb4_stretch | tt | 25 | wcs | typ | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_typ_10u` | tb4_stretch | tt | 25 | wcs | typ | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_typ_10u` | tb4_stretch | tt | 25 | wcs | typ | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_typ_10u` | tb4_stretch | tt | 25 | wcs | typ | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_typ_10u` | tb4_stretch | tt | 25 | wcs | typ | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_bcs_100u` | tb4 | tt | 25 | wcs | bcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_bcs_100u` | tb4 | tt | 25 | wcs | bcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_bcs_100u` | tb4 | tt | 25 | wcs | bcs | ESD.6 pdrv \|VGD\| r | 3.593 V | <= 3.3 V |
| `tb4_tt_25C_wcs_bcs_100u` | tb4 | tt | 25 | wcs | bcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_bcs_100u` | tb4 | tt | 25 | wcs | bcs | ESD.6 ndrv \|VGS\| r | 3.593 V | <= 3.3 V |
| `tb4_tt_25C_wcs_bcs_100u` | tb4 | tt | 25 | wcs | bcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_bcs_100u` | tb4 | tt | 25 | wcs | bcs | ESD.6 ndrv \|VGD\| r | 3.593 V | <= 3.3 V |
| `tb4_tt_25C_wcs_bcs_100u` | tb4 | tt | 25 | wcs | bcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_bcs_10u` | tb4_stretch | tt | 25 | wcs | bcs | \|discharge-channel current\| 0-100 us | 274.4 uA | <= 100 uA |
| `tb4_tt_25C_wcs_bcs_10u` | tb4_stretch | tt | 25 | wcs | bcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_bcs_10u` | tb4_stretch | tt | 25 | wcs | bcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_bcs_10u` | tb4_stretch | tt | 25 | wcs | bcs | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_bcs_10u` | tb4_stretch | tt | 25 | wcs | bcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_bcs_10u` | tb4_stretch | tt | 25 | wcs | bcs | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_bcs_10u` | tb4_stretch | tt | 25 | wcs | bcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_bcs_10u` | tb4_stretch | tt | 25 | wcs | bcs | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_bcs_10u` | tb4_stretch | tt | 25 | wcs | bcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_wcs_100u` | tb4 | tt | 25 | wcs | wcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_wcs_100u` | tb4 | tt | 25 | wcs | wcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_wcs_100u` | tb4 | tt | 25 | wcs | wcs | ESD.6 pdrv \|VGD\| r | 3.585 V | <= 3.3 V |
| `tb4_tt_25C_wcs_wcs_100u` | tb4 | tt | 25 | wcs | wcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_wcs_100u` | tb4 | tt | 25 | wcs | wcs | ESD.6 ndrv \|VGS\| r | 3.585 V | <= 3.3 V |
| `tb4_tt_25C_wcs_wcs_100u` | tb4 | tt | 25 | wcs | wcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_wcs_100u` | tb4 | tt | 25 | wcs | wcs | ESD.6 ndrv \|VGD\| r | 3.585 V | <= 3.3 V |
| `tb4_tt_25C_wcs_wcs_100u` | tb4 | tt | 25 | wcs | wcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_wcs_10u` | tb4_stretch | tt | 25 | wcs | wcs | \|discharge-channel current\| 0-100 us | 1.83 mA | <= 100 uA |
| `tb4_tt_25C_wcs_wcs_10u` | tb4_stretch | tt | 25 | wcs | wcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_wcs_10u` | tb4_stretch | tt | 25 | wcs | wcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_wcs_10u` | tb4_stretch | tt | 25 | wcs | wcs | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_wcs_10u` | tb4_stretch | tt | 25 | wcs | wcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_wcs_10u` | tb4_stretch | tt | 25 | wcs | wcs | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_wcs_10u` | tb4_stretch | tt | 25 | wcs | wcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_wcs_10u` | tb4_stretch | tt | 25 | wcs | wcs | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_tt_25C_wcs_wcs_10u` | tb4_stretch | tt | 25 | wcs | wcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_typ_100u` | tb4 | ff | -40 | typ | typ | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_typ_100u` | tb4 | ff | -40 | typ | typ | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_typ_100u` | tb4 | ff | -40 | typ | typ | ESD.6 pdrv \|VGD\| r | 3.593 V | <= 3.3 V |
| `tb4_ff_m40C_typ_typ_100u` | tb4 | ff | -40 | typ | typ | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_typ_100u` | tb4 | ff | -40 | typ | typ | ESD.6 ndrv \|VGS\| r | 3.593 V | <= 3.3 V |
| `tb4_ff_m40C_typ_typ_100u` | tb4 | ff | -40 | typ | typ | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_typ_100u` | tb4 | ff | -40 | typ | typ | ESD.6 ndrv \|VGD\| r | 3.593 V | <= 3.3 V |
| `tb4_ff_m40C_typ_typ_100u` | tb4 | ff | -40 | typ | typ | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_typ_10u` | tb4_stretch | ff | -40 | typ | typ | \|discharge-channel current\| 0-100 us | 426.4 uA | <= 100 uA |
| `tb4_ff_m40C_typ_typ_10u` | tb4_stretch | ff | -40 | typ | typ | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_typ_10u` | tb4_stretch | ff | -40 | typ | typ | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_typ_10u` | tb4_stretch | ff | -40 | typ | typ | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_typ_10u` | tb4_stretch | ff | -40 | typ | typ | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_typ_10u` | tb4_stretch | ff | -40 | typ | typ | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_typ_10u` | tb4_stretch | ff | -40 | typ | typ | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_typ_10u` | tb4_stretch | ff | -40 | typ | typ | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_typ_10u` | tb4_stretch | ff | -40 | typ | typ | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_bcs_100u` | tb4 | ff | -40 | typ | bcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_bcs_100u` | tb4 | ff | -40 | typ | bcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_bcs_100u` | tb4 | ff | -40 | typ | bcs | ESD.6 pdrv \|VGD\| r | 3.597 V | <= 3.3 V |
| `tb4_ff_m40C_typ_bcs_100u` | tb4 | ff | -40 | typ | bcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_bcs_100u` | tb4 | ff | -40 | typ | bcs | ESD.6 ndrv \|VGS\| r | 3.597 V | <= 3.3 V |
| `tb4_ff_m40C_typ_bcs_100u` | tb4 | ff | -40 | typ | bcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_bcs_100u` | tb4 | ff | -40 | typ | bcs | ESD.6 ndrv \|VGD\| r | 3.597 V | <= 3.3 V |
| `tb4_ff_m40C_typ_bcs_100u` | tb4 | ff | -40 | typ | bcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_bcs_10u` | tb4_stretch | ff | -40 | typ | bcs | \|discharge-channel current\| 0-100 us | 130.5 uA | <= 100 uA |
| `tb4_ff_m40C_typ_bcs_10u` | tb4_stretch | ff | -40 | typ | bcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_bcs_10u` | tb4_stretch | ff | -40 | typ | bcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_bcs_10u` | tb4_stretch | ff | -40 | typ | bcs | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_bcs_10u` | tb4_stretch | ff | -40 | typ | bcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_bcs_10u` | tb4_stretch | ff | -40 | typ | bcs | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_bcs_10u` | tb4_stretch | ff | -40 | typ | bcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_bcs_10u` | tb4_stretch | ff | -40 | typ | bcs | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_bcs_10u` | tb4_stretch | ff | -40 | typ | bcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_wcs_100u` | tb4 | ff | -40 | typ | wcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_wcs_100u` | tb4 | ff | -40 | typ | wcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_wcs_100u` | tb4 | ff | -40 | typ | wcs | ESD.6 pdrv \|VGD\| r | 3.589 V | <= 3.3 V |
| `tb4_ff_m40C_typ_wcs_100u` | tb4 | ff | -40 | typ | wcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_wcs_100u` | tb4 | ff | -40 | typ | wcs | ESD.6 ndrv \|VGS\| r | 3.589 V | <= 3.3 V |
| `tb4_ff_m40C_typ_wcs_100u` | tb4 | ff | -40 | typ | wcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_wcs_100u` | tb4 | ff | -40 | typ | wcs | ESD.6 ndrv \|VGD\| r | 3.589 V | <= 3.3 V |
| `tb4_ff_m40C_typ_wcs_100u` | tb4 | ff | -40 | typ | wcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_wcs_10u` | tb4_stretch | ff | -40 | typ | wcs | \|discharge-channel current\| 0-100 us | 1.052 mA | <= 100 uA |
| `tb4_ff_m40C_typ_wcs_10u` | tb4_stretch | ff | -40 | typ | wcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_wcs_10u` | tb4_stretch | ff | -40 | typ | wcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_wcs_10u` | tb4_stretch | ff | -40 | typ | wcs | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_wcs_10u` | tb4_stretch | ff | -40 | typ | wcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_wcs_10u` | tb4_stretch | ff | -40 | typ | wcs | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_wcs_10u` | tb4_stretch | ff | -40 | typ | wcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_wcs_10u` | tb4_stretch | ff | -40 | typ | wcs | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_typ_wcs_10u` | tb4_stretch | ff | -40 | typ | wcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_typ_100u` | tb4 | ff | -40 | bcs | typ | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_typ_100u` | tb4 | ff | -40 | bcs | typ | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_typ_100u` | tb4 | ff | -40 | bcs | typ | ESD.6 pdrv \|VGD\| r | 3.597 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_typ_100u` | tb4 | ff | -40 | bcs | typ | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_typ_100u` | tb4 | ff | -40 | bcs | typ | ESD.6 ndrv \|VGS\| r | 3.597 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_typ_100u` | tb4 | ff | -40 | bcs | typ | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_typ_100u` | tb4 | ff | -40 | bcs | typ | ESD.6 ndrv \|VGD\| r | 3.597 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_typ_100u` | tb4 | ff | -40 | bcs | typ | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_typ_10u` | tb4_stretch | ff | -40 | bcs | typ | \|discharge-channel current\| 0-100 us | 248.8 uA | <= 100 uA |
| `tb4_ff_m40C_bcs_typ_10u` | tb4_stretch | ff | -40 | bcs | typ | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_typ_10u` | tb4_stretch | ff | -40 | bcs | typ | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_typ_10u` | tb4_stretch | ff | -40 | bcs | typ | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_typ_10u` | tb4_stretch | ff | -40 | bcs | typ | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_typ_10u` | tb4_stretch | ff | -40 | bcs | typ | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_typ_10u` | tb4_stretch | ff | -40 | bcs | typ | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_typ_10u` | tb4_stretch | ff | -40 | bcs | typ | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_typ_10u` | tb4_stretch | ff | -40 | bcs | typ | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_bcs_100u` | tb4 | ff | -40 | bcs | bcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_bcs_100u` | tb4 | ff | -40 | bcs | bcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_bcs_100u` | tb4 | ff | -40 | bcs | bcs | ESD.6 pdrv \|VGD\| r | 3.6 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_bcs_100u` | tb4 | ff | -40 | bcs | bcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_bcs_100u` | tb4 | ff | -40 | bcs | bcs | ESD.6 ndrv \|VGS\| r | 3.6 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_bcs_100u` | tb4 | ff | -40 | bcs | bcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_bcs_100u` | tb4 | ff | -40 | bcs | bcs | ESD.6 ndrv \|VGD\| r | 3.6 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_bcs_100u` | tb4 | ff | -40 | bcs | bcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_bcs_10u` | tb4_stretch | ff | -40 | bcs | bcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_bcs_10u` | tb4_stretch | ff | -40 | bcs | bcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_bcs_10u` | tb4_stretch | ff | -40 | bcs | bcs | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_bcs_10u` | tb4_stretch | ff | -40 | bcs | bcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_bcs_10u` | tb4_stretch | ff | -40 | bcs | bcs | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_bcs_10u` | tb4_stretch | ff | -40 | bcs | bcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_bcs_10u` | tb4_stretch | ff | -40 | bcs | bcs | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_bcs_10u` | tb4_stretch | ff | -40 | bcs | bcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_wcs_100u` | tb4 | ff | -40 | bcs | wcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_wcs_100u` | tb4 | ff | -40 | bcs | wcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_wcs_100u` | tb4 | ff | -40 | bcs | wcs | ESD.6 pdrv \|VGD\| r | 3.593 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_wcs_100u` | tb4 | ff | -40 | bcs | wcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_wcs_100u` | tb4 | ff | -40 | bcs | wcs | ESD.6 ndrv \|VGS\| r | 3.593 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_wcs_100u` | tb4 | ff | -40 | bcs | wcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_wcs_100u` | tb4 | ff | -40 | bcs | wcs | ESD.6 ndrv \|VGD\| r | 3.593 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_wcs_100u` | tb4 | ff | -40 | bcs | wcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_wcs_10u` | tb4_stretch | ff | -40 | bcs | wcs | \|discharge-channel current\| 0-100 us | 659.6 uA | <= 100 uA |
| `tb4_ff_m40C_bcs_wcs_10u` | tb4_stretch | ff | -40 | bcs | wcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_wcs_10u` | tb4_stretch | ff | -40 | bcs | wcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_wcs_10u` | tb4_stretch | ff | -40 | bcs | wcs | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_wcs_10u` | tb4_stretch | ff | -40 | bcs | wcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_wcs_10u` | tb4_stretch | ff | -40 | bcs | wcs | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_wcs_10u` | tb4_stretch | ff | -40 | bcs | wcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_wcs_10u` | tb4_stretch | ff | -40 | bcs | wcs | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_bcs_wcs_10u` | tb4_stretch | ff | -40 | bcs | wcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_typ_100u` | tb4 | ff | -40 | wcs | typ | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_typ_100u` | tb4 | ff | -40 | wcs | typ | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_typ_100u` | tb4 | ff | -40 | wcs | typ | ESD.6 pdrv \|VGD\| r | 3.589 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_typ_100u` | tb4 | ff | -40 | wcs | typ | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_typ_100u` | tb4 | ff | -40 | wcs | typ | ESD.6 ndrv \|VGS\| r | 3.589 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_typ_100u` | tb4 | ff | -40 | wcs | typ | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_typ_100u` | tb4 | ff | -40 | wcs | typ | ESD.6 ndrv \|VGD\| r | 3.589 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_typ_100u` | tb4 | ff | -40 | wcs | typ | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_typ_10u` | tb4_stretch | ff | -40 | wcs | typ | \|discharge-channel current\| 0-100 us | 679 uA | <= 100 uA |
| `tb4_ff_m40C_wcs_typ_10u` | tb4_stretch | ff | -40 | wcs | typ | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_typ_10u` | tb4_stretch | ff | -40 | wcs | typ | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_typ_10u` | tb4_stretch | ff | -40 | wcs | typ | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_typ_10u` | tb4_stretch | ff | -40 | wcs | typ | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_typ_10u` | tb4_stretch | ff | -40 | wcs | typ | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_typ_10u` | tb4_stretch | ff | -40 | wcs | typ | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_typ_10u` | tb4_stretch | ff | -40 | wcs | typ | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_typ_10u` | tb4_stretch | ff | -40 | wcs | typ | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_bcs_100u` | tb4 | ff | -40 | wcs | bcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_bcs_100u` | tb4 | ff | -40 | wcs | bcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_bcs_100u` | tb4 | ff | -40 | wcs | bcs | ESD.6 pdrv \|VGD\| r | 3.593 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_bcs_100u` | tb4 | ff | -40 | wcs | bcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_bcs_100u` | tb4 | ff | -40 | wcs | bcs | ESD.6 ndrv \|VGS\| r | 3.593 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_bcs_100u` | tb4 | ff | -40 | wcs | bcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_bcs_100u` | tb4 | ff | -40 | wcs | bcs | ESD.6 ndrv \|VGD\| r | 3.593 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_bcs_100u` | tb4 | ff | -40 | wcs | bcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_bcs_10u` | tb4_stretch | ff | -40 | wcs | bcs | \|discharge-channel current\| 0-100 us | 221.6 uA | <= 100 uA |
| `tb4_ff_m40C_wcs_bcs_10u` | tb4_stretch | ff | -40 | wcs | bcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_bcs_10u` | tb4_stretch | ff | -40 | wcs | bcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_bcs_10u` | tb4_stretch | ff | -40 | wcs | bcs | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_bcs_10u` | tb4_stretch | ff | -40 | wcs | bcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_bcs_10u` | tb4_stretch | ff | -40 | wcs | bcs | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_bcs_10u` | tb4_stretch | ff | -40 | wcs | bcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_bcs_10u` | tb4_stretch | ff | -40 | wcs | bcs | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_bcs_10u` | tb4_stretch | ff | -40 | wcs | bcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_wcs_100u` | tb4 | ff | -40 | wcs | wcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_wcs_100u` | tb4 | ff | -40 | wcs | wcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_wcs_100u` | tb4 | ff | -40 | wcs | wcs | ESD.6 pdrv \|VGD\| r | 3.585 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_wcs_100u` | tb4 | ff | -40 | wcs | wcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_wcs_100u` | tb4 | ff | -40 | wcs | wcs | ESD.6 ndrv \|VGS\| r | 3.585 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_wcs_100u` | tb4 | ff | -40 | wcs | wcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_wcs_100u` | tb4 | ff | -40 | wcs | wcs | ESD.6 ndrv \|VGD\| r | 3.585 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_wcs_100u` | tb4 | ff | -40 | wcs | wcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_wcs_10u` | tb4_stretch | ff | -40 | wcs | wcs | \|discharge-channel current\| 0-100 us | 1.575 mA | <= 100 uA |
| `tb4_ff_m40C_wcs_wcs_10u` | tb4_stretch | ff | -40 | wcs | wcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_wcs_10u` | tb4_stretch | ff | -40 | wcs | wcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_wcs_10u` | tb4_stretch | ff | -40 | wcs | wcs | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_wcs_10u` | tb4_stretch | ff | -40 | wcs | wcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_wcs_10u` | tb4_stretch | ff | -40 | wcs | wcs | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_wcs_10u` | tb4_stretch | ff | -40 | wcs | wcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_wcs_10u` | tb4_stretch | ff | -40 | wcs | wcs | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ff_m40C_wcs_wcs_10u` | tb4_stretch | ff | -40 | wcs | wcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_typ_100u` | tb4 | ss | 125 | typ | typ | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_typ_100u` | tb4 | ss | 125 | typ | typ | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_typ_100u` | tb4 | ss | 125 | typ | typ | ESD.6 pdrv \|VGD\| r | 3.592 V | <= 3.3 V |
| `tb4_ss_125C_typ_typ_100u` | tb4 | ss | 125 | typ | typ | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_typ_100u` | tb4 | ss | 125 | typ | typ | ESD.6 ndrv \|VGS\| r | 3.592 V | <= 3.3 V |
| `tb4_ss_125C_typ_typ_100u` | tb4 | ss | 125 | typ | typ | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_typ_100u` | tb4 | ss | 125 | typ | typ | ESD.6 ndrv \|VGD\| r | 3.592 V | <= 3.3 V |
| `tb4_ss_125C_typ_typ_100u` | tb4 | ss | 125 | typ | typ | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_typ_10u` | tb4_stretch | ss | 125 | typ | typ | \|discharge-channel current\| 0-100 us | 4.033 mA | <= 100 uA |
| `tb4_ss_125C_typ_typ_10u` | tb4_stretch | ss | 125 | typ | typ | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_typ_10u` | tb4_stretch | ss | 125 | typ | typ | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_typ_10u` | tb4_stretch | ss | 125 | typ | typ | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_typ_10u` | tb4_stretch | ss | 125 | typ | typ | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_typ_10u` | tb4_stretch | ss | 125 | typ | typ | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_typ_10u` | tb4_stretch | ss | 125 | typ | typ | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_typ_10u` | tb4_stretch | ss | 125 | typ | typ | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_typ_10u` | tb4_stretch | ss | 125 | typ | typ | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_bcs_100u` | tb4 | ss | 125 | typ | bcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_bcs_100u` | tb4 | ss | 125 | typ | bcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_bcs_100u` | tb4 | ss | 125 | typ | bcs | ESD.6 pdrv \|VGD\| r | 3.595 V | <= 3.3 V |
| `tb4_ss_125C_typ_bcs_100u` | tb4 | ss | 125 | typ | bcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_bcs_100u` | tb4 | ss | 125 | typ | bcs | ESD.6 ndrv \|VGS\| r | 3.596 V | <= 3.3 V |
| `tb4_ss_125C_typ_bcs_100u` | tb4 | ss | 125 | typ | bcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_bcs_100u` | tb4 | ss | 125 | typ | bcs | ESD.6 ndrv \|VGD\| r | 3.595 V | <= 3.3 V |
| `tb4_ss_125C_typ_bcs_100u` | tb4 | ss | 125 | typ | bcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_bcs_10u` | tb4_stretch | ss | 125 | typ | bcs | \|discharge-channel current\| 0-100 us | 1.311 mA | <= 100 uA |
| `tb4_ss_125C_typ_bcs_10u` | tb4_stretch | ss | 125 | typ | bcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_bcs_10u` | tb4_stretch | ss | 125 | typ | bcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_bcs_10u` | tb4_stretch | ss | 125 | typ | bcs | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_bcs_10u` | tb4_stretch | ss | 125 | typ | bcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_bcs_10u` | tb4_stretch | ss | 125 | typ | bcs | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_bcs_10u` | tb4_stretch | ss | 125 | typ | bcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_bcs_10u` | tb4_stretch | ss | 125 | typ | bcs | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_bcs_10u` | tb4_stretch | ss | 125 | typ | bcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_wcs_100u` | tb4 | ss | 125 | typ | wcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_wcs_100u` | tb4 | ss | 125 | typ | wcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_wcs_100u` | tb4 | ss | 125 | typ | wcs | ESD.6 pdrv \|VGD\| r | 3.588 V | <= 3.3 V |
| `tb4_ss_125C_typ_wcs_100u` | tb4 | ss | 125 | typ | wcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_wcs_100u` | tb4 | ss | 125 | typ | wcs | ESD.6 ndrv \|VGS\| r | 3.588 V | <= 3.3 V |
| `tb4_ss_125C_typ_wcs_100u` | tb4 | ss | 125 | typ | wcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_wcs_100u` | tb4 | ss | 125 | typ | wcs | ESD.6 ndrv \|VGD\| r | 3.588 V | <= 3.3 V |
| `tb4_ss_125C_typ_wcs_100u` | tb4 | ss | 125 | typ | wcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_wcs_10u` | tb4_stretch | ss | 125 | typ | wcs | \|discharge-channel current\| 0-100 us | 11.3 mA | <= 100 uA |
| `tb4_ss_125C_typ_wcs_10u` | tb4_stretch | ss | 125 | typ | wcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_wcs_10u` | tb4_stretch | ss | 125 | typ | wcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_wcs_10u` | tb4_stretch | ss | 125 | typ | wcs | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_wcs_10u` | tb4_stretch | ss | 125 | typ | wcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_wcs_10u` | tb4_stretch | ss | 125 | typ | wcs | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_wcs_10u` | tb4_stretch | ss | 125 | typ | wcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_wcs_10u` | tb4_stretch | ss | 125 | typ | wcs | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_typ_wcs_10u` | tb4_stretch | ss | 125 | typ | wcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_typ_100u` | tb4 | ss | 125 | bcs | typ | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_typ_100u` | tb4 | ss | 125 | bcs | typ | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_typ_100u` | tb4 | ss | 125 | bcs | typ | ESD.6 pdrv \|VGD\| r | 3.595 V | <= 3.3 V |
| `tb4_ss_125C_bcs_typ_100u` | tb4 | ss | 125 | bcs | typ | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_typ_100u` | tb4 | ss | 125 | bcs | typ | ESD.6 ndrv \|VGS\| r | 3.596 V | <= 3.3 V |
| `tb4_ss_125C_bcs_typ_100u` | tb4 | ss | 125 | bcs | typ | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_typ_100u` | tb4 | ss | 125 | bcs | typ | ESD.6 ndrv \|VGD\| r | 3.595 V | <= 3.3 V |
| `tb4_ss_125C_bcs_typ_100u` | tb4 | ss | 125 | bcs | typ | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_typ_10u` | tb4_stretch | ss | 125 | bcs | typ | \|discharge-channel current\| 0-100 us | 1.672 mA | <= 100 uA |
| `tb4_ss_125C_bcs_typ_10u` | tb4_stretch | ss | 125 | bcs | typ | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_typ_10u` | tb4_stretch | ss | 125 | bcs | typ | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_typ_10u` | tb4_stretch | ss | 125 | bcs | typ | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_typ_10u` | tb4_stretch | ss | 125 | bcs | typ | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_typ_10u` | tb4_stretch | ss | 125 | bcs | typ | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_typ_10u` | tb4_stretch | ss | 125 | bcs | typ | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_typ_10u` | tb4_stretch | ss | 125 | bcs | typ | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_typ_10u` | tb4_stretch | ss | 125 | bcs | typ | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_bcs_100u` | tb4 | ss | 125 | bcs | bcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_bcs_100u` | tb4 | ss | 125 | bcs | bcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_bcs_100u` | tb4 | ss | 125 | bcs | bcs | ESD.6 pdrv \|VGD\| r | 3.599 V | <= 3.3 V |
| `tb4_ss_125C_bcs_bcs_100u` | tb4 | ss | 125 | bcs | bcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_bcs_100u` | tb4 | ss | 125 | bcs | bcs | ESD.6 ndrv \|VGS\| r | 3.599 V | <= 3.3 V |
| `tb4_ss_125C_bcs_bcs_100u` | tb4 | ss | 125 | bcs | bcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_bcs_100u` | tb4 | ss | 125 | bcs | bcs | ESD.6 ndrv \|VGD\| r | 3.599 V | <= 3.3 V |
| `tb4_ss_125C_bcs_bcs_100u` | tb4 | ss | 125 | bcs | bcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_bcs_10u` | tb4_stretch | ss | 125 | bcs | bcs | \|discharge-channel current\| 0-100 us | 594.3 uA | <= 100 uA |
| `tb4_ss_125C_bcs_bcs_10u` | tb4_stretch | ss | 125 | bcs | bcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_bcs_10u` | tb4_stretch | ss | 125 | bcs | bcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_bcs_10u` | tb4_stretch | ss | 125 | bcs | bcs | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_bcs_10u` | tb4_stretch | ss | 125 | bcs | bcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_bcs_10u` | tb4_stretch | ss | 125 | bcs | bcs | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_bcs_10u` | tb4_stretch | ss | 125 | bcs | bcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_bcs_10u` | tb4_stretch | ss | 125 | bcs | bcs | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_bcs_10u` | tb4_stretch | ss | 125 | bcs | bcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_wcs_100u` | tb4 | ss | 125 | bcs | wcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_wcs_100u` | tb4 | ss | 125 | bcs | wcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_wcs_100u` | tb4 | ss | 125 | bcs | wcs | ESD.6 pdrv \|VGD\| r | 3.592 V | <= 3.3 V |
| `tb4_ss_125C_bcs_wcs_100u` | tb4 | ss | 125 | bcs | wcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_wcs_100u` | tb4 | ss | 125 | bcs | wcs | ESD.6 ndrv \|VGS\| r | 3.592 V | <= 3.3 V |
| `tb4_ss_125C_bcs_wcs_100u` | tb4 | ss | 125 | bcs | wcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_wcs_100u` | tb4 | ss | 125 | bcs | wcs | ESD.6 ndrv \|VGD\| r | 3.592 V | <= 3.3 V |
| `tb4_ss_125C_bcs_wcs_100u` | tb4 | ss | 125 | bcs | wcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_wcs_10u` | tb4_stretch | ss | 125 | bcs | wcs | \|discharge-channel current\| 0-100 us | 4.302 mA | <= 100 uA |
| `tb4_ss_125C_bcs_wcs_10u` | tb4_stretch | ss | 125 | bcs | wcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_wcs_10u` | tb4_stretch | ss | 125 | bcs | wcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_wcs_10u` | tb4_stretch | ss | 125 | bcs | wcs | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_wcs_10u` | tb4_stretch | ss | 125 | bcs | wcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_wcs_10u` | tb4_stretch | ss | 125 | bcs | wcs | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_wcs_10u` | tb4_stretch | ss | 125 | bcs | wcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_wcs_10u` | tb4_stretch | ss | 125 | bcs | wcs | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_bcs_wcs_10u` | tb4_stretch | ss | 125 | bcs | wcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_typ_100u` | tb4 | ss | 125 | wcs | typ | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_typ_100u` | tb4 | ss | 125 | wcs | typ | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_typ_100u` | tb4 | ss | 125 | wcs | typ | ESD.6 pdrv \|VGD\| r | 3.588 V | <= 3.3 V |
| `tb4_ss_125C_wcs_typ_100u` | tb4 | ss | 125 | wcs | typ | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_typ_100u` | tb4 | ss | 125 | wcs | typ | ESD.6 ndrv \|VGS\| r | 3.588 V | <= 3.3 V |
| `tb4_ss_125C_wcs_typ_100u` | tb4 | ss | 125 | wcs | typ | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_typ_100u` | tb4 | ss | 125 | wcs | typ | ESD.6 ndrv \|VGD\| r | 3.588 V | <= 3.3 V |
| `tb4_ss_125C_wcs_typ_100u` | tb4 | ss | 125 | wcs | typ | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_typ_10u` | tb4_stretch | ss | 125 | wcs | typ | \|discharge-channel current\| 0-100 us | 10.27 mA | <= 100 uA |
| `tb4_ss_125C_wcs_typ_10u` | tb4_stretch | ss | 125 | wcs | typ | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_typ_10u` | tb4_stretch | ss | 125 | wcs | typ | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_typ_10u` | tb4_stretch | ss | 125 | wcs | typ | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_typ_10u` | tb4_stretch | ss | 125 | wcs | typ | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_typ_10u` | tb4_stretch | ss | 125 | wcs | typ | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_typ_10u` | tb4_stretch | ss | 125 | wcs | typ | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_typ_10u` | tb4_stretch | ss | 125 | wcs | typ | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_typ_10u` | tb4_stretch | ss | 125 | wcs | typ | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_bcs_100u` | tb4 | ss | 125 | wcs | bcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_bcs_100u` | tb4 | ss | 125 | wcs | bcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_bcs_100u` | tb4 | ss | 125 | wcs | bcs | ESD.6 pdrv \|VGD\| r | 3.592 V | <= 3.3 V |
| `tb4_ss_125C_wcs_bcs_100u` | tb4 | ss | 125 | wcs | bcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_bcs_100u` | tb4 | ss | 125 | wcs | bcs | ESD.6 ndrv \|VGS\| r | 3.592 V | <= 3.3 V |
| `tb4_ss_125C_wcs_bcs_100u` | tb4 | ss | 125 | wcs | bcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_bcs_100u` | tb4 | ss | 125 | wcs | bcs | ESD.6 ndrv \|VGD\| r | 3.592 V | <= 3.3 V |
| `tb4_ss_125C_wcs_bcs_100u` | tb4 | ss | 125 | wcs | bcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_bcs_10u` | tb4_stretch | ss | 125 | wcs | bcs | \|discharge-channel current\| 0-100 us | 3.081 mA | <= 100 uA |
| `tb4_ss_125C_wcs_bcs_10u` | tb4_stretch | ss | 125 | wcs | bcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_bcs_10u` | tb4_stretch | ss | 125 | wcs | bcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_bcs_10u` | tb4_stretch | ss | 125 | wcs | bcs | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_bcs_10u` | tb4_stretch | ss | 125 | wcs | bcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_bcs_10u` | tb4_stretch | ss | 125 | wcs | bcs | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_bcs_10u` | tb4_stretch | ss | 125 | wcs | bcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_bcs_10u` | tb4_stretch | ss | 125 | wcs | bcs | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_bcs_10u` | tb4_stretch | ss | 125 | wcs | bcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_wcs_100u` | tb4 | ss | 125 | wcs | wcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_wcs_100u` | tb4 | ss | 125 | wcs | wcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_wcs_100u` | tb4 | ss | 125 | wcs | wcs | ESD.6 pdrv \|VGD\| r | 3.584 V | <= 3.3 V |
| `tb4_ss_125C_wcs_wcs_100u` | tb4 | ss | 125 | wcs | wcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_wcs_100u` | tb4 | ss | 125 | wcs | wcs | ESD.6 ndrv \|VGS\| r | 3.584 V | <= 3.3 V |
| `tb4_ss_125C_wcs_wcs_100u` | tb4 | ss | 125 | wcs | wcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_wcs_100u` | tb4 | ss | 125 | wcs | wcs | ESD.6 ndrv \|VGD\| r | 3.584 V | <= 3.3 V |
| `tb4_ss_125C_wcs_wcs_100u` | tb4 | ss | 125 | wcs | wcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_wcs_10u` | tb4_stretch | ss | 125 | wcs | wcs | \|discharge-channel current\| 0-100 us | 30.99 mA | <= 100 uA |
| `tb4_ss_125C_wcs_wcs_10u` | tb4_stretch | ss | 125 | wcs | wcs | ESD.6 clamp \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_wcs_10u` | tb4_stretch | ss | 125 | wcs | wcs | ESD.6 clamp \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_wcs_10u` | tb4_stretch | ss | 125 | wcs | wcs | ESD.6 pdrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_wcs_10u` | tb4_stretch | ss | 125 | wcs | wcs | ESD.6 pdrv \|VGD\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_wcs_10u` | tb4_stretch | ss | 125 | wcs | wcs | ESD.6 ndrv \|VGS\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_wcs_10u` | tb4_stretch | ss | 125 | wcs | wcs | ESD.6 ndrv \|VGS\| h | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_wcs_10u` | tb4_stretch | ss | 125 | wcs | wcs | ESD.6 ndrv \|VGD\| r | 3.63 V | <= 3.3 V |
| `tb4_ss_125C_wcs_wcs_10u` | tb4_stretch | ss | 125 | wcs | wcs | ESD.6 ndrv \|VGD\| h | 3.63 V | <= 3.3 V |

## Measured failures against proposed limits, and proposed corrections

- **TB.3, ESD.6 after the pulse window**: ESD.6 clamp \|VGD\| p up to 3.459 V; ESD.6 pdrv \|VGD\| p up to 3.495 V; ESD.6 ndrv \|VGS\| p up to 3.431 V; ESD.6 ndrv \|VGD\| p up to 3.495 V, against 3.3 V, in 9 of 9 runs. The window ends at 110 ns while the rail is still at its pulse peak and the timer node, charged through the timer resistor during the pulse, sits above standby for a few RC (about 1 us) afterwards; the driver's NMOS gate is that node. Proposed correction: let the ESD.6 pulse allowance cover the trigger network's recovery, a few RC after the pulse, or give the timer node a post-window limit of its own.
- **TB.4, ESD.6 on a differential that follows the rail**: ESD.6 clamp \|VGD\| r up to 3.63 V; ESD.6 clamp \|VGD\| h up to 3.63 V; ESD.6 pdrv \|VGD\| r up to 3.6 V; ESD.6 pdrv \|VGD\| h up to 3.63 V; ESD.6 ndrv \|VGS\| r up to 3.6 V; ESD.6 ndrv \|VGS\| h up to 3.63 V; ESD.6 ndrv \|VGD\| r up to 3.6 V; ESD.6 ndrv \|VGD\| h up to 3.63 V, against 3.3 V, in 27 of 27 runs. These peaks are within 0.1 V of the 3.63 V rail. Proposed correction: review the ESD.6 limit for a differential taken across the supply, or cap the SUP.2 high rail at 3.30 V for the ramp.

- **NC.2, clamp hold-on, as the plan defines it** (trigger resistor x 100; TB.3, largest |supply current| 5-6 us; the recovery-leakage check must fail): the check fails, the fault is detected, in 0 of the 9 faulted runs that came back with the check (9 planned). The 5-6 us supply current is at most 54.91 pA in the faulted runs, against 16.54 nA in the healthy pairs that came back.
  Where it is not detected: on a powered rail the clamp releases when the rail returns to its standby voltage, whatever the timer; the driver's NMOS gate is the timer node, which sits at that voltage. Proposed correction: seed the hold-on as a release failure, not a timer failure.
  In the unpowered fixture the fault does not hold the clamp on either (tb1long_nc2: gate 284.1 mV at 6 us, healthy 304.1 mV).
  With the driver pulldown open (nc2open) the 5-6 us current is 49.91 mA.
  In the [first record](../20261224T154500Z/record.md), TB.3 measured 37.28 pA at 5-6 us for `nc2_tt_25C_typ_typ`, below the 100 nA limit. TB.3 did not detect the seeded timer fault there.

- **Feed-forward capacitor (a builder addition to ESD.2)**: with it reduced to a nominal 24 fF the TB.3 rail peaks at 5.146 V (worst of 9), against 4.694 V with the 5.1 pF capacitor of the cell. ESD.2 names a resistor, a capacitor and an inverter; the record puts the second capacitor to #17 to ratify or reject.

## Model limitations (section 6.1, PVT.5, ESD.10)

- The `sg13_hv` models describe normal operation and forward conduction. They do not reproduce snapback, second breakdown or thermal failure, so nothing here is a failure current, an HBM or CDM pass level, or latch-up immunity under a JESD78 test (ESD.10, LU.4). TB.1 measures discharge path charge and peak rail and device voltages during the applied pulse. TB.3 also measures recovery leakage on the powered rail.
- The ESD.4 stimulus peaks at 1.3 A over a 110 ns pulse window. The model has no transient safe-operating area; ESD.5 and the pulse allowance of ESD.6 are provisional budgets.
- The models are skewed-mean corner sections; process and mismatch are never drawn together (`cornerMOShv.lib` header). The Monte Carlo here is local mismatch only.
- The ESD diodes have no corner and no mismatch model; the clamp has none, so no corner result speaks to diode spread (PVT.5). The bond pad has no model; the clamp cell has no pad.
- Breakdown voltages are process-control parameters; ESD.7 uses the published minimum as a design bound and nothing else.

## Tool and harness findings

- **Seeding (MC.5).** On ngspice-47 a `setseed` in `.spiceinit`, an `.options seed=` card and a control-block `setseed` without a re-parse all leave the instance-parameter `agauss` draws of the `_mismatch` sections unseeded (three runs of one seed gave three values, observed before the first record, `20261224T154500Z`). `setseed <seed>` followed by `reset` is the committed procedure. Every planned replay reproduced the reported measurements, and the plain controls were invariant. `setseed` followed by `source` of the deck, the wording of MC.5, cannot load the PDK libraries on this build: a deck sourced from a control block resolves models before the subcircuit bodies that define them.
- **Voltage-source currents.** `save all` keeps node voltages only; a deck that reads `i(vsense)` must list `vsense#branch` in its `.save` card, and a source named like `V1` loses its branch vector altogether.
- **`cap_cmim` corners.** The pinned `cornerCAP.lib` scales both the area and the perimeter coefficient (`cap_carea` and `cap_cpara`, 0.9 / 1.1); PVT.4's rationale says the perimeter coefficient is fixed. `cap_cmim` reads `cap_carea` through `cmim_core` and nothing else, so the capacitor itself moves by the stated +/-10 %.

## Raw evidence

- `manifest.json`: the DUT and spec digests, git head, seed base and every deck's sha256. `results.json` holds its sha256 and header fields, not a second copy.
- `results.json`: every unit's point, status, measurements, per-check outcomes and the harness extractor values from its returned trace; the Monte Carlo digests.
- `klt/<group>.report.json.gz`: the `klt sim` envelopes (unit status, deck digests, worker environment, job ids).
- `klt/<group>.request.json[.gz]`: the deck-list requests as submitted.
- `klt/<group>.submit.txt`: every submit attempt, each under its `=== <UTC time> submit <group>` header, with the fleet's refusals as it printed them.
- `klt/<group>.attach.txt`: the output of the `--attach` that collected the group.
- `klt/mc.attach.txt`, `klt/mc.report.json.gz`, `klt/mc.submit.txt`, `klt/tb4.attach.txt`, `klt/tb4.report.json.gz`, `klt/tb4.submit.txt`: byte-for-byte copies of record `20261226T061128Z`'s, their sha256 under `sources` in `results.json`. The submit attempts counted above for tb4 and mc are that record's.
- `traces/tb4_tt_25C_typ_typ_100u.csv.gz`, `traces/tb4_tt_25C_typ_typ_10u.csv.gz`: the traces record `20261226T061128Z` committed for its representative decks of those groups, carried unchanged.
- `decks/`: representative bench decks and the DUT file.
- MC res_typ (§7.1): [`mc_mm_typ_s0000.spice`](decks/mc_mm_typ_s0000.spice), worker log `mc_mm_typ_s0000/stdout.bin` unavailable in this record.
- MC res_bcs (§7.1): [`mc_mm_bcs_s0000.spice`](decks/mc_mm_bcs_s0000.spice), worker log `mc_mm_bcs_s0000/stdout.bin` unavailable in this record.
- MC res_wcs (§7.1): [`mc_mm_wcs_s0000.spice`](decks/mc_mm_wcs_s0000.spice), worker log `mc_mm_wcs_s0000/stdout.bin` unavailable in this record.
- `traces/`: the returned resampled trace of one representative unit per kind (one time/value column pair per vector, in deck order). TB.4 writes five pairs for rail voltage, clamp-gate voltage, timer-node voltage, discharge-channel current and supply current.

