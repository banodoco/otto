# Chunk C6 — ephemeral cold-boot `otto wake-role`

[Plan](../plan.md) · [Tasks](../tasks.md) · [Rounds](../rounds.md) · [Chunk check rubric](../../../../templates/contribution/chunk-check.md)

**Chunk:** C6 · **Class:** complex · **Target repository:** `banodoco/otto` · **`pr_base`:** `main` · **Branch:** `loop/c6-wake-role` · **Depends on:** [C3](C3-ec2-worker-parity.md), [C7a](C7a-core-runtime-extract.md)

**Admission:** `ACCEPT` — receipt `chunk_sha256` `b485d55aa146983121ca0231a73d1c47d3bfd4bcc88afd27c7d70c5982d95538` bound to this page's canonical text with this line removed ([Classification](#classification)); the class, `pr_base` and rows above and below are covered.

One chunk, one page, one pull request: the loop's ephemeral root. A role boots on a machine that has no history of it, holds a lease that outlives no host, receives its turn-1 brief automatically, and stops the machine only once its work is durably safe. The six lines below are answered in place; the classification is mechanical, not asserted.

**1. Prior art.** Searched `otto/`, `otto/hosts/`, `deploy/aws/`: every primitive already exists and only the join is missing — `shared_reads.py` ([GH-2](https://github.com/banodoco/otto/pull/488)) is the one shared GitHub reader that wakes a message at most once per account; `hosts/worker_health.py` ([RT-1](https://github.com/banodoco/otto/pull/468)) reports health from independent timestamped observations; `hosts/worker_checkpoint.py` ([SR-2](https://github.com/banodoco/otto/pull/491)) persists the complete checkpoint a replacement needs; `hosts/{base,omp_controller,omp_relay,schedule}.py` are the host adapters; and `deploy/aws/driver/ec2_task_driver.py` ([#502](https://github.com/banodoco/otto/pull/502), `1de70090`) drives the EC2 fleet. What no module does is boot a role cold from zero with a generation-fenced, TTL lease, so today the loop leans on long-lived "pet" hosts identified by a PID and `st_dev` — exactly the drift [#490](https://github.com/banodoco/otto/pull/490) had to reconcile. This chunk is the **thin orchestration seam** over those modules, not a reimplementation of any.

**2. Layer home.** Core and host adapter, per `otto:workstreams/building-on-otto`: the boot and lease are workspace-neutral mechanisms (`otto/wake.py`) surfaced as `otto wake-role`, and the transport is the existing host adapter and the EC2 task driver. No repository, workspace or operator command is named in core; the workspace supplies its own fleet endpoint and lease store. The seam calls GH-2, RT-1, SR-2 and #502 read-only, and depends on [C7a](C7a-core-runtime-extract.md) for the core primitives.

**3. Lane / project home.** No new lane. The chunk is the loop's own runtime ([plan.md](../plan.md), standing task IL-0) and lands as rows under the existing `N` route in [tasks.md](../tasks.md). Its consumers already own their parts: [managed worker startup](../../managed-worker-startup/plan.md), [managed worker retirement](../../managed-worker-retirement/plan.md) and [session history and recovery](../../session-history-and-recovery/plan.md). **SR-3, SR-4 and RT-2 to RT-4 stay owned by `fleet-operations` and plug into this seam through declared hooks as they land** — the seam MUST NOT reimplement their contracts; it declares a hook and calls it.

**4. Bounded scope.** Target repository `banodoco/otto`, `pr_base` `main`, branch `loop/c6-wake-role`, one PR. Two rows. Non-goals: no new scheduler, no new GitHub reader, no change to the health, checkpoint or task-driver contracts, no forked copy of an SR/RT module, no standing pet host, no release, tag or consumer pin, and no other worktree or running process.

**5. Authority and invariants.** Trusted `main` only; one writer on `otto/wake.py`, `otto/cli.py` and `tests/test_wake.py`. The seam is fail-closed and its effects are bounded by four hard invariants: it acts on the **exact triggering comment ID** (not an unverified tail-of-10 window); it enforces a **strict trusted-sender check** before acting on a message; every write is **generation-fenced**, so a superseded holder cannot act; and it issues the EC2 `stop` **only after** a durable output/checkpoint acknowledgement and a **verified exclusive instance/job ownership** — never a shared or reassigned host, and never from an unconditional `finally`. A stale generation, a wrong sender or an unacknowledged checkpoint all stop the stop. Owner gates unchanged — no spend beyond the instance the owner already authorised, no publication, no release, no tag.

**6. Proof and rollback.** Focused proof: `python3 -m unittest tests.test_wake` green; a cold boot on an empty host joins a generation-fenced lease, produces its turn-1 brief (brief, exact triggering comment, board tail and SR-2 checkpoint state), and stops the EC2 instance only after a durable ack confirms exclusive ownership; a superseded generation, a wrong sender, an unacknowledged checkpoint, and a shared/reassigned host each refuse the stop. Rollback is one PR revert — the change is additive and inert unless the verb is called. Loop delta: the loop's roles stop being pet hosts; [rounds.md](../rounds.md) records the round.

## Proposed tasks.md rows

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| C6-1 **Generation-fenced TTL lease.** Join the existing primitives into a cold-boot lease: GH-2 wakes carry a generation, RT-1 observations gate a takeover, SR-2 state is read for the brief, and no lease is bound to a PID or `st_dev`. Declare hooks for SR-3/SR-4/RT-2..4 rather than implementing them. | N | C3, C7a | `otto/wake.py`, `tests/test_wake.py` | `python3 -m unittest tests.test_wake` green; a superseded generation is refused; a lease expires by TTL, not by a host identity; the fleet-operations hooks are declared, not forked. | [ ] |
| C6-2 **Turn-1 brief and safe stop.** Compose the turn-1 brief from the exact triggering comment ID, board tail and SR-2 checkpoint, enforce the trusted-sender check, and stop the EC2 instance through #502's driver only after a durable ack and verified exclusive ownership. | N | C6-1 | `otto/wake.py`, `otto/cli.py`, `tests/test_wake.py` | A cold boot produces the full turn-1 brief with no operator step; a wrong sender, an unacknowledged checkpoint or a shared/reassigned host refuses the stop; a terminal exit stops the one owned instance. | [ ] |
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
