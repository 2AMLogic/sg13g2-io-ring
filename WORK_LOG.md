# Work Log

Merged pull requests and closed issues.

## Entries

### 2026-12-31

- **Issue #84** (closed): Run the ESD pulse bench (TB.2) on the analog pad cells with the rail clamp
- **PR #115**: sim(gpio-esd): record TB.2 and NC.3 for io_ana_lc (FAIL, mostly incomplete)
- **Issue #116** (closed): layout records pin stale supply_pads.py / ring_cells.py digests: main red since #110
- **PR #117**: layout: append records matching current generators (main red since #110)
- **Issue #93** (closed): Use one submission receipt parser for clamp attach and collect
- **PR #109**: Use the collector’s receipt grammar for clamp attach
- **Issue #89** (closed): Share closed-window peak calculations in the clamp and ESD extractors
- **PR #113**: refactor(sim): share closed-window peak calculations in clamp and ESD extractors
- **Issue #86** (closed): Share the klt draw and JSON subprocess helpers across layout runners
- **PR #110**: refactor: share the klt draw and JSON subprocess helpers across layout runners
- **Issue #103** (closed): Reuse the streaming file digest in six layout evidence runners
- **PR #112**: Stream SHA-256 for layout evidence files
- **Issue #99** (closed): Read the analog capacitance report once for grading and archival
- **PR #111**: fix: archive the graded analog capacitance report
- **Issue #106** (closed): Share the missing fleet report diagnostic in the GPIO collectors
- **PR #108**: Share the missing fleet report diagnostic across GPIO collectors

### 2026-12-30

- **PR #104**: docs: Guide document maintenance update
- **PR #105**: refactor: scope the GPIO probe selection to one build() call
- **Issue #70** (closed): Remove shared probe state from the GPIO request generators
- **PR #101**: docs: record io_ana_lc TB.2 upload failure
- **Issue #94** (closed): io_clamp_vddio timer capacitor exceeds MIM.g as one device
- **PR #102**: fix: model each clamp timer plate in the schematic

### 2026-12-29

- **PR #96**: sim: record the io_ana TB.2 run; io_ana_lc still refused capacity
- **Issue #90** (closed): Draw the VDDIO rail clamp cell and check it in abutment
- **PR #95**: layout: draw the VDDIO rail clamp cell and check it in abutment
- **PR #92**: docs: record fleet capacity refusals for the analog TB.2 runs
- **Issue #82** (closed): Draw the io_ana and io_ana_lc pad cells and check them in abutment
- **PR #87**: layout: draw the io_ana and io_ana_lc pad cells and check them in abutment
- **Issue #83** (closed): Compute the VDDIO rail resistance of the drawn ring and the clamp spacing RAIL.1 allows
- **PR #88**: Estimate VDDIO rail resistance and clamp spacing on the passive ring
- **PR #85**: feat: extend the ESD pulse bench to both analog pads
- **Issue #79** (closed): io_corner: VDDIO mitre fails Slt.c.TM1 when the corner is turned and abutted
- **PR #81**: layout: fix VDDIO mitre Slt.c.TM1 on turned, abutted corners
- **Issue #78** (closed): Assemble a closed ring from the corner, supply pad and filler cells and check rail continuity
- **PR #80**: layout: assemble the passive ring and check rail continuity (#78)
- **Issue #71** (closed): Draw the filler cells and the corner cell with a layout generator
- **PR #76**: layout: draw the filler cells and the corner cell with a layout generator (exploratory)

### 2026-12-28

- **PR #75**: layout: draw the four supply pad cells with bond pad and rail connection (exploratory)
- **PR #74**: Add io_ana / io_ana_lc netlists and schematic pad capacitance bench (#73)
- **Issue #72** (closed): Draw the four supply pad cells with bond pad and rail connection
- **Issue #73** (closed): Write netlists for the two analog pass-through pads and measure their pad capacitance

### 2026-12-26

