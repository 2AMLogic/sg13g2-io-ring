# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The generated timestamp dates the snapshot. Run `git log -1 -- WORK_PLAN.md` to find the merge that wrote it.

<!-- Maintained automatically by the Guide triage agent. -->
<!-- guide:plan-body:start -->
_Generated: 2026-12-19T23:29:00Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#4**: Add SG13G2 pad DC, AC-capacitance and switching extractors with known-answer tests

## Important

`loom:important`; taken before unlabelled work.

- **#1**: Draft target specification for SG13G2 1.2 V / 3.3 V GPIO, analog pass-through, supply, rail-clamp, and corner pad cells (spec/io-ring.md + DR-0001)

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#4**: Add SG13G2 pad DC, AC-capacitance and switching extractors with known-answer tests

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#1**: Draft target specification for SG13G2 1.2 V / 3.3 V GPIO, analog pass-through, supply, rail-clamp, and corner pad cells (spec/io-ring.md + DR-0001)

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

_None._

## Proposed

Issues carrying `loom:curated`.

- **#1**: Draft target specification for SG13G2 1.2 V / 3.3 V GPIO, analog pass-through, supply, rail-clamp, and corner pad cells (spec/io-ring.md + DR-0001) *(curated)*
- **#4**: Add SG13G2 pad DC, AC-capacitance and switching extractors with known-answer tests *(curated)*

## Proposed (Architect / Hermit)

_None._

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 1 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 1 |
| In Progress (`loom:building`) | 1 |
| Held, no other bucket | 3 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 0 |
| Curated | 2 |
| Architect / Hermit proposals | 0 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
