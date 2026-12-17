# Check a delivered commit locally

Use this source-checkout pilot to run focused Python checks on authorized work while publication or shared CI is on hold. It creates private evidence only. No operation starts a worker, changes a reservation, spends against a provider ledger, opens a pull request, pushes a ref or marks a task complete. The original dispatcher remains responsible for capacity, attempts, spend and review. Never run two dispatchers for the same scope.

## Choose a custody boundary

**Controller integration.** A workspace that already supplies authenticated dispatch observations can check an active delivery with the following Python API. The controller must verify current owner authority, work and test scope, outstanding claims, provider status, repository and destination pins. Supply the actual brief's approved paths and exact test IDs. Re-read all active holds in the callback and raise on any change in authority.

```python
from otto.dispatch_stage import Check, stage

# refresh_dispatch returns a new otto.dispatch_types.DispatchSnapshot each call.
receipt = stage(checkout, private_state, Check(**approved_values),
                refresh=refresh_dispatch, expected_lane=approved_lane)
```

Take the exact operational lane (for example `lane:fleet-operations`) from the authenticated assignment before reading the live snapshot. Both observations must show that same sole operational owner and include the task in its scope. The receipt pins the lane. A transfer cannot clear the original attempt marker. Use tuples for paths, tests and remaining claims. The controller checks the original reservation, active holder, attempt, start, base, card, open dependencies and complete board coverage before and after the checks. The result is `LOCAL_TESTED`. This pilot handles a single GitHub repository and a single authenticated attempt. An unresolved writer, missing observation, stopped task or changed binding blocks this path. Otto's dev adapter currently leaves live coordinator ports unprovisioned and covers only its declared dispatch projects. This change does not enable live Fleet reservations.

**Operator inspection.** To check an already delivered commit without a live adapter, use this private request format. Replace every placeholder and use only individually authorized unittest methods. The example uses an existing Otto test for the check mechanism. An actual task needs its own focused cases. The holder and attempt are operator labels. The result is always `LOCAL_INSPECTED` with unverified custody. This result cannot substitute for an authenticated parent receipt.

```json
{
  "task": "task:PROJECT/CARD",
  "holder": "<original holder>",
  "attempt": "<original attempt>",
  "repository": "banodoco/otto",
  "base": "<40 lowercase hex digits>",
  "branch": "<local delivery branch>",
  "head": "<40 lowercase hex digits>",
  "paths": ["otto/dispatch_stage.py", "tests/test_dispatch_stage.py"],
  "tests": ["test_dispatch_stage.StageTests.test_interruption_is_never_an_implicit_retry"],
  "inputs_sha256": "<64 lowercase hex digits>",
  "remaining": ["independent review", "required hosted evidence"]
}
```

The inputs digest should cover the reviewed environment, toolchain, dependencies, fixtures, relevant configuration, generated inputs and any installed artifact identities. Keep that manifest privately with the request. The tool records the supplied digest, Python and platform. It cannot infer missing external pins. A directory grant must end with `/`. Keep the request and a private state directory outside the checkout. Use one persistent evidence directory for this assignment.

```sh
python3 -B -m otto.dispatch_stage --repo "$checkout" --state-dir "$state" --inspect-local "$request"
```

The validator checks the complete changed history, including later reversions. It tests a clean clone of the exact commit with its remote removed. Each named case must actually execute, pass and leave the checkout clean. The process receives a temporary home, PATH and hidden CUDA devices. Tests still execute code with host privileges. Use reviewed offline checks on an isolated CPU host with appropriate filesystem and network restrictions.

The returned SHA-256 pins a private receipt. Keep the receipt and attempt marker. One attempt and candidate may be checked once per custody mode. A collision, interrupted `LOCAL_CHECKING` marker or `LOCAL_HELD` failure requires reconciliation of the original work, test process and results. Never infer a worker retry or refund. An input or branch mismatch can refuse before an attempt is recorded.

## Check the first combined candidate

Use a separate local integration branch that contains both the tested task and the exact target. Change the request's branch and head to that candidate. Set `task_receipt` to the original receipt digest and `target` to the integrated target's full commit ID. Preserve the original task, base, holder, mode, attempt and outstanding claims. Scope paths to the approved changes beyond the target and select the cases that exercise the new interaction. Record the combined input digest. Run the same command or controller API. An unrelated candidate, rewritten task branch or different reservation refuses this handoff. Canonical readiness, reviews and cross-project joins remain unchanged.

## Compare through qualification

A Fleet operator can inspect an Otto worker's receipt against a candidate using the following read-only command from the Otto repository. The task must be a named Fleet worker. It cannot be a lead preflight, trial or review stop. This adds an observation to the output and leaves the candidate list and all holds unchanged.

```sh
python3 -B scripts/fleet_operations.py --json --compare-local "$receipt" --worker-task "$task" \
  --state-dir "$state" --candidate "$head" --inputs-sha256 "$inputs"
```

For another workspace use `otto.dispatch_stage.compare(checkout, private_state, receipt, task=task, repository=repository, head=head, inputs_sha256=inputs, expected_lane=approved_lane)`. Authenticated receipts without the expected lane, including older unbound results, refuse comparison. Operator inspections have no verified lane. Only compare trusted private receipts pinned by the controller or operator. Digests detect change and do not authenticate the writer.

- `same-candidate` identifies matching commit, environment and declared inputs. Reuse only the cases and behavior actually covered.
- `verify-commit-independence` identifies an equivalent tree with different history. Check embedded revision metadata, build identity and exact-head requirements before carrying a result forward.
- `reassess` indicates changed inputs or source. Identify affected consumers, generated outputs and interaction points. Repeat the affected checks against the actual candidate. Broaden coverage if impact cannot be bounded.

Freeze the actual release commits, installed artifact digests, pinned dependencies and served baseline for qualification. Run the applicable release checks and required hosted workflows at the designated venue. A change after qualification needs a revised candidate, reassessment of affected evidence and any required approval. Fast-forwarding the identical qualified commit creates no new interaction to retest. Check the target, authority and resulting deployed identity. Existing [proof rules](../guidance/workstreams/green.md#carry-forward-proof), branch protections, publication controls and deployment checks still apply.

## Verify the pilot

From the repository root run `PYTHONPATH=tests python3 -B -m unittest test_dispatch_stage test_fleet_operations`. The tests use temporary Git repositories, actual unittest methods, the dispatch reader and simulated external inputs. They require no live credentials or hosted services.
