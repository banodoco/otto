# Host provisioning invariants

Every EC2 host the fleet launches — orchestrator, Lead or worker — must come up
satisfying the three invariants below. They are written down here because the
fleet's launch path is **not** in this repository: the `omp-astrid` and
`omp-astrid-fleet` stacks and the Fleet Controller Lambda live in the
`omp-mycelial` account. `fleet-baseline/` is a read-only capture of them, so a
change to what a new machine gets is either a stack/Lambda change or a host
bootstrap change, and this file is the checklist both must meet.

A host that fails an invariant still boots and still looks healthy. Each one was
found by a live failure, so treat the verification command as part of the
provisioning, not as an optional check.

## 1. CPU credits are `unlimited` on every `t3.*` host

A `t3.*` host left on `standard` credits is throttled to its baseline once the
CPU-credit balance is spent, which reads as a mysterious slowdown in a lane that
was previously healthy.

`t3` launches as `unlimited` by default, and nothing in this repository or the
live launch path overrides it — `run_instances` in the Fleet Controller passes
no `CreditSpecification`, so the account default applies. Verified on the whole
fleet (25 hosts, `us-east-1`, 2026-12-31): every host reports `unlimited`.

Verify a new host:

```sh
aws ec2 describe-instance-credit-specifications \
  --instance-ids "$INSTANCE_ID" \
  --query 'InstanceCreditSpecifications[].CpuCredits' --output text
# expect: unlimited
```

Flip one that lapsed (the launch template's default only affects hosts launched
afterwards, so an existing host needs this explicit call):

```sh
aws ec2 modify-instance-credit-specification \
  --instance-id "$INSTANCE_ID" \
  --credit-specification CpuCredits=unlimited
```

Do **not** make this explicit as a `CreditSpecification` argument on the shared
`run_instances` call: the call is also the path for non-burstable instance
types, and a credit specification there is an error. The `t3` default plus this
check is the durable form.

## 2. The lane launcher delegates to `scripts/dispatch_once.py`

A scheduled lane tick must be started through `scripts/dispatch_once.py` in the
**foreground**, per
[`docs/task-dispatch.md`](https://github.com/banodoco/astrid-dev/blob/main/docs/task-dispatch.md)
§ "Schedule a pass that never disables itself":

```sh
python3 scripts/dispatch_once.py --lane "$LANE" --state-dir "$STATE" \
  -- --execute "$PERMIT" --queue-admission
```

What a launcher must **not** do, and why each one cost a lane time:

- **It must not disable its own schedule.** A launcher that counted consecutive
  failed passes and disabled its own timer after two let a dirty checkout, an
  expired permit or one unlucky network read silence a whole lane until a person
  noticed. `dispatch_once.py` never turns a schedule off; consecutive failures
  stay as evidence in `$STATE/aux/<lane>.tick-failures.json`, cleared by the
  next pass that succeeds, and only the owner or the Lead disables a schedule.
- **It must not run the pass with `--detach`.** `--detach` returns `0` as soon
  as a session has started, so the exit status says nothing about the pass. Run
  it in the foreground and let the scheduler's own detachment keep workers
  alive.
- **It must not take an outer lock that skips the tick before Python runs.** An
  outer `flock -n` in the crontab silently drops a tick and leaves no queuing
  opportunity; `dispatch_once.py` holds its own per-lane launch lock and skips a
  tick that finds the previous one still running.

Verify a host's launcher:

```sh
grep -v '^[[:space:]]*#' ~/.local/state/astrid-dispatch/*dispatch-once*.sh |
  grep -c 'otto schedule disable'      # expect: 0
grep -c 'dispatch_once.py' ~/.local/state/astrid-dispatch/*dispatch-once*.sh
crontab -l | grep -c 'flock'           # expect: 0 for a dispatcher lane
```

## 3. A board sender is enrolled before the first board write

A host that writes the board needs a sender. The deployment operator enrols a
role once, using the existing authoritative journal — never `--initialize`, which
exclusively creates a new store and is refused for repairing a moved host or an
available store. See
[`docs/pulse.md`](https://github.com/banodoco/otto/blob/main/docs/pulse.md) §
"Board send journal" for the full custody rules.

```sh
otto board sender --for "$ASSIGNMENT" --actor-session "$INSTANCE_ID" \
  --install /home/ec2-user/.local/state/astrid-dispatch/board-send.sqlite3 --json
```

The command is read-only against the journal (it opens it `mode=ro`). Expected
success line:

```json
{"reason": "Journal and repository access checked. Publication unverified.", "state": "ready"}
```

Two prerequisites, both of which fail closed rather than warn:

- run it **inside a workspace root** (`~/astrid/astrid-dev`), not from `$HOME`;
- tighten `~/.config/otto` to `chmod 700` — the tool creates it at `775` and then
  refuses its own directory with `Unsafe board sender directory`.

This writes the private profile `~/.config/otto/board-senders/<assignment>.toml`,
which binds the repository, session, poster and journal. The environment
variables `OTTO_BOARD_POSTER` and `OTTO_BOARD_SEND_STORE` remain supported, and
`tick-prelude.sh`'s `tool_sender()` judges the wake's **own** assignment
(`OTTO_LANE_ROLE`, which the controller passes on the Step 0 line): its exact
`<assignment>.toml` must be a private owned file bound to this host (or to
`OTTO_BOARD_SESSION`) whose journal exists and is readable/writable; a profile
for some other assignment proves nothing. Without a profile for that assignment,
an absolute, writable `OTTO_BOARD_SEND_STORE` is the one other accepted source.
With neither, the prelude prints a typed `PRELAUNCH_REFUSAL` (binding, host,
reason) and reports `sender_ready=false` with `SENDER_PROFILE_MISSING` (or the
specific `SENDER_PROFILE_*` / `SENDER_STORE_UNAVAILABLE` defect) in seconds,
before any work. A wake that names no assignment is only checked for *some*
sender, reporting `OTTO_BOARD_SEND_STORE_MISSING` when there is none.

Verify a host:

```sh
ls ~/.config/otto/board-senders/            # a .toml per enrolled assignment
echo "${OTTO_BOARD_SEND_STORE:-UNSET}"      # or an absolute writable store path
```

Enrol only an assignment the host actually holds. A host with no board
assignment must not be given a fabricated one to make the check pass; several
hosts legitimately write no board, and the readiness report is what tells the
difference.

## Disk size is not an invariant

The `HostTemplate` v1 root volume launches at **50 GiB**, and that is deliberate:
`deploy/aws/host-ops/handler.py` defines `GROW_STEPS_GIB = (50, 100, 150)` and
grows a host one step at a time, one step per host per seven days, inside a
500 GiB monthly budget, refusing anything not on the ladder. Raising the launch
default would move hosts past that ladder and its rate and budget limits, so a
larger root volume is requested through `otto-host-ops`, not by changing the
template default.

Hosts that need the broker to grow their volume must carry the `OmpFleet=astrid`
tag on the **volume**, not only the instance — the broker's IAM policy conditions
`ec2:ModifyVolume` on `ec2:ResourceTag/OmpFleet`. The live `HostTemplate` v1 tags
only the instance, so this is a known precondition recorded in
[`fleet-baseline/README.md`](fleet-baseline/README.md) before any host can be
grown.
