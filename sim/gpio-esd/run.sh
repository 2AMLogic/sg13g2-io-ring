#!/usr/bin/env bash
# TB.2 (io_gpio with io_clamp_vddio, unpowered) on the batch fleet.
#
#   run.sh gen       write the decks and requests (SCRATCH/gen)
#   run.sh run [WAIT_S]  submit all 72 units as one batch job (--wait-for-capacity, default 600)
#   run.sh collect   parse the reports, grade, write RECORD
#
# The request goes to the batch fleet; there is no local fallback.
# The decks live in SCRATCH, outside the repository: `gen`
# regenerates them byte for byte, and the record keeps every deck's SHA-256.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
SCRATCH="${GPIO_ESD_SCRATCH:-/tmp/sg13g2-io-ring-gpio-esd}"
GEN="$SCRATCH/gen"
OUT="$SCRATCH/out"
STAMP="$(date -u +%Y%m%d-%H%M%S)-$(git -C "$REPO" rev-parse --short HEAD)"
RECORD="${GPIO_ESD_RECORD:-$HERE/records/$STAMP}"
export PDK_ROOT="${PDK_ROOT:-$HOME/share/pdk}" PDK="${PDK:-ihp-sg13g2}" KLT_SIM_BACKEND=batch

case "${1:-}" in
  gen)
    mkdir -p "$GEN"
    python3 "$HERE/esd_bench.py" gen "$GEN"
    ;;
  run)
    mkdir -p "$OUT"
    klt sim "$GEN/all.request.json" --backend batch --wait-for-capacity "${2:-600}" \
      -o "$OUT/all" --report-out "$OUT/all.report.json.gz" > "$OUT/all.log" 2>&1 || true
    tail -n 3 "$OUT/all.log"
    ;;
  collect)
    mkdir -p "$RECORD/klt" "$RECORD/decks"
    if [ ! -s "$OUT/all.report.json.gz" ]; then
      echo "gpio-esd: no report in $OUT: nothing to collect" >&2
      exit 1
    fi
    gzip -9 -c "$GEN/all.request.json" > "$RECORD/klt/all.request.json.gz"
    cp "$OUT/all.report.json.gz" "$OUT/all.log" "$RECORD/klt/"
    cp "$GEN/manifest.json" "$RECORD/manifest.json"
    for id in tb2_pos_tt_25C_typ_typ tb2_neg_tt_25C_typ_typ nc3_pos_tt_25C_typ_typ \
              diag_rs0_pos_tt_25C_typ_typ diag_tt1p_pos_tt_25C_typ_typ; do
      cp "$GEN/$id.spice" "$RECORD/decks/"
    done
    python3 "$HERE/esd_bench.py" collect "$GEN" "$RECORD" "$OUT/all=$RECORD/klt/all.report.json.gz"
    echo "record: $RECORD"
    ;;
  *)
    sed -n '2,12p' "$0"
    exit 2
    ;;
esac
