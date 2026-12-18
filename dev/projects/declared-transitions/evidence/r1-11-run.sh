#!/usr/bin/env bash
# R1.11 — packaged-starter discovery run (reproducible).
#
# Builds a wheel from this worktree, installs it into a fresh venv, creates a
# disposable workspace from the INSTALLED starter through the CLI's own `otto
# new` path (the packaged agent/start.md front door), adds the harbour-office
# overlay and the actor's declaration, then runs the declare-a-command proof
# through the packaged CLI. Offline: no network, no tags, no publishes.
#
# Usage: bash r1-11-run.sh          (scratch dir is printed at the end)
set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
SCRATCH="$(mktemp -d "${TMPDIR:-/tmp}/r111.XXXXXX")"
DIST="$SCRATCH/dist"
VENV="$SCRATCH/venv"
WS="$SCRATCH/harbour-office"
OTTO="$VENV/bin/otto"

# Pin wheel timestamps so the built wheel's SHA-256 is reproducible run to run.
export SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-1700000000}"

run() {                       # run <label> <cmd...>
  echo "--- $1"
  shift
  echo "\$ $*"
  local out code
  out="$("$@" 2>&1)"; code=$?
  printf '%s\n' "$out"
  echo "[exit $code]"
}

echo "repo:    $REPO_ROOT"
echo "scratch: $SCRATCH"

echo "=== build wheel ==="
python3 -m build --wheel --no-isolation --outdir "$DIST" "$REPO_ROOT" >/dev/null || exit 1
WHEEL="$(ls "$DIST"/*.whl)"
echo "wheel: $WHEEL"
echo "wheel sha256: $(shasum -a 256 "$WHEEL" | awk '{print $1}')"

echo "=== fresh venv ==="
python3 -m venv "$VENV" || exit 1
"$VENV/bin/pip" install --no-index --no-deps "$WHEEL" >/dev/null || exit 1
echo "otto --version: $("$OTTO" --version)"

echo "=== disposable workspace from the installed starter (CLI path) ==="
"$OTTO" new "$WS" --name harbour-office --template projects || exit 1
PKG_START="$(ls "$VENV"/lib/python*/site-packages/otto/starter/agent/start.md)"
echo "front door served by wheel: $(diff -q "$WS/agent/start.md" "$PKG_START" >/dev/null \
  && echo "byte-identical to $PKG_START")"
echo "front door declares: $(grep -n 'Declare a command' "$WS/agent/start.md")"

echo "=== harbour-office overlay (records + rule source + declaration) ==="
mkdir -p "$WS/slips" "$WS/docs" "$WS/transitions"
printf '# Pier 1\n\n**Vessel:** Aurora\n\n**State:** waiting\n\n**Clearance:** C-104\n\n**Berth:** B2\n' > "$WS/slips/pier-1.md"
printf '# Pier 2\n\n**Vessel:** Borealis\n\n**State:** waiting\n' > "$WS/slips/pier-2.md"
cat > "$WS/docs/harbour-rules.md" <<'MD'
# Harbour rules

## Clearance

A slip may be cleared only when a clearance reference has been recorded on
the slip.

## Berth

A slip may be cleared only when a berth has been assigned and recorded on the
slip.

## Authority

Only the harbourmaster may clear a slip, and only from the recorded session
`sess-7`. A clearing request from any other actor or session is refused and no
record is changed.
MD
cat > "$WS/transitions/slip-clear.toml" <<'TOML'
version = 1
name = "slip-clear"
description = "Clear a harbour slip by setting its State to cleared"
arguments = [
  { name = "record", type = "string", position = 1, required = true },
  { name = "actor", type = "string", flags = ["--actor"], required = true },
]
[[bindings]]
name = "target"
kind = "record"
record_kind = "slip"
id = { arg = "record" }
[authority]
actor = { arg = "actor" }
allowed = { literal = [["harbourmaster", "sess-7"]] }
roles = ["harbourmaster"]
source = "docs/harbour-rules.md#authority"
[[guards]]
id = "clearance-present"
builtin = "field-present"
inputs = { record = { binding = "target" }, field = { literal = "Clearance" } }
source = "docs/harbour-rules.md#clearance"
[[guards]]
id = "berth-present"
builtin = "field-present"
inputs = { record = { binding = "target" }, field = { literal = "Berth" } }
source = "docs/harbour-rules.md#berth"
[[effects]]
id = "set-cleared"
builtin = "set-field"
inputs = { target = { binding = "target" }, field = { literal = "State" }, value = { literal = "cleared" } }
TOML
printf '\n[kinds.slip]\nname = "slips"\nfiles = ["slips/*.md"]\nfields = { Vessel = { type = "text", required = true }, State = { type = "text", required = true }, Clearance = { type = "text" }, Berth = { type = "text" } }\n\n[transitions]\ndirectory = "transitions"\n' >> "$WS/otto.toml"
echo "declaration sha256: $(shasum -a 256 "$WS/transitions/slip-clear.toml" | awk '{print $1}')"

echo
echo "=== proof (packaged CLI, cwd=$WS) ==="
cd "$WS" || exit 1
run "1  otto transitions list"                             "$OTTO" transitions list
run "2  otto transitions show slip-clear"                  "$OTTO" transitions show slip-clear
run "3  otto check"                                        "$OTTO" check
run "4  otto transition --dry-run slip-clear pier-1 --actor harbourmaster:sess-7" \
                                                           "$OTTO" transition --dry-run slip-clear pier-1 --actor harbourmaster:sess-7
echo "   pier-1 State after dry-run: $(grep -m1 'State' "$WS/slips/pier-1.md")"
run "5  otto transition slip-clear pier-1 --actor harbourmaster:sess-7" \
                                                           "$OTTO" transition slip-clear pier-1 --actor harbourmaster:sess-7
echo "   pier-1 after apply: $(grep -m1 'State' "$WS/slips/pier-1.md")"
run "6  otto transition slip-clear pier-1 --actor harbourmaster:sess-7 (retry)" \
                                                           "$OTTO" transition slip-clear pier-1 --actor harbourmaster:sess-7
run "7  otto transition slip-clear pier-2 --actor harbourmaster:sess-7 (two missing)" \
                                                           "$OTTO" transition slip-clear pier-2 --actor harbourmaster:sess-7
echo "   pier-2 after refusal: $(grep -m1 'State' "$WS/slips/pier-2.md")"
run "8  otto transition slip-clear pier-1 --actor harbourmaster:sess-99 (over-authority)" \
                                                           "$OTTO" transition slip-clear pier-1 --actor harbourmaster:sess-99
run "9  otto check"                                        "$OTTO" check

echo
echo "scratch retained: $SCRATCH"
