# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The generated timestamp dates the snapshot. Run `git log -1 -- WORK_PLAN.md` to find the merge that wrote it.

<!-- Maintained automatically by the Guide triage agent. -->
<!-- guide:plan-body:start -->
_Generated: 2026-12-30T05:55:59Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#98**: Force the GPIO driver high-impedance while VDD is down, with a power-sequencing bench *(held: champion merge-risk hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

- **#7**: Design and simulate the SG13G2 bidirectional GPIO cell *(held)*
- **#17**: Ratify the DR-0001 schematic simulation targets *(held)*
- **#84**: Run the ESD pulse bench (TB.2) on the analog pad cells with the rail clamp *(held)*
- **#91**: Give the GPIO level shifter a defined state while VDD is down
- **#97**: Finish the TB.5 rerun of io_gpio on the power-sequencing netlist (60 GE.9 points, GE.1, GE.2, GE.7) *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#84**: Run the ESD pulse bench (TB.2) on the analog pad cells with the rail clamp *(held)*
- **#91**: Give the GPIO level shifter a defined state while VDD is down

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#98**: Force the GPIO driver high-impedance while VDD is down, with a power-sequencing bench — closes #91 *(held: champion merge-risk hold)*

## Proposed

Issues carrying `loom:curated`.

- **#3**: Design SG13G2 1.2 V-to-3.3 V level shifter, Schmitt GPIO transceiver, and active VDDIO rail-clamp schematics across PVT *(curated)* *(held)*
- **#7**: Design and simulate the SG13G2 bidirectional GPIO cell *(curated)* *(held)*
- **#17**: Ratify the DR-0001 schematic simulation targets *(curated)* *(held)*
- **#84**: Run the ESD pulse bench (TB.2) on the analog pad cells with the rail clamp *(curated)* *(held)*
- **#91**: Give the GPIO level shifter a defined state while VDD is down *(curated)*
- **#97**: Finish the TB.5 rerun of io_gpio on the power-sequencing netlist (60 GE.9 points, GE.1, GE.2, GE.7) *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#70**: Remove shared probe state from the GPIO request generators *(hermit)* *(held)*
- **#86**: Share the klt draw and JSON subprocess helpers across layout runners *(hermit)*
- **#89**: Share closed-window peak calculations in the clamp and ESD extractors *(hermit)*
- **#93**: Use one submission receipt parser for clamp attach and collect *(hermit)*
- **#99**: Read the analog capacitance report once for grading and archival *(hermit)*
- **#103**: Reuse the streaming file digest in six layout evidence runners *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 0 |
| Important | 5 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 1 |
| Held, no other bucket | 1 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 1 |
| Curated | 6 |
| Architect / Hermit proposals | 6 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
