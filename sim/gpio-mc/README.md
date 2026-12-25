# gpio-mc: the mismatch Monte Carlo of `io_gpio`

The mismatch Monte Carlo of `design/io_gpio.spice` for the statistical rows
GE.3, GE.4, GE.6 and GE.7 ([`spec/io-ring.md`](../../spec/io-ring.md) §7.1:
MC.1 to MC.7) with the NC.5 control. [`mc_bench.py`](mc_bench.py) writes the
decks and the requests, grades what comes back and renders the record;
[run.sh](run.sh) carries them to the batch fleet. Pre-silicon simulation only,
against the **proposed** per-draw limits under the operator ruling of
2026-12-24 on #17. A limit is never relaxed here: a draw over a limit is
recorded with its value and a proposed correction, and a draw that did not
converge fails its point (MC.6).

## What runs

One self-contained ngspice deck per draw, carried to the fleet as `klt sim`
deck-list requests. 21,600 mismatch draws and 72 control units.

| Group | Rows and measurement | Points (MC.3) | Resistor sections | Decks |
|---|---|---|---|---|
| `ge34` | GE.3 and GE.4: the TB.6 receiver ramp, `PAD` 0 → `VDDIO` → 0 over 1 ms, driver off; `VIH` and `VIL` at the 50 % crossings of `DIN` | `tt_25C_nn`, `ff_m40C_hh`, `ss_125C_ll`, `ff_125C_hh` | `res_typ` | 4800 |
| `ge6` | GE.6: the TB.5 tri-state point, `PAD` at 0, `VDDIO` / 2 and `VDDIO` | `tt_25C_nn`, `ff_125C_hh` | `res_typ` | 2400 |
| `ge7` | GE.7: the TB.5 pull point, `PAD` at `VDDIO` / 2, `OE` low, `PD` high | the four `ge34` points | `res_typ`, `res_bcs`, `res_wcs` | 14,400 |
| `ctl` | NC.5: the replay of two planned seeds (draws 7 and 603) and the same two seeds on the plain sections, at every point and resistor corner | all 18 | | 72 |

**Sections (MC.2).** `mos_<p>_mismatch` of both MOS libraries and the
`_mismatch` section of the point's resistor corner; `cap_typ` and the diodes
stay typical (§6.1: the diode models have no statistics).

**Seeding (MC.5).** Seed = `SEED_BASE + draw`, with `SEED_BASE = 20261225`.
Each deck runs `setseed <seed>` and then `reset`, the re-parse that pins the
instance-parameter `agauss` draws on ngspice-47, before each of its two
solves (the finding of [`../clamp-vddio`](../clamp-vddio/README.md), "Seeding").
The replay of a selected seed in a second unit must reproduce every printed
value, and it did at all 18 points, across fleet jobs and between the fleet
and a local run.

**Witnesses (MC.7).** Every deck carries one fixed-bias copy per family the
mismatch sections cover, with the W and L of a DUT instance: HV NMOS
(`XMNPD` of the pull-down, 5 / 0.6 µm) and HV PMOS (`XMP_PAD` of a driver
slice, 13 / 0.5 µm) at VDS = VGS = 3.30 V (PMOS VSD = VSG = 3.30 V); LV NMOS
and LV PMOS (`XLV_N`, `XLV_P` of the down-shifter) at 1.20 V; and the `rppd`
`XRPD` of the pull-down with 1.0 V across it. They are solved at a separate
operating point after the row's own analysis, so the row keeps its specified
conditions. NC.5 requires every witness to vary across enabled seeds, the two
selected seeds to differ on every witness, the replays to be identical, and
the plain control to be invariant.

Each witness is one device (`m = 1`). `XMP_PAD` has `m = 10` in the DUT, and
mismatch sigma scales as 1/sqrt(m·l·w), so the `hvp` witness spreads sqrt(10)
(about 3.2) times as much as that instance. The other four DUT instances have
`m = 1`. The witness sigma of `hvp` is not the driver slice's.

