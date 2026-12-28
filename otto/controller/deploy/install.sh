#!/usr/bin/env bash
# otto/controller/deploy/install.sh — the P4-5a leaf controller's deployment surface.
#
# The leaf is ``python -m otto.controller`` (:mod:`otto.controller`), pinned and
# deployed separately from the Otto it supervises. This script renders and
# installs its two host surfaces, idempotently and without root:
#
#   * linux  — a ``systemd --user`` oneshot service plus a timer. The service runs
#              ``python -m otto.controller --once --mode shadow``; the timer fires
#              it on a fixed cadence with ``Persistent=false``, so a host that was
#              woken late never fires an overdue catch-up beside the controller.
#   * darwin — an **observer-only** ``launchd`` LaunchAgent. macOS is pinned to
#              ``--mode shadow``; ``--mode live`` is refused here, because the
#              leaf authors the fence on the Linux host and only observes on macOS.
#
# The tick is **generated from the declared schedule**: the installer reads the
# schedule document the leaf will evaluate and binds the finest cadence it needs,
# so the committed tree carries no machine cadence binding. An operator may pin
# one explicitly by giving both ``--cadence`` and ``--interval``.
#
# The gate (fleet-operations brief, P4-5a support): the leaf holds **zero launch
# credentials** until RS4 returns ACCEPT, and support work must not create a
# production slot claim. So ``--mode shadow`` is the default on both platforms and
# nothing here claims a slot.
#
# Usage:
#   install.sh [--platform auto|linux|darwin] [--mode shadow|live]
#              [--python PATH] [--project-root PATH] [--workspace PATH]
#              [--config PATH] [--schedules PATH]
#              [--ledger PATH] [--fence-repo PATH] [--holder NAME]
#              [--unit-dir DIR] [--cadence CRON] [--interval SECONDS]
#              [--window-seconds SECONDS] [--no-apply] [--print]
#
# ``--workspace`` is the dispatch-enabled workspace root (``dev/otto.toml``) the
# pinned ``otto task pulse`` contract reads — never a bare repository root.
# ``--config`` is the host-local authority file (default
# ``~/.config/otto/controller.toml``); when it exists it must be a regular file
# at mode ``0600``, and a real install requires it.
#
# ``--print`` renders the surface to stdout and writes nothing; ``--no-apply``
# writes the files but runs no ``systemctl``/``launchctl``. Re-running with the
# same arguments is a no-op: a file whose bytes already match is left untouched.
set -euo pipefail

PROGRAM="${0##*/}"
LABEL="com.otto.controller"
UNIT_STEM="otto-controller"
#: The cadence a host that declares nothing keeps — the fleet's existing timer.
DEFAULT_TICK_SECONDS=300

info() { printf '%s: %s\n' "$PROGRAM" "$*" >&2; }
die() { printf '%s: %s\n' "$PROGRAM" "$*" >&2; exit 2; }

mode="shadow"
platform="auto"
python_bin="python3"
project_root=""
workspace=""
config=""
schedules=""
ledger=""
fence_repo=""
holder=""
unit_dir=""
# ``--cadence``/``--interval`` are unset by default so the tick is derived from
# the declared schedule below; an operator pinning one must pin both.
cadence=""
interval_seconds=""
# ``--once`` evaluates a single instant, so a periodic tick must replay the
# interval it slept through: a zero-width window is empty and nothing is ever
# due. The window is idempotent — the fence keys on the slot — so a window equal
# to the cadence is safe and correct.
window_seconds=""
print_only=0
apply=1

usage() {
    sed -n '2,/^set -euo/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'
}

while [ $# -gt 0 ]; do
    case "$1" in
        --platform)       platform="${2:?--platform needs a value}"; shift 2 ;;
        --mode)           mode="${2:?--mode needs a value}"; shift 2 ;;
        --python)         python_bin="${2:?--python needs a value}"; shift 2 ;;
        --project-root)   project_root="${2:?--project-root needs a value}"; shift 2 ;;
        --workspace)      workspace="${2:?--workspace needs a value}"; shift 2 ;;
        --config)         config="${2:?--config needs a value}"; shift 2 ;;
        --schedules)      schedules="${2:?--schedules needs a value}"; shift 2 ;;
        --ledger)         ledger="${2:?--ledger needs a value}"; shift 2 ;;
        --fence-repo)     fence_repo="${2:?--fence-repo needs a value}"; shift 2 ;;
        --holder)         holder="${2:?--holder needs a value}"; shift 2 ;;
        --unit-dir)       unit_dir="${2:?--unit-dir needs a value}"; shift 2 ;;
        --cadence)        cadence="${2:?--cadence needs a value}"; shift 2 ;;
        --interval)       interval_seconds="${2:?--interval needs a value}"; shift 2 ;;
        --window-seconds) window_seconds="${2:?--window-seconds needs a value}"; shift 2 ;;
        --no-apply)       apply=0; shift ;;
        --print)          print_only=1; apply=0; shift ;;
        -h|--help)        usage; exit 0 ;;
        *)                die "unknown argument: $1 (try --help)" ;;
    esac
