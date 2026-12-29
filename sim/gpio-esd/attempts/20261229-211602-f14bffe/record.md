# `io_ana_lc` TB.2 batch submission, 2026-12-29 (capacity refusals)

**No `io_ana_lc` transients ran.** TB.2 and NC.3 remain unmeasured on that pad.
The `io_ana` request, submitted the same day, did run
([record](../../records/io_ana/20261229-193648-f14bffe/record.md)).

Submitter `loom-crew-4`, klt 0.10.16.dev285+gf591fef18ab6, repo commit `f14bffe`,
with `sim/gpio-esd/run.sh gen` and `run.sh run <wait>`, a fresh scratch directory
each round. Every launch was refused at the fleet's shared vCPU budget or instance
cap, and no worker returned a report. Times are UTC and approximate.

| Round | From / to | Capacity wait | Job and log |
|---|---|---|---|
| 1 | 18:56 / 19:40 | 2400 s | [klt-sim-654cb1368ebe](io_ana_lc.round1.txt) |
| 2 | 19:42 / 20:34 | 3000 s | [klt-sim-f4a9a5753e1c](io_ana_lc.round2.txt) |
| 3 | 20:35 / 21:16 | 2400 s | [klt-sim-03a104975ffd](io_ana_lc.round3.txt) |

klt left each refused job queued. All three were then cancelled with
`klt sim <request> --cancel <job>`.

The three requests are byte-identical to the archived
[`io_ana_lc` request](../20261229-120402-9bc7815/io_ana_lc.request.json.gz)
(uncompressed SHA-256 `9abcbb9861f72880c7f844e04d9a0ef6003bbad8e3a8e54c37a103ad76860fee`),
so the netlist hashes in that record apply.
