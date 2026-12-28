#!/usr/bin/env bash
# Analog pad capacitance and leakage on the batch fleet.
#
#   run.sh gen           write the decks and request (SCRATCH/gen)
#   run.sh run [WAIT_S]  submit as one batch job (--wait-for-capacity, default 600)
#   run.sh collect       parse the report, grade, write a new record
#
# There is no local fallback.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
SCRATCH="${ANALOG_CAP_SCRATCH:-/tmp/sg13g2-io-ring-analog-cap}"
GEN="$SCRATCH/gen"
OUT="$SCRATCH/out"
export PDK_ROOT="${PDK_ROOT:-$HOME/share/pdk}" PDK="${PDK:-ihp-sg13g2}"

case "${1:-}" in
  gen)
    python3 "$HERE/cap_bench.py" gen "$GEN"
    ;;
  run)
    mkdir -p "$OUT"
    klt sim "$GEN/all.request.json" --backend batch --wait-for-capacity "${2:-600}" \
      -o "$OUT/all" --report-out "$OUT/all.report.json.gz"
    ;;
  collect)
    RECORD="${ANALOG_CAP_RECORD:-$HERE/records/$(date -u +%Y%m%d-%H%M%S)-$(git -C "$REPO" rev-parse --short HEAD)}"
    if [ -e "$RECORD" ]; then
      echo "analog-cap: $RECORD exists; records are append-only" >&2
      exit 1
    fi
    python3 "$HERE/cap_bench.py" collect "$GEN" "$RECORD" "$OUT/all" "$OUT/all.report.json.gz"
    echo "record: $RECORD"
    ;;
  *)
    sed -n '2,9p' "$0"
    exit 2
    ;;
esac