done

case "$mode" in
    shadow|live) ;;
    *) die "--mode must be shadow or live, not '$mode'" ;;
esac

if [ "$platform" = "auto" ]; then
    case "$(uname -s)" in
        Linux)  platform="linux" ;;
        Darwin) platform="darwin" ;;
        *)      die "unsupported platform: $(uname -s) (use --platform)" ;;
    esac
fi
case "$platform" in
    linux|darwin) ;;
    *) die "--platform must be auto, linux or darwin, not '$platform'" ;;
esac

# macOS is observer-only: the fence is authored on the Linux host, so a launchd
# agent that could run ``--mode live`` would be a second writer on the same ref.
if [ "$platform" = "darwin" ] && [ "$mode" = "live" ]; then
    die "the macOS launchd surface is observer-only; use --mode shadow (or run live on Linux)"
fi

if [ -z "$project_root" ]; then
    project_root="$(cd -- "$(dirname -- "$0")/../../.." && pwd)"
fi
[ -d "$project_root/otto/controller" ] ||
    die "--project-root '$project_root' does not contain otto/controller"

# The pulse venue: ``otto task pulse`` reads a *dispatch-enabled workspace*
# (``dev/otto.toml``), never the repository root, so the workspace is a required
# binding the leaf passes through as ``--root``.
: "${workspace:=$project_root/dev}"
[ -f "$workspace/otto.toml" ] ||
    die "--workspace '$workspace' has no otto.toml (pass --workspace, e.g. '<checkout>/dev')"

# Host-local authority: ``controller.toml`` at mode 0600, never a credential and
# never committed. When the file exists it is validated here as well as at load;
# a real install requires it, while ``--print``/``--no-apply`` may render first.
: "${config:=${XDG_CONFIG_HOME:-$HOME/.config}/otto/controller.toml}"
if [ -e "$config" ]; then
    [ -f "$config" ] || die "--config '$config' is not a regular file"
    cfg_mode="$(stat -c '%a' "$config" 2>/dev/null || stat -f '%Lp' "$config" 2>/dev/null || echo '')"
    [ "$cfg_mode" = "600" ] ||
        die "--config '$config' must be mode 0600, not ${cfg_mode:-unknown} (chmod 600 '$config')"
elif [ "$apply" = "1" ]; then
    die "a 0600 host-local authority config is required: $config (write it, chmod 600, then re-run)"
fi

: "${schedules:=${XDG_CONFIG_HOME:-$HOME/.config}/otto/controller-schedules.json}"
if [ -z "$cadence" ] && [ -z "$interval_seconds" ]; then
    # Generate the tick from the declared schedule — never from a constant. The
    # leaf owns the derivation (otto/controller/cadence.py), so the installer and
    # the runner agree on what "the declared cadence" means by construction.
    derived=""
    if [ -f "$schedules" ]; then
        derived="$(PYTHONPATH="$project_root${PYTHONPATH:+:$PYTHONPATH}" \
            "$python_bin" -m otto.controller --print-cadence --schedules "$schedules" \
            2>/dev/null || true)"
    fi
    derived_seconds="$(printf '%s\n' "$derived" | sed -n '1p')"
    derived_calendar="$(printf '%s\n' "$derived" | sed -n '2p')"
    case "$derived_seconds" in
        ''|*[!0-9]*)
            # Nothing declared (or a document the leaf refused): a workspace that
            # declares nothing keeps today's behaviour.
            info "no declared schedule at '$schedules': using the default ${DEFAULT_TICK_SECONDS}s cadence"
            interval_seconds=300
            cadence="*:0/5"
            ;;
        *)
            interval_seconds="$derived_seconds"
            cadence="${derived_calendar:-*:0/5}"
            info "tick generated from the declared schedule: ${cadence} (${interval_seconds}s)"
            ;;
    esac
elif [ -n "$cadence" ] && [ -z "$interval_seconds" ]; then
    die "--cadence needs --interval too (a systemd expression cannot be read back as seconds)"
elif [ -z "$cadence" ] && [ -n "$interval_seconds" ]; then
    derived_calendar="$(PYTHONPATH="$project_root${PYTHONPATH:+:$PYTHONPATH}" \
        "$python_bin" -c 'import sys; from otto.controller.cadence import on_calendar; print(on_calendar(int(sys.argv[1])))' \
        "$interval_seconds" 2>/dev/null || true)"
    cadence="${derived_calendar:-*:0/5}"
fi
: "${ledger:=${XDG_DATA_HOME:-$HOME/.local/state}/otto/controller-shadow.jsonl}"
: "${fence_repo:=${XDG_DATA_HOME:-$HOME/.local/state}/otto/coordination.git}"
: "${window_seconds:=$interval_seconds}"

if [ -z "$unit_dir" ]; then
    case "$platform" in
        linux)  unit_dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user" ;;
        darwin) unit_dir="$HOME/Library/LaunchAgents" ;;
    esac
