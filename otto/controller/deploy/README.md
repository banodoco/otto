# Deploying the P4-5a leaf controller

This directory is the **deployment surface** for the dependency-isolated leaf
`python -m otto.controller` ([:mod:`otto.controller`](../__init__.py)). The leaf
is pinned and deployed separately from the Otto it supervises, so its host
plumbing lives here rather than in the Otto CLI or runtime.

`install.sh` renders and installs two host surfaces, idempotently and without
root:

| Platform | Surface | Cadence |
| --- | --- | --- |
| Linux | `systemd --user` oneshot service + timer | `OnCalendar` **generated from the declared schedule**, `Persistent=false` |
| macOS | **observer-only** `launchd` LaunchAgent | `StartInterval` **generated from the same declaration** |

```sh
# Render without touching the host (used by the focused test):
bash install.sh --print --platform linux
bash install.sh --print --platform darwin

# Install for the current user on this host:
bash install.sh

# Write the units but do not touch systemd/launchd:
bash install.sh --no-apply --unit-dir /tmp/units
```

## The tick is generated from the declared schedule

The unit is a function of what the host **declared**, never of a cadence binding
committed in git. Before rendering, `install.sh` reads the schedule document it
is about to bind (`--schedules`, default
`~/.config/otto/controller-schedules.json`) and asks the leaf for the tick that
declaration needs ([`cadence.py`](../cadence.py)):

```sh
python -m otto.controller --print-cadence --schedules ~/.config/otto/controller-schedules.json
# 300
# *:0/5
```

The rule is the finest declared cadence: a schedule's period is the smallest gap
between two consecutive slot instants it produces (`interval` `15m` → 900 s,
`cron` `0 */6 * * *` → 21600 s, `weekly` `mon 09:30` → 7 d, `once` → none), the
tick is the finest of those across the enabled schedules, and it is rounded down
to a cadence `systemd` can express exactly. `--window-seconds` is set equal to
it, so each wake-up replays exactly the interval it slept through.

Two operator escape hatches and one default:

* `--cadence CRON --interval SECONDS` pins the tick explicitly (give both);
* `--interval SECONDS` alone derives the matching `OnCalendar`;
* a host that **declares nothing** keeps today's 5-minute timer (300 s), with an
  informational notice — the same "a workspace that declares nothing keeps
  today's behaviour" rule the pack states.

## The gate: observe, never claim

The fleet-operations brief assigns this lane the leaf's **deployment** and the
two-host contention proof, and nothing else: `P4-5a` owns the fence, `P4-6b`
owns packaging and the credentialless 24h shadow. The gate is explicit — **the
controller holds zero launch credentials until `RS4` returns `ACCEPT`**, and
support work must not create a production slot claim on the shadow host.

So the surface defaults to `--mode shadow` on both platforms. In shadow mode the
runner evaluates every due slot, mints the same `(schedule_id, canonical_utc_slot)`
key the live path would, asks the pinned `otto task pulse --json` contract what
Otto sees, and records a `Decision` in a local JSONL ledger — it **never claims
ownership, never reserves a ref slot and never launches a worker**
([`runner.py`](../runner.py)). macOS is pinned harder still: `install.sh` refuses
`--mode live` on `darwin`, because the fence is authored on the Linux host and a
second writer on the same ref is exactly what the bilateral fence exists to
prevent.

## Configuration

The installer resolves machine bindings and passes them as environment variables
the leaf already reads (`otto/controller/__main__.py`). Every value is a path or
an identity — never a credential:

`--once` evaluates a single instant, so a periodic tick must replay the interval
it slept through: the surface passes `--window-seconds` equal to the generated
cadence. A zero-width window is empty, and nothing would ever be due — the fence
keys on the slot, so the replay is idempotent.

| Variable | Default | Meaning |
| --- | --- | --- |
| `PYTHONPATH` | the checkout root | makes `otto.controller` importable |
| `OTTO_CONTROLLER_WORKSPACE` | `<checkout>/dev` | the **dispatch-enabled** workspace root the pinned `otto task pulse --root` reads (`dev/otto.toml`) |
| `OTTO_CONTROLLER_CONFIG` | `~/.config/otto/controller.toml` | host-local authority; when present it must be a regular file at mode `0600` |
| `OTTO_CONTROLLER_SCHEDULES` | `~/.config/otto/controller-schedules.json` | the schedule document (`load_schedules`) |
| `OTTO_CONTROLLER_FENCE_REPO` | `~/.local/state/otto/coordination.git` | the git remote the fence refs live on |
| `OTTO_CONTROLLER_LEDGER` | `~/.local/state/otto/controller-shadow.jsonl` | the shadow decision ledger |
| `OTTO_CONTROLLER_HOLDER` | `controller-<hostname>` | this host's identity in the ownership generation |

`--workspace` binds the pulse venue (`dev/otto.toml`, never a bare repository
root), and `--config` names the host-local authority file. The leaf loads
`controller.toml` **strictly** ([`config.py`](../config.py)): an existing file
must be a regular file at mode `0600`, an unknown key is fatal, and a config that
git tracks is refused — authority bindings never live in version control. A real
install (`install.sh` with no `--print`/`--no-apply`) requires the config to
exist; rendering first is allowed.

`schedules.example.json` shows the document shape; a schedule with no `command`
is bookkeeping-only, so a shadow run over it launches nothing.

## Two-host contention proof readiness

The proof itself is `P4-5a`'s (`tests/test_controller_p4_5a.py::TwoHostContentionTest`),
and it runs against the real `refs/otto/coordination` ref. This surface supplies
the two hosts and the deploy path for it:

1. Install the surface on two hosts with distinct `--holder` values and the same
   `--fence-repo`, pointing at the real coordination remote.
2. Confirm both hosts observe the same slot set: `--mode shadow --once --json`
   writes only the local ledger and leaves the production refs untouched.
3. Only after `P4-6b`'s credentialless 24h shadow and `RS4 ACCEPT` does a host
   run `--mode live`, where exactly one of the two wins the `--force-with-lease`
   push and the loser is refused cleanly — never a second launch of one slot.

## Uninstall

```sh
systemctl --user disable --now otto-controller.timer   # Linux
rm -f ~/.config/systemd/user/otto-controller.{service,timer}

launchctl bootout "gui/$(id -u)/com.otto.controller"   # macOS
rm -f ~/Library/LaunchAgents/com.otto.controller.plist
```
