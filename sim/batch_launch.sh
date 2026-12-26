#!/usr/bin/env bash
# The launch and recording sequence shared by the TB.5 and TB.6 entry points,
# sim/gpio-dc/run.sh and sim/gpio-tran/run.sh. An entry point sources this file,
# sets
#   HERE           its bench directory, holding gen_requests.py and collect.py
#   LOCAL          the single-point requests, run on the launching host, in this order
#   FLEET          the requests submitted to the batch fleet, in this order; left
#                  unset for every generated request that is not in LOCAL
#   MAX_IN_FLIGHT  how many fleet requests are in flight at once
# and calls `launch_bench "$@"` with the options of collect.py. It does not
# return.
#
# The run directory is <HERE>/corners/<UTC stamp>-<short sha>/: the requests the
# generator lists, the klt artifacts and results.tsv. FLEET goes to the batch
# fleet through `klt sim --batch-set` with `--wait-for-capacity 600`; nothing in
# it is ever run locally, and an empty FLEET submits nothing. LOCAL runs whether
# or not the fleet did. Every plain report is then gzip-compressed (a 45-corner
# report is several MB of JSON; collect.py reads either form) and collect.py
# writes <HERE>/records/<id>.md. The exit status is the batch set's: a failed
# fleet still collects and prints the record line, then exits 1; a failed
# generator exits 1 before any launch, a failed collector after its message.
launch_bench() {
  local bench sim id out setrc=0 n r
  local args=() exclude=() fleet=()
  bench="$(basename "$HERE")"
  sim="$(dirname "$HERE")"
  export PDK_ROOT="${PDK_ROOT:-$HOME/share/pdk}" PDK="${PDK:-ihp-sg13g2}" KLT_SIM_BACKEND=batch
  id="$(date -u +%Y%m%d-%H%M%S)-$(git -C "$sim/.." rev-parse --short HEAD)"
  out="$HERE/corners/$id"
  mkdir -p "$out/klt" || exit 1
  python3 "$HERE/gen_requests.py" "$out" > "$out/requests.list" || exit 1

  if [ -z "${FLEET+x}" ]; then
    for n in "${LOCAL[@]}"; do exclude+=(-e "$n"); done
    mapfile -t fleet < <(grep -v -x "${exclude[@]}" "$out/requests.list")
  else
    fleet=("${FLEET[@]}")
  fi
  if [ "${#fleet[@]}" -gt 0 ]; then
    for n in "${fleet[@]}"; do args+=("$out/$n.json"); done
    klt sim --batch-set "${args[@]}" --max-in-flight "$MAX_IN_FLIGHT" --wait-for-capacity 600 \
      -o "$out/klt" --format json > "$out/klt/set-report.json" 2> "$out/klt/klt-sim.stderr"
    setrc=$?
    [ "$setrc" -ne 0 ] && echo "$bench: batch set exited $setrc (see $out/klt/klt-sim.stderr); not falling back to local" >&2
  fi
  for n in "${LOCAL[@]}"; do
    mkdir -p "$out/klt/$n"
    klt sim "$out/$n.json" --backend local -o "$out/klt/$n/art" --format json \
      --report-out "$out/klt/$n/report.json.gz" > "$out/klt/$n/stdout" 2> "$out/klt/$n/stderr" || true
  done
  for r in "$out"/klt/*/report.json; do [ -f "$r" ] && gzip -f "$r"; done
  python3 "$HERE/collect.py" "$out" "$out/klt" "$@" > /dev/null || { echo "$bench: collect failed" >&2; exit 1; }
  echo "record: $HERE/records/$id.md"
  [ "$setrc" -eq 0 ] || exit 1
}
