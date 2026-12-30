# clamp-vddio

Exploratory schematic-simulation evidence for `design/io_clamp_vddio.spice`
(benches of #8, fleet runs of #41): the benches TB.1, TB.3 and TB.4, the standby row ESD.9, the ESD.9
mismatch Monte Carlo of section 7.1, and the controls NC.2, NC.3 and NC.5 of
[`spec/io-ring.md`](../../spec/io-ring.md). Pre-silicon simulation only: **no
cell here is ESD-rated or qualified** and no HBM level is claimed (ESD.10).

Every number is measured against the **proposed** rows under the operator
ruling of 2026-12-24 on #17. A limit is never relaxed here. A value over a
limit is recorded with its value, its conditions and a proposed correction;
a missing point, trace or control fails the milestone.

The [two-plate timer check](records/20261230T023555Z-timer/record.md) records
one local nominal ESD.9 run and identifies the clamp included by the TB.2
generator. The earlier fleet records measured the single-plate DUT identified
by the digest in each manifest.

## What runs

One self-contained ngspice deck per point, carried to the batch fleet as
`klt sim` deck-list requests (there is no local fallback for a grid).

| Group | Bench | Points | Decks |
|---|---|---|---|
| `tb1` | TB.1 `esd_rail`: unpowered clamp, one ESD.4 pulse into `VDDIO`, to 1 µs, solver step ≤ 50 ps | 5 process × 3 temperatures × 3 resistor × 3 capacitor corners | 135, plus NC.3 (clamp width ÷ 10) at `tt` 25 °C, `ff` −40 °C and `ss` 125 °C, plus two runs to 10 µs for information (healthy and NC.2's timer × 100) |
| `tb3` | TB.3 `esd_rail_powered`: `VDDIO` at 3.30 V through 50 Ω, the same pulse, to 10 µs | `tt_25C_nn` × the nine R/C pairs | 9, plus NC.2 (timer × 100) × 9, the cell without its feed-forward capacitor × 9, and the driver pulldown open × 1 |
| `tb4` | TB.4 `pwr_ramp`: 0 to 3.63 V in 100 µs, held to 130 µs, solver step ≤ 1 ns | `tt` 25 °C, `ff` −40 °C, `ss` 125 °C × the nine R/C pairs | 27, plus the 10 µs stretch ramp at the same 27 points, reported separately |
| `esd9` | ESD.9 standby after 100 µs, terminal potentials and settling | `tt_25C_nn` at `res_typ`, `res_bcs`, `res_wcs` | 3 |
| `mc` | ESD.9 mismatch Monte Carlo: standby and the four MC.7 witnesses in every unit | 1200 draws per resistor corner, mismatch sections and the plain control | 7218 with the replays |

**Deck convention.** Models are the PDK's own `.lib` sections through
`$PDK_ROOT`; the DUT is included by relative path; the control block opens
with the four OSDI files of `../pdk.json`, pins one thread and prints every
result as `m_<name> = <value>`. The discharge-channel trace is the PSP103
`ids` plus `idedge` of `XClamp` (drain to source), saved explicitly, and the
path charge is its trapezoidal integral over the closed 0–110 ns window: the
capacitive current of the rail is excluded by construction. Each device
differential is formed from node voltages and reduced per window with `MAX`
and `MIN`; a check uses the larger magnitude. ESD.6 uses the 4.0 V allowance
only inside the stress window and 3.30 V after it; ESD.7 covers the whole
run. A 0 V source in the DUT's `VSSIO` lead makes the return current a
measured vector (`qpulse`, the delivered pulse charge).

**Seeding (MC.5).** Each Monte Carlo unit runs `setseed <seed>` and then
`reset`, which re-parses the whole deck, before each of its two solves. On
ngspice-47 that is the one route that pins the instance-parameter `agauss`
draws of the `_mismatch` sections: a `setseed` in `.spiceinit`, an
`.options seed=` card and a bare control-block `setseed` all leave them
unseeded, and `setseed` followed by `source` (the wording of MC.5) cannot
load the PDK libraries, because a deck sourced from a control block resolves
each model before the subcircuit body that defines it. The seed is
`SEED_BASE + draw` with `SEED_BASE = 20261224`.

**Witnesses (MC.7).** Every standby deck carries fixed-bias copies of the
four DUT instances with their geometry: the driver NMOS, the discharge NMOS
and the driver PMOS at VDS = VGS = 3.30 V (PMOS VSD = VSG = 3.30 V), and the
timer `rppd` with 1.0 V across it. They are solved at a separate operating
point after the standby transient, so the whole-clamp current keeps its
specified conditions.

## Run

```
sim/clamp-vddio/run.sh gen            # decks and requests into /tmp/sg13g2-io-ring-clamp/gen
sim/clamp-vddio/run.sh submit         # klt sim --submit-only, --wait-for-capacity 600, per group
sim/clamp-vddio/run.sh attach GROUP [JOB]   # collect one submitted group into RECORD/klt
sim/clamp-vddio/run.sh collect        # parse, evaluate, write RECORD/results.json
python3 sim/clamp-vddio/clamp_bench.py record RECORD
sim/clamp-vddio/run.sh probe UNIT     # one unit locally through klt sim (debug only, not evidence)
sim/clamp-vddio/run.sh selftest       # hermetic tests: no PDK, no ngspice, no fleet
```

`CLAMP_RECORD` names the record directory (default
`records/<UTC stamp>/`). The generated decks stay outside the repository:
`gen` regenerates them byte for byte from the committed code and the DUT,
and the record keeps every deck's SHA-256 in `manifest.json` and one deck per
deterministic bench kind under `decks/`. Collection also saves one measured Monte
Carlo deck and its simulator stdout per point and resistor corner, preferring
a mismatch draw.

A single unit may be run locally (`run.sh probe`); a grid goes to the fleet.
If the fleet refuses the launch, the error is reported with the record and
the grid is not run locally. Run `submit` again until it exits 0: every
attempt is appended to `RECORD/klt/<group>.submit.txt` under its own `===`
header. `attach` requires the final attempt's `submitted:` receipt and returns
the collection exit status; `attach GROUP JOB` instead takes a named job that
holds exactly one receipt in that log, the job of an earlier attempt when a
later one was stopped (a line starting `aborted:` says why) or refused. Its
diagnostics are in `RECORD/klt/<group>.attach.txt`.
A failed attach that produced a report saves it as `<group>.attach-failed.json.gz`.
Keep one submit waiting at a time: each launch evaluation briefly holds vCPU against the
shared budget (2AMLogic/2am#10334), so a herd of retries refuses itself.
Do not edit `run.sh` while a `submit` runs: bash reads a script as it
executes it, and a run edited mid-flight dies after its receipt.

**Reusing a group from an earlier record.** `CLAMP_REUSE="<records>/<id>:<group,...>"`
makes `collect` take the evaluated units of those groups from that record
instead of this run's. The collector checks the DUT and specification
digests, seed base, draw count and the full ordered plan for every selected
group. Each reused group must have submitted the same request and have a
worker report tied to its own submission receipt. The collector checks each
result against its planned unit and worker status and deck digest. Fresh and
reused units both need all required measurements and a harness cross-check
for trace-producing kinds. Reused checks and values must reproduce from the
stored measurements. Every contributing job or shard must report the same
simulator and pinned PDK, including its stamp and install digest.

Accepted results carry a `source` field in `results.json`. The `sources` block
records the source jobs and digests of the carried submit logs, attach output
and reports. Unusable units keep their diagnostics in `missing.json` and leave
the record INCOMPLETE. Collection accepts byte-identical copies on retry and
refuses conflicting evidence already in the destination. Fresh traces come
from their collected report's scratch directory. Reused traces come from
their source record.

The `tb1`, `tb3`, `tb4` and Monte Carlo requests state `batch.job_timeout_s`
(3480 s: the fleet's whole-job ceiling less its startup slack). Their serial
bound, the sum of the unit timeouts, passes that ceiling although a job runs
its units concurrently and every bench solves in seconds. With it every group
is one fleet job, so a job that lands carries its whole group: on the shared
budget an instance admission is the scarce resource. The decks are unchanged.

## Reading a record

Records are in `records/<id>/`, append-only.

- **`record.md`**: completeness and evidence class, identification (spec
  revision, DUT hash, the worker's per-unit deck digests against
  `manifest.json`, simulator, PDK and OSDI, fleet jobs with the group each
  ran, the job bound each request states, seed base, and per reused group
  its source record, that record's jobs and what was checked of it),
  commands, the submit record counted from the committed logs, one table per
  bench with each check's worst value and failing points, the Monte Carlo
  digests and NC.5, the controls, every measured failure with a proposed
  correction, the model limitations of section 6.1, and the tool findings.
- **`results.json`**: every unit's point, status, measurements, per-check
  outcome, and the harness extractor values computed from its returned
  trace; the Monte Carlo digests; the manifest's header fields and sha256
  (the per-deck list stays in `manifest.json` only). A reused unit carries a
  `source` field naming its record, and the `sources` block holds, per
  record, the groups and units taken, their jobs, what was carried and the
  sha256 of each carried file, the units not evaluated there, and that
  record's environment. Every planned unit appears exactly once, in the
  plan's order.
- **`klt/`**: the requests as submitted, the `klt sim` envelopes, and per
  group the submit log (one `=== <UTC time> submit <group>` header per
  attempt, with the fleet's refusals as it printed them) and the `--attach`
  output. For a reused group these are byte-for-byte copies of the source
  record's files, and the attempts they count are that record's.
- **`missing.json`** (incomplete records only): every absent or unusable unit,
  with the backend error.
- **`decks/`**, **`logs/`** and **`traces/`**: representative decks, per-corner
  Monte Carlo simulator stdout, and returned transient traces (one time/value
  column pair per vector, resampled at 1 ns, 2 ns or 50 ns). The record links
  each Monte Carlo example and identifies any unavailable artifact.

The in-deck `meas` reductions run on the solver's own steps and decide every
check. The returned trace is put through `harness/extract_esd.py`
(`extract_pulse`, `peak_voltage`) and `harness/extract_clamp.py`
(`path_charge`, `window_abs_max`) as a cross-check, recorded beside them.

## Tests

`python3 -m unittest discover -s sim/tests` covers `extract_clamp.py` on
synthetic traces, and `clamp_bench.py` without a PDK: the plan and its
counts, every deck's text against the convention, the parser, each check
against synthetic measurements that pass and that fail one at a time, the
Monte Carlo control against synthetic draws, the trace reader, and the
record: what `collect --reuse` takes and carries, every difference that
refuses a source, and what the writer states of a complete, an incomplete
and a reused record. A committed `record.md` is what the writer renders from
its own `results.json` and `klt/` (`TestCommittedRecord`).
