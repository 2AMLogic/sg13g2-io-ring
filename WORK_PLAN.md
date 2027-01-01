# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The generated timestamp dates the snapshot. Run `git log -1 -- WORK_PLAN.md` to find the merge that wrote it.

<!-- Maintained automatically by the Guide triage agent. -->
<!-- guide:plan-body:start -->
_Generated: 2027-01-01T09:23:20Z (snapshot; compare against live labels)_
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
- **#91**: Give the GPIO level shifter a defined state while VDD is down
- **#97**: Finish the TB.5 rerun of io_gpio on the power-sequencing netlist (60 GE.9 points, GE.1, GE.2, GE.7) *(held)*
- **#121**: Cut a tagged release with layout renders and signoff files (Bronze requirement) *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#91**: Give the GPIO level shifter a defined state while VDD is down
- **#118**: Investigate how #110 and the streaming-digest change merged into a red main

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
- **#91**: Give the GPIO level shifter a defined state while VDD is down *(curated)*
- **#97**: Finish the TB.5 rerun of io_gpio on the power-sequencing netlist (60 GE.9 points, GE.1, GE.2, GE.7) *(curated)* *(held)*
- **#118**: Investigate how #110 and the streaming-digest change merged into a red main *(curated)*

## Proposed (Architect / Hermit)

- **#114**: Share the request-writing build() and main() of the two GPIO bench generators *(hermit)*
- **#120**: Grade TB.2 from the fleet reports and manifest it archives *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 0 |
| Important | 5 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 2 |
| Held, no other bucket | 1 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 1 |
| Curated | 6 |
| Architect / Hermit proposals | 2 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
