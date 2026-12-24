#!/usr/bin/env bash
# TB.5 gpio_dc: GE.1, GE.2, GE.6, GE.7, GE.9 and NC.4 for design/io_gpio.spice.
#   sim/gpio-dc/run.sh [collect.py options, e.g. --supersedes <id> --reason <why>]
# GPIO_DC_MAX_IN_FLIGHT (default 4) sets how many requests are submitted at once.
# Writes sim/gpio-dc/corners/<UTC stamp>-<short sha>/ (requests, reports, results.tsv)
# and the append-only record sim/gpio-dc/records/<id>.md.
#
# Multi-corner requests go to the batch fleet through `klt sim --batch-set` with
# `--wait-for-capacity 600`; the grid is never run by looping ngspice here. If the
# fleet refuses the launch the run fails, keeps the transcript and writes the record
# with those rows "not run"; there is no local fallback. The two single-point
# requests (`ctl4_hl`, `nc4_hl`) are one corner each and run locally.
# Reports are kept gzip-compressed (a 45-corner report is several MB of JSON);
# collect.py reads either form.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SIM="$(dirname "$HERE")"
export PDK_ROOT="${PDK_ROOT:-$HOME/share/pdk}" PDK="${PDK:-ihp-sg13g2}" KLT_SIM_BACKEND=batch
ID="$(date -u +%Y%m%d-%H%M%S)-$(git -C "$SIM/.." rev-parse --short HEAD)"
OUT="$HERE/corners/$ID"
mkdir -p "$OUT/klt" || exit 1
python3 "$HERE/gen_requests.py" "$OUT" > "$OUT/requests.list" || exit 1

SETRC=0
mapfile -t MULTI < <(grep -v -x -e ctl4_hl -e nc4_hl "$OUT/requests.list")
if [ "${#MULTI[@]}" -gt 0 ]; then
  ARGS=(); for n in "${MULTI[@]}"; do ARGS+=("$OUT/$n.json"); done
  klt sim --batch-set "${ARGS[@]}" --max-in-flight "${GPIO_DC_MAX_IN_FLIGHT:-4}" --wait-for-capacity 600 \
    -o "$OUT/klt" --format json > "$OUT/klt/set-report.json" 2> "$OUT/klt/klt-sim.stderr"
  SETRC=$?
  [ "$SETRC" -ne 0 ] && echo "gpio-dc: batch set exited $SETRC (see $OUT/klt/klt-sim.stderr); not falling back to local" >&2
fi
for n in ctl4_hl nc4_hl; do
  mkdir -p "$OUT/klt/$n"
  klt sim "$OUT/$n.json" --backend local -o "$OUT/klt/$n/art" --format json \
    --report-out "$OUT/klt/$n/report.json.gz" > "$OUT/klt/$n/stdout" 2> "$OUT/klt/$n/stderr" || true
done
for r in "$OUT"/klt/*/report.json; do [ -f "$r" ] && gzip -f "$r"; done
python3 "$HERE/collect.py" "$OUT" "$OUT/klt" "$@" > /dev/null || { echo "gpio-dc: collect failed" >&2; exit 1; }
echo "record: $HERE/records/$ID.md"
[ "$SETRC" -eq 0 ] || exit 1
