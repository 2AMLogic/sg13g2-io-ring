#!/usr/bin/env bash
# io_gpio mismatch Monte Carlo (GE.3, GE.4, GE.6, GE.7; MC.1-MC.7; NC.5) on the batch fleet.
#
#   run.sh gen                       write the decks and requests (SCRATCH/gen)
#   run.sh submit [GROUP...]         klt sim --submit-only, --wait-for-capacity 600, per group
#   run.sh attach GROUP              collect a submitted group into RECORD/klt
#   run.sh collect                   parse the reports, evaluate, write RECORD
#   run.sh record                    render RECORD/record.md from results.json
#   run.sh probe UNIT                one unit locally through klt sim (debug only, not evidence)
#   run.sh selftest                  hermetic tests, no PDK and no fleet
#
# GROUP is ge34, ge6, ge7 or ctl. Every request goes to the batch fleet; there is
# no local fallback for the grid. The generated decks live in SCRATCH (outside the
# repository): `gen` regenerates them byte for byte from the committed code and
# the DUT, and the record keeps every deck's SHA-256 in manifest.json and one deck
# per kind under decks/.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
SCRATCH="${GPIO_MC_SCRATCH:-/tmp/sg13g2-io-ring-gpio-mc}"
GEN="$SCRATCH/gen"
OUT="$SCRATCH/out"
STAMP="$(date -u +%Y%m%d-%H%M%S)-$(git -C "$REPO" rev-parse --short HEAD)"
RECORD="${GPIO_MC_RECORD:-$HERE/records/$STAMP}"
export PDK_ROOT="${PDK_ROOT:-$HOME/share/pdk}" PDK="${PDK:-ihp-sg13g2}" KLT_SIM_BACKEND=batch
#: decks per fleet job: a slice of 1200 ramp draws or 2400 operating-point draws
#: runs in minutes on the slice's 16-worker pool.
UNITS_PER_JOB="ge34=1200 ge6=2400 ge7=2400 ctl=0"

units_per_job() { local v; v="$(echo "$UNITS_PER_JOB" | tr ' ' '\n' | grep "^$1=" | cut -d= -f2)"; echo "$v"; }

groups() {
  if [ "$#" -gt 0 ]; then printf '%s\n' "$@"; else printf '%s\n' ge34 ge6 ge7 ctl; fi
}

case "${1:-}" in
  gen)
    mkdir -p "$GEN" "$OUT" "$RECORD/klt" "$RECORD/decks"
    python3 "$HERE/mc_bench.py" gen "$GEN"
    gzip -9 -c "$GEN/manifest.json" > "$RECORD/manifest.json.gz"
    for g in ge34 ge6 ge7 ctl; do gzip -9 -c "$GEN/$g.request.json" > "$RECORD/klt/$g.request.json.gz"; done
    python3 - "$GEN" "$RECORD/decks" <<'EOF'
import json, shutil, sys
from pathlib import Path
gen, dest = Path(sys.argv[1]), Path(sys.argv[2])
manifest = json.loads((gen / "manifest.json").read_text())
seen = set()
for group in manifest["groups"].values():
    for unit in group:
        key = (unit["group"], unit["kind"], unit["point"]["res"])
        if key in seen or unit["point"]["draw"] != 7:
            continue
        seen.add(key)
        shutil.copy(gen / f"{unit['id']}.spice", dest / f"{unit['id']}.spice")
shutil.copy(gen / "io_gpio.spice", dest / "io_gpio.spice")
EOF
    echo "gen: $GEN  record: $RECORD"
    ;;
  submit)
    shift
    mkdir -p "$OUT" "$RECORD/klt"
    for g in $(groups "$@"); do
      # A split `--submit-only` into a directory that already holds a shard map
      # returns the map's jobs and launches nothing, whatever the request holds
      # (seen 2026-12-24: the second pull grid came back as the first one's jobs).
      if [ -f "$OUT/$g/batch-shards.json" ]; then
        echo "gpio-mc: $OUT/$g/batch-shards.json exists: submit would re-attach to those jobs, not launch. Move it away or set GPIO_MC_SCRATCH." >&2
        exit 1
      fi
      n="$(units_per_job "$g")"
      args=(--submit-only --wait-for-capacity 600 --max-concurrent-jobs 12 -o "$OUT/$g")
      if [ "$n" != "0" ]; then args+=(--max-units-per-job "$n"); fi
      {
        echo "## $g ($(date -u +%FT%TZ))"
        echo "klt sim <gen>/$g.request.json --backend batch ${args[*]} --format json"
      } >> "$RECORD/commands.txt"
      echo "== submit $g"
      klt sim "$GEN/$g.request.json" --backend batch "${args[@]}" --format json 2>&1 | tee "$RECORD/klt/$g.submit.txt"
    done
    ;;
  attach)
    g="$2"
    if [ -f "$OUT/$g/batch-shards.json" ]; then
      target="$OUT/$g/batch-shards.json"
    else
      target="$(grep -oE 'klt-sim-[0-9a-f]{12}' "$RECORD/klt/$g.submit.txt" | head -1)"
    fi
    args=(--attach "$target" -o "$OUT/$g" --report-out "$RECORD/klt/$g.report.json.gz")
    n="$(units_per_job "$g")"
    if [ "$n" != "0" ]; then args+=(--max-units-per-job "$n"); fi
    echo "klt sim <gen>/$g.request.json --backend batch ${args[*]} --format json  # attach $(date -u +%FT%TZ)" >> "$RECORD/commands.txt"
    klt sim "$GEN/$g.request.json" --backend batch "${args[@]}" --format json > "$OUT/$g.attach.txt" 2>&1 || true
    tail -3 "$OUT/$g.attach.txt" | sed 's/^klt sim .*--attach/<klt sim ... --attach/' > "$RECORD/klt/$g.attach.tail"
    ;;
  collect)
    pairs=()
    for g in ge34 ge6 ge7 ctl; do
      [ -f "$RECORD/klt/$g.report.json.gz" ] && pairs+=("$OUT/$g=$RECORD/klt/$g.report.json.gz")
    done
    python3 "$HERE/mc_bench.py" collect "$GEN" "$RECORD" "${pairs[@]}"
    python3 "$HERE/mc_bench.py" record "$RECORD"
    ;;
  record)
    python3 "$HERE/mc_bench.py" record "${2:-$RECORD}"
    ;;
  probe)
    python3 "$HERE/mc_bench.py" probe "$GEN" "$OUT/probe" "$2"
    ;;
  selftest)
    python3 -m unittest discover -s "$REPO/sim/tests" -p "test_*.py" 2>&1 | tail -3
    ;;
  *)
    sed -n '2,16p' "$0"
    exit 2
    ;;
esac
