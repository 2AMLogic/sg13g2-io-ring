# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The generated timestamp dates the snapshot. Run `git log -1 -- WORK_PLAN.md` to find the merge that wrote it.

<!-- Maintained automatically by the Guide triage agent. -->
<!-- guide:plan-body:start -->
_Generated: 2026-12-25T06:15:39Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

- **#7**: Design and simulate the SG13G2 bidirectional GPIO cell
- **#17**: Ratify the DR-0001 schematic simulation targets *(held)*
- **#29**: Run PVT grids through `klt sim` and retire the in-repo ngspice runner
- **#41**: Run the remaining io_clamp_vddio bench grids and mismatch Monte Carlo, and commit a complete record

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#7**: Design and simulate the SG13G2 bidirectional GPIO cell
- **#29**: Run PVT grids through `klt sim` and retire the in-repo ngspice runner
- **#41**: Run the remaining io_clamp_vddio bench grids and mismatch Monte Carlo, and commit a complete record

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#43**: Remove three uncalled definitions from the GPIO bench code (corner_results, _Line, node_of)

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#45**: refactor(sim): remove three uncalled definitions from the GPIO bench code

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

_None._

## Proposed

Issues carrying `loom:curated`.

- **#7**: Design and simulate the SG13G2 bidirectional GPIO cell *(curated)*
- **#17**: Ratify the DR-0001 schematic simulation targets *(curated)* *(held)*
- **#41**: Run the remaining io_clamp_vddio bench grids and mismatch Monte Carlo, and commit a complete record *(curated)*

## Proposed (Architect / Hermit)

- **#44**: Remove the test-only corner-matrix helpers and unused constants from the GPIO bench code *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 0 |
| Important | 4 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 3 |
| In Progress (`loom:building`) | 1 |
| Held, no other bucket | 2 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 0 |
| Curated | 3 |
| Architect / Hermit proposals | 1 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
