#!/usr/bin/env bash
# Astrid integration: idempotent installer for the OMP issue extension.
#
# Installs one managed launcher (`omp-issue`) and records the extension path. It is optional and safe to
# re-run: it only ever writes its own two locations and never edits OMP settings, other users' extensions or
# any profile. It stores no credentials and starts no subscription.
#
#   bash integrations/astrid/install.sh [--dry-run] [--profile claude|codex|linux] [--repo DIR] [--ext PATH] [--bin DIR] [--home DIR]
set -euo pipefail

dry_run=false
profile="linux"
here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
repo="$(cd -- "$here/../.." && pwd -P)"
ext=""
bin="${ASTRID_OMP_ISSUE_BIN:-$HOME/.local/bin}"
home="${ASTRID_OMP_ISSUE_HOME:-$HOME/.local/share/astrid-omp-issue}"

usage() { echo 'Usage: install.sh [--dry-run] [--profile claude|codex|linux] [--repo DIR] [--ext PATH] [--bin DIR] [--home DIR]'; }

while (( $# )); do
  case "$1" in
    --dry-run) dry_run=true; shift ;;
    --profile) profile="${2:?}"; shift 2 ;;
    --repo) repo="$(cd -- "${2:?}" && pwd -P)"; shift 2 ;;
    --ext) ext="${2:?}"; shift 2 ;;
    --bin) bin="${2:?}"; shift 2 ;;
    --home) home="${2:?}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
  esac
done
ext="${ext:-$repo/adapters/omp/index.ts}"
launcher_src="$here/launch.mjs"

run() { if $dry_run; then printf 'DRY %s\n' "$*"; else eval "$@"; fi; }
fail() { echo "install: $*" >&2; exit 1; }

# Capabilities. A missing OMP is not fatal for an install that only records paths, but a missing node is.
command -v node >/dev/null || fail 'node is required on PATH'
node_major="$(node -p 'process.versions.node.split(".")[0]')"
[[ "$node_major" -ge 24 ]] || fail "node 24+ is required (found $(node --version))"
[[ -f "$launcher_src" ]] || fail "launcher missing at $launcher_src"
[[ -f "$ext" ]] || fail "extension not found at $ext (pass --ext; adapters/omp/index.ts is owned elsewhere)"
command -v omp >/dev/null || echo "install: warning: omp is not on PATH; install it before launching" >&2

echo "Profile $profile"
echo "Extension $ext"
echo "Launcher $bin/omp-issue"
echo "Home $home"

run "mkdir -p '$home' '$bin'"
run "printf '%s\n' '$ext' > '$home/extension'"

# The managed launcher. A single owned name; never a symlink over anything we do not own.
launcher_tmp="$(mktemp "${TMPDIR:-/tmp}/omp-issue.XXXXXX")"
cat > "$launcher_tmp" <<WRAPPER
#!/usr/bin/env bash
# Managed by astrid-omp-issue (integrations/astrid/install.sh). Re-run the installer to update.
exec node "$launcher_src" "\$@"
WRAPPER
if $dry_run; then
  rm -f "$launcher_tmp"
  printf 'DRY install launcher %s\n' "$bin/omp-issue"
else
  install -m 755 "$launcher_tmp" "$bin/omp-issue"
  rm -f "$launcher_tmp"
fi

echo "Installed. Enable it in a session with: omp-issue --claim <receipt.json>"
echo "It attaches to a board but never subscribes or stores credentials; see integrations/astrid/README.md."
