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
# `python -m deploy.aws.controller.convert render`, and /etc/otto/controller.env
# from `... convert env`: the one place that reads the frozen legacy document.
# This script only checks that they are present, private (config and intake are
# mode 0600, which otto.controller.config and intake.py enforce) and complete
# (every required runtime variable is set in controller.env, and the model-routing
# table OTTO_MODEL_ROUTING names exists) before it installs
# a unit that would read them — and then hands them to the service user, since a
# root-owned 0600 file is unreadable by the service that must load it.
#
# One service account runs everything: `ec2-user`, created here when the image
# (Ubuntu) does not ship it. The unit, the user-data bootstrap and this script all
# name the same one.
#
# Usage:
#   install.sh --bundle FILE --sha256 HEX [--release NAME] [--root DIR] [--etc DIR]
#              [--state DIR] [--unit-dir DIR] [--service-user NAME]
#              [--service-group NAME] [--admin-user NAME] [--admin-group NAME]
#              [--print] [--no-apply] [--no-systemctl]
#
#   --bundle    a local release tarball: the tree with its pinned `venv/` and the
#               repo's `src/deploy/aws/` (the wheel carries `otto`, not
#               `deploy.aws`; the unit's PYTHONPATH points at `current/src`),
#               already staged from the approved release prefix.
#   --sha256    the bundle's expected SHA-256. The release directory is named
#               after it, so two installs of the same bundle are the same tree.
#   --print     render the plan to stdout and write nothing at all.
#   --no-apply  write the release, the symlink and the unit, but run no
#               `systemctl`, create no user and make no ownership change.
#   --no-systemctl
#               apply ownership but run no `systemctl` (the offline proof).
#   --admin-*   the owner of root-owned paths (default root; an offline proof
#               passes the invoking user).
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
DEFAULT_SERVICE_USER=ec2-user

#: Every runtime variable the controller's adapters read; controller.env must
#: carry each one before the unit is installed.
REQUIRED_ENV="OTTO_CONTROLLER_ALLOWED_HOSTS OTTO_AWS_FLEET_FUNCTION OMP_RELEASE_PREFIX OTTO_CONTROLLER_BUCKET OMP_BUCKET OTTO_FLEET_BINDINGS OTTO_NOTIFY_DESTINATION OTTO_MODEL_ROUTING"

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
use_systemctl=1
print_only=0
service_user="$DEFAULT_SERVICE_USER"
service_group=""
admin_user=root
admin_group=root

while [ $# -gt 0 ]; do
  case "$1" in
    --bundle) bundle="${2:-}"; shift 2 ;;
    --sha256) sha256="${2:-}"; shift 2 ;;
    --release) release="${2:-}"; shift 2 ;;
    --root) root="${2:-}"; shift 2 ;;
    --etc) etc="${2:-}"; shift 2 ;;
    --state) state="${2:-}"; shift 2 ;;
    --unit-dir) unit_dir="${2:-}"; shift 2 ;;
    --service-user) service_user="${2:-}"; shift 2 ;;
    --service-group) service_group="${2:-}"; shift 2 ;;
    --admin-user) admin_user="${2:-}"; shift 2 ;;
    --admin-group) admin_group="${2:-}"; shift 2 ;;
    --print) print_only=1; shift ;;
    --no-apply) apply=0; shift ;;
    --no-systemctl) use_systemctl=0; shift ;;
    -h|--help) sed -n '2,60p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) die "unknown argument $1" ;;
  esac
done

service_group="${service_group:-$service_user}"
[ -n "$service_user" ] || die "--service-user is empty"
[ -n "$admin_user" ] && [ -n "$admin_group" ] || die "--admin-user and --admin-group are required"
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
intake="$etc/intake.json"
env_file="$etc/controller.env"

plan() {
  cat <<EOF
bundle       : $bundle
sha256       : $sha256
release      : $release
release dir  : $release_dir
current      : $root/current -> $release_dir
service user : $service_user:$service_group (created if absent)
state dir    : $state (mode 0700, owner $service_user)
config       : $config (mode 0600 required, owner $service_user)
intake       : $intake (mode 0600 required, owner $service_user)
env file     : $env_file (required variables: $REQUIRED_ENV; mode 0640, $admin_user:$service_group)
model routing: the file OTTO_MODEL_ROUTING names (must exist)
src tree     : $release_dir/src/deploy/aws (PYTHONPATH=$root/current/src)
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
[ -f "$intake" ] || die "no $intake: run \`python -m deploy.aws.controller.convert render\` first"
mode="$(stat -c '%a' "$intake")"
[ "$mode" = "600" ] || die "$intake must be mode 0600, not $mode"

# The unit's EnvironmentFile is the runtime contract. A missing or incomplete
# one would start a controller whose adapters fail on their first launch, so it
# is refused here, before anything is staged.
[ -f "$env_file" ] || die "no $env_file: run \`python -m deploy.aws.controller.convert env\` first"
env_value() {
  sed -n "s/^$1=//p" "$env_file" | tail -n 1 | sed -e 's/^"//' -e 's/"$//'
}
for name in $REQUIRED_ENV; do
  [ -n "$(env_value "$name")" ] || die "$env_file does not set $name"
done
routing_file="$(env_value OTTO_MODEL_ROUTING)"
[ -f "$routing_file" ] || die "$env_file: OTTO_MODEL_ROUTING names $routing_file, which does not exist: copy the model-routing.yaml there first"
case "$(env_value OTTO_NOTIFY_DESTINATION)" in
  github) destination_env="OTTO_NOTIFY_GITHUB_REPO OTTO_NOTIFY_GITHUB_ISSUE" ;;
  sns) destination_env="OTTO_NOTIFY_SNS_TOPIC_ARN" ;;
  discord) destination_env="OTTO_NOTIFY_DISCORD_WEBHOOK_URL_FILE" ;;
  *) die "$env_file: OTTO_NOTIFY_DESTINATION must be github, sns or discord" ;;
