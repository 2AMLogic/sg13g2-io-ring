# gpio-tran: TB.6 `gpio_tran`, receiver thresholds and toggle

The transient bench of `design/io_gpio.spice` ([`gen_requests.py`](gen_requests.py)
writes the requests, [run.sh](run.sh) runs them, [`collect.py`](collect.py)
grades the reports and applies the GE.5 rule). Like [`../gpio-dc`](../gpio-dc/README.md)
it is a set of `klt sim` requests, not a harness testbench: the grid goes to the
batch fleet, and the single points run on the launching host. The limits, the
PVT axes and the record format come from [`../gpio_common.py`](../gpio_common.py).

## Requests

| Request | Rows | Points |
|---|---|---|
| `ramp_ll`, `ramp_nn`, `ramp_hh` | GE.3 and GE.4: `PAD` ramps 0 → `VDDIO` → 0 over 1 ms with the driver off. `VIH` and `VIL` are the `PAD` voltages at the rising and falling 50 % crossings of `DIN` (`.meas ... FIND v(pad) WHEN v(din)=<VDD/2>`), the hysteresis their difference; `DIN` is also checked against both `VDD` rails | 15 each, 45 paired |
| `tog_out_ll`, `tog_out_hl` | GE.5 output path: `DOUT` → `PAD` at 50 MHz into 20 pF, `OE` high, strong drive, `DOUT` edges of 0.5 ns (0.4 ns from 10 % to 90 %) | one each: `ss_125C_ll` (the row's point) and `sf_m40C_hl` |
| `tog_in_ll`, `tog_in_hl` | GE.5 input path: `PAD` → `DIN` at 50 MHz, the 20 pF on `PAD`, `OE` and `PD` low, `DIN` unloaded, `PAD` edges of 2.4 ns (1.92 ns from 10 % to 90 %) | the same two points |

The toggle requests carry what the rule and the stress rows need: the crossing
series of the stimulus at 50 % of its rail and of the destination at 50 %, 90 %
and 10 % of its supply (`measurements[].crossings`, with supply-relative levels
so one request follows its corner), and, as expressions, the largest |VGS|, |VGD|
and |VDS| of every MOS device over the whole run, each bounded by its ESD row.

**The GE.5 rule** (§4) is applied by `collect.py` to the crossing series: after
20 settling periods, 80 consecutive periods are checked. In every half-cycle the
destination must cross up through 90 % of its supply after the stimulus rise and
before the next stimulus fall, and down through 10 % after that fall and before
the next rise. One missed half-cycle fails the run. The record also gives the
slowest crossing (the largest delay from a stimulus edge to the destination's
90 % or 10 % crossing) and the margin (the smallest time left before the
half-cycle ends). The `sf_m40C_hl` runs are reported beside the row's
`ss_125C_ll` point, never in its place.

## Records

`records/<id>.md` is append-only; its bundle is `corners/<id>/` (requests,
circuit bodies, `klt/<name>/report.json.gz`, `results.tsv`). The latest record
is the one `sim/README.md` and `design/README.md` cite. A missed limit is a
failure with a proposed correction; a run that did not happen is "not run",
never a pass.

`GPIO_TRAN_TOGGLE_TIMEOUT_S` bounds each local toggle run (the request's
`options.timeout_s`, 1800 s unless set). A run that is known not to finish
needs only long enough to show it; the record names the value it used.

## The 125 °C stall

The two toggle runs at `ss_125C_ll` do not finish in ngspice-47 with the
pinned models: the deck stalls on the receiver-gate node's secondary
`dantenna` from 120 °C up, on both paths. [`repro/`](repro/README.md) holds
the diagnosis and the deck that reproduces it in a second, with the model
parameters whose change clears it. Those runs stay "not run" in every record
until a simulator or model correction is ratified for #17.

Not in this bench: the mismatch Monte Carlo of §7.1 (GE.3, GE.4, GE.6, GE.7
with the MC.5 seeds and NC.5 witnesses) and TB.2, which waits on the clamp
netlist of #8.
