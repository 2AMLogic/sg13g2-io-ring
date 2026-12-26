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
#
# The sequence itself is ../batch_launch.sh, shared with sim/gpio-dc.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$HERE/../batch_launch.sh"
FLEET=(ramp_ll ramp_nn ramp_hh)
LOCAL=(tog_out_ll tog_in_ll tog_out_hl tog_in_hl)
MAX_IN_FLIGHT="${GPIO_TRAN_MAX_IN_FLIGHT:-3}"
launch_bench "$@"