fi

render_service() {
    # The leaf reads these by name (otto/controller/__main__.py). They are paths
    # and an identity, never a credential: shadow mode launches nothing. The
    # workspace is the dispatch-enabled root the pinned pulse contract reads, and
    # the config is the 0600 host-local authority the leaf refuses to read
    # unless it is strict.
    printf '%s\n' \
        '[Unit]' \
        'Description=Otto P4-5a leaf controller tick (shadow observer)' \
        'Documentation=file:'"$project_root"'/otto/controller/deploy/README.md' \
        'After=network-online.target' \
        '' \
        '[Service]' \
        'Type=oneshot' \
        'WorkingDirectory='"$project_root" \
        'Environment=PYTHONPATH='"$project_root" \
        'Environment=OTTO_CONTROLLER_WORKSPACE='"$workspace" \
        'Environment=OTTO_CONTROLLER_CONFIG='"$config" \
        'Environment=OTTO_CONTROLLER_SCHEDULES='"$schedules" \
        'Environment=OTTO_CONTROLLER_FENCE_REPO='"$fence_repo" \
        'Environment=OTTO_CONTROLLER_LEDGER='"$ledger"
    if [ -n "$holder" ]; then
        printf '%s\n' 'Environment=OTTO_CONTROLLER_HOLDER='"$holder"
    fi
    printf '%s\n' \
        'ExecStart='"$python_bin"' -m otto.controller --once --mode '"$mode"' --window-seconds '"$window_seconds"' --json' \
        '' \
        '[Install]' \
        'WantedBy=default.target'
}

render_timer() {
    printf '%s\n' \
        '[Unit]' \
        'Description=Run the Otto P4-5a leaf controller on a fixed cadence (no catch-up)' \
        '' \
        '[Timer]' \
        'OnCalendar='"$cadence" \
        'Persistent=false' \
        'AccuracySec=30s' \
        'Unit='"$UNIT_STEM"'.service' \
        '' \
        '[Install]' \
        'WantedBy=timers.target'
}

render_plist() {
    cat <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$python_bin</string>
    <string>-m</string>
    <string>otto.controller</string>
    <string>--once</string>
    <string>--mode</string>
    <string>shadow</string>
    <string>--window-seconds</string>
    <string>$window_seconds</string>
    <string>--json</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PYTHONPATH</key><string>$project_root</string>
    <key>OTTO_CONTROLLER_WORKSPACE</key><string>$workspace</string>
    <key>OTTO_CONTROLLER_CONFIG</key><string>$config</string>
    <key>OTTO_CONTROLLER_SCHEDULES</key><string>$schedules</string>
    <key>OTTO_CONTROLLER_FENCE_REPO</key><string>$fence_repo</string>
    <key>OTTO_CONTROLLER_LEDGER</key><string>$ledger</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>StartInterval</key><integer>$interval_seconds</integer>
  <key>ProcessType</key><string>Background</string>
  <key>StandardOutPath</key><string>$ledger.out.log</string>
  <key>StandardErrorPath</key><string>$ledger.err.log</string>
</dict>
</plist>
PLIST
}

declare -a targets=() bodies=()
case "$platform" in
    linux)
        targets+=("$unit_dir/$UNIT_STEM.service"); bodies+=("$(render_service)")
        targets+=("$unit_dir/$UNIT_STEM.timer");   bodies+=("$(render_timer)")
        ;;
    darwin)
        targets+=("$unit_dir/$LABEL.plist");       bodies+=("$(render_plist)")
        ;;
esac

if [ "$print_only" = "1" ]; then
    for i in "${!targets[@]}"; do
        printf '# === %s ===\n%s\n' "${targets[$i]}" "${bodies[$i]}"
    done
    exit 0
fi

if [ "$platform" = "linux" ] && [ "$mode" = "live" ]; then
    info "WARNING: writing a LIVE unit; the leaf must hold no launch credentials until RS4 ACCEPT"
fi

mkdir -p "$unit_dir"
for i in "${!targets[@]}"; do
    target="${targets[$i]}"
    tmp="$(mktemp "$unit_dir/.${UNIT_STEM}.XXXXXX")"
    printf '%s\n' "${bodies[$i]}" >"$tmp"
    if [ -f "$target" ] && cmp -s "$tmp" "$target"; then
        rm -f "$tmp"
        info "unchanged: $target"
    else
        mv -f "$tmp" "$target"
        info "wrote:     $target"
    fi
done

if [ "$apply" = "1" ]; then
    case "$platform" in
        linux)
            systemctl --user daemon-reload
            systemctl --user enable --now "$UNIT_STEM.timer"
            ;;
        darwin)
            uid="$(id -u)"
            launchctl bootout "gui/$uid/$LABEL" 2>/dev/null || true
            launchctl bootstrap "gui/$uid" "$unit_dir/$LABEL.plist"
            launchctl enable "gui/$uid/$LABEL"
            ;;
    esac
fi
info "done: platform=$platform mode=$mode unit_dir=$unit_dir"
