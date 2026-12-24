#!/usr/bin/env python3
"""Exploratory: the whole-cell GE.5 toggle deck with the `dantenna` transit time set to 1 ps.

    python3 toggle_tt.py --path out in --corner ss_125C_ll [--pdk-root PATH] [--timeout 600]

**A model alteration, never a record.** The deck is the bench's own toggle
body (`sim/gpio-tran/gen_requests.py`, `toggle()`), with the two `altermod`
lines that clear the 125 C stall (README.md) added before the run. It answers
the design question the stall hides, whether the cell toggles at `ss_125C_ll`
at 50 MHz, and prints the GE.5 edge-by-edge result as the collector would:
missed half-cycles over the 80 checked periods, the slowest 90 % / 10 %
crossing and the margin left in its half-cycle. One ngspice per path, in
sequence.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRAN = HERE.parent
sys.path.insert(0, str(TRAN.parent))
import gpio_common as g  # noqa: E402

_gen = importlib.util.spec_from_file_location("tran_gen_requests", TRAN / "gen_requests.py")
gen = importlib.util.module_from_spec(_gen)
_gen.loader.exec_module(gen)

#: the `tt` variant of repro.py.
ALTERS = ["altermod darea tt=1e-12", "altermod dperim tt=1e-12"]
#: stimulus and destination node of each path (`gen_requests.toggle`).
SIGNALS = {"out": ("dout", "pad"), "in": ("pad", "din")}
DAT = "toggle_tt.dat"


def deck(pdk_root: Path, body: str, corner: str, path: str, work: Path) -> str:
    """The bench body wrapped in the models of `corner`, the alteration, and a
    `wrdata` of the stimulus and destination waveforms into `work`."""
    process, temperature, _ = g.parse_corner_name(corner)
    pdk = Path(pdk_root) / "ihp-sg13g2"
    stimulus, destination = (f"v({node})" for node in SIGNALS[path])
    lines = ["* TB.6 toggle with the dantenna transit time set to 1 ps: exploratory, not a record.",
             "* Written by sim/gpio-tran/repro/toggle_tt.py.", f".temp {temperature:g}"]
    lines += [f'.lib "{pdk / entry["lib"]}" {entry["section"]}' for entry in g.sections(process)]
    lines += [body.rstrip(), ".control"]
    lines += [f"pre_osdi '{pdk / o['pdk_relative']}'" for o in g.osdi_preload()]
    lines += ["set num_threads=1", "set filetype=ascii", *ALTERS, f"tran 50p {gen.T_STOP_S:g} 0 50p",
              f"wrdata {work / DAT} {stimulus} {destination} {stimulus} {stimulus}", ".endc", ".end", ""]
    return "\n".join(lines)


def crossings(t, y, level, rising):
    """Linearly interpolated times `y` crosses `level`, inside the checked window."""
    out = []
    for i in range(1, len(t)):
        if (rising and y[i - 1] < level <= y[i]) or (not rising and y[i - 1] > level >= y[i]):
            u = t[i - 1] + (level - y[i - 1]) / (y[i] - y[i - 1]) * (t[i] - t[i - 1])
            if gen.CHECK_FROM_S <= u <= gen.CHECK_TO_S:
                out.append(u)
    return out


def grade(path: str, code: str, t, s, d) -> str:
    """The GE.5 rule of `collect.py` on the written waveforms."""
    vdd, vddio = g.SUPPLIES[code]
    s_hi = vdd if path == "out" else vddio
    d_hi, d_lo = (0.9 * vddio, 0.1 * vddio) if path == "out" else (0.9 * vdd, 0.1 * vdd)
    s_rise, s_fall = crossings(t, s, 0.5 * s_hi, True), crossings(t, s, 0.5 * s_hi, False)
    up, down = crossings(t, d, d_hi, True), crossings(t, d, d_lo, False)
    missed, delays, slacks = 0, [], []
    # the 80 checked periods; the series run one period further so a late
    # crossing is seen on the wrong side of its half-cycle, as in collect.py.
    n = min(gen.CHECK_PERIODS, len(s_rise) - 1, len(s_fall))
    for k in range(n):
        for start, end, series in zip((s_rise[k], s_fall[k]), (s_fall[k], s_rise[k + 1]), (up, down)):
            u = next((x for x in series if x > start), None)
            if u is None or u > end:
                missed += 1
            else:
                delays.append(u - start)
                slacks.append(end - u)
    slowest = f"{max(delays) * 1e9:.3f} ns" if delays else "—"
    margin = f"{min(slacks) * 1e9:.3f} ns" if slacks else "—"
    verdict = "pass" if not missed and n == gen.CHECK_PERIODS else "FAIL"
    return (f"{missed} of {2 * n} half-cycles missed; slowest 90 % / 10 % crossing {slowest} after its "
            f"stimulus edge, {margin} before the half-cycle ends; destination {min(d):.4g} .. {max(d):.4g} V; {verdict}")


def run(text: str, work: Path, timeout_s: float) -> tuple[str, list]:
    """`(outcome, [(time, stimulus, destination)])`: `runs`, `stalled` on the
    timeout, `aborted` when ngspice failed."""
    path = work / "toggle_tt.spice"
    path.write_text(text, encoding="utf-8")
    data = work / DAT
    data.unlink(missing_ok=True)
    try:
        subprocess.run(["ngspice", "-n", "-b", str(path)], capture_output=True, text=True, timeout=timeout_s, check=True)
    except subprocess.TimeoutExpired:
        return "stalled", []
    except subprocess.CalledProcessError:
        return "aborted", []
    rows = [l.split() for l in data.read_text(encoding="utf-8").splitlines() if l.strip()]
    return "runs", [(float(r[0]), float(r[1]), float(r[3])) for r in rows if len(r) >= 8]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--path", nargs="+", choices=sorted(SIGNALS), default=["out", "in"])
    ap.add_argument("--corner", choices=("ss_125C_ll", "sf_m40C_hl"), default="ss_125C_ll")
    ap.add_argument("--pdk-root", default=os.environ.get("PDK_ROOT", str(Path.home() / "share/pdk")))
    ap.add_argument("--timeout", type=float, default=600.0)
    ap.add_argument("--work", default=str(HERE / "_build"))
    args = ap.parse_args()
    work = Path(args.work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    code = "ll" if args.corner.endswith("_ll") else "hl"
    for path in args.path:
        _, body = gen.toggle(path, code, os.path.relpath(g.DESIGN, work), False)
        outcome, rows = run(deck(Path(args.pdk_root).expanduser(), body, args.corner, path, work), work, args.timeout)
        if outcome != "runs":
            print(f"tog_{path}_{code} {args.corner}: {outcome}")
            continue
        t, s, d = zip(*rows)
        print(f"tog_{path}_{code} {args.corner} (dantenna tt = 1 ps, exploratory): {grade(path, code, list(t), list(s), list(d))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
