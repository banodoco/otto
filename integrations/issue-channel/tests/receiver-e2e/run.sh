#!/usr/bin/env bash
# Run the receiver black-box suite (signed webhook -> real server -> hub -> OMP).
#
#   ./run.sh                          # both files, default `omp` (17.4.0)
#   ./run.sh receiver-e2e             # just the main proof
#   OMP_BIN=/abs/path/omp19/omp ./run.sh
#
# Node 24 is required. OMP_BIN overrides the `omp` executable; pass an ABSOLUTE
# path (e.g. OMP_BIN="/absolute/path/to/omp19" from the repo root).
set -euo pipefail
cd "$(dirname "$0")"
files=(*.test.mjs)
if [ "$#" -gt 0 ]; then
  files=()
  for pattern in "$@"; do files+=("${pattern}".test.mjs); done
fi
exec node --test "${files[@]}"
