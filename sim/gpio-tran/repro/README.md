# repro: why the TB.6 toggle runs do not finish at 125 °C

Record [`20261224-182621-a09b59e`](../records/20261224-182621-a09b59e.md)
left `tog_in_ll` "not run": ngspice did not finish it in 1800 s, twice, nor a
60 ns cut in 900 s, while the same deck runs in 38 s at `sf_m40C_hl`. This is
the diagnosis, with the deck that reproduces it on any host with the pinned
PDK and ngspice-47:

```
cd sim/gpio-tran/repro
python3 repro.py --temp 115 120 125            # baseline: the PDK models as pinned
python3 repro.py --temp 125 --variant tt rs bv xti ik
```

## What stalls

[`repro.py`](repro.py) writes the smallest deck that shows it: the `tog_in`
stimulus (a `PAD` edge of 2.4 ns) through the receiver's series `rppd` into
the receiver-gate node, with that node's **secondary `dantenna`** and the first
gate of `io_gpio_hyst`. Nothing else of the cell is in it. One ngspice per
temperature, in sequence:

| Deck | 115 °C | 120 °C | 125 °C |
|---|---|---|---|
| reproducer, PDK models as pinned | runs (254 rows, 12 ns) | runs | **stalled**: the step collapses at 0.24 ns and time stops advancing |

In the whole-cell deck the same happens at 120 °C and above, at every process
corner probed (`tt`, `ss`, `sf`), and on both toggle paths: the run either never
returns or ends in `Timestep too small ... trouble with node "vvssio#branch"`,
depending on the sizing. At 110 °C and below, and at every other corner of the
matrix, the deck runs in seconds. The slow GE.3 / GE.4 ramp (1 ms) is not
affected: it completes at `ss_125C_ll`.

## What names the culprit

Each variant changes one parameter of the `dantenna` models (`darea`,
`dperim`, `dcorner` of `libs.tech/ngspice/models/diodes.lib`) with `altermod`
before the run. These are **model alterations for diagnosis only**; no record
is taken with them.

| Variant at 125 °C | Change from the PDK value | Outcome |
|---|---|---|
| `tt` | transit time `7.009e-7` s to `1e-12` s | runs |
| `rs` | series resistance to 0 | runs |
| `bv` | breakdown voltage to 1000 V (the breakdown term off) | runs |
| `xti` | saturation-current temperature exponent 5.04 to 3 | stalled |
| `ik` | high-injection knee to 1 A | stalled |

So the stall is in the `dantenna` model's own charge and series-resistance
terms as ngspice-47 evaluates them above about 120 °C, on a node that a
resistor (not a source) drives: the `dpantenna` models on the same node carry
`tt = 1e-12` and do not stall it, and the primary `dantenna` on `PAD`, which a
source or the driver holds, does not either. Removing the secondary
`dantenna` alone, or replacing it by its junction capacitance, also makes the
whole-cell deck run. Solver options do not: `method=gear`, `gear2only`,
`reltol`, `abstol`, `gmin`, `gshunt`, `cshunt`, `itl1`, `trtol` and `noopiter`
were each tried on the whole-cell deck and none moved the stall time.

The PDK's own header says the model "is designed for reverse direction of the
diodes". In TB.6 the diode is reverse biased throughout; its 700 ns transit
time is physically inactive there, and the stall is a numerical artefact of
the model's implementation, not a behaviour of the cell.

## What this means for the rows

- **GE.5 at `ss_125C_ll` cannot be recorded** with the pinned models in
  ngspice-47, on either path. The TB.6 record keeps both runs "not run", as
  [`spec/io-ring.md`](../../../spec/io-ring.md) §8.1 requires of a missing
  point. Proposed correction for #17: a simulation-model decision record that
  either pins a simulator whose diode model does not stall here, or sets the
  `dantenna` transit time to the `dpantenna` value for the TB.6 decks, with the
  replay this directory provides as its evidence.
- **Exploratory, not a record**: [`toggle_tt.py`](toggle_tt.py) runs the
  bench's own whole-cell toggle deck at `ss_125C_ll` with the `tt` alteration
  (`python3 toggle_tt.py --path out in`) and grades it with the GE.5 rule. On
  the re-sized netlist (`3b448836…`), over the 80 checked periods of 2.04 µs:

  | Run | Half-cycles missed | Slowest 90 % / 10 % crossing | Margin in the 10 ns half-cycle |
  |---|---|---|---|
  | `tog_out_ll`, `DOUT` → `PAD` | 0 of 160 | 5.273 ns (10 % crossing 3.71 ns after a fall) | 4.727 ns |
  | `tog_in_ll`, `PAD` → `DIN` | 0 of 160 | 1.282 ns | 8.718 ns |

  Both paths meet GE.5 at its corner in that model. The design therefore
  toggles as the row asks; what is missing is a record the pinned models can
  produce, and the re-sized cell's output-path margin is 4.7 ns of 10 ns.

`sim/tests/test_gpio_tran_repro.py` builds the reproducer's deck and checks its variants
without a PDK or ngspice.
