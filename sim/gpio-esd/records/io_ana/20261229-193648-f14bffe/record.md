# 20261229-193648-f14bffe

**Status**: FAIL (exploratory: limits are proposed)
**Experiment**: TB.2 `esd_pad`, `io_ana` with `io_clamp_vddio`, unpowered, one ESD.4 pulse at `PAD` in each polarity; NC.3
**Record time (UTC)**: 20261229-193648
**Spec revision**: `spec/io-ring.md` at `bc94762` (sha256 `dfd8bc98dd7c0f5303f23f57abc4a5fe379941a7d188724d0164835793398ca0`; limits proposed, DR-0001 partial ratification for stimuli and methods)
**DUT**: `design/io_ana.spice` sha256 `6b1a3bbb555f21b76957fcf900105c3635633c041a4633872fa271d0b03696de`; `design/io_clamp_vddio.spice` sha256 `2d74972a9da25b0622a9f348f18c57fbb4b7977e7db3535cf0bdccc32c21d594`
**Repo commit**: `f14bffe`; klt `0.10.9`; ngspice `47`; PDK release pin `0.3.0`, worker stamp `{"variant": "ihp-sg13g2", "root": "/opt/pdk", "stamp_scheme": "store-version-sha256", "stamp_sha256": "550613537fc488f3b372af74a4001879f012c8465b816f1b85c6d3446b2cfb49", "stamp_text": "store:0.3.0", "models_staged": false, "stamp_scope": "image", "install": {"sha256": "db6e037261ae9fa06b4c4e55f68e11ade71d1adf43c3a02e9c8be6bedd415342", "version": "0.3.0", "via": null, "synced": null}, "store_layout": "flat"}`; OSDI `psp103.osdi, psp103_nqs.osdi, r3_cmc.osdi, mosvar.osdi`
**Fleet jobs**: `klt-sim-01d66548e6f1` (c7i.4xlarge, failed, runner klt `0.10.9`)
**Claim**: FAILED: positive: ESD.11 PAD maximum 0-110 ns.
**No ESD rating is claimed** (ESD.10).

## Commands

```
export ESD_CELL=io_ana
sim/gpio-esd/run.sh gen
sim/gpio-esd/run.sh run [WAIT_S]
sim/gpio-esd/run.sh collect
```

Corners: (`tt`, 25 °C), (`ss`, 125 °C), (`ff`, −40 °C), each at the nine `res_*` × `cap_*` pairs, both polarities (54 runs); diodes `dio_tt` (PVT.5). Representative decks are under `decks/`, every deck's SHA-256 is in `manifest.json`, `results.json` holds each run's checks and `measurements.json.gz` every `m_` value of every run, the terminal extrema of each device among them.

Runs complete to 1 µs: 10 of 54.

Each unit's engine timeout is 300 s and the job's stated wall bound is 2400 s (`batch.job_timeout_s`); the units of a job run concurrently, sixteen at a time.

An incomplete transient fails the bench. Its stress-window values grade nothing:

