# spec

**Status: RATIFIED on merge for the GPIO (#7) and standalone clamp (#8)
schematic targets listed in the specification.** This covers their circuit
topologies, operating and pulse limits, PVT and mismatch matrices, benches
and negative controls. Analog-pad targets, layout and ring signoff remain
proposed. The ratifying PR records the distinct EE and market reviews,
operator approval and passing `2am/ratification` check on the merged head.

| File | What it is |
|---|---|
| [I/O ring specification](io-ring.md) | Row-by-row scope for #7 and #8, limits, source basis, measurements and controls |
| [DR-0001](decision-records/DR-0001-target-spec.md#partial-ratification-for-issues-7-and-8) | Partial ratification scope, PDK audit, supply and protection decisions, and remaining integration questions |

Agents do not relax a ratified row to make a result pass. A change to a row
is a new decision record.
