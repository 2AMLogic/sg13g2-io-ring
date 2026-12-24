#!/usr/bin/env python3
"""The reproducer of the TB.6 stall at 125 C: why `tog_out_ll` and `tog_in_ll` cannot run.

    python3 repro.py [--temp 115 120 125] [--variant baseline tt rs bv] [--timeout 30]

One ngspice per (variant, temperature), run in sequence on the launching host:
each is a single corner, a probe and not a grid. The deck is the smallest that
shows the stall: a `PAD` edge through the receiver's series `rppd` into the
receiver-gate node, with that node's secondary `dantenna` and the first gate of
`io_gpio_hyst` (README.md). The `baseline` variant uses the pinned PDK models as
they are; every other variant changes one parameter of the `dantenna` models
with `altermod` before the run, which is what names the culprit. One line per
run: `runs` with the rows ngspice accepted, `aborted` when ngspice gave up, or
`stalled` when the timeout killed it.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
DESIGN = REPO / "design" / "io_gpio.spice"
#: the model sections of the TB.6 requests that this reproducer needs
#: (`sim/gpio_common.py`), as (PDK-relative library, section).
MODELS = (("libs.tech/ngspice/models/cornerMOSlv.lib", "mos_tt"),
          ("libs.tech/ngspice/models/cornerMOShv.lib", "mos_tt"),
          ("libs.tech/ngspice/models/cornerDIO.lib", "dio_tt"))
OSDI = ("psp103.osdi", "psp103_nqs.osdi", "r3_cmc.osdi", "mosvar.osdi")
#: what each variant changes in the `dantenna` models before the run. The PDK
#: values are in `diodes.lib`: `darea` and `dperim` carry `tt = 7.009e-7`
#: (the `dpantenna` models 1e-12), `rs` of 2.2e5 / 1.7e6 / 4.9e5 ohm and `bv`
#: of 11.64 / 31.86 / 11.64 V.
VARIANTS = {
    "baseline": [],
    "tt": ["altermod darea tt=1e-12", "altermod dperim tt=1e-12"],
    "rs": ["altermod darea rs=0", "altermod dperim rs=0", "altermod dcorner rs=0"],
    "bv": ["altermod darea bv=1e3", "altermod dperim bv=1e3", "altermod dcorner bv=1e3"],
    "xti": ["altermod darea xti=3", "altermod dperim xti=3"],
    "ik": ["altermod darea ik=1", "altermod dperim ik=1", "altermod dcorner ik=1"],
}
#: the run stops here: a healthy deck takes under a second.
STOPS_AFTER_S = 12e-9
VDDIO_V = 2.97
#: the receiver's series resistance: `XRIN` is 1 x 2 um of `rppd`, about 565 ohm.
SERIES_OHM = 565


def deck(pdk_root: Path, design_include: str, temperature_c: float, variant: str) -> str:
    """The reproducer at one temperature and variant. ``design_include`` is
    `design/io_gpio.spice` relative to wherever the deck is written."""
    variant_dir = Path(pdk_root) / "ihp-sg13g2"
    lines = [
        "* TB.6 stall reproducer: a PAD edge through the series rppd into the receiver-gate node,",
        "* with that node's secondary dantenna and the first gate of io_gpio_hyst. One temperature.",
        "* Written by sim/gpio-tran/repro/repro.py.",
    ]
    lines += [f'.lib "{variant_dir / lib}" {section}' for lib, section in MODELS]
    lines += [
        f".temp {temperature_c:g}",
        f"VVDDIO vddio 0 {VDDIO_V:g}",
        "* the `tog_in_<code>` stimulus: PAD from VSSIO to VDDIO with 2.4 ns edges.",
        "VPAD pad 0 PULSE(0 2.97 0 2.4n 2.4n 7.6n 20n)",
        f"RRIN pad rxi {SERIES_OHM}",
        "XDSL 0 rxi dantenna l=2u w=5u",
        f'.include "{design_include}"',
        "XHY rxi rxh vddio 0 io_gpio_hyst",
        ".control",
    ]
    lines += [f"pre_osdi '{variant_dir / 'libs.tech/ngspice/osdi' / o}'" for o in OSDI]
    lines += ["set num_threads=1", *VARIANTS[variant], f"tran 50p {STOPS_AFTER_S:g} 0 50p", "quit", ".endc", ".end", ""]
    return "\n".join(lines)


def run(text: str, work: Path, timeout_s: float) -> tuple[str, int]:
    """`(outcome, rows)` of one ngspice run: `runs` when it returned, `aborted`
    when it stopped on a timestep it could not keep, `stalled` when the timeout
    killed it."""
    path = work / "repro.spice"
    path.write_text(text, encoding="utf-8")
    try:
        r = subprocess.run(["ngspice", "-n", "-b", str(path)], capture_output=True, text=True, timeout=timeout_s)
        out = r.stdout
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
        return "stalled", out.count("Reference value")
    (work / "repro.log").write_text(out, encoding="utf-8")
    rows = [l for l in out.splitlines() if "Data Rows" in l]
    n = int(rows[-1].split(":")[1]) if rows else 0
    return ("aborted" if "Timestep too small" in out else "runs"), n


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pdk-root", default=os.environ.get("PDK_ROOT", str(Path.home() / "share/pdk")))
    ap.add_argument("--temp", type=float, nargs="+", default=[115.0, 120.0, 125.0])
    ap.add_argument("--variant", nargs="+", default=["baseline"], choices=sorted(VARIANTS))
    ap.add_argument("--timeout", type=float, default=30.0, help="seconds per run")
    ap.add_argument("--work", default=str(HERE / "_build"), help="where the deck and the log go (git-ignored)")
    args = ap.parse_args()
    work = Path(args.work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    include = os.path.relpath(DESIGN, work)
    print(f"variant     temp (C)  outcome  rows")
    for variant in args.variant:
        for t in args.temp:
            outcome, n = run(deck(Path(args.pdk_root).expanduser(), include, t, variant), work, args.timeout)
            print(f"{variant:<11} {t:<8g} {outcome:<8} {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