- `io_ana_tb2_pos_tt_25C_typ_typ`: stops at 732.8 ns (`timestep too small` at 732.8 ns on `vssio#branch`)
- `io_ana_tb2_pos_tt_25C_typ_bcs`: stops at 611.0 ns (`timestep too small` at 611.0 ns on `a`)
- `io_ana_tb2_pos_tt_25C_typ_wcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns on `a`)
- `io_ana_tb2_pos_tt_25C_bcs_typ`: stops at 875.6 ns (`timestep too small` at 875.6 ns)
- `io_ana_tb2_pos_tt_25C_bcs_bcs`: stops at 614.7 ns (`timestep too small` at 614.7 ns on `a`)
- `io_ana_tb2_pos_tt_25C_bcs_wcs`: stops at 733.6 ns (`timestep too small` at 733.6 ns)
- `io_ana_tb2_pos_tt_25C_wcs_typ`: stops at 199.0 ns (`timestep too small` at 199.0 ns on `a`)
- `io_ana_tb2_pos_tt_25C_wcs_wcs`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_tb2_pos_ss_125C_typ_typ`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_tb2_pos_ss_125C_typ_bcs`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_tb2_pos_ss_125C_typ_wcs`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_tb2_pos_ss_125C_bcs_typ`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_tb2_pos_ss_125C_bcs_bcs`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_tb2_pos_ss_125C_bcs_wcs`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_tb2_pos_ss_125C_wcs_typ`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_tb2_pos_ss_125C_wcs_bcs`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_tb2_pos_ss_125C_wcs_wcs`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_tb2_neg_tt_25C_typ_typ`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_tb2_neg_tt_25C_typ_bcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns on `a`)
- `io_ana_tb2_neg_tt_25C_typ_wcs`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_tb2_neg_tt_25C_bcs_typ`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_tb2_neg_tt_25C_bcs_bcs`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_tb2_neg_tt_25C_bcs_wcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns on `padf`)
- `io_ana_tb2_neg_tt_25C_wcs_typ`: stops at 110.0 ns (`timestep too small` at 110.0 ns on `a`)
- `io_ana_tb2_neg_tt_25C_wcs_bcs`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_tb2_neg_tt_25C_wcs_wcs`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_tb2_neg_ss_125C_typ_typ`: stops at 110.0 ns (`timestep too small` at 110.0 ns)
- `io_ana_tb2_neg_ss_125C_typ_bcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns)
- `io_ana_tb2_neg_ss_125C_typ_wcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns)
- `io_ana_tb2_neg_ss_125C_bcs_typ`: stops at 110.0 ns (`timestep too small` at 110.0 ns on `a`)
- `io_ana_tb2_neg_ss_125C_bcs_bcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns)
- `io_ana_tb2_neg_ss_125C_bcs_wcs`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_tb2_neg_ss_125C_wcs_typ`: stops at 110.0 ns (`timestep too small` at 110.0 ns on `padf`)
- `io_ana_tb2_neg_ss_125C_wcs_bcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns)
- `io_ana_tb2_neg_ss_125C_wcs_wcs`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_tb2_neg_ff_m40C_typ_typ`: stops at 110.0 ns (`timestep too small` at 110.0 ns)
- `io_ana_tb2_neg_ff_m40C_typ_bcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns on `d.xdut.xdpu2.d3#internal`)
- `io_ana_tb2_neg_ff_m40C_typ_wcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns on `a`)
- `io_ana_tb2_neg_ff_m40C_bcs_typ`: stops at 110.0 ns (`timestep too small` at 110.0 ns)
- `io_ana_tb2_neg_ff_m40C_bcs_bcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns on `padf`)
- `io_ana_tb2_neg_ff_m40C_bcs_wcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns on `padf`)
- `io_ana_tb2_neg_ff_m40C_wcs_typ`: stops at 110.0 ns (`timestep too small` at 110.0 ns on `a`)
- `io_ana_tb2_neg_ff_m40C_wcs_bcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns)
- `io_ana_tb2_neg_ff_m40C_wcs_wcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns)
- `io_ana_nc3_pos_tt_25C_typ_bcs`: stops at 701.8 ns (`timestep too small` at 701.8 ns)
- `io_ana_nc3_pos_tt_25C_bcs_typ`: stops at 613.0 ns (`timestep too small` at 613.0 ns on `a`)
- `io_ana_nc3_pos_tt_25C_bcs_bcs`: stops at 739.1 ns (`timestep too small` at 739.1 ns)
- `io_ana_nc3_pos_tt_25C_bcs_wcs`: stops at 716.0 ns (`timestep too small` at 716.0 ns on `a`)
- `io_ana_nc3_pos_tt_25C_wcs_typ`: stops at 110.0 ns (`timestep too small` at 110.0 ns on `padf`)
- `io_ana_nc3_pos_tt_25C_wcs_bcs`: stops at 724.7 ns (`timestep too small` at 724.7 ns)
- `io_ana_nc3_pos_tt_25C_wcs_wcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns)
- `io_ana_nc3_pos_ss_125C_typ_typ`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_nc3_pos_ss_125C_typ_bcs`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_nc3_pos_ss_125C_typ_wcs`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_nc3_pos_ss_125C_bcs_typ`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_nc3_pos_ss_125C_bcs_bcs`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_nc3_pos_ss_125C_bcs_wcs`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_nc3_pos_ss_125C_wcs_typ`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_nc3_pos_ss_125C_wcs_bcs`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_nc3_pos_ss_125C_wcs_wcs`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_nc3_pos_ff_m40C_typ_bcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns on `d.xdut.xdsl.d3#internal`)
- `io_ana_nc3_pos_ff_m40C_wcs_bcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns on `padf`)
- `io_ana_nc3_neg_tt_25C_typ_typ`: stops at 110.0 ns (`timestep too small` at 110.0 ns)
- `io_ana_nc3_neg_tt_25C_typ_bcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns)
- `io_ana_nc3_neg_tt_25C_typ_wcs`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_nc3_neg_tt_25C_bcs_typ`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_nc3_neg_tt_25C_bcs_bcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns on `a`)
- `io_ana_nc3_neg_tt_25C_bcs_wcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns)
- `io_ana_nc3_neg_tt_25C_wcs_typ`: stops at 110.0 ns (`timestep too small` at 110.0 ns on `a`)
- `io_ana_nc3_neg_tt_25C_wcs_bcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns)
- `io_ana_nc3_neg_tt_25C_wcs_wcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns on `a`)
- `io_ana_nc3_neg_ss_125C_typ_typ`: stops at 110.0 ns (`timestep too small` at 110.0 ns)
- `io_ana_nc3_neg_ss_125C_typ_bcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns on `padf`)
- `io_ana_nc3_neg_ss_125C_typ_wcs`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_nc3_neg_ss_125C_bcs_typ`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_nc3_neg_ss_125C_bcs_bcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns on `a`)
- `io_ana_nc3_neg_ss_125C_bcs_wcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns)
- `io_ana_nc3_neg_ss_125C_wcs_typ`: stops at 110.0 ns (`timestep too small` at 110.0 ns)
- `io_ana_nc3_neg_ss_125C_wcs_bcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns on `a`)
- `io_ana_nc3_neg_ss_125C_wcs_wcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns on `vssio#branch`)
- `io_ana_nc3_neg_ff_m40C_typ_typ`: stops at 110.0 ns (`timestep too small` at 110.0 ns)
- `io_ana_nc3_neg_ff_m40C_typ_bcs`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_nc3_neg_ff_m40C_typ_wcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns)
- `io_ana_nc3_neg_ff_m40C_bcs_typ`: stops at 110.0 ns (`timestep too small` at 110.0 ns on `a`)
- `io_ana_nc3_neg_ff_m40C_bcs_bcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns)
- `io_ana_nc3_neg_ff_m40C_bcs_wcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns)
- `io_ana_nc3_neg_ff_m40C_wcs_typ`: stops at 110.0 ns (`timestep too small` at 110.0 ns)
- `io_ana_nc3_neg_ff_m40C_wcs_bcs`: did not finish (killed at the 300 s unit timeout; missing `out/trace.csv`)
- `io_ana_nc3_neg_ff_m40C_wcs_wcs`: stops at 110.0 ns (`timestep too small` at 110.0 ns)

