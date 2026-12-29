#!/usr/bin/env bash
# Power-sequencing bench of design/io_gpio.spice (issue #91), on the batch fleet.
#
#   run.sh gen    <gen> [--netlist PATH]   decks and seq.request.json (420 decks)
#   run.sh submit <gen> <out>              klt sim --submit-only, --wait-for-capacity 600
#   run.sh attach <gen> <out> <job>        collect the job's outputs into <out>
#   run.sh record <gen> <out> <record-dir> [collect options]
#
# The grid is never run on the launching host; there is no local fallback. A
# refused submission is run again (`submit`) and its transcript kept.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PDK_ROOT="${PDK_ROOT:-$HOME/share/pdk}"
cmd="${1:-}"; gen="${2:-}"
case "$cmd" in
  gen) python3 "$HERE/seq_bench.py" gen "$gen" "${@:3}" ;;
  submit)
    mkdir -p "$3"
    klt sim "$gen/seq.request.json" --backend batch --submit-only --wait-for-capacity 600 \
      -o "$3" --format json 2>&1 | tee -a "$3/submit.txt" ;;
  attach)
    klt sim "$gen/seq.request.json" --backend batch --attach "$4" -o "$3" --format json \
      --report-out "$3/report.json" > "$3/attach.stdout" ;;
  record)
    python3 "$HERE/seq_bench.py" collect "$gen" "$3/report.json" "$3" "$4" \
      --receipt "$3/submit.txt" "${@:5}" ;;
  *) sed -n '2,12p' "${BASH_SOURCE[0]}" >&2; exit 2 ;;
esac