**The latch nodeset of the operating-point decks.** A DC solve of the
up-shifter's cross-coupled latch has a second, unstable equilibrium, at which
a driver gate conducts. Without a hint, 6 of 14,400 pull draws converged to
it and read a pull resistance of 2.2 Ω to 2.9 Ω (a driver slice on, 0.77 A at
midrail). The `ge6` and `ge7` decks carry a `.nodeset` on the `la` and `lb`
nodes of all five up-shifters, to the state their static inputs dictate (OE
and DOUT low; the pull-down's shifter follows PD). It selects the stable state
a powered cell is in and changes no other draw's verdict. It does move the
other 14,394 pull draws slightly, through the different starting guess: 2,153
of them differ between the two records, by at most 5.4e-4 relative. The
witnesses are identical. The six failing draws read 31.8 to 38.6 kΩ with it.

**Deck convention.** Models are the PDK's own `.lib` sections through
`$PDK_ROOT`; the DUT is included by relative path; the control block opens
with the four OSDI files of [`../pdk.json`](../pdk.json), pins one thread and
prints every result as `m_<name> = <value>` at ten digits. `collect` reads
both engine streams: an error line of either means the draw produced no
complete result.

## Run

```
sim/gpio-mc/run.sh gen                       # decks and requests into /tmp/sg13g2-io-ring-gpio-mc/gen
sim/gpio-mc/run.sh submit [GROUP...]         # klt sim --submit-only, --wait-for-capacity 600, per group
sim/gpio-mc/run.sh attach GROUP              # collect one submitted group into RECORD/klt
sim/gpio-mc/run.sh collect                   # parse, evaluate, write RECORD
sim/gpio-mc/run.sh record                    # render RECORD/record.md from results.json
sim/gpio-mc/run.sh probe UNIT                # one unit locally through klt sim (debug only, not evidence)
sim/gpio-mc/run.sh selftest                  # hermetic tests: no PDK, no ngspice, no fleet
```

`GPIO_MC_RECORD` names the record directory (default
`records/<UTC stamp>-<short sha>/`). The generated decks stay outside the
repository: `gen` regenerates them byte for byte from the committed code and
the DUT, and the record keeps every deck's SHA-256 in `manifest.json.gz` and
one deck per kind under `decks/`. Each request states `batch.job_timeout_s`
(2400 s): the fleet's whole-job ceiling would otherwise refuse a slice on the
serial sum of 1200 per-deck timeouts, and a slice of 1200 ramp draws or 2400
operating points runs in two to four minutes on its 16-worker `c7i.4xlarge`
or `m6i.4xlarge`. `submit` refuses a directory that already holds a shard
map: `klt sim --submit-only` re-attaches to such a map's jobs and launches
nothing, whatever the request holds (seen on 2026-12-24; klayout-tools#11104). Each request
also states `batch.job_timeout_s`: the fleet's whole-job ceiling otherwise
refuses a slice on the serial sum of its per-deck timeouts, although a slice
runs in two to four minutes (klayout-tools#11105).

## Reading a record

Records are in `records/<id>/`, append-only.

- **`record.md`**: status, claim, completeness, identification (spec
  revision, DUT hash, commits, simulator, PDK and OSDI, fleet jobs), commands,
  one digest table per row (N, mean, sigma, minimum, maximum over the passing
  draws), the witness digests, the NC.5 table, every failure with its proposed
  correction, the model limitations of §6.1 and the fleet notes.
- **`results.json`**: the digests, the NC.5 outcomes, the environment, and
  every unit that did not pass.
- **`draws.tsv.gz`**: every unit's status, pass flag, measured values and
  witnesses by seed (mismatch, replay and plain), the data the digests
  summarise.
- **`klt/`**: the requests as submitted and the `klt sim` envelopes;
  **`decks/`**: one deck per kind and the DUT; **`logs/`**: the engine output
  of one unit per point, resistor corner and kind (draw 7, a selected seed).

## The latest record

[`20261224-233048-e95a663`](records/20261224-233048-e95a663/record.md) is the
whole plan on `design/io_gpio.spice` sha256 `3b448836…`: all 21,600 draws came
back, and NC.5 passes at all 18 points. Its verdicts:

- **GE.7 passes at all twelve points and resistor corners**: the pull
  resistance lies between 31.35 kΩ (`ff_m40C_hh`, `res_bcs`) and 40.48 kΩ
  (`ss_125C_ll`, `res_wcs`) against 20 to 60 kΩ; the mismatch sigma is 0.11
  to 0.13 kΩ, about a third of a percent.
- **GE.6 passes at both points**: the largest pad current of any draw is
  0.927 nA at `tt_25C_nn` against 100 nA and 25.7 nA at `ff_125C_hh` against
  1 µA.
- **GE.3 and GE.4 pass at `tt_25C_nn` and `ss_125C_ll`**: the largest `VIH`
  is 1.649 V and 1.538 V, the smallest `VIL` 1.254 V and 1.170 V, the smallest
  hysteresis 348 mV and 328 mV.
- **GE.3 and GE.4 fail at `ff_m40C_hh` and `ff_125C_hh` under MC.6**: one
  draw in 1200 at each point aborted with `timestep too small` at the
  receiver's switching point (0.242 ms and 0.254 ms), the event the TB.6
  record `cae604e` has at `sf_m40C_hh`. The 1199 draws that ran at each are
  far inside the limits (`VIH` at most 1.857 V, `VIL` at least 1.350 V,
  hysteresis at least 367 mV), so the failures are a numerical event of the
  receiver, not a mismatch outcome. The record names the proposed correction
  for #17.

It supersedes [`20261224-230836-2c98491`](records/20261224-230836-2c98491/record.md),
the first submission, whose GE.6 deck lost two of its three values and whose
pull grids ran without the latch nodeset.

## Tests

`python3 -m unittest discover -s sim/tests` covers the bench without a PDK:
the plan and its counts, every deck's text against the convention, the
parser on both print forms and on the engine's error lines, each per-draw
limit against synthetic draws that pass and that fail one at a time, the
digests, NC.5 against synthetic replays, plain controls and constant
witnesses, the collector on synthetic unit directories, and the record.
