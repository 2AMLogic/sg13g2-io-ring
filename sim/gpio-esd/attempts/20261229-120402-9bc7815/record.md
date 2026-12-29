# Analog pad TB.2 batch submission, 2026-12-29

**No transients ran.** At 12:04:02 UTC the submitter invoked `klt sim` for each
pad with `--backend batch --wait-for-capacity 600`. Both uploads exited before
fleet admission. The submitter had no `batch-runner-submit` profile. No worker
returned a report, so TB.2 and NC.3 remain unmeasured for both pads.

Each request contains 54 healthy decks (three process/temperature pairs × nine
R/C pairs × two polarities) and 54 matching clamp-width controls. Each klt dry
run reported `valid` with 108 units, 110 staged files and an empty warnings
list. The job IDs below were allocated on the submitter. Both live submissions
exited 1. The linked logs give the upload diagnostic.

| Submitted request | Job ID and log | SHA-256 of uncompressed request |
|---|---|---|
| [io_ana](io_ana.request.json.gz) | [klt-sim-9be11fa7b03a](io_ana.txt) | `4831489325db42d8abee16802d01346de6f8e4ef0e15757a0568683738255fae` |
| [io_ana_lc](io_ana_lc.request.json.gz) | [klt-sim-eae4c9735d93](io_ana_lc.txt) | `9abcbb9861f72880c7f844e04d9a0ef6003bbad8e3a8e54c37a103ad76860fee` |

## Reproducing the requests

The decks came from commit `9bc78157405a243d60637cbf002b0d108b87c279`.
At that revision, run `ESD_CELL=io_ana sim/gpio-esd/run.sh gen` and repeat with
`ESD_CELL=io_ana_lc`. Each manifest gives the SHA-256 of every deck.

| Netlist | SHA-256 |
|---|---|
| `design/io_ana.spice` | `6b1a3bbb555f21b76957fcf900105c3635633c041a4633872fa271d0b03696de` |
| `design/io_ana_lc.spice` | `14947b314ba85df6a6c30abbddf2d608b28bdbb2c6359f7c6ecaa50d31d54dd7` |
| `design/io_clamp_vddio.spice` | `2d74972a9da25b0622a9f348f18c57fbb4b7977e7db3535cf0bdccc32c21d594` |

The submitter used klt 0.10.0 and AWS CLI 1.46.3. Both requests name
`ihp-sg13g2` release `0.3.0` and select `dio_tt` in each deck. There is no
worker PDK stamp or ngspice version for this attempt.

Spec §6.1 applies to any later transient record. IHP characterizes the antenna
diodes for reverse bias, and the upper `dpantenna` omits forward bipolar action.
Forward pulse-current division and pad peaks are model estimates without
high-current validation.
