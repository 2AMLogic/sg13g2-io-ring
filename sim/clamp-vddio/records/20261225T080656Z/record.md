# 20261225T080656Z: io_clamp_vddio exploratory benches (issue #41)

**Status**: EXPLORATORY. Measured against the proposed rows of `spec/io-ring.md` under the operator ruling of 2026-12-24 on #17 (design and simulation may start on the proposed rows; nothing is accepted until #17 ratifies them). Pre-silicon simulation only: no cell is ESD-rated or qualified, no HBM level and no CDM target is claimed (ESD.10, section 6.1).

**Completeness**: INCOMPLETE. Units received by kind: {"tb1": "0 of 135", "nc3": "0 of 3", "tb1long": "0 of 1", "nc2_unpowered": "0 of 1", "tb3": "0 of 9", "nc2": "0 of 9", "nc2open": "0 of 1", "tb3_nocff": "0 of 9", "tb4": "0 of 27", "tb4_stretch": "0 of 27", "esd9": "0 of 3"}, Monte Carlo 0 of 7218. 7443 planned unit(s) did not come back. Units that came back without a passing status, a measurement or a trace: none. Per the issue, a missing point, trace or control fails the milestone; the tables below hold what was measured.

**Evidence class**: no fleet job is part of this record; it is not evidence for #17.

**Fleet submits** (`klt sim --backend batch --submit-only --wait-for-capacity 600`), counted from `klt/<group>.submit.txt`: tb1: 9 submit attempt(s), 9 log line(s) reporting `batch_no_capacity`, no report; tb3: 10 submit attempt(s), 7 log line(s) reporting `batch_no_capacity`, no report; tb4: 9 submit attempt(s), 3 log line(s) reporting `batch_no_capacity`, no report; esd9: 10 submit attempt(s), 6 log line(s) reporting `batch_no_capacity`, no report; mc: 57 submit attempt(s), 1 log line(s) reporting `batch_no_capacity`, 1 attempt(s) refused before submission by the client's job-ceiling check, 224 log line(s) reporting a shard's launch outcome as unknown, no report.

Every missing or unusable unit is named, with its backend error, in `missing.json`.

| Bench | Units | Every check met | Over a proposed limit |
|---|---|---|---|
| TB.1 esd_rail, unpowered clamp | 0 | 0 | 0 |
| TB.3 esd_rail_powered, recovery | 0 | 0 | 0 |
| TB.4 pwr_ramp, false trigger | 0 | 0 | 0 |
| ESD.9 standby | 0 | 0 | 0 |
| ESD.9 mismatch Monte Carlo | 0 | 0 | see the Monte Carlo section |

## Identification

