# `io_ana_lc` TB.2 submission, 2026-12-30

**No transients ran.** At 01:51 UTC the upload stopped with
`batch_launch_credentials`. The submitter on `loom-crew-2` (session hostname
`0c63b1b2cc0b`) lacked the configured AWS profile `batch-runner-submit`.
klt allocated the ID `klt-sim-3358fcebdbbd` locally. The request never reached
the fleet queue, so there was no job to cancel and fleet capacity is unknown.
[Submission log](io_ana_lc.txt)

The request came from `ESD_CELL=io_ana_lc sim/gpio-esd/run.sh gen` at commit
`58d1190b9a0ca55a34fb46eb6dd287a68760cbde`. A first invocation stopped
before upload because klt could not locate the provisioner. With
`KLT_BATCH_PROVISION_SCRIPT` set and fresh scratch, `run.sh run 4800`
exited 1 at the upload. The client was klt `0.10.17.dev8+gc4c4de3cab1d.dirty`
with AWS CLI `1.46.3`. The request pins IHP SG13G2 `0.3.0`. There is no
worker PDK stamp or ngspice version for this attempt.

The dry run validated 108 units and 110 staged files. For each polarity, the
request pairs 27 healthy decks with 27 clamp-width controls. Its bytes match
the [archived request](../20261229-120402-9bc7815/io_ana_lc.request.json.gz)
(SHA-256 `9abcbb9861f72880c7f844e04d9a0ef6003bbad8e3a8e54c37a103ad76860fee`).
The [pad and clamp netlist hashes](../20261229-120402-9bc7815/record.md#reproducing-the-requests)
also match.

TB.2 remains unmeasured for both polarities. NC.3 has no healthy/control pair
to grade. A retry needs a submitter with the named profile. When measurements
are available, spec §6.1 limits their interpretation. The pinned antenna
diode models lack high-current forward validation, and the upper
`dpantenna` omits forward bipolar action.