- **PR #68**: sim: share the TB.5 and TB.6 batch launch sequence
- **PR #67**: sim: drop the uncalled threshold, output-level and switching extractors from extract_pad.py
- **Issue #65** (closed): Share the TB.5 and TB.6 batch launch sequence
- **Issue #51** (closed): Remove the uncalled threshold, output-level and switching extractors from extract_pad.py
- **PR #63**: sim: share one sample sigma calculation for the MC.6 and MC.7 digests
- **PR #64**: sim: drop the unused formatting parameters of gpio_common.row and the uncalled mc_bench._fmt
- **PR #61**: sim: share the GPIO DC and transient report intake
- **PR #59**: sim: share one ngspice measurement parser across the collectors
- **PR #56**: sim(clamp-vddio): finish the TB.1, TB.3 and ESD.9 fleet runs; complete record reusing #54's TB.4 and Monte Carlo
- **PR #55**: sim(gpio-esd): wall-clock job bound and stop reasons; fleet refused the TB.2 record again
- **PR #54**: sim(clamp-vddio): run TB.4 and the ESD.9 Monte Carlo on the fleet; one job per group; record writer states what ran
- **Issue #62** (closed): Use one sample sigma calculation for MC.6 and MC.7 digests
- **Issue #60** (closed): Drop the unused formatting parameters of gpio_common.row and the uncalled mc_bench._fmt
- **Issue #57** (closed): Share GPIO DC and transient report intake
- **Issue #58** (closed): Share ngspice measurement parsing across the fleet benches

### 2026-12-25

- **PR #53**: sim: run pdk-smoke through klt sim and retire the in-repo ngspice runner
- **PR #49**: refactor(sim): remove test-only corner-matrix helpers and unused constants
- **PR #52**: sim(gpio-esd): TB.2 bench for io_gpio with the rail clamp (no record yet)
- **Issue #29** (closed): Run PVT grids through `klt sim` and retire the in-repo ngspice runner
- **Issue #44** (closed): Remove the test-only corner-matrix helpers and unused constants from the GPIO bench code
- **PR #48**: sim(clamp-vddio): record refused fleet run of the remaining grids; fix record writer
- **PR #45**: refactor(sim): remove three uncalled definitions from the GPIO bench code
- **Issue #41** (closed): Run the remaining io_clamp_vddio bench grids and mismatch Monte Carlo, and commit a complete record
- **Issue #43** (closed): Remove three uncalled definitions from the GPIO bench code (corner_results, _Line, node_of)
- **PR #40**: sim(gpio-mc): the mismatch Monte Carlo of io_gpio for GE.3, GE.4, GE.6 and GE.7

### 2026-12-24

- **PR #39**: Re-size the io_gpio up-shifter; TB.5 and TB.6 records on the new netlist; diagnose the 125 C toggle stall
- **PR #38**: sim(gpio): first full TB.5 grid, TB.6 bench and record
- **PR #36**: Design and simulate the SG13G2 RC-triggered VDDIO rail clamp (exploratory, issue #8)
- **PR #35**: feat(design): transistor-level io_gpio cell and first DC bench (TB.5)
- **Issue #8** (closed): Design and simulate the SG13G2 RC-triggered VDDIO rail clamp
- **PR #33**: feat: run the PDK's own DRC decks for the 230 rules the curated deck does not model
- **Issue #31** (closed): Add a runner for the PDK's own DRC deck so the pad, latch-up and slit rules in SIGN.1 and SIGN.3 are checked by machine
- **PR #19**: docs: ratify GPIO and rail-clamp simulation stimuli and methods

### 2026-12-22

- **PR #30**: fix: fail CI when the simulation test directory is missing
- **Issue #25** (closed): Remove the absent-directory skip from the CI simulation test step

### 2026-12-21

- **PR #27**: feat: pin the simulation PDK and load SG13G2 models in the harness
- **PR #24**: docs: write the roadmap
- **Issue #26** (closed): Pin the simulation PDK and toolchain, and load the SG13G2 models in the harness

### 2026-12-20

- **PR #21**: refactor: share waveform validation between pad and ESD extractors
- **PR #16**: feat: add pad DC, switching and AC-capacitance extractors with tests
- **PR #14**: docs: add proposed I/O ring target specification and DR-0001
- **Issue #20** (closed): Share identical waveform validation in pad and ESD extractors
- **Issue #2** (closed): Bootstrap SG13G2 PSP103/ngspice pad-characterization and HBM pulse testbench harness plus klt DRC/LVS mini-ring CI
- **Issue #4** (closed): Add SG13G2 pad DC, AC-capacitance and switching extractors with known-answer tests
- **Issue #1** (closed): Draft target specification for SG13G2 1.2 V / 3.3 V GPIO, analog pass-through, supply, rail-clamp, and corner pad cells (spec/io-ring.md + DR-0001)

### 2026-12-19

- **PR #12**: fix: require an ensure_capabilities call in the klt reuse check
- **PR #10**: feat: add klt pin checker, mini-ring rail template and CI
- **PR #9**: feat: add TLP/HBM ESD transient extractor with planted-fault tests
- **Issue #11** (closed): Require the klt capability check in layout runners
- **Issue #6** (closed): Add layout toolchain pin checker, mini-ring script template and CI workflow
- **Issue #5** (closed): Add SG13G2 TLP/HBM clamp transient extractor with planted-fault negative controls