- **Record id**: 20261225T080656Z
- **Specification revision**: `spec/io-ring.md` sha256 `dfd8bc98dd7c0f5303f23f57abc4a5fe379941a7d188724d0164835793398ca0` at `39465b7fb2064ae3b8f39b53f3022e001844517b` (PR #19 partial ratification merged; circuit topology, electrical limits, passive-corner coverage, MC.5, the section 8 fixtures and limits and the section 8.1 controls proposed).
- **DUT netlist**: `design/io_clamp_vddio.spice` sha256 `2d74972a9da25b0622a9f348f18c57fbb4b7977e7db3535cf0bdccc32c21d594`; every deck's sha256 is in `manifest.json`, and one deck per kind is under `decks/`.
- **Simulator**: none; no unit of this record ran.
- **PDK**: IHP-Open-PDK release 0.3.0 (commit 5cccb161f7492697cfa52eb14dc03beb00bdca9e, `sim/pdk.json`), variant `ihp-sg13g2`, model files cornerMOSlv.lib, cornerMOShv.lib, cornerRES.lib, cornerCAP.lib. No fleet worker observed it.
- **OSDI**: `psp103.osdi`, `psp103_nqs.osdi`, `r3_cmc.osdi`, `mosvar.osdi` of the pinned release, loaded by `pre_osdi` in every deck (the four files of the PDK's own `.spiceinit`).
- **Fleet jobs**: none
- **Seed base**: 20261224 (seed = SEED_BASE + draw index, MC.5); 1200 draws per resistor corner.

## Commands

```
export CLAMP_RECORD=$PWD/sim/clamp-vddio/records/<id>
sim/clamp-vddio/run.sh gen
sim/clamp-vddio/run.sh submit <group>   # tb1 tb3 tb4 esd9 mc
#   klt sim <gen>/<group>.request.json --backend batch --submit-only --wait-for-capacity 600 \
#       --max-concurrent-jobs 6 -o <out>/<group>      (mc also: --max-units-per-job 1805)
sim/clamp-vddio/run.sh collect          # parses, evaluates, renders record.md
```

## TB.1 esd_rail, unpowered clamp

135 points (5 process x 3 temperatures x 3 resistor x 3 capacitor corners, PVT.4) and the paired NC.3 runs at the three named process-temperature points with res_typ / cap_typ.

0 of 0 healthy units meet every check.

| check | limit | worst | at | pass / total | failing points |
|---|---|---|---|---|---|

## TB.3 esd_rail_powered, recovery

tt_25C_nn with each of the nine PVT.4 R/C pairs, each paired with its NC.2 run (timer resistor x 100); one run with the feed-forward capacitor reduced to a nominal 24 fF (tb3_nocff) per pair, and one NC.2 run with the driver pulldown open (nc2open).

0 of 0 healthy units meet every check.

| check | limit | worst | at | pass / total | failing points |
|---|---|---|---|---|---|

## TB.4 pwr_ramp, false trigger

tt at 25 C, ff at -40 C and ss at 125 C, each with the nine PVT.4 R/C pairs: the 100 us ramp (tb4) and, reported separately, the 10 us stretch ramp (tb4_stretch).

0 of 0 healthy units meet every check.

| check | limit | worst | at | pass / total | failing points |
|---|---|---|---|---|---|

## ESD.9 standby

tt_25C_nn at res_typ, res_bcs and res_wcs with cap_typ, plain sections, after 100 us.

0 of 0 healthy units meet every check.

| check | limit | worst | at | pass / total | failing points |
|---|---|---|---|---|---|

## ESD.9 mismatch Monte Carlo (MC.1-MC.7) and NC.5

Sections per MC.2: `mos_tt_mismatch` of both MOS libraries and `res_<corner>_mismatch`; `cap_typ` stays plain. Witness biases: each MOS copy at VDS = VGS = 3.30 V (PMOS VSD = VSG = 3.30 V), body at its rail; the trigger `rppd` with 1.0 V across it. Each unit solves the whole-clamp standby transient to 100 us and, separately, the witnesses at a fixed operating point, both after `setseed <seed>` and `reset` (the re-parse that pins the draws on ngspice-47).

| corner | mode | draws | all within 100 nA | standby current mean / sigma / max | witnesses min != max | replays identical |
|---|---|---|---|---|---|---|
| res_typ | mm | 0 | 0 | n/a | no result (0 draws) | no result (0 of 3 replays) |
| res_typ | plain | 0 | 0 | n/a | no result (0 draws) | no result (0 of 3 replays) |
| res_bcs | mm | 0 | 0 | n/a | no result (0 draws) | no result (0 of 3 replays) |
| res_bcs | plain | 0 | 0 | n/a | no result (0 draws) | no result (0 of 3 replays) |
| res_wcs | mm | 0 | 0 | n/a | no result (0 draws) | no result (0 of 3 replays) |
| res_wcs | plain | 0 | 0 | n/a | no result (0 draws) | no result (0 of 3 replays) |

| corner | NC.5 plain, every seed identical | mm witnesses all vary | replays identical | point |
|---|---|---|---|---|
| res_typ | no result (0 of 1200 draws) | no result (0 draws) | no result (0 of 3 replays) | NOT met |
| res_bcs | no result (0 of 1200 draws) | no result (0 draws) | no result (0 of 3 replays) | NOT met |
| res_wcs | no result (0 of 1200 draws) | no result (0 draws) | no result (0 of 3 replays) | NOT met |

Witness digests (mean / sigma / min / max over the draws that met the limit):



Per-draw values, witnesses and the replays are in `results.json`.

## Negative controls (section 8.1)

A control counts only on the check section 8.1 names for it. A fault that trips another check, or none, has escaped the check it was seeded for; that is recorded as such.

| control | seeded fault | the check it must fail | faulted | healthy pair | outcome |
|---|---|---|---|---|---|
| nc3 `nc3_tt_25C_typ_typ` | clamp width / 10 | NC.3 ESD.5 rail peak 0-110 ns | no result | - | INVALID |
| nc3 `nc3_ff_m40C_typ_typ` | clamp width / 10 | NC.3 ESD.5 rail peak 0-110 ns | no result | - | INVALID |
| nc3 `nc3_ss_125C_typ_typ` | clamp width / 10 | NC.3 ESD.5 rail peak 0-110 ns | no result | - | INVALID |
| nc2_unpowered `tb1long_nc2_tt_25C_typ_typ` | timer resistor x 100, unpowered, to 10 us (information) | none: the gate at 6 us | no result | - | INVALID |
| nc2 `nc2_tt_25C_typ_typ` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | no result | - | INVALID |
| nc2open `nc2open_tt_25C_typ_typ` | driver pulldown open | NC.2 (pulldown open) recovery leakage, largest \|supply current\| 5-6 us | no result | - | INVALID |
| nc2 `nc2_tt_25C_typ_bcs` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | no result | - | INVALID |
| nc2 `nc2_tt_25C_typ_wcs` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | no result | - | INVALID |
| nc2 `nc2_tt_25C_bcs_typ` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | no result | - | INVALID |
| nc2 `nc2_tt_25C_bcs_bcs` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | no result | - | INVALID |
| nc2 `nc2_tt_25C_bcs_wcs` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | no result | - | INVALID |
| nc2 `nc2_tt_25C_wcs_typ` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | no result | - | INVALID |
| nc2 `nc2_tt_25C_wcs_bcs` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | no result | - | INVALID |
| nc2 `nc2_tt_25C_wcs_wcs` | timer resistor x 100 | recovery leakage, largest \|supply current\| 5-6 us | no result | - | INVALID |
| NC.5 | mismatch sections replaced by plain | every seed identical | no result for 3609 planned unit(s) | - | INVALID |

## Every value over a proposed limit

None among the units held here.

## Measured failures against proposed limits, and proposed corrections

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
- `klt/<group>.request.json[.gz]`: the deck-list requests as submitted.
- `decks/`: one deck per kind and the DUT file as run.

