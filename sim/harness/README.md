# Measurement extractors

Pure Python over sampled traces. Nothing here runs a simulator: the benches
simulate with `klt sim` and pass the returned waveforms in. Each module's
docstring is its contract.

| Module | What it extracts |
|---|---|
| `extract_pad.py` | pad DC, switching and AC-capacitance values |
| `extract_esd.py` | TLP/HBM pulse voltage and leakage |
| `extract_clamp.py` | clamp path charge and window peak |
| `_waveform.py` | the trace validation and windowing all three share |

Their tests are `../tests/test_extract_*.py` and `test_waveform.py`.

The package keeps the name `harness` because records and the specification
cite these paths. The ngspice runner that used to live here was removed in
issue #29; records taken with it stay under their experiment's `records/`.
