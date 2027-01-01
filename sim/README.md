# sim

Testbenches and PVT corner results (ngspice). The benches run through `klt sim`.
`harness/` holds the measurement extractors, `pdk-smoke/` the first experiment
and its records, and `tests/` the hermetic tests. Records are append-only
evidence: a result is superseded by a later record that says why, never by
deleting one.

| Path | What it is |
|---|---|
| [`pdk.json`](pdk.json) | The PDK pin: the IHP-Open-PDK release, the model file of each device family, the OSDI files every deck loads, and the pin's append-only history. |
| [`toolchain.json`](toolchain.json) | The toolchain pin: the PDK release string, an ngspice floor and a Python floor. Checked by `pdk-smoke/run.py`. |
| [`pdk-smoke/`](pdk-smoke/) | The model-loading smoke test, the host check and their records ([README](pdk-smoke/README.md)). |
| [`clamp-vddio/`](clamp-vddio/) | The `io_clamp_vddio` benches: TB.1, TB.3, TB.4, ESD.9, its mismatch Monte Carlo and the NC.2, NC.3 and NC.5 controls, run as `klt sim` deck lists on the batch fleet, with their records ([README](clamp-vddio/README.md)). |
| [`measurements.py`](measurements.py) | The one parser of the `m_<name> = <value>` line every deck's control block prints, bare or annotated, and the one sample digest (N, mean, sample sigma, minimum, maximum) of the Monte Carlo records. `clamp-vddio`, `gpio-esd` and `gpio-mc` collect through the parser; `clamp-vddio` and `gpio-mc` summarize their draws through the digest. |
| [`gpio_common.py`](gpio_common.py) | What the GPIO benches share: the PVT axes, the proposed limits of `spec/io-ring.md` named by row, the netlist flattening, the report intake of the DC and transient collectors, the grading helpers and the record header. |
| [`batch_launch.sh`](batch_launch.sh) | The launch and recording sequence the TB.5 and TB.6 entry points share: the run directory and requests, the fleet batch set with its 600 s capacity wait and no local fallback, the local single points, report compression, collect, and the exit status. Each entry point names its fleet and local requests and its in-flight default. |
| [`gpio-dc/`](gpio-dc/) | TB.5 `gpio_dc` as `klt sim` requests: GE.1, GE.2, GE.6, GE.7, GE.9 and NC.4, with per-device DC stress; its append-only records ([README](gpio-dc/README.md)). |
| [`gpio-tran/`](gpio-tran/) | TB.6 `gpio_tran`: GE.3, GE.4 over the 45 corners and GE.5 at its two points with the switching extrema; its records ([README](gpio-tran/README.md)). |
| [`gpio-mc/`](gpio-mc/) | The mismatch Monte Carlo of §7.1 for GE.3, GE.4, GE.6 and GE.7: 1200 seeded draws per point and resistor corner as `klt sim` deck lists on the batch fleet, with the MC.7 witnesses in every deck and the NC.5 replay and plain control; its append-only records ([README](gpio-mc/README.md)). |
| [`gpio-seq/`](gpio-seq/) | Power sequencing of `io_gpio`: VDDIO-first, VDD-first and VDD removal, 14 cases over 30 points as one `klt sim` deck list on the batch fleet; its append-only records ([README](gpio-seq/README.md)). |
| [`gpio-esd/`](gpio-esd/) | TB.2 `esd_pad` for `io_gpio`, `io_ana` and `io_ana_lc` with the rail clamp, both polarities and NC.3. One batch request per cell. Run status and records ([README](gpio-esd/README.md)). |
| [`analog-cap/`](analog-cap/) | Schematic, pre-layout capacitance at `PAD` (TB.7 biases) and 125 °C pad leakage of `io_ana` and `io_ana_lc`, with an added-capacitor control, as one `klt sim` deck list; its records ([README](analog-cap/README.md)). |
| [`gpio-tran/repro/`](gpio-tran/repro/) | The reproducer of the TB.6 stall at 125 °C: the smallest deck that stops ngspice-47 with the pinned models, and the model parameters whose change clears it ([README](gpio-tran/repro/README.md)). |
| [`harness/`](harness/) | The measurement extractors ([README](harness/README.md)). |
| [`tests/`](tests/) | Hermetic tests of the extractors, of `pdk-smoke`'s runner, of the `clamp-vddio` decks, checks and Monte Carlo control, of the two GPIO benches and the TB.2 bench, of the analog pad netlists and capacitance bench, of the GPIO mismatch Monte Carlo, of the TB.6 stall reproducer and of the shared launch sequence against a stub `klt`. They need no PDK and no ngspice; CI runs them. |

## What is pinned

- **PDK**: IHP-Open-PDK release v0.3.0, the release `spec/io-ring.md`
  inspected, installed as variant `ihp-sg13g2`. A record's numbers are taken
  against the release's model files, so the pin is exact: the install must
  record `0.3.0`. Some fetched trees also record the commit in
  `.fetched-commit`. The host check compares the release string. The release's
  commit is documented in `pdk.json`.
- **ngspice**: floor 47, the engine the first record was taken on. A newer
  engine is allowed and recorded; an older one is refused as unvalidated.
- **Python**: floor 3.10, the oldest interpreter the hermetic suite was run
  on (3.10 to 3.13). Python does not touch the simulated numbers.

The two MOS model files are one family each, because both carry the
same-named `mos_<p>` sections (`spec/io-ring.md` PVT.1), and the resistor and
capacitor sections come from their own files and stay typical in every MOS
corner (PVT.4). Every deck explicitly loads the four OSDI files named in
the PDK's `.spiceinit`. Each `klt sim` report names any ngspice startup
file the run read (`environment.ngspice_init`).

## How a host is checked against it

From the repository root:

```
python3 sim/pdk-smoke/run.py check
```

It writes no record, takes a few seconds and needs `klt` (at least the commands
of [`../layout/toolchain.json`](../layout/toolchain.json), `sim` among them),
ngspice and the PDK. `klt sim` finds the PDK itself, or takes `PDK_ROOT` and
`PDK`.

| Check | Mechanism | Otherwise |
|---|---|---|
| Pin files | `toolchain.json` holds exactly its three pins, well-formed; no key is declared twice | exit 1 |
| klt | the shared capability check, `layout/toolchain_pin.py` | exit 3 |
| PDK release | `models.pdk_version` in every request: `klt sim` refuses another release with `pdk_version_unmet` before simulating | exit 3 |
| ngspice | `ngspice --version` before the run, and the report's `engine_version` after it, at least `ngspice_min_major` (klt's own `engine_version` pin is exact, not a floor) | exit 3 |
| Python | at least `python_min` | exit 3 |
| Request | `klt sim --dry-run` reports no warning, so no ignored key | exit 1 |
| Negative control | `ff` with one or both MOS families held at `mos_tt` fails, naming exactly those currents | exit 1 |

A drifted host gets no record. There is no override.

These checks belong to `pdk-smoke`. The cell benches pin the model files they
send through `pdk.json` and name the PDK, engine and klt they ran on in each
record; run `check` on a host before trusting a local run there.

## Tests

From the repository root:

```
python3 -m unittest discover -s sim/tests
```
