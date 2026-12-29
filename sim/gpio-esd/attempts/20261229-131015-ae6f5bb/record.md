# Analog pad TB.2 batch submission, 2026-12-29 (capacity refusals)

**No transients ran.** TB.2 and NC.3 remain unmeasured for both pads.

The submitter on host `loom-crew-12` had the `batch-runner-submit` profile that
the [earlier attempt](../20261229-120402-9bc7815/record.md) lacked, and every
job's request was uploaded. The fleet then refused every launch: it was at its
shared vCPU budget or instance cap for each cell's three rounds. No worker
returned a report.

| Round | Capacity wait | Launch attempts per cell | `io_ana` job and log | `io_ana_lc` job and log |
|---|---|---|---|---|
| 1 | 600 s | 3 | [klt-sim-0c8d6a6347f6](io_ana.round1.txt) | [klt-sim-9c18df931897](io_ana_lc.round1.txt) |
| 2 | 2400 s | 7 | [klt-sim-b875006ca510](io_ana.round2.txt) | [klt-sim-7edc71452eb2](io_ana_lc.round2.txt) |
| 3 | 2400 s | 7 | [klt-sim-7802c19dd9d1](io_ana.round3.txt) | [klt-sim-6427c7dafee0](io_ana_lc.round3.txt) |

The rounds ran from about 13:10 to 14:50 UTC. The last refusal of every job was
`batch_no_capacity`; earlier ones in a round include `batch_concurrency_cap`.
klt left each refused job queued. All six were then cancelled with
`klt sim <request> --cancel <job>`.

The six requests are byte-identical to the archived
[`io_ana`](../20261229-120402-9bc7815/io_ana.request.json.gz) and
[`io_ana_lc`](../20261229-120402-9bc7815/io_ana_lc.request.json.gz) requests
(uncompressed SHA-256 `4831489325db42d8abee16802d01346de6f8e4ef0e15757a0568683738255fae`
and `9abcbb9861f72880c7f844e04d9a0ef6003bbad8e3a8e54c37a103ad76860fee`), so the
netlist hashes in that record apply. Each holds 54 healthy decks and 54 NC.3
controls. The submitter used klt 0.10.16.dev180+g0710e2eb06af, at repo commit
`ae6f5bb`, with `sim/gpio-esd/run.sh gen` and `run.sh run <wait>`.

Spec §6.1 applies to any later transient record. IHP characterizes the antenna
diodes for reverse bias, and the upper `dpantenna` omits forward bipolar action.
Forward pulse-current division and pad peaks are model estimates without
high-current validation.
