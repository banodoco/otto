#!/usr/bin/env bash
# Run the OMP acceptance harness (host smoke + acceptance + Astrid/Otto path).
#   ./run.sh                     # all files
#   ./run.sh host-smoke          # just the harness self-tests
#   ./run.sh otto                # just the Astrid Dev -> Otto -> OMP path
#   OMP_BIN=/path/to/omp ./run.sh
#
# Node 24 is required. OMP_BIN overrides the `omp` executable (default: whatever
# `omp` resolves to on PATH, i.e. 17.4.0 in this workspace). Pass an ABSOLUTE
# path, e.g. OMP_BIN="/absolute/path/to/omp19" (19.6.1) run from the repo root.
set -euo pipefail
cd "$(dirname "$0")"
files=(*.test.mjs)
if [ "$#" -gt 0 ]; then
  files=()
  for pattern in "$@"; do files+=("${pattern}".test.mjs); done
fi
exec node --test "${files[@]}"
