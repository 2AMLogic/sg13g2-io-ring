#!/usr/bin/env bash
# TB.2 (ESD_CELL with io_clamp_vddio, unpowered) on the batch fleet.
#
#   ESD_CELL=io_gpio (default), io_ana or io_ana_lc selects one pad for all three steps.
#   run.sh gen       write the decks and requests (SCRATCH/gen)
#   run.sh run [WAIT_S]  submit the pad and its paired controls as one batch job (--wait-for-capacity, default 600)
#   run.sh collect   parse the reports, grade, write RECORD
#
# The request goes to the batch fleet; there is no local fallback.
# The decks live in SCRATCH, outside the repository: `gen`
# regenerates them byte for byte, and the record keeps every deck's SHA-256.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
CELL="${ESD_CELL:-io_gpio}"
case "$CELL" in
  io_gpio)   DEFAULT_SCRATCH=/tmp/sg13g2-io-ring-gpio-esd; RECORDS="$HERE/records" ;;
  io_ana|io_ana_lc) DEFAULT_SCRATCH="/tmp/sg13g2-io-ring-$CELL-esd"; RECORDS="$HERE/records/$CELL" ;;
  *) echo "Unknown TB.2 pad: $CELL" >&2; exit 2 ;;
esac
SCRATCH="${GPIO_ESD_SCRATCH:-$DEFAULT_SCRATCH}"
GEN="$SCRATCH/gen"
OUT="$SCRATCH/out"
STAMP="$(date -u +%Y%m%d-%H%M%S)-$(git -C "$REPO" rev-parse --short HEAD)"
RECORD="${GPIO_ESD_RECORD:-$RECORDS/$STAMP}"
export PDK_ROOT="${PDK_ROOT:-$HOME/share/pdk}" PDK="${PDK:-ihp-sg13g2}" KLT_SIM_BACKEND=batch

if [[ ${1:-} = gen || ${1:-} = run ]] && [ -e "$OUT/all.log" ]; then
  echo "Existing batch attempt in $OUT. Choose a fresh GPIO_ESD_SCRATCH for a new attempt." >&2
  exit 1
fi

case "${1:-}" in
  gen)
    mkdir -p "$GEN"
    python3 "$HERE/esd_bench.py" gen "$GEN" "$CELL"
    ;;
  run)
    mkdir -p "$OUT"
    klt sim "$GEN/all.request.json" --backend batch --wait-for-capacity "${2:-600}" \
      -o "$OUT/all" --report-out "$OUT/all.report.json.gz" 2>&1 | tee "$OUT/all.log"
    ;;
  collect)
    if [ ! -s "$OUT/all.report.json.gz" ]; then
      echo "gpio-esd: no report in $OUT: nothing to collect" >&2
      exit 1
    fi
    mkdir -p "$(dirname "$RECORD")"
    mkdir "$RECORD" || { echo "Cannot create $RECORD; records are append-only" >&2; exit 1; }
    mkdir "$RECORD/klt"
    gzip -9 -c "$GEN/all.request.json" > "$RECORD/klt/all.request.json.gz"
    cp "$OUT/all.report.json.gz" "$OUT/all.log" "$RECORD/klt/"
    cp "$GEN/manifest.json" "$RECORD/manifest.json"
    python3 "$HERE/esd_bench.py" collect "$GEN" "$RECORD" "$OUT/all=$RECORD/klt/all.report.json.gz"
    echo "record: $RECORD"
    ;;
  *)
    sed -n '2,12p' "$0"
    exit 2
    ;;
esac
