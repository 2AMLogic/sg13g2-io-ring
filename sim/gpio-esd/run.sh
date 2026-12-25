#!/usr/bin/env bash
# TB.2 (io_gpio with io_clamp_vddio, unpowered) on the batch fleet.
#
#   run.sh gen       write the decks and requests (SCRATCH/gen)
#   run.sh run [GROUP...]  submit each group and wait for it (batch, --wait-for-capacity 600)
#   run.sh collect   parse the reports, grade, write RECORD
#
# Every group is a multi-unit request and goes to the batch fleet; there is no
# local fallback. The decks live in SCRATCH, outside the repository: `gen`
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
GROUPS_=(tb2 nc3 diag)

case "${1:-}" in
  gen)
    mkdir -p "$GEN"
    python3 "$HERE/esd_bench.py" gen "$GEN"
    ;;
  run)
    mkdir -p "$OUT"
    shift
    if [ "$#" -eq 0 ]; then set -- "${GROUPS_[@]}"; fi
    for g in "$@"; do
      echo "== $g: klt sim $g.request.json --backend batch --wait-for-capacity 600"
      klt sim "$GEN/$g.request.json" --backend batch --wait-for-capacity 600 \
        -o "$OUT/$g" --report-out "$OUT/$g.report.json.gz" > "$OUT/$g.log" 2>&1 || true
      tail -3 "$OUT/$g.log"
    done
    ;;
  collect)
    mkdir -p "$RECORD/klt" "$RECORD/decks"
    pairs=()
    for g in "${GROUPS_[@]}"; do
      gzip -9 -c "$GEN/$g.request.json" > "$RECORD/klt/$g.request.json.gz"
      if [ -f "$OUT/$g.report.json.gz" ]; then
        cp "$OUT/$g.report.json.gz" "$RECORD/klt/"
        pairs+=("$OUT/$g=$RECORD/klt/$g.report.json.gz")
      fi
    done
    cp "$GEN/manifest.json" "$RECORD/manifest.json"
    for id in tb2_pos_tt_25C_typ_typ tb2_neg_tt_25C_typ_typ; do cp "$GEN/$id.spice" "$RECORD/decks/"; done
    python3 "$HERE/esd_bench.py" collect "$GEN" "$RECORD" "${pairs[@]}"
    echo "record: $RECORD"
    ;;
  *)
    sed -n '2,12p' "$0"
    exit 2
    ;;
esac
