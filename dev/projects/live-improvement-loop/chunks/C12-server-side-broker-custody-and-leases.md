# Chunk C12 — server-side broker pull-request and merge custody with per-branch leases

[Plan](../plan.md) · [Tasks](../tasks.md) · [Rounds](../rounds.md) · [Chunk check rubric](../../../../templates/contribution/chunk-check.md)

**Chunk:** C12 · **Class:** complex · **Target repository:** `banodoco/otto` · **`pr_base`:** `main` · **Branch:** `loop/c12-broker-custody` · **Depends on:** [C2](C2-policy-check-pr.md), [C10](C10-fail-loud-adherence-invariants.md)

**Admission:** `ACCEPT` — receipt `chunk_sha256` `3eaaa1b78ba80ceaf2dae6c7641c48bfd75bdf0b706f793827bc6f9478b7a10f` bound to this page's canonical text with this line removed ([Classification](#classification)); the class, `pr_base` and rows above and below are covered.

One chunk, one page, one pull request: custody moves out of the client. The right to open a pull request, to request a merge and to merge is decided by the broker that owns the branch — not by whatever wrapper a worker happens to run — and a lane must hold the branch to merge to it. The six lines below are answered in place; the classification is mechanical, not asserted.

**1. Prior art.** Searched `otto/`, `otto/runtime/` and `deploy/`: `otto/runtime/launch.py` already proves generation-fenced custody with `AppointmentStore`, `custody_epoch`, `active_holder` and `_custody_section`, and `otto/runtime/lanes.py::acquire_flock` is the single-writer lock — but both are **client-side** and per-slot, and neither arbitrates a GitHub merge, so today custody rests on client wrappers around `gh`. `otto/dispatch_holders.py::HolderProjection`, `ReplacementDecision` and `LimitedStreak` project the current holder; `otto/policies.py` ([C2](C2-policy-check-pr.md)) proves a trusted base branch over a diff and `otto/contribution_auto_merge.py::_trusted_target` with `otto/gh.py::checks` read the merge prerequisites; `otto/dispatch_review.py` carries the review request/report and the Chairman gate; [C10](C10-fail-loud-adherence-invariants.md) supplies the `(lane, window)` adherence the lease epoch rides on. What is missing is the **broker-enforced** custody contract — worker versus Lead privilege, draft-only worker pull requests, and a merge gated on an allowlisted base, green checks, the review/Chairman gate and a held `lane/job` lease. That contract is new.

**2. Layer home.** Core, per `otto:workstreams/building-on-otto`: the custody contract, its JSON schema and its offline verifier are workspace-neutral mechanisms (`otto/broker.py`) surfaced through `otto/cli.py`. No repository, workspace, account, ARN, endpoint or credential is named in core; the workspace supplies its allowlisted bases, its review gate and its lane/job identities. The contract is enforced **server-side in the GitHub broker**, not in a client `gh` wrapper, so a client that bypasses the wrapper is still refused; the AWS broker and its IAM deploy are owner-gated and out of this PR's blast radius.

**3. Lane / project home.** No new lane and no new project. The chunk is the loop's own custody floor ([plan.md](../plan.md), standing task IL-0) and lands as rows under the existing `N` route in [tasks.md](../tasks.md). Its consumers already own their parts: [contribution automation](../../contribution-automation/plan.md), [agent hosts and boards](../../agent-hosts-and-boards/plan.md) and [multi-repo delivery](../../multi-repo-delivery/plan.md), and its reviewer/Chairman gate is the one [release lane delivery](../../release-lane-delivery/plan.md) already names.

**4. Bounded scope.** Target repository `banodoco/otto`, `pr_base` `main`, branch `loop/c12-broker-custody`, one PR. Two rows, depending on C2 and C10. **The AWS broker and IAM deploy is owner-gated; only the contract, its JSON schema and its offline verification tests land in this repository.** Non-goals: no live GitHub write and no live AWS deploy, no committed account ID, ARN, endpoint or secret, no IAM policy change and no broker rollout, no change to `otto/gh.py`'s read contract or to the boards comment vocabulary, no release, tag or consumer pin, and no other worktree or running process.

**5. Authority and invariants.** Trusted `main` only; one writer on `otto/broker.py`, `otto/cli.py` and `tests/test_broker_custody.py`. Custody is fail-closed on four invariants: (a) enforcement lives in the **broker**, not in a client wrapper — a client that skips the wrapper is still refused; (b) a **worker** may push and open a **draft** pull request only — opening a non-draft pull request or requesting a merge is refused for a worker identity, while a Lead may open a pull request and request a merge; (c) the broker merges only when **all four** hold together — the base branch is allowlisted, the checks are green, the required review/Chairman gate is met, and the lane holds the branch lease keyed by its `lane/job` owner — and any single miss refuses; (d) a superseded lease epoch refuses, so a stale holder cannot merge. Owner gates unchanged — no spend, no publication, no release, no tag.

