# gpio-esd

Exploratory schematic-simulation evidence for TB.2 `esd_pad` of
[`spec/io-ring.md`](../../spec/io-ring.md) on `io_gpio` (issue #7): the cell and
the `io_clamp_vddio` of issue #8 on shared rails, unpowered, with one ESD.4
pulse into or out of `PAD`, and the NC.3 control. Pre-silicon simulation only:
**no cell is ESD-rated or qualified** and no HBM level is claimed (ESD.10).
`io_ana` and `io_ana_lc` do not exist yet, so their TB.2 runs are not here.

## Fixture

Only `VSSIO` is grounded. `VDDIO`, `VDD` and `VSS` float, `DOUT`, `OE`, `PD`
and `DRV` are tied to local `VSS`, `DIN` is unloaded, and every node starts at
0 V. The current source sits between `VSSIO` and `PAD`; a 0 V source in series
measures what it delivers. Solver step at most 50 ps, to 1 µs.

| Group | Runs | What |
|---|---|---|
| `tb2` | 54 | (`tt` 25 °C, `ss` 125 °C, `ff` −40 °C) × nine R/C pairs × two polarities |
| `nc3` | 6 | the clamp NMOS width ÷ 10, at the three points, both polarities |
| `diag` | 12 | **diode models altered**, to say where a result comes from: series resistance 0 (`rs0`), `dantenna` transit time 1 ps (`tt1p`). Grades no row |

Diode conduction current is the model's current less its capacitive current,
summed over the area, perimeter and corner diodes. The clamp and driver channel
currents are PSP103 `ids` plus `idedge`; the drivers' pad-side junction current
(`ijs` plus `ijd`) is recorded separately. Every `sg13` MOS of both cells has
|VGS|, |VGD| and |VDS| taken in the 0–110 ns window and from 110 ns to 1 µs.
A run that does not reach 1 µs fails, whatever it measured before stopping.

## Run

```
sim/gpio-esd/run.sh gen             # decks and requests into /tmp/sg13g2-io-ring-gpio-esd/gen
sim/gpio-esd/run.sh run [WAIT_S]    # one klt sim batch job; capacity wait, default 600 s
sim/gpio-esd/run.sh collect         # grade and write records/<stamp>-<commit>/
python3 -m unittest discover -s sim/tests -p 'test_gpio_esd.py'
```

Records are in `records/<id>/`, append-only: `record.md`, `results.json`,
`manifest.json` (every deck's SHA-256), `measurements.json.gz` (every `m_` value
of every run, the terminal extrema of each device among them), `klt/` (requests
and reports) and nominal decks for both TB.2 polarities, the positive NC.3
control and both positive diagnostic alterations.

A unit's engine timeout is 300 s and the request states a whole-job wall bound
of 2400 s (`batch.job_timeout_s`): the units of a job run concurrently, so the
serial sum of unit timeouts says nothing about the job. A run that stops before
1 µs is recorded with where it stopped and why (`timestep too small` on a node,
the unit timeout, or no result).

## State: no record yet

The grid has **not run**. The shared batch fleet refused every launch on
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
