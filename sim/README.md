# sim

Testbenches and PVT corner results (ngspice). `harness/` carries the generic
sim-harness-core (see `harness/README.md`), `pdk-smoke/` the first experiment
and its record, and `tests/` the hermetic tests. Records are append-only
evidence: a result is superseded by a later record that says why, never by
deleting one.

| Path | What it is |
|---|---|
| [`pdk.json`](pdk.json) | The PDK pin: the IHP-Open-PDK release, the model file of each device family, the OSDI files every deck loads, and the pin's append-only history. Read by `harness/pdk.py`. |
| [`toolchain.json`](toolchain.json) | The toolchain pin: the PDK release string, an ngspice floor and a Python floor. Checked by `harness/toolchain.py`. |
| [`pdk-smoke/`](pdk-smoke/) | The model-loading smoke test and its record ([README](pdk-smoke/README.md)). |
| [`clamp-vddio/`](clamp-vddio/) | The `io_clamp_vddio` benches: TB.1, TB.3, TB.4, ESD.9, its mismatch Monte Carlo and the NC.2, NC.3 and NC.5 controls, run as `klt sim` deck lists on the batch fleet, with their records ([README](clamp-vddio/README.md)). |
| [`gpio_common.py`](gpio_common.py) | What the GPIO benches share: the PVT axes, the proposed limits of `spec/io-ring.md` named by row, the netlist flattening, the grading helpers and the record header. |
| [`gpio-dc/`](gpio-dc/) | TB.5 `gpio_dc` as `klt sim` requests: GE.1, GE.2, GE.6, GE.7, GE.9 and NC.4, with per-device DC stress; its append-only records ([README](gpio-dc/README.md)). |
| [`gpio-tran/`](gpio-tran/) | TB.6 `gpio_tran`: GE.3, GE.4 over the 45 corners and GE.5 at its two points with the switching extrema; its records ([README](gpio-tran/README.md)). |
| [`gpio-mc/`](gpio-mc/) | The mismatch Monte Carlo of §7.1 for GE.3, GE.4, GE.6 and GE.7: 1200 seeded draws per point and resistor corner as `klt sim` deck lists on the batch fleet, with the MC.7 witnesses in every deck and the NC.5 replay and plain control; its append-only records ([README](gpio-mc/README.md)). |
| [`gpio-esd/`](gpio-esd/) | TB.2 `esd_pad` for `io_gpio` with the rail clamp, both polarities, and NC.3, as one `klt sim` deck list; bench only, **no record yet** ([README](gpio-esd/README.md)). |
| [`gpio-tran/repro/`](gpio-tran/repro/) | The reproducer of the TB.6 stall at 125 °C: the smallest deck that stops ngspice-47 with the pinned models, and the model parameters whose change clears it ([README](gpio-tran/repro/README.md)). |
| [`harness/`](harness/) | PDK resolution, deck composition, the toolchain preflight and evidence records ([README](harness/README.md)). |
| [`tests/`](tests/) | Hermetic tests of the harness, of `pdk-smoke`'s check, of the `clamp-vddio` decks, checks and Monte Carlo control, of the two GPIO benches and the TB.2 bench, of the GPIO mismatch Monte Carlo and of the TB.6 stall reproducer. They need no PDK and no ngspice; CI runs them. |

## What is pinned

- **PDK**: IHP-Open-PDK release v0.3.0, the release `spec/io-ring.md`
  inspected, installed as variant `ihp-sg13g2`. A record's numbers are taken
  against the release's model files, so the pin is exact: the install must
  record `0.3.0`. Some fetched trees also record the commit in
  `.fetched-commit`. The harness checks the release string. The release's
  commit is documented in `pdk.json`.
- **ngspice**: floor 47, the engine the first record was taken on. A newer
  engine is allowed and recorded; an older one is refused as unvalidated.
- **Python**: floor 3.10, the oldest interpreter the hermetic suite was run
  on (3.10 to 3.13). Python does not touch the simulated numbers.

The two MOS model files are one family each, because both carry the
same-named `mos_<p>` sections (`spec/io-ring.md` PVT.1), and the resistor and
capacitor sections come from their own files and stay typical in every MOS
corner (PVT.4). Every deck explicitly loads the four OSDI files named in
the PDK's `.spiceinit`. The harness runs `ngspice -n -b` so user startup
files in the scratch directory or home directory cannot change the run.

## How a host is checked against it

From `sim/`, every `run` and `selftest` resolves the PDK and then runs the
pin preflight before any scratch directory, evidence bundle or simulator
exists:

| Check | Passes when | Otherwise |
|---|---|---|
| Install | the located variant directory holds every file `pdk.json` names | the run stops and names each missing file |
| Pins file | `toolchain.json` is well-formed: known keys only, a nonblank release, an integer ngspice floor, a dotted Python floor | exit 1; `--allow-toolchain-drift` does not bypass it |
| PDK release | the first usable marker equals `pdk_version` | drift |
| ngspice | `ngspice --version` reports a major version of at least `ngspice_min_major` | drift |
| Python | the running interpreter is at least `python_min` | drift |

A drift exits 3 with every drifted tool listed and nothing simulated. A
record against a drifted toolchain would not be comparable with the others,
so it is refused rather than banked. `--allow-toolchain-drift` proceeds
deliberately and records the drift verbatim in the record's Environment
(`Toolchain pins: **DRIFTED**`), so a drifted record is never mistaken for a
pinned one.

To check a host, run the smoke experiment's negative control; it runs the
same preflight and takes about a second:

```
cd sim
python3 -m harness.cli selftest pdk-smoke
```

### Pointing the harness at an install

`pdk.json` names no host path. A host supplies its install in one of three
ways, tried in this order:

1. `SG13G2_PDK_PATH` -- the variant directory itself,
   for example `/opt/pdk/ihp-sg13g2`.
2. `PDK_ROOT` and `PDK` -- `$PDK_ROOT/$PDK`, the open_pdks convention, for
   example `PDK_ROOT=/opt/pdk PDK=ihp-sg13g2`.
3. `sim/pdk.local.json` -- the same shape as `pdk.json`, winning per key. It
   is machine-local: do not commit it.

With none of them set, the built-in roots are searched for the variant:
`~/.volare`, `~/.ciel`, `/usr/share/pdk`, `/usr/local/share/pdk`,
`~/share/pdk` and `/opt/pdk`. Which one was used, and the release it records,
are in every record's Environment.

The harness checks `SOURCES` and then `.fetched-version` in the variant
directory. If neither supplies a release, it checks `../.fetched-version`
for fetched trees that keep release metadata alongside the variant. The
record names the marker relative to the variant directory.

## Tests

From the repository root:

```
python3 -m unittest discover -s sim/tests
```