## Positive stress

| Check | Worst | Limit | Margin | Worst at | Failing runs | Verdict |
|---|---|---|---|---|---|---|
| path charge, upper primary diode | 37.85 nC | 35.75 nC | +2.097 nC | `ff_m40C_res_bcs_cap_typ` | 0 of 10 | incomplete |
| path charge, clamp channel | 40.36 nC | 35.75 nC | +4.614 nC | `ff_m40C_res_wcs_cap_typ` | 0 of 10 | incomplete |
| ESD.5 rail peak 0-110 ns | 2.113 V | 4 V | +1.887 V | `tt_25C_res_wcs_cap_bcs` | 0 of 10 | incomplete |
| ESD.11 PAD maximum 0-110 ns | 1380 V | 5 V | -1375 V | `tt_25C_res_wcs_cap_bcs` | 10 of 10 | FAIL |
| ESD.6 sg13_hv gate, 0-110 ns | 2.094 V | 4 V | +1.906 V | `tt_25C_res_wcs_cap_bcs`, `xclamp.xclamp vgs` | 0 of 10 | incomplete |
| ESD.6 sg13_hv gate, 110 ns-1 us | 0.787 V | 3.3 V | +2.513 V | `tt_25C_res_wcs_cap_bcs`, `xclamp.xclamp vgs` | 0 of 10 | incomplete |
| ESD.7 sg13_hv |VDS| | 2.113 V | 5.3 V | +3.187 V | `tt_25C_res_wcs_cap_bcs`, `xclamp.xclamp vds` | 0 of 10 | incomplete |

