# Chunk C6 — ephemeral cold-boot `otto wake-role`

[Plan](../plan.md) · [Tasks](../tasks.md) · [Rounds](../rounds.md) · [Chunk check rubric](../../../../templates/contribution/chunk-check.md)

**Chunk:** C6 · **Class:** complex · **Target repository:** `banodoco/otto` · **`pr_base`:** `main` · **Branch:** `loop/c6-wake-role`

**Admission:** `ACCEPT` — receipt `chunk_sha256` `33e5de802e28c4ac600466606ec7cef8b1cbe2d66fa42e22ce4e81148ad0c477` bound to this page's canonical text with this line removed ([Classification](#classification)); the class, `pr_base` and rows above and below are covered.

One chunk, one page, one pull request: the loop's ephemeral root, and the CP-1 line in [rounds.md](../rounds.md#round-1-receipts) coming home to core. A role must be able to boot on a machine that has no history of it, hold a generation-fenced lease that outlives no host, receive its turn-1 brief automatically, and stop the machine the moment its turn ends. The six lines below are answered in place; the classification is mechanical, not asserted.

**1. Prior art.** Searched `otto/`, `otto/hosts/`, `deploy/aws/`: every primitive already exists and only the join is missing — `shared_reads.py` ([GH-2](https://github.com/banodoco/otto/pull/488)) is the one shared GitHub reader that wakes a message at most once per account; `hosts/worker_health.py` ([RT-1](https://github.com/banodoco/otto/pull/468)) reports a worker's health from independent timestamped observations; `hosts/worker_checkpoint.py` ([SR-2](https://github.com/banodoco/otto/pull/491)) persists the complete checkpoint a replacement needs; `hosts/{base,omp_controller,omp_relay,schedule}.py` are the host adapters; and `deploy/aws/driver/ec2_task_driver.py` ([#502](https://github.com/banodoco/otto/pull/502), `1de70090`) drives the EC2 fleet. What no module does is boot a role cold from zero with a generation-fenced, TTL lease, so today the loop leans on long-lived "pet" hosts identified by a PID and `st_dev` — exactly the drift [#490](https://github.com/banodoco/otto/pull/490) had to reconcile.

**2. Layer home.** Core and host adapter, per `otto:workstreams/building-on-otto`: the boot and lease are workspace-neutral mechanisms (`otto/wake.py`) surfaced as `otto wake-role`, and the transport is the existing host adapter and the EC2 task driver. No repository, workspace or operator command is named in core; the workspace supplies its own fleet endpoint and its own lease store. The join reuses `shared_reads`, `worker_health`, `worker_checkpoint` and `ec2_task_driver` read-only rather than forking any of them.

**3. Lane / project home.** No new lane. The chunk is the loop's own runtime ([plan.md](../plan.md), standing task IL-0) and lands as rows under the existing `N` route in [tasks.md](../tasks.md). Its consumers already own their parts: [managed worker startup](../../managed-worker-startup/plan.md), [managed worker retirement](../../managed-worker-retirement/plan.md) and [session history and recovery](../../session-history-and-recovery/plan.md). **SR-3, SR-4 and RT-2 to RT-4 stay owned by `fleet-operations` and plug into this boot as they land**; this chunk opens no shadow lane for them.

**4. Bounded scope.** Target repository `banodoco/otto`, `pr_base` `main`, branch `loop/c6-wake-role`, one PR. Three rows, no dependency outside itself. Non-goals: no new scheduler, no new GitHub reader, no change to the health or checkpoint contracts, no standing pet host, no release, tag or consumer pin, and no other worktree or running process.

**5. Authority and invariants.** Trusted `main` only; one writer on `otto/wake.py`, `otto/cli.py` and `tests/test_wake.py`. Permissions do not widen: the lease is generation-fenced and TTL-bounded, so a stale holder cannot act, and the only effect is stopping the one named instance on a terminal exit. The joins are read-only. Owner gates unchanged — no spend beyond the instance the owner already authorised, no publication, no release, no tag.

**6. Proof and rollback.** Focused proof: `python3 -m unittest tests.test_wake` green; a cold boot on an empty host joins a lease, produces its turn-1 brief (brief, board tail, triggering comment and checkpoint), and stops the EC2 instance on a terminal exit; a superseded generation is refused. Rollback is one PR revert — the change is additive and inert unless the verb is called. Loop delta: the loop's roles stop being pet hosts; [rounds.md](../rounds.md) records the round.

## Proposed tasks.md rows

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| C6-1 **Generation-fenced TTL lease.** Join the existing primitives into a cold-boot lease: `shared_reads.py` wakes get a generation, `worker_health.py` observations gate a takeover, and no lease is bound to a PID or `st_dev`. | N | — | `otto/wake.py`, `tests/test_wake.py` | `python3 -m unittest tests.test_wake` green; a superseded generation is refused; a lease expires by TTL, not by a host identity. | [ ] |
| C6-2 **Automatic turn-1 brief and stop.** Compose the turn-1 brief from brief, board tail, triggering comment and `worker_checkpoint.py` state, and stop the EC2 instance through `ec2_task_driver.py` on a terminal exit. | N | C6-1 | `otto/wake.py`, `otto/cli.py`, `tests/test_wake.py` | A cold boot produces the full turn-1 brief with no operator step; a terminal exit stops the named instance and no other. | [ ] |
| C6-3 **Chunk record.** Record this chunk: the six rubric lines, its rows, its classification inputs and its ACCEPT receipt, and note that SR-3/SR-4/RT-2..4 stay with `fleet-operations`. | N | C6-1, C6-2 | `dev/projects/live-improvement-loop/chunks/C6-ephemeral-wake-role.md` | This page classifies as `complex` from the block below and its `chunk_sha256` recomputes; `otto check` stays green in `dev/`. | [ ] |

## Classification

The classifier's inputs, exactly:

```toml
touched_paths = [
  "otto/wake.py",
  "otto/cli.py",
  "tests/test_wake.py",
  "dev/projects/live-improvement-loop/chunks/C6-ephemeral-wake-role.md",
]
repos = ["banodoco/otto"]
lanes = ["live-improvement-loop"]
deleted_lines = 0
changes_authority_or_schema = false
```

`classify_chunk` returns `complex`: `otto/wake.py` and `otto/cli.py` match `otto/**`, the protected paths that carry the package's mechanism and its command surface. It is a single-repository, single-lane, additive change and it is still `complex`, which is the point of proving the class mechanically instead of arguing it.

The record cannot carry a SHA-256 of itself. The immutable chunk SHA is recorded in the `**Admission:**` line above (`chunk_sha256`), taken over this page's canonical text with the admission line removed — reproduce it with `python3 -c "import sys; from otto.chunks import chunk_sha256; print(chunk_sha256(''.join(l for l in open(sys.argv[1]) if not l.startswith('**Admission:**'))))" dev/projects/live-improvement-loop/chunks/C6-ephemeral-wake-role.md`. Any later material edit invalidates that acceptance. Admission is not activation, integration, publication or deployment authority.
