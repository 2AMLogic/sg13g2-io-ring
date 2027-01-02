# gpio-esd

Exploratory schematic-simulation evidence for TB.2 `esd_pad` of
[`spec/io-ring.md`](../../spec/io-ring.md) on `io_gpio` (issue #7), `io_ana` and `io_ana_lc` (issue #84). Each pad and
the `io_clamp_vddio` of issue #8 share four unpowered rails. The bench applies one ESD.4
pulse into or out of `PAD` and repeats it with the NC.3 clamp-width fault. Pre-silicon simulation only:
**no cell is ESD-rated or qualified** and no HBM level is claimed (ESD.10).

## Fixture

Only `VSSIO` is grounded. `VDDIO`, `VDD` and `VSS` float. On GPIO, `DOUT`, `OE`, `PD`
and `DRV` are tied to local `VSS`, `DIN` is unloaded, and every node starts at
0 V. The current source sits between `VSSIO` and `PAD`; a 0 V source in series
measures what it delivers. Solver step at most 50 ps, to 1 µs.

| GPIO group | Runs | What |
|---|---|---|
| `tb2` | 54 | (`tt` 25 °C, `ss` 125 °C, `ff` −40 °C) × nine R/C pairs × two polarities |
| `nc3` | 6 | the clamp NMOS width ÷ 10, at the three points, both polarities |
| `diag` | 12 | **diode models altered**, to say where a result comes from: series resistance 0 (`rs0`), `dantenna` transit time 1 ps (`tt1p`). Grades no row |

Each analog pad has 54 pinned-model TB.2 decks at the same points and 54 NC.3 decks.
Each control changes only the clamp NMOS width (4000 µm to 400 µm) at the matching
process, temperature, R/C pair and polarity. Only a pulse-window rail or gate
check that passes healthy and fails with the fault detects NC.3. Section 8.1 also
requires a passing healthy run for the pair to count as evidence.

On both analog pads, the protected pin on the secondary side of the series resistor, `A`, is unloaded. Its
0–110 ns minimum and maximum are measured separately from `PAD`. The upper and
lower path integrals each sum the conduction currents of both primary fingers
on `io_ana` and one on `io_ana_lc`. Only the clamp has MOS devices. The pad
driver currents, ESD.8 (LV gates) and the unused core-rail differential are
inapplicable. IHP models the antenna diodes in reverse bias and omits forward
bipolar action in `dpantenna`. The simulated charge division and pad peaks in
forward bias lack high-current validation (spec §6.1).

Diode conduction current is the model's current less its capacitive current,
summed over the area, perimeter and corner diodes. The clamp and driver channel
currents are PSP103 `ids` plus `idedge`; the drivers' pad-side junction current
(`ijs` plus `ijd`) is recorded separately. Every `sg13` MOS of both cells has
|VGS|, |VGD| and |VDS| taken in the 0–110 ns window and from 110 ns to 1 µs.
A run that does not reach 1 µs fails, whatever it measured before stopping.
So does a unit that returns no `out/trace.csv`, or whose `deck_sha256` differs
from the manifest's (nothing it measured is kept). Neither counts toward NC.3.
`run` and `collect` refuse a scratch directory generated for another pad, and
only one `run` can claim a scratch directory.

## Run

```
export ESD_CELL=io_ana               # io_ana_lc for the other analog pad, io_gpio (default) for GPIO
sim/gpio-esd/run.sh gen             # write the selected pad’s decks, manifest and request
sim/gpio-esd/run.sh run [WAIT_S]    # one klt sim batch job; capacity wait, default 600 s
sim/gpio-esd/run.sh collect         # grade returned units, including failed transients
python3 -m unittest discover -s sim/tests -p 'test_*esd.py'
```

Each cell has its own scratch directory. Set `GPIO_ESD_SCRATCH` to a fresh directory for a new attempt.
Analog records are in `records/<cell>/<id>/` and GPIO records in `records/<id>/`. Each record contains `record.md`, `results.json`,
`manifest.json` (every deck's SHA-256), `measurements.json.gz` (every `m_` value
of every run, the terminal extrema of each device among them), `klt/` (requests
and reports) and nominal decks for both TB.2 polarities, the positive NC.3
control and, for GPIO, both positive diagnostic alterations. `collect` archives the
manifest and reports first and grades those copies.

A unit's engine timeout is 300 s and the request states a whole-job wall bound
of 2400 s (`batch.job_timeout_s`): the units of a job run concurrently, so the
serial sum of unit timeouts says nothing about the job. A run that stops before
1 µs is recorded with where it stopped and why (`timestep too small` on a node,
the unit timeout, or no result).

## Analog batch status

### `io_ana`: run, FAIL, mostly incomplete

[Record `20261229-193648-f14bffe`](records/io_ana/20261229-193648-f14bffe/record.md), 2026-12-29. Schematic simulation,
proposed limits, pinned diode models (no high-current forward validation, §6.1).

| 27 runs each | Reached 1 µs | What stopped the rest |
|---|---|---|
| healthy, positive | 10 (`ff` −40 °C all nine, one `tt`) | `timestep too small`, or the 300 s unit timeout (all nine `ss` 125 °C) |
| healthy, negative | 0 | the same two causes |
| NC.3, positive | 9 | the same two causes |
| NC.3, negative | 0 | the same two causes |

- In all 10 complete healthy runs `PAD` reaches about +1380 V against ESD.11's +5 V.
  Their other positive-stress checks are within limits, the rail peak at 2.11 V
  against 4 V (ESD.5). Those rows stay "incomplete", not passed.
- Negative stress has no graded result. Runs that reached 110 ns and then stopped
  show `PAD` near −1.4 kV in `results.json` (`window_only`); this grades nothing.
- NC.3 is **not claimed as met**. Seven completed positive pairs show the rail going
  from 1.85 V to 7.17 V and failing ESD.5 and ESD.6 with the fault, but their healthy
  runs fail ESD.11 (§8.1).

The kilovolt pad peaks are consistent with the diode series resistance described
under the GPIO probes below; no altered-model run on this pad tests that.

### `io_ana_lc`: run, FAIL, mostly incomplete

[Record `20261231-133820-ea38b9d`](records/io_ana_lc/20261231-133820-ea38b9d/record.md), 2026-12-31, job
`klt-sim-020fd67430f4` (submitter klt `0.10.18.dev37+gb68c90200fa5`, runner klt `0.10.9`, ngspice 47).
Schematic simulation, proposed limits, pinned diode models (no high-current forward validation, §6.1).

| 27 runs each | Reached 1 µs | What stopped the rest |
|---|---|---|
| healthy, positive | 18 (all of `tt` and `ff`) | the 300 s unit timeout (all nine `ss` 125 °C) |
| healthy, negative | 0 | `timestep too small`, or the 300 s unit timeout |
| NC.3, positive | 24 (all of `tt` and `ff`, six `ss`) | `timestep too small` |
| NC.3, negative | 0 | `timestep too small`, or the 300 s unit timeout |

- In all 18 complete healthy runs `PAD` peaks far above ESD.11's +5 V (worst about
  +2.6 kV), and the upper primary diode carries 35.51 to 35.58 nC, just under the
  35.75 nC floor. The clamp channel (about 40.2 nC), rail peak (2.11 V against 4 V,
  ESD.5) and clamp MOS stresses are within limits in those runs. Those rows stay
  "incomplete", not passed.