## Negative stress

| Check | Worst | Limit | Margin | Worst at | Failing runs | Verdict |
|---|---|---|---|---|---|---|

## Pulse, pad, protected node and rails (0–110 ns, min / max over completed runs)

| Polarity | Runs | Delivered (nC) | `PAD` (V) | `A` (V) | `VDDIO`−`VSSIO` (V) |
|---|---|---|---|---|---|
| positive | 10 | 71.50 | -0.000 / 1379.760 | -0.000 / 1337.350 | -0.000 / 2.113 |
| negative | 0 | — | — | — | — |

Delivered charge is signed into `PAD`. The passive pad has no MOS or output drivers. Only the three clamp HV MOS devices contribute to ESD.6 and ESD.7. ESD.8 (LV gates) is inapplicable. The unconnected core rails have no device terminals and no simulated differential. Pin `A` is unloaded.

## Negative control NC.3 (clamp width ÷ 10)

| Polarity | Point | Rail peak healthy → faulted (V) | Voltage checks the healthy run passes and the fault fails | Checks the healthy run fails | Outcome |
|---|---|---|---|---|---|
| positive | `tt_25C_res_typ_cap_typ` | — | — | — | incomplete pair |
| positive | `tt_25C_res_typ_cap_bcs` | — | — | — | incomplete pair |
| positive | `tt_25C_res_typ_cap_wcs` | — | — | — | incomplete pair |
| positive | `tt_25C_res_bcs_cap_typ` | — | — | — | incomplete pair |
| positive | `tt_25C_res_bcs_cap_bcs` | — | — | — | incomplete pair |
| positive | `tt_25C_res_bcs_cap_wcs` | — | — | — | incomplete pair |
| positive | `tt_25C_res_wcs_cap_typ` | — | — | — | incomplete pair |
| positive | `tt_25C_res_wcs_cap_bcs` | — | — | — | incomplete pair |
| positive | `tt_25C_res_wcs_cap_wcs` | — | — | — | incomplete pair |
| positive | `ss_125C_res_typ_cap_typ` | — | — | — | incomplete pair |
| positive | `ss_125C_res_typ_cap_bcs` | — | — | — | incomplete pair |
| positive | `ss_125C_res_typ_cap_wcs` | — | — | — | incomplete pair |
| positive | `ss_125C_res_bcs_cap_typ` | — | — | — | incomplete pair |
| positive | `ss_125C_res_bcs_cap_bcs` | — | — | — | incomplete pair |
| positive | `ss_125C_res_bcs_cap_wcs` | — | — | — | incomplete pair |
| positive | `ss_125C_res_wcs_cap_typ` | — | — | — | incomplete pair |
| positive | `ss_125C_res_wcs_cap_bcs` | — | — | — | incomplete pair |
| positive | `ss_125C_res_wcs_cap_wcs` | — | — | — | incomplete pair |
| positive | `ff_m40C_res_typ_cap_typ` | 1.854 → 7.171 | ESD.5 rail peak 0-110 ns (7.171 V); ESD.6 sg13_hv gate, 0-110 ns (7.168 V) | 1 | detected, healthy run fails other checks |
| positive | `ff_m40C_res_typ_cap_bcs` | — | — | — | incomplete pair |
| positive | `ff_m40C_res_typ_cap_wcs` | 1.854 → 7.171 | ESD.5 rail peak 0-110 ns (7.171 V); ESD.6 sg13_hv gate, 0-110 ns (7.168 V) | 1 | detected, healthy run fails other checks |
| positive | `ff_m40C_res_bcs_cap_typ` | 1.854 → 7.171 | ESD.5 rail peak 0-110 ns (7.171 V); ESD.6 sg13_hv gate, 0-110 ns (7.168 V) | 1 | detected, healthy run fails other checks |
| positive | `ff_m40C_res_bcs_cap_bcs` | 1.854 → 7.171 | ESD.5 rail peak 0-110 ns (7.171 V); ESD.6 sg13_hv gate, 0-110 ns (7.168 V) | 1 | detected, healthy run fails other checks |
| positive | `ff_m40C_res_bcs_cap_wcs` | 1.854 → 7.171 | ESD.5 rail peak 0-110 ns (7.171 V); ESD.6 sg13_hv gate, 0-110 ns (7.168 V) | 1 | detected, healthy run fails other checks |
| positive | `ff_m40C_res_wcs_cap_typ` | 1.854 → 7.171 | ESD.5 rail peak 0-110 ns (7.171 V); ESD.6 sg13_hv gate, 0-110 ns (7.168 V) | 1 | detected, healthy run fails other checks |
| positive | `ff_m40C_res_wcs_cap_bcs` | — | — | — | incomplete pair |
| positive | `ff_m40C_res_wcs_cap_wcs` | 1.854 → 7.171 | ESD.5 rail peak 0-110 ns (7.171 V); ESD.6 sg13_hv gate, 0-110 ns (7.168 V) | 1 | detected, healthy run fails other checks |
| negative | `tt_25C_res_typ_cap_typ` | — | — | — | incomplete pair |
| negative | `tt_25C_res_typ_cap_bcs` | — | — | — | incomplete pair |
| negative | `tt_25C_res_typ_cap_wcs` | — | — | — | incomplete pair |
| negative | `tt_25C_res_bcs_cap_typ` | — | — | — | incomplete pair |
| negative | `tt_25C_res_bcs_cap_bcs` | — | — | — | incomplete pair |
| negative | `tt_25C_res_bcs_cap_wcs` | — | — | — | incomplete pair |
| negative | `tt_25C_res_wcs_cap_typ` | — | — | — | incomplete pair |
| negative | `tt_25C_res_wcs_cap_bcs` | — | — | — | incomplete pair |
| negative | `tt_25C_res_wcs_cap_wcs` | — | — | — | incomplete pair |
| negative | `ss_125C_res_typ_cap_typ` | — | — | — | incomplete pair |
| negative | `ss_125C_res_typ_cap_bcs` | — | — | — | incomplete pair |
| negative | `ss_125C_res_typ_cap_wcs` | — | — | — | incomplete pair |
| negative | `ss_125C_res_bcs_cap_typ` | — | — | — | incomplete pair |
| negative | `ss_125C_res_bcs_cap_bcs` | — | — | — | incomplete pair |
| negative | `ss_125C_res_bcs_cap_wcs` | — | — | — | incomplete pair |
| negative | `ss_125C_res_wcs_cap_typ` | — | — | — | incomplete pair |
| negative | `ss_125C_res_wcs_cap_bcs` | — | — | — | incomplete pair |
| negative | `ss_125C_res_wcs_cap_wcs` | — | — | — | incomplete pair |
| negative | `ff_m40C_res_typ_cap_typ` | — | — | — | incomplete pair |
| negative | `ff_m40C_res_typ_cap_bcs` | — | — | — | incomplete pair |
| negative | `ff_m40C_res_typ_cap_wcs` | — | — | — | incomplete pair |
| negative | `ff_m40C_res_bcs_cap_typ` | — | — | — | incomplete pair |
| negative | `ff_m40C_res_bcs_cap_bcs` | — | — | — | incomplete pair |
| negative | `ff_m40C_res_bcs_cap_wcs` | — | — | — | incomplete pair |
| negative | `ff_m40C_res_wcs_cap_typ` | — | — | — | incomplete pair |
| negative | `ff_m40C_res_wcs_cap_bcs` | — | — | — | incomplete pair |
| negative | `ff_m40C_res_wcs_cap_wcs` | — | — | — | incomplete pair |

NC.3: 0 of 54 pairs have a passing healthy run and a detected fault. Not met across the planned pairs.

Section 8.1 accepts a healthy run as evidence only if it meets its limits. Where the healthy run fails other checks, the control shows that the named check can tell the two apart, and it does not turn the healthy run into passing evidence.

## Model limitations (section 6.1)

- ESD diodes have no corner and no mismatch model.
- IHP describes `dantenna` and `dpantenna` as models for reverse bias. TB.2 forward-biases them. The upper `dpantenna` model omits forward bipolar action. **Current division and pad peaks here are model estimates without high-current validation.**
- The HV MOS models omit snapback and breakdown. The bond pad has no model.

## Findings

Each FAIL row above is recorded as a failure of its proposed limit. No limit is changed.

**Proposed correction for #17** (by decision record): the forward, high-current behaviour of the two antenna diodes needs a basis the pinned models do not give: measured or TLP data, or a documented forward model, with its own simulation-model decision. Until then TB.2 cannot distinguish a weak pad design from the model's series resistance.
