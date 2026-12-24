#!/usr/bin/env bash
# TB.6 gpio_tran: GE.3, GE.4 and GE.5 for design/io_gpio.spice.
#   sim/gpio-tran/run.sh [collect.py options, e.g. --supersedes <id> --reason <why>]
# GPIO_TRAN_MAX_IN_FLIGHT (default 3) sets how many ramp requests are in flight at once.
# GPIO_TRAN_TOGGLE_TIMEOUT_S (default 1800) bounds each local toggle run.
# Writes sim/gpio-tran/corners/<UTC stamp>-<short sha>/ (requests, reports, results.tsv)
# and the append-only record sim/gpio-tran/records/<id>.md.
#
# The three ramp requests (45 paired corners in all) go to the batch fleet through
# `klt sim --batch-set` with `--wait-for-capacity 600`; the grid is never run by
# looping ngspice here. If the fleet refuses the launch the run keeps the transcript
# and writes the record with those rows "not run"; there is no local fallback. The
# four toggle requests (tog_*) are one corner each and run locally. Reports are kept
# gzip-compressed; collect.py reads either form.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SIM="$(dirname "$HERE")"
export PDK_ROOT="${PDK_ROOT:-$HOME/share/pdk}" PDK="${PDK:-ihp-sg13g2}" KLT_SIM_BACKEND=batch
ID="$(date -u +%Y%m%d-%H%M%S)-$(git -C "$SIM/.." rev-parse --short HEAD)"
OUT="$HERE/corners/$ID"
mkdir -p "$OUT/klt" || exit 1
python3 "$HERE/gen_requests.py" "$OUT" > "$OUT/requests.list" || exit 1
FLEET=(ramp_ll ramp_nn ramp_hh)
LOCAL=(tog_out_ll tog_in_ll tog_out_hl tog_in_hl)

SETRC=0
ARGS=(); for n in "${FLEET[@]}"; do ARGS+=("$OUT/$n.json"); done
klt sim --batch-set "${ARGS[@]}" --max-in-flight "${GPIO_TRAN_MAX_IN_FLIGHT:-3}" --wait-for-capacity 600 \
  -o "$OUT/klt" --format json > "$OUT/klt/set-report.json" 2> "$OUT/klt/klt-sim.stderr"
SETRC=$?
[ "$SETRC" -ne 0 ] && echo "gpio-tran: batch set exited $SETRC (see $OUT/klt/klt-sim.stderr); not falling back to local" >&2
for n in "${LOCAL[@]}"; do
  mkdir -p "$OUT/klt/$n"
  klt sim "$OUT/$n.json" --backend local -o "$OUT/klt/$n/art" --format json \
    --report-out "$OUT/klt/$n/report.json.gz" > "$OUT/klt/$n/stdout" 2> "$OUT/klt/$n/stderr" || true
done
for r in "$OUT"/klt/*/report.json; do [ -f "$r" ] && gzip -f "$r"; done
python3 "$HERE/collect.py" "$OUT" "$OUT/klt" "$@" > /dev/null || { echo "gpio-tran: collect failed" >&2; exit 1; }
echo "record: $HERE/records/$ID.md"
[ "$SETRC" -eq 0 ] || exit 1
