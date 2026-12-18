# Chunk C8 — default AWS host profile

[Plan](../plan.md) · [Tasks](../tasks.md) · [Rounds](../rounds.md) · [Chunk check rubric](../../../../templates/contribution/chunk-check.md)

**Chunk:** C8 · **Class:** complex · **Target repository:** `banodoco/otto` · **`pr_base`:** `main` · **Branch:** `loop/admit-c8-default-aws` · **Depends on:** [C4](C4-new-project-template.md), [C6](C6-ephemeral-wake-role.md), [C7b](C7b-software-template-adoption.md)

**Admission:** `ACCEPT` — receipt `chunk_sha256` `385580b509875384c0a72c994b58906f74f807a639f6e6e85a9b2ed054e7a905` bound to this page's canonical text with this line removed ([Classification](#classification)); the class, `pr_base` and rows above and below are covered.

One chunk, one page, one pull request: the contract that makes AWS the default host without putting a single cloud fact in git. A workspace declares *what* runtime it needs; the operator declares *where* work runs by default; the two meet as a logical dedication on disposable cattle. The six lines below are answered in place; the classification is mechanical, not asserted.

**1. Prior art.** Read `deploy/aws/driver/` ([#502](https://github.com/banodoco/otto/pull/502), `1de70090`): `ec2_task_driver.Ec2TaskDriverTransport` already presents the fleet through the four-call AW-3 surface (`run`/`result`/`list`/`stop`) with one operation ledger and one refusal vocabulary; `deploy/aws/image/image.toml` already names capability layers; `otto/config.py::load_workspace` already reads the workspace file. The Astra-reviewed contract in `multi-repo-aws-architecture.md` and `gpt-6.3-astra-review.md` (four small, boring contracts) and the `aws-worker-environment` rows AW-3 and AW-4 name the rest. What is missing is the *default-host* contract: no workspace declares a `[runtime]` block, no operator profile exists, and a job has no `(workspace_id, project_id, lane_id)` dedication. All three are new; nothing existing is replaced.

**2. Layer home.** Core, template and operator config, per `otto:workstreams/building-on-otto`: the flattened `[runtime]` and `[orchestration]` readers are workspace-neutral mechanisms (`otto/config.py`, `otto/runtime.py`); the operator's `~/.otto/host-profile.toml` reader and the readiness gate are core (`otto/host_profile.py`) surfaced through `otto/cli.py`; the dedication binding is core (`otto/dedication.py`). No repository, workspace, account, ARN or endpoint is named in core; the workspace supplies its own `capabilities` and the operator supplies their own profile. The seam calls AW-3 read-only and declares hooks for the `fleet-operations` lease/reconciler/fuse rather than forking them.

**3. Lane / project home.** No new lane and no new project. The chunk is the loop's own default-host contract ([plan.md](../plan.md), standing task IL-0) and lands as rows under the existing `N` route in [tasks.md](../tasks.md). Its consumers are every Otto workspace ([managed worker startup](../../managed-worker-startup/plan.md), [managed worker retirement](../../managed-worker-retirement/plan.md)); its cited contract is the Astra-reviewed `multi-repo-aws-architecture.md`. **The DynamoDB lease, the 5-minute EventBridge reconciler and the 8-hour host fuse stay owned by `fleet-operations` (AW-4) and plug into this seam through declared hooks.**

**4. Bounded scope.** Target repository `banodoco/otto`, `pr_base` `main`, branch `loop/admit-c8-default-aws`, one PR. Four rows, depending on C4, C6 and C7b. Non-goals: no live AWS account and no committed account ID, ARN, endpoint or secret; no new AMI image; no second launcher in `personal-relay`; no change to AW-3's four-call seam or to the `fleet-operations` lease, reconciler and fuse contracts; no release, tag or consumer pin; and no other worktree or running process.

**5. Authority and invariants.** Trusted `main` only; one writer on the runtime, profile, dedication and chunk-record paths. Five hard invariants: (a) the default host is the owner's own **logical machine**, and AWS is selected only when the operator's `~/.otto/host-profile.toml` proves the four readiness criteria with `default_host = "aws"` — otherwise `fallback = "deny"` refuses, never a silent local run; (b) the workspace `[runtime]` block is declarative and carries no cloud identifier, so a checkout stays publishable; (c) a lane's dedication is the logical triple `(workspace_id, project_id, lane_id)`, never a host id — the host is disposable cattle behind the single AW-3 `Ec2TaskDriverTransport`; (d) the lease, the 5-minute EventBridge reconciler and the 8-hour non-renewable fuse are `fleet-operations`' (AW-4), declared by hook and never reimplemented; (e) an operator `setup_cmd` runs unprivileged. Owner gates unchanged — no spend, no publication, no release, no tag.

**6. Proof and rollback.** Focused proof: `python3 -m unittest tests.test_runtime_declaration tests.test_host_profile tests.test_dedication` green; with no profile present the host resolves to the owner's own machine; a profile missing any readiness criterion yields `deny`; a lane resolves to exactly one dedicated host through AW-3 and no second launcher path exists; a superseded holder is refused by the fenced lease. Rollback is one PR revert — the change is additive and inert until a profile selects `aws`. Loop delta: the loop's work can run on disposable AWS cattle by default while the owner's machine stays the fallback; [rounds.md](../rounds.md) records the round.

## Proposed tasks.md rows

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| C8-1 **`[runtime]` and `[orchestration]` declarations.** Add the optional workspace `[runtime]` block — `isolation = "dedicated"`, `capabilities = [...]`, `git_lfs`, an unprivileged `setup_cmd` — and `[orchestration] check_in = "3h"` as implicit defaults that resolve locally, with zero cloud config in git. | N | C4 | `otto/config.py`, `otto/runtime.py`, `tests/test_runtime_declaration.py` | A workspace with no `[runtime]` block resolves the documented defaults; an undeclared capability or a privileged `setup_cmd` is refused; `otto check` stays green in `dev/`. | [ ] |
| C8-2 **Operator/org host profile and readiness gate.** Read the operator's `~/.otto/host-profile.toml` (`default_host`, `fallback`) and resolve `default_host = "aws"` only when the four readiness criteria hold: a non-interactive AWS service identity, versioned fleet infra in git, detached cgroup jobs surviving the 30-minute SSM timeout, and verified checkpoint recovery after a forced host loss; `fallback = "deny"` refuses rather than silently running on the owner's machine. | N | C8-1 | `otto/host_profile.py`, `otto/cli.py`, `tests/test_host_profile.py` | With the profile absent the default host is the owner's own logical machine; `aws` is selected only when all four criteria are proven; a missing criterion yields `deny`, not a local run. | [ ] |
| C8-3 **Logical dedication over disposable cattle.** Bind `(workspace_id, project_id, lane_id)` to one fenced lease served by the single `Ec2TaskDriverTransport` (AW-3), with the DynamoDB lease, the 5-minute EventBridge reconciler and the 8-hour host fuse owned by `fleet-operations` (AW-4); `personal-relay` keeps no second launcher. | N | C6, C8-2 | `otto/dedication.py`, `tests/test_dedication.py` | A lane's identity resolves to one dedicated host through AW-3 and no second launcher path exists; a superseded holder is refused by the fenced lease; the reconciler and fuse are declared hooks, not forked copies. | [ ] |
| C8-4 **Chunk record.** Record this chunk: the six rubric lines, its rows, its classification inputs and its ACCEPT receipt, and align `multi-repo-aws-architecture.md` as the cited contract. | N | C8-1, C8-2, C8-3 | `dev/projects/live-improvement-loop/chunks/C8-default-aws-host-profile.md` | This page classifies as `complex` from the block below and its `chunk_sha256` recomputes; `otto check` stays green in `dev/`. | [ ] |

## Classification

The classifier's inputs, exactly:

```toml
touched_paths = [
  "otto/config.py",
  "otto/runtime.py",
  "otto/host_profile.py",
  "otto/cli.py",
  "otto/dedication.py",
  "tests/test_runtime_declaration.py",
  "tests/test_host_profile.py",
  "tests/test_dedication.py",
  "dev/projects/live-improvement-loop/chunks/C8-default-aws-host-profile.md",
]
repos = ["banodoco/otto"]
lanes = ["live-improvement-loop"]
deleted_lines = 0
changes_authority_or_schema = false
```

`classify_chunk` returns `complex`: `otto/config.py`, `otto/runtime.py`, `otto/host_profile.py`, `otto/cli.py` and `otto/dedication.py` all match `otto/**`, the protected path that carries the package's mechanism and its command surface, and the chunk adds a new configuration contract besides. It is a single-repository, single-lane, additive change and it is still `complex`, which is the point of proving the class mechanically instead of arguing it.

The record cannot carry a SHA-256 of itself. The immutable chunk SHA is recorded in the `**Admission:**` line above (`chunk_sha256`), taken over this page's canonical text with the admission line removed — reproduce it with `python3 -c "import sys; from otto.chunks import chunk_sha256; print(chunk_sha256(''.join(l for l in open(sys.argv[1]) if not l.startswith('**Admission:**'))))" dev/projects/live-improvement-loop/chunks/C8-default-aws-host-profile.md`. Any later material edit invalidates that acceptance. Admission is not activation, integration, publication or deployment authority.
