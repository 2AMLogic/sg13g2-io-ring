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
`manifest.json` (every deck's SHA-256), `klt/` (requests and reports) and two
representative decks.
