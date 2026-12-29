# gpio-seq: power sequencing of `io_gpio`

Exploratory characterization (issue #91) of the pad with one rail up and the
other off, moving or removed. Nothing here grades a row of `spec/io-ring.md`:
the cutoff and the current bound are criteria of this bench.
[`seq_bench.py`](seq_bench.py) holds every source, case and bound;
[`run.sh`](run.sh) submits the decks to the batch fleet and records them.

## Stimuli

| Item | Value |
|---|---|
| Rail ramps | linear, 10 µs from 0 to the corner's value (and back) |
| Rail off | held at 0 V by an ideal source (a floating rail is not modelled) |
| Core inputs | follow the instantaneous VDD (`B` sources), 0 or VDD |
| PAD | forced to 0, 1/2 or 1 × the instantaneous VDDIO through a 0 V sense source |
| Points | `tt`, `ff`, `ss`, `fs`, `sf` × −40, 25, 125 °C × `ll`, `hh`: 30 per case |
| Integration | Gear (trapezoidal rings on the stiff pad source and reads as pad current), 20 ns maximum step |

| Sequence | Order and holds |
|---|---|
| `vddio_first` | VDDIO up at 1 to 11 µs; seed kick 12 to 13 µs; VDD off until 60 µs with PAD at VDDIO/2, 0 (21 µs), VDDIO/2 (31 µs), VDDIO (41 µs), VDDIO/2 (51 µs); VDD up 60 to 70 µs; PAD 0 (81 µs), VDDIO (91 µs); end 100 µs |
| `vdd_first` | VDD up at 1 to 11 µs; VDDIO up 20 to 30 µs; PAD VDDIO/2, 0 (41 µs), VDDIO (51 µs); end 60 µs |
| `removal` | both rails up from the operating point; PAD VDDIO/2, 0 (11 µs), VDDIO (16 µs); VDD down 20 to 30 µs with PAD at VDDIO/2 (20 µs); PAD 0 (41 µs), VDDIO/2 (51 µs), VDDIO (61 µs); end 70 µs |

**Initial states.** In `vddio_first` the latches have no defined state while
VDD is down, so a switch (200 Ω, 1 TΩ open) pulls one latch node of each
up-shifter to VSSIO for 1 µs and opens. The seeds are `contend` (every output
device on), `safe` (the complement), `up`, `down` and `cross` (slice A pulls up,
slice B pulls down); `contend` is run again with the core asking to drive high.
The kick and 1 µs after it are excluded from every measurement. In `removal` the
powered core inputs (`hiz`, `drive_hi`, `drive_lo`, `pull`) set the latches, and
`vdd_first` runs the same four core states. The latch nodes are free outside the
kick, and every read records them; the record counts the points where the seed
was still latched at the first VDD-off read.

## Criteria

With **VDD below 0.30 V** and **VDDIO above 0.9 of the corner's value**:

- both slices' PMOS and NMOS gates and the pull-down gate within 0.30 V of off;
- |IPAD| ≤ 1 µA at each settled read, with PAD forced at 0, VDDIO/2 and VDDIO;
- |IPAD| above 1 µA for at most 100 ns in total, outside 0.5 µs after a pad-source
  edge (internal nodes switching leave nanosecond charge spikes).

And in every sequence, no PMOS gate on together with an NMOS or pull-down gate.
Peak currents, durations and the ramp of VDDIO below 0.9 are reported.

## Records

`records/<id>/` is append-only: `record.md`, the netlist and the `tt_25C_ll`
decks under `decks/`, `manifest.json` (every deck's SHA-256), the fleet report,
`results.json.gz` (every measurement), one trace per unit under `traces/`
(rails, PAD voltage and current, IVDDIO, the four driver gates and the pull-down
enable, every 200 ns) and the submission transcript.

`records/<id>-poc-trip/` is the DC trip point of the core-supply detector alone
([`poc_trip.py`](poc_trip.py)).

Not covered: VDD held between 0.30 V and the functional core supply (the pad
state there is whatever was latched), ramp rates other than 10 µs, a floating
core rail, mismatch, resistor corners, and layout parasitics.
