#!/usr/bin/env bash
# Astrid integration: doctor for the OMP issue extension.
#
# Read-only local preflight: no inference, no network, no workspace changes. Checks the actual OMP version and
# paths, the extension entry, the managed launcher and the node runtime. Exit 0 only when every check passes.
#
#   bash integrations/astrid/doctor.sh [--profile claude|codex|linux] [--repo DIR] [--ext PATH] [--bin DIR] [--omp BIN] [--json]
set -euo pipefail

profile="linux"
here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
repo="$(cd -- "$here/../.." && pwd -P)"
ext=""
bin="${ASTRID_OMP_ISSUE_BIN:-$HOME/.local/bin}"
omp_bin="${OMP_ISSUE_OMP:-omp}"
json=false

usage() { echo 'Usage: doctor.sh [--profile claude|codex|linux] [--repo DIR] [--ext PATH] [--bin DIR] [--omp BIN] [--json]'; }

while (( $# )); do
  case "$1" in
    --profile) profile="${2:?}"; shift 2 ;;
    --repo) repo="$(cd -- "${2:?}" && pwd -P)"; shift 2 ;;
    --ext) ext="${2:?}"; shift 2 ;;
    --bin) bin="${2:?}"; shift 2 ;;
    --omp) omp_bin="${2:?}"; shift 2 ;;
    --json) json=true; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
  esac
done
ext="${ext:-$repo/adapters/omp/index.ts}"

failed=0
results=()
check() {
  local label="$1"; shift
  if "$@" >/dev/null 2>&1; then results+=("PASS $label"); else results+=("FAIL $label"); failed=1; fi
}

# OMP version: the two targets the extension supports.
SUPPORTED_OMPS="17.4.0 19.6.1"
omp_detected=""
if command -v "$omp_bin" >/dev/null 2>&1; then
  omp_detected="$("$omp_bin" --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1 || true)"
fi
check "omp on PATH ($omp_bin)" command -v "$omp_bin"
if [[ -n "$omp_detected" ]]; then
  if [[ " $SUPPORTED_OMPS " == *" $omp_detected "* ]]; then
    results+=("PASS omp version $omp_detected")
  else
    results+=("FAIL omp version $omp_detected (supported: $SUPPORTED_OMPS)"); failed=1
  fi
else
  results+=("FAIL omp version (could not detect; run '$omp_bin --version')"); failed=1
fi

node_major="$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null || echo 0)"
if [[ "$node_major" -ge 24 ]]; then results+=("PASS node $(node --version)"); else results+=("FAIL node 24+ required (found ${node_major})"); failed=1; fi

check "extension entry $ext" test -f "$ext"
check "managed launcher $bin/omp-issue" test -x "$bin/omp-issue"

for line in "${results[@]}"; do
  if [[ "$line" == FAIL* ]]; then echo "$line" >&2; else echo "$line"; fi
done
if $json; then
  ok=false; [[ "$failed" == 0 ]] && ok=true
  printf '{"profile":"%s","omp":"%s","ompPath":"%s","extension":"%s","ok":%s}\n' \
    "$profile" "${omp_detected:-unknown}" "$(command -v "$omp_bin" || echo '')" "$ext" "$ok"
fi
echo 'This checks local provisioning only. Verify extension loading and product behavior in a real session.'
exit "$failed"