esac
for name in $destination_env; do
  [ -n "$(env_value "$name")" ] || die "$env_file does not set $name"
done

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
  install -d -m 0755 -o "$admin_user" -g "$admin_group" "$root/releases"
  rm -rf "$release_dir"
  install -d -m 0755 -o "$admin_user" -g "$admin_group" "$release_dir"
  tar -xzf "$bundle" -C "$release_dir" --no-same-owner --no-same-permissions
  printf '%s\n' "$sha256" > "$stamp"
  info "staged $release_dir"
fi

python_bin="$release_dir/venv/bin/python"
[ -x "$python_bin" ] || die "$release_dir carries no pinned venv/bin/python"

# The wheel installs `otto`, not `deploy.aws`, so the adapters the schedule rows
# run (`python -m deploy.aws.controller.*`) come from the staged repo tree. It
# must be present and namespace-only: an __init__.py on the path to controller/
# would shadow the other `deploy` packages and the test packages.
src="$release_dir/src"
for needed in controller/tick.py controller/intake.py controller/observe.py \
              controller/notify.py controller/journal.py controller/tick-prelude.sh \
              controller/gh-overlay.sh driver/ec2_cli.py driver/ec2_fleet_transport.py; do
  [ -f "$src/deploy/aws/$needed" ] || die "$release_dir carries no src/deploy/aws/$needed"
done
for shadow in deploy deploy/aws deploy/aws/controller; do
  [ ! -e "$src/$shadow/__init__.py" ] || die "$src/$shadow/__init__.py must not exist (namespace package)"
done
PYTHONPATH="$src${PYTHONPATH:+:$PYTHONPATH}" "$python_bin" -c \
  'import deploy.aws.controller.tick, deploy.aws.controller.intake, deploy.aws.controller.observe, otto.controller.service' \
  || die "the staged release does not import its adapters through PYTHONPATH=$root/current/src"

# 3. Swap the release pointer atomically: a reader sees the old tree or the new
#    one, never a half-written path.
ln -sfn "$release_dir" "$root/.current.$$"
mv -Tf "$root/.current.$$" "$root/current"
[ "$(readlink -f "$root/current")" = "$(readlink -f "$release_dir")" ] \
  || die "$root/current does not resolve to $release_dir"

# 4. Hand the host-local authority to the service user. controller.toml and
#    intake.json must stay mode 0600 (the loaders refuse anything else), so they
#    are *owned* by the service user: a root-owned 0600 file is unreadable by the
#    process that has to load it. The env file is read by systemd as root and by
#    the service user's own tools, so it is group-readable, never world-readable.
if [ "$apply" -eq 1 ]; then
  if ! id -u "$service_user" >/dev/null 2>&1; then
    useradd --create-home --shell /bin/bash --user-group "$service_user"
    info "created service user $service_user"
  fi
  install -d -m 0700 -o "$service_user" -g "$service_group" "$state"
  install -d -m 0700 -o "$service_user" -g "$service_group" "$state/receipts"
  # The frozen handoff record (and anything convert wrote beside it as root) is
  # state the service owns.
  chown -R -h "$service_user:$service_group" "$state"
  install -d -m 0750 -o "$admin_user" -g "$service_group" "$etc"
  for file in "$config" "$intake"; do
    chown "$service_user:$service_group" "$file"
    chmod 0600 "$file"
  done
  chown "$admin_user:$service_group" "$env_file"
  chmod 0640 "$env_file"
  if [ -f "$etc/schedules.json" ]; then
    chown "$admin_user:$service_group" "$etc/schedules.json"
    chmod 0644 "$etc/schedules.json"
  fi
fi

# 5. Install the unit, disabled. Nothing here enables or starts it.
install -m 0644 -o "$admin_user" -g "$admin_group" "$unit_source" "$unit_dir/$UNIT_NAME"
if [ "$apply" -eq 1 ] && [ "$use_systemctl" -eq 1 ]; then
  systemctl daemon-reload
fi

info "installed $release (unit $UNIT_NAME is disabled)"
cat >&2 <<EOF
Next, with the archive verified and the old writer fenced:
  sudo systemd-analyze verify $unit_dir/$UNIT_NAME
  sudo systemctl enable --now $UNIT_NAME
EOF
