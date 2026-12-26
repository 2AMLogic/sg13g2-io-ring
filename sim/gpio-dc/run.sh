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
#
# The sequence itself is ../batch_launch.sh, shared with sim/gpio-tran: every
# generated request but the two single-point ones goes to the fleet, in the
# generator's order.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$HERE/../batch_launch.sh"
LOCAL=(ctl4_hl nc4_hl)
MAX_IN_FLIGHT="${GPIO_DC_MAX_IN_FLIGHT:-4}"
launch_bench "$@"
