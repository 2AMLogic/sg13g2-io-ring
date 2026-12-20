# spec

**Status: RATIFIED on merge for the GPIO (#7) and standalone clamp (#8)
simulation stimuli and statistical methods.** These are SUP.1–SUP.3 as
stimuli, ESD.4, ESD.10, §6.1, PVT.1–PVT.3, PVT.5–PVT.6, MC.1–MC.4 and
MC.6–MC.7 as methods including the §7.1 point selection. The 3.63 V external
rail defines a test condition with device-bias feasibility pending.

**Proposed pending evidence:** §1 schematic topologies, applicable
SUP.4–SUP.7, GF.1–GF.5, GE.1–GE.7, GE.9, LU.1, ESD.1–ESD.3,
ESD.5–ESD.9, ESD.11, PVT.4, the MC.5 seed procedure pending replay,
§7.1 numerical limits and passive corners, TB.1–TB.6 fixtures and pass
criteria, and NC.2–NC.5 controls. The
specification and DR-0001 tables define each cell's applicability.
Analog-pad targets, geometry and ring signoff remain proposed.
The ratifying PR requires distinct EE and market reviews and operator
approval with a passing `2am/ratification` on its merged head.

The [evidence handoff](decision-records/DR-0001-target-spec.md#evidence-handoff-for-issues-7-and-8)
defines the initial characterization and subsequent ratification required for
final acceptance of #7 and #8. Issue #17 tracks the remaining ratification.

| File | What it is |
|---|---|
| [I/O ring specification](io-ring.md) | Row-by-row scope for #7 and #8, limits, source basis, measurements and controls |
| [DR-0001](decision-records/DR-0001-target-spec.md#partial-ratification-for-issues-7-and-8) | Partial ratification scope, PDK audit, open supply and protection questions, and evidence handoff |

Agents do not relax a ratified row to make a result pass. A change to a row
is a new decision record.
