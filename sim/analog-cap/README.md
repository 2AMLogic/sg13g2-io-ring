# analog-cap

Exploratory, **schematic-only, pre-layout** capacitance at `PAD` and 125 °C pad leakage of `io_ana`
and `io_ana_lc` (`design/`, issue #73). TB.7 and GE.8 of [`spec/io-ring.md`](../../spec/io-ring.md)
are defined on the extracted layout, so nothing here is a GE.8 verdict. The extracted-layout
measurement is in [`layout/README.md`](../../layout/README.md#analog-pad-cells-exploratory).

Each deck carries, per cell and pad bias (0, `VDDIO`/2, `VDDIO`), the cell and a control copy with
100 fF added from `PAD` to AC ground; the control must read 100 ± 0.1 fF higher at every frequency
(1 MHz, 100 MHz, 1 GHz). Capacitance goes through `harness/extract_pad.py`. Twelve points: TB.7's
`tt_25C_nn` and temperature, supply-code and resistor-corner extremes (`POINTS` in `cap_bench.py`).

The GE.8 comparison is device capacitance plus a pad-plate estimate (66 × 66 µm × 13 aF/µm²).
Unextracted interconnect is missing. Diode models are typical-only: **diode process spread is not
covered**. ESD adequacy is unverified.

```
sim/analog-cap/run.sh gen             # decks and request into /tmp/sg13g2-io-ring-analog-cap/gen
sim/analog-cap/run.sh run [WAIT_S]    # one klt sim batch job; capacity wait, default 600 s
sim/analog-cap/run.sh collect         # grade and write records/<stamp>-<commit>/
python3 -m unittest discover -s sim/tests -p 'test_analog_cap.py'
```

Records are in `records/<id>/`, append-only.
