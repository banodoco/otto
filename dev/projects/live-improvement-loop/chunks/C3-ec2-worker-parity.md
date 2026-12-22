# Chunk C3 — EC2 worker parity and S3 checkpointing

[Plan](../plan.md) · [Tasks](../tasks.md) · [Rounds](../rounds.md) · [Chunk check rubric](../../../../templates/contribution/chunk-check.md)

**Chunk:** C3 · **Class:** complex · **Target repository:** `banodoco/otto` · **`pr_base`:** `main` · **Branch:** `loop/c3-ec2-worker-parity`

**Admission:** `ACCEPT` — receipt `chunk_sha256` `f470eb1afc86a56147fb5827b367cef136d3135427650c5547a31d21a3de3c73` bound to this page's canonical text with this line removed ([Classification](#classification)); the class, `pr_base` and rows above and below are covered.

One chunk, one page, one pull request: the loop's proof-offload chunk, carrying IL-5 ([tasks.md](../tasks.md)) as its execution truth. The six lines below are answered in place; the classification is mechanical, not asserted.

**1. Prior art.** Searched `deploy/aws/` and `scripts/`: the nearest mechanisms are the canonical in-repo EC2 fleet launcher and `Ec2FleetTransport` ([#498](https://github.com/banodoco/otto/pull/498), `de11068d`) and the `Ec2TaskDriver` seam that presents the fleet through AW-3's four-call transport ([#502](https://github.com/banodoco/otto/pull/502), `1de70090`); `deploy/aws/image/image.toml` is the worker image; `scripts/lane_checkpoint.py` already persists a lane's checkpoints locally; and the [AWS worker environment](../../aws-worker-environment/plan.md) project (AW-2 to AW-4) owns the runtime. No in-repo mechanism yet carries a brief over 3000 B to S3, syncs a `--session-dir` JSONL to S3, or installs Chromium on the worker, so parity has no existing home.

**2. Layer home.** Workspace and template, per `otto:workstreams/building-on-otto`: the transport and its S3 checkpointing are a workspace's operator mechanism (`deploy/aws/driver/`, `scripts/`), and the worker image plus its bootstrap are the packaged template (`deploy/aws/image/`). Core names no cloud; the workspace supplies its own endpoint, region and profile through the environment, exactly as the driver README already requires. The operator-side `omp-fleet` skill scripts and `personal-relay`'s `deploy/install-chromium-ubuntu.sh` are separate custody and are touched outside this chunk.

**3. Lane / project home.** The existing [AWS worker environment](../../aws-worker-environment/plan.md) project owns the runtime (AW-2 to AW-4) and this chunk feeds it; no shadow lane is opened. The chunk lands as rows under the loop's `N` route in [tasks.md](../tasks.md), carrying IL-5.

**4. Bounded scope.** Target repository `banodoco/otto`, `pr_base` `main`, branch `loop/c3-ec2-worker-parity`, one PR. Three rows. Non-goals: no live AWS account, credential, account identifier or ARN in the repository; no new provider; no change to the AW-3 seam or its contract; no second launcher; no release, tag or consumer pin; and no other worktree or running process.

**5. Authority and invariants.** Trusted `main` only; one writer on `deploy/aws/driver/`, `deploy/aws/image/`, `scripts/lane_checkpoint.py` and `tests/aws/`. `transport.py`'s AW-3 contract is imported read-only and unchanged. Permissions do not widen: every runtime value still comes from the environment and offline mode performs no cloud call. **Owner gate:** IL-5 is the loop's one cross-fence element; it needs the owner's dated EC2 cap ([inputs.md](../inputs.md#owner-decisions)) before any billable run, and this admission is not that authorisation, not spend, not publication and not release authority.

**6. Proof and rollback.** Focused proof: `python3 -m unittest discover -s tests/aws -p "test_*.py"` green offline, plus a single authorised proof run whose brief (over 3000 B) and session JSONL land in S3 with Chromium installed and the raised cap stated; the exact run is recorded in [rounds.md](../rounds.md). Rollback is one PR revert — the change is additive and offline mode stays inert. Loop delta: this chunk is the loop's own offload path; its measured effect is the IL-5 re-run.

## Proposed tasks.md rows

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| C3-1 **S3 brief and checkpoint transport.** Carry a brief over 3000 B to S3 as a URL and sync a `--session-dir` JSONL to S3, reusing `scripts/lane_checkpoint.py`'s record shape behind the existing driver. | N | — | `deploy/aws/driver/`, `scripts/lane_checkpoint.py`, `tests/aws/` | Offline tests green; a brief over 3000 B round-trips through S3 as a URL and the session JSONL syncs; offline mode makes no cloud call. | [ ] |
| C3-2 **Worker image parity.** Install Chromium on the worker image and state the raised host cap, so a proof run needs nothing from the owner's machine. | N | — | `deploy/aws/image/`, `tests/aws/` | The image manifest installs Chromium and declares the raised cap; the parity check passes offline. | [ ] |
| C3-3 **Chunk record.** Record this chunk: the six rubric lines, its rows, its classification inputs and its ACCEPT receipt. | N | C3-1, C3-2 | `dev/projects/live-improvement-loop/chunks/C3-ec2-worker-parity.md` | This page classifies as `complex` from the block below and its `chunk_sha256` recomputes; `otto check` stays green in `dev/`. | [ ] |

## Classification

The classifier's inputs, exactly:

```toml
touched_paths = [
  "deploy/aws/driver/ec2_cli.py",
  "deploy/aws/driver/ec2_fleet_transport.py",
  "deploy/aws/image/image.toml",
  "scripts/lane_checkpoint.py",
  "tests/aws/test_ec2_fleet_transport.py",
  "dev/projects/live-improvement-loop/chunks/C3-ec2-worker-parity.md",
]
repos = ["banodoco/otto"]
lanes = ["live-improvement-loop"]
deleted_lines = 0
changes_authority_or_schema = false
```

`classify_chunk` returns `complex`: the four `deploy/**` paths match the protected pattern that carries the shipped worker and its deployment, and `scripts/lane_checkpoint.py` is the checkpoint writer. It is a single-repository, single-lane, additive change and it is still `complex`, which is the point of proving the class mechanically instead of arguing it.

The record cannot carry a SHA-256 of itself. The immutable chunk SHA is recorded in the `**Admission:**` line above (`chunk_sha256`), taken over this page's canonical text with the admission line removed — reproduce it with `python3 -c "import sys; from otto.chunks import chunk_sha256; print(chunk_sha256(''.join(l for l in open(sys.argv[1]) if not l.startswith('**Admission:**'))))" dev/projects/live-improvement-loop/chunks/C3-ec2-worker-parity.md`. Any later material edit invalidates that acceptance. Admission is not activation, integration, publication or deployment authority.