**6. Proof and rollback.** Focused proof: `python3 -m unittest tests.test_broker_custody` green, entirely offline; a worker's non-draft pull request is refused; a merge by a non-holder, against an un-allowlisted base, over a non-green check, without the review/Chairman gate, or with a stale lease epoch is refused; a Lead's merge with every condition met and the lease held is admitted. Rollback is one PR revert — the contract, schema and verifier are additive and inert until the broker reads them, and nothing is deployed. Loop delta: the loop's merge authority is decided where the branch lives, not by the client that asked; [rounds.md](../rounds.md) records the round.

## Proposed tasks.md rows

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| C12-1 **Broker custody contract and per-branch lease.** Define the server-side custody contract and its JSON schema — worker push + draft pull request only, Lead pull request and merge request, and a merge gated on an allowlisted base, green checks, the review/Chairman gate and a held `lane/job` lease epoch — with an offline verifier and no client `gh` wrapper. | N | C2, C10 | `otto/broker.py`, `tests/test_broker_custody.py` | `python3 -m unittest tests.test_broker_custody` green and offline; a worker's non-draft pull request is refused; a merge missing any one condition, or holding a stale lease epoch, is refused; a fully-qualified Lead merge is admitted. | [ ] |
| C12-2 **`otto broker` surface and chunk record.** Surface the contract as `otto broker` for offline verification, state that the AWS broker/IAM deploy is owner-gated while the contract, schema and tests land in-repo, and record this chunk: the six rubric lines, its rows, its classification inputs and its ACCEPT receipt. | N | C12-1 | `otto/cli.py`, `dev/projects/live-improvement-loop/chunks/C12-server-side-broker-custody-and-leases.md` | `otto broker` verifies a supplied custody decision offline; the page states the owner-gated deploy and lands the contract, schema and tests in-repo; this page classifies as `complex` and its `chunk_sha256` recomputes; `otto check` stays green in `dev/`. | [ ] |

## Record

C12 was admitted by [#566](https://github.com/banodoco/otto/pull/566) (`c3ac03b`) on 19 December 2026 as the chunk card alone, and executed afterwards as one pull request per row — both on this repository (`banodoco/otto`) and this lane (`live-improvement-loop`), so "one chunk, one page, one pull request" reads here as one pull request per row rather than one for the whole chunk. The rows above landed as:

| Row | Pull request | Merge | What it proved |
| --- | --- | --- | --- |
| C12-1 | [#619](https://github.com/banodoco/otto/pull/619) | `fa9d1569` | The custody contract and its JSON schema arrive in `otto/broker.py` with an offline verifier and no client `gh` wrapper: a worker may push and open a draft pull request only, and a merge is admitted only when the base is allowlisted, the checks are green, the review/Chairman gate is met on the exact head and the lane holds the current `lane/job` lease epoch — any single miss, a mismatched owner or a superseded epoch refuses. |
| C12-2 | [#623](https://github.com/banodoco/otto/pull/623) | `3f7e2c68` | `otto broker verify` answers a supplied custody decision offline and `otto broker schema` exports the decision schema the owner-gated broker deploys from, while the AWS broker/IAM deploy stays owner-gated; the chunk record itself is this page. |

Both rows landed after admission, and neither moves a pin, tag, package or consumer. This is a record edit, so the `**Admission:**` line above is re-taken over the page's current body; reproduce the receipt with the command at the foot of this page. Admission is still not activation, integration, publication or deployment authority.

## Classification

The classifier's inputs, exactly:

```toml
touched_paths = [
  "otto/broker.py",
  "otto/cli.py",
  "tests/test_broker_custody.py",
  "dev/projects/live-improvement-loop/chunks/C12-server-side-broker-custody-and-leases.md",
]
repos = ["banodoco/otto"]
lanes = ["live-improvement-loop"]
deleted_lines = 0
changes_authority_or_schema = false
```

`classify_chunk` returns `complex`: `otto/broker.py` and `otto/cli.py` match `otto/**`, the protected paths that carry the package's mechanism and its command surface, and the chunk adds a new authority contract besides. It is a single-repository, single-lane, additive change and it is still `complex`, which is the point of proving the class mechanically instead of arguing it.

The record cannot carry a SHA-256 of itself. The immutable chunk SHA is recorded in the `**Admission:**` line above (`chunk_sha256`), taken over this page's canonical text with the admission line removed — reproduce it with `python3 -c "import sys; from otto.chunks import chunk_sha256; print(chunk_sha256(''.join(l for l in open(sys.argv[1]) if not l.startswith('**Admission:**'))))" dev/projects/live-improvement-loop/chunks/C12-server-side-broker-custody-and-leases.md`. Any later material edit invalidates that acceptance. Admission is not activation, integration, publication or deployment authority.
