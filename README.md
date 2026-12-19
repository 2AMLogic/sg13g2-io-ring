# sg13g2-io-ring

A Dual-voltage 1.2 V / 3.3 V I/O pad ring and ESD cell family on the [IHP SG13G2](https://github.com/IHP-GmbH/IHP-Open-PDK) open PDK,
designed by AI agents driving
[klayout-tools](https://github.com/2AMLogic/klayout-tools) and the open-source
flow — xschem + ngspice, with layout, DRC, and LVS through klayout-tools.

It provides abutment-compatible perimeter I/O, power, corner, and ESD clamp cells bridging IHP SG13G2's 1.2 V core logic domain and 3.3 V external package pins.

## Status

```
Area (measured, post-layout): not yet measured
Design stage: spec
```

<!-- The two fields above are correct as they stand for a repo where nothing is
     built yet, so there is nothing to fill in here — only to keep current. They
     are a fixed-location summary a chip-level integrator reads without parsing
     the prose below, so the keys, their spelling, and their order do not change.

     Area (measured, post-layout): the as-built area of a DRC-clean,
     LVS-matched layout, as a number with units (e.g. 1.059 mm²), taken from
     this repo's own committed measurement. Never a target, a plan, or an
     estimate — the ratified bound is the AREA row of the target-specification
     table below. Until a layout exists, the literal "not yet measured".

     Design stage: exactly one token, from this ladder, in order —
     spec | schematic-sim | layout-DRC-LVS-clean | extracted-verified | silicon
     — describing what this repo has produced and recorded evidence for, never
     what it is aiming at. One token; not a range, not a hedge, not prose. -->

**Just opened, specification phase.** Nothing is designed yet, nothing has been
taped out, and nothing has been measured.

**Not being built yet:**
- **Multi-gigabit matched CML SerDes or 60 GHz RF GSG launch pads.** This family covers CMOS bidirectional GPIO, low-capacitance analog pass-through, supply, rail-clamp, filler, and corner cells.
- **Silicon TLP/HBM tester qualification.** Pre-silicon verification proves transient clamp turn-on, holding/clamping voltage below gate-oxide breakdown, leakage, and extracted pad capacitance across PVT.

## Built agent-native

Every specification, decision record, testbench, and line of documentation in
this repo is produced by AI agents working from a ratified spec and an
append-only evidence trail — not human-authored work that agents merely
assisted with. Verification is the product: every claim traces to a recorded
result. Where the agents hit friction with the open-source tooling — most often
[klayout-tools](https://github.com/2AMLogic/klayout-tools) — that friction gets
filed as a public issue against the tool itself, so the fix benefits everyone
using IHP SG13G2, not just this repo.

## Target specification (DRAFT — engineering to ratify, see issue #1)

| Parameter | Target | Stretch |
|---|---|---|
| Core / I/O supplies (`VDD` / `VDDIO`) | `VDD`: 1.2 V ± 10%; `VDDIO`: 3.3 V ± 10% across `-40 °C` to `125 °C` | — |
| GPIO output drive (`V_OH` / `V_OL` at `±4 mA` / `±8 mA` programmable) | `V_OH >= 0.8 * VDDIO`, `V_OL <= 0.4 V` across 45 PVT corners | Programmable slew & pull-up/pull-down |
| GPIO input receiver (`V_IH` / `V_IL` + Schmitt hysteresis) | `V_IH <= 2.0 V`, `V_IL >= 0.8 V`, hysteresis `>= 200 mV` | — |
| Max toggle frequency (`20 pF` external load, `ss`, `125 °C`) | ≥ 50 MHz | ≥ 100 MHz |
| ESD diode + active `VDDIO`-`VSSIO` rail clamp stress bench (`1.3 A` 100 ns HBM-equivalent pulse) | Peak pad/internal gate voltage stays below `sg13_hv` transient SOA ceiling; DC leakage ≤ 100 nA at `25 °C` | ≤ 20 nA at `25 °C` |
| Analog pass-through pad total extracted capacitance (`pad + ESD`) | ≤ 350 fF (with low-cap RF/high-speed variant ≤ 150 fF documented) | ≤ 100 fF |
| Ring abutment pitch & continuity | Clean `klt drc` / `klt lvs` on single cells and an abutted 4-side mini-ring (`VDD`, `VSS`, `VDDIO`, `VSSIO` continuous) | — |

Issue #1 takes this target spec through review. A separate EE reviewer and a
separate market reviewer, neither the author of the PR or of the design, read centrally pinned
instructions and record their reviews against the PR's current head; the
operator then ratifies, and the `2am/ratification` status turns green. The
review instructions are not stored in this repo, and a new push to the PR
starts the reviews over.

## Repo layout

```
design/        schematics (xschem)
layout/        physical verification (DRC/LVS) + its tooling; artifact locations set by the adopted flow
measurements/  silicon characterization (empty until tape-out)
sim/           analog testbenches + PVT corner results
spec/          ratified spec + decision records
WORK_LOG.md    merged pull requests and closed issues
WORK_PLAN.md   backlog snapshot from GitHub labels
```

## License

Apache License 2.0 — see [LICENSE](LICENSE).