- Negative stress has no graded result. Runs that reached 110 ns and then stopped
  show `PAD` near −2.7 kV in `results.json` (`window_only`); this grades nothing.
- NC.3 is **not demonstrated**. In the 18 completed positive pairs the faulted clamp
  raises the rail from about 1.85–2.11 V to 7.18–8.17 V and fails ESD.5 and ESD.6,
  but every healthy run fails two other checks (§8.1).

### Earlier attempts on `io_ana_lc`

No transients ran in these. The fleet refused every launch in
[three rounds](attempts/20261229-211602-f14bffe/record.md) on 2026-12-29, and on
2026-12-30 [the upload stopped](attempts/20261230-015133-58d1190/record.md) because the
submitter lacked the `batch-runner-submit` profile.

### Earlier attempts on both analog pads

- [First submission](attempts/20261229-120402-9bc7815/record.md): upload stopped
  because the submitter lacked the `batch-runner-submit` profile. The record
  archives both requests.
- [Second submission](attempts/20261229-131015-ae6f5bb/record.md): the fleet refused
  every launch for both pads.

## GPIO batch status

The GPIO grid has **not run**. The shared batch fleet refused every launch on
2026-12-25 (`batch_no_capacity`, shared vCPU budget) from 10:25 to 12:47 UTC, over several
capacity waits, the last of 2400 s. The grid is not run locally. TB.2 and NC.3 therefore stay
"not run".

It refused every launch again on 2026-12-26, with the fix for 2AMLogic/2am#10334 in
place: two 2400 s waits, 07:55 to 08:36 UTC (job `klt-sim-b7e99230a2ed`, 10 launch
attempts) and 08:39 to 09:20 UTC (job `klt-sim-853781f6a738`, 9 attempts), and one of
1200 s, 09:21 to 09:42 UTC (job `klt-sim-ad0f07fe4b62`, 7 attempts). At every
attempt the 224 vCPU budget was full or over-committed: 48 to 96 vCPU running, 128 to
288 vCPU in flight and up to 576 vCPU held by other launches with unconfirmed
admission, 64 vCPU of the in-flight figure under two finished jobs' durable requests;
between 0 and 608 vCPU over. Holds of that last kind are 2AMLogic/2am#10366, open and
waiting on a hand reconciliation. `klt sim` retries with a backoff that grows to
10 min (2AMLogic/klayout-tools#11274), which is why a 2400 s wait makes about ten
attempts.

### Single-corner probes (not a record)

One local ngspice-47 run each, `res_typ` / `cap_typ`, on the netlists
`io_gpio.spice` `3b448836…` and `io_clamp_vddio.spice` `2d74972a…`. They say
what to expect from the grid and grade no row.

| Run | Pulse into the primary diode | `PAD` peak, 0–110 ns (ESD.11 bound) | Ran to 1 µs |
|---|---|---|---|
| `tt` 25 °C, positive | 0.26 nC of 71.5 (clamp channel 71.5 nC) | +14.0 V (+5.0 V) | yes |
| `tt` 25 °C, negative | 0.03 nC of 71.5 | −13.8 V (−2.0 V) | yes |
| `ss` 125 °C, positive | 0.32 nC | +17.0 V | **no**: `timestep too small` at 136 ns |
| `tt` 25 °C, positive, diode `rs` = 0 (altered model) | 64 nC | +4.09 V | yes |

In the two `tt` pinned-model runs the pad-side current goes through the output
driver (channel plus junction, positive: 26.5 + 44.7 nC of PMOS; negative:
28.3 + 43 nC of NMOS), and HV gates and drains see about 14 V against ESD.6 and
ESD.7. The pinned `dantenna` and `dpantenna` models carry area and perimeter
series resistances that come to about 2.9 kΩ and 2.3 kΩ for the 7 µm × 10 µm
primary diodes. IHP describes both as reverse-bias models (spec §6.1). With the
resistance removed the diode takes the pulse, so these probe failures follow
from that model term; they do not show whether the drawn diodes are adequate.
