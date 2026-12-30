#!/usr/bin/env bash
# deploy/aws/controller/install.sh — stage one pinned otto-controller release.
#
# The installer is the only thing that writes /opt/otto. It verifies the bundle
# digest, unpacks the release under its own SHA-named directory, and swaps
# /opt/otto/current atomically, so the running revision is always one whole,
# hash-verified tree. It then installs the systemd unit — and **does not enable
# it**: enabling the unit is the cutover act, taken with the operator watching,
# never a side effect of an install.
#
# The host-local authority files are not generated here. /etc/otto/controller.toml,
# /etc/otto/intake.json and /etc/otto/schedules.json come from
# `python -m deploy.aws.controller.convert render`, which is the one place that
# reads the frozen legacy document. This script only checks that the config is
# present and private (mode 0600) before it installs a unit that would read it.
#
# Usage:
#   install.sh --bundle FILE --sha256 HEX [--release NAME] [--root DIR] [--etc DIR]
#              [--state DIR] [--unit-dir DIR] [--print] [--no-apply]
#
#   --bundle    a local release tarball (the tree, with its `venv/`), already
#               staged from the approved release prefix next to this checkout.
#   --sha256    the bundle's expected SHA-256. The release directory is named
#               after it, so two installs of the same bundle are the same tree.
#   --print     render the plan to stdout and write nothing at all.
#   --no-apply  write the release, the symlink and the unit, but run no
#               `systemctl` and no ownership change outside --root/--state.
#
# Linux only: the atomic swap uses GNU `mv -T` and the state directory mode is
# the only thing standing between the journal and another local user.
set -euo pipefail

PROGRAM="${0##*/}"
UNIT_NAME="otto-controller.service"
DEFAULT_ROOT=/opt/otto
DEFAULT_ETC=/etc/otto
DEFAULT_STATE=/var/lib/otto-controller
DEFAULT_UNIT_DIR=/etc/systemd/system
SERVICE_USER=ec2-user
SERVICE_GROUP=ec2-user

info() { printf '%s: %s\n' "$PROGRAM" "$*" >&2; }
die() { printf '%s: %s\n' "$PROGRAM" "$*" >&2; exit 2; }

bundle=""
sha256=""
release=""
root="$DEFAULT_ROOT"
etc="$DEFAULT_ETC"
state="$DEFAULT_STATE"
unit_dir="$DEFAULT_UNIT_DIR"
apply=1
print_only=0

while [ $# -gt 0 ]; do
  case "$1" in
    --bundle) bundle="${2:-}"; shift 2 ;;
    --sha256) sha256="${2:-}"; shift 2 ;;
    --release) release="${2:-}"; shift 2 ;;
    --root) root="${2:-}"; shift 2 ;;
    --etc) etc="${2:-}"; shift 2 ;;
    --state) state="${2:-}"; shift 2 ;;
    --unit-dir) unit_dir="${2:-}"; shift 2 ;;
    --print) print_only=1; shift ;;
    --no-apply) apply=0; shift ;;
    -h|--help) sed -n '2,40p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) die "unknown argument $1" ;;
  esac
done

[ -n "$bundle" ] || die "--bundle is required"
[ -n "$sha256" ] || die "--sha256 is required"
case "$sha256" in
  *[!0-9a-f]*) die "--sha256 must be lowercase hex" ;;
esac
[ "${#sha256}" -eq 64 ] || die "--sha256 must be a full SHA-256 digest"
release="${release:-$sha256}"
case "$release" in
  *[!0-9a-zA-Z._-]*) die "--release carries an unexpected character" ;;
esac
[ -f "$bundle" ] || die "no bundle at $bundle"

release_dir="$root/releases/$release"
here="$(cd -- "$(dirname -- "$0")" && pwd)"
unit_source="$here/$UNIT_NAME"
[ -f "$unit_source" ] || die "no $UNIT_NAME beside this script"
config="$etc/controller.toml"
env_file="$etc/controller.env"

plan() {
  cat <<EOF
bundle       : $bundle
sha256       : $sha256
release      : $release
release dir  : $release_dir
current      : $root/current -> $release_dir
state dir    : $state (mode 0700, owner $SERVICE_USER)
config       : $config (mode 0600 required)
env file     : $env_file (mode 0600, created empty if missing)
unit         : $unit_dir/$UNIT_NAME (installed disabled)
apply        : $apply
EOF
}

if [ "$print_only" -eq 1 ]; then
  plan
  exit 0
fi

if [ ! -f "$config" ]; then
  die "no $config: run \`python -m deploy.aws.controller.convert render\` first"
fi
mode="$(stat -c '%a' "$config")"
[ "$mode" = "600" ] || die "$config must be mode 0600, not $mode"

# 1. Verify the bundle before anything is unpacked.
actual="$(sha256sum "$bundle" | cut -d' ' -f1)"
[ "$actual" = "$sha256" ] || die "bundle digest mismatch: $actual != $sha256"

# 2. Stage the release under its own digest, once.
stamp="$release_dir/.bundle.sha256"
if [ -f "$stamp" ] && [ "$(cat "$stamp")" = "$sha256" ]; then
  info "release $release is already staged"
else
  tar -tzf "$bundle" | grep -qE '(^/|(^|/)\.\.(/|$))' \
    && die "bundle carries an absolute or escaping path"
  install -d -m 0755 -o root -g root "$root/releases"
  rm -rf "$release_dir"
  install -d -m 0755 -o root -g root "$release_dir"
  tar -xzf "$bundle" -C "$release_dir" --no-same-owner --no-same-permissions
  printf '%s\n' "$sha256" > "$stamp"
  info "staged $release_dir"
fi

python_bin="$release_dir/venv/bin/python"
[ -x "$python_bin" ] || die "$release_dir carries no pinned venv/bin/python"

# 3. Swap the release pointer atomically: a reader sees the old tree or the new
#    one, never a half-written path.
ln -sfn "$release_dir" "$root/.current.$$"
mv -Tf "$root/.current.$$" "$root/current"
[ "$(readlink -f "$root/current")" = "$(readlink -f "$release_dir")" ] \
  || die "$root/current does not resolve to $release_dir"

# 4. The state directory is private, and the config directory is not world
#    readable: the projection beside it carries board and identity bindings.
if [ "$apply" -eq 1 ]; then
  install -d -m 0700 -o "$SERVICE_USER" -g "$SERVICE_GROUP" "$state"
  install -d -m 0700 -o "$SERVICE_USER" -g "$SERVICE_GROUP" "$state/receipts"
  install -d -m 0750 -o root -g "$SERVICE_GROUP" "$etc"
  chmod 0600 "$config"
  # The unit reads this file, so it has to exist before the unit starts. An
  # existing file is never touched: it holds whatever the operator decided.
  if [ ! -f "$env_file" ]; then
    install -m 0600 -o root -g "$SERVICE_GROUP" /dev/null "$env_file"
    info "created $env_file (empty); put adapter settings there, e.g. OTTO_AWS_FLEET_FUNCTION"
  fi
fi

# 5. Install the unit, disabled. Nothing here enables or starts it.
install -m 0644 -o root -g root "$unit_source" "$unit_dir/$UNIT_NAME"
if [ "$apply" -eq 1 ]; then
  systemctl daemon-reload
fi

info "installed $release (unit $UNIT_NAME is disabled)"
cat >&2 <<EOF
Next, with the archive verified and the old writer fenced:
  sudo systemd-analyze verify $unit_dir/$UNIT_NAME
  sudo systemctl enable --now $UNIT_NAME
EOF
