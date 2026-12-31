---
description: Move one route or alias to a new model, transport or credit rail, across one workspace or the whole Hub portfolio, and prove it before and after the flip.
parent: otto:workstreams/coordination
applies_to: chairman, leader, orchestrator, manager
---

# Switch a model route

## When to use

When a route or alias has to move to a different model, transport or credit rail: moving Astra from AWS Bedrock onto the ChatGPT `codex-astra` rail, swapping a subscription window for metered capacity, or putting a route back on its spillover after a rate limit, exhaustion or outage. Use it for one workspace, or once across the Hub portfolio when several workspaces share a binding. Use it only to change a binding that already exists; adding a brand-new task type is an ordinary edit to the routing file under [plan](plan.md).

Which route a task should take is [route model families](../settings.md#route-model-families) and [judgment bindings](../settings.md#judgment-bindings); this workstream is only how to change one binding safely.

## Outcome

One authoritative routing file carries the new binding, every consumer — dispatchers, rendered briefs and the OMP `modelRoles` config — agrees with it, a live canary confirms the target transport starts the intended model, and the change reverts by one line.

## Inputs

- The authoritative routing file for the scope, in precedence order: `OTTO_MODEL_ROUTING` → `<workspace>/model-routing.yaml` → `~/.omp/agent/model-routing.yaml`, plus its optional companion `model-allocation.yaml` beside it.
- The exact route or alias to move; the target model, transport and billing rail; and the reason (a credit window, exhaustion, an outage, an owner decision).
- The operator's transport auth for the destination — for the Codex rail, the operator's `omp-codex-seed` and an `omp` login — and one read-only canary prompt.

Bindings are data, never code: the same file feeds every consumer, and a binding edit changes no Python module. Never hardcode a model id in a script, a brief, a rendered table or a host regex — name the route, or read the file, so there is one place to switch.

## Procedure

1. **Prove the destination before flipping anything.** Authenticate and canary the target transport first: seed the transport (for the Codex rail, the operator's `omp-codex-seed`), resolve the binding with `python3 -B -m otto.managed_models --root WORKSPACE --route <route>` (or `--role <name>`), and run one read-only canary tick on the destination that echoes `Started <model>`. A canary that fails leaves the route on its current binding; do not flip a route whose destination has not started the intended model.

2. **Edit only the one route or preference.** Change the single `routes.<name>.model` line in the authoritative `model-routing.yaml`, or the single `rails`/`preferences` entry in `model-allocation.yaml` that names the new rail. Keep every vendor id in `aliases` and point the route at the alias, so the next move is one line. Do **not** rewrite an unrelated role (`lead`, `N`, `X`, `T`), rename a route, or delete the spillover alias — an alias such as `astra` → `aws/us.openai.gpt-6.3-astra` is what keeps the route alive when the preferred rail is exhausted.

3. **Sync and verify every consumer.** Confirm the file and the running config agree before declaring the switch:
   - `python3 -m otto.runtime.routing sync-omp --check` — the OMP config's `modelRoles` matches the `@route` references; a non-zero exit is drift, so fix the config and re-check.
   - `otto check` — the workspace still validates, including the routing schema and the required `N`/`X`/`S`/`T` bands.
   - `otto routing status` — the frozen selection for each route, with any active cooldown, credit window or override shown.
   - One live canary tick on the new binding, confirming `Started <model>` and GREEN adherence on the board.
   Record the routing file's `sha256` and the exact binding in the accepted run, not in prose.

4. **Roll back by one line.** Revert the single `routes.<name>.model` line, or clear the window or override with `otto routing clear` or `otto routing resume`, and re-run step 3. When the move is a soft preference in `model-allocation.yaml`, the canonical binding is the automatic spillover: an exhausted or paused rail is skipped with its reason and the next one is tried, so the route keeps working with no edit at all ([allocation](../settings.md#route-model-families)).

## Moving the pin itself: preview, reconcile, undo

A workspace's `model-routing.yaml` is the effective table, materialized from the
organisation template's one declared default. Moving that default — a pack pin
bump, or a pack whose bytes carry a newer table — is a routing *change*, and it
is reviewed and applied through the same preview → apply contract the pack pin
move already uses:

    otto routing preview --workspace . [--candidate PACK_DIR] [--json]

The preview writes nothing. It names the candidate default (`pack/template@version`
and the declared content digest) and then, for **local** and **ec2**, the old and
the new effective binding of every route with the source that won, and flags:

- **a route the change removes or adds**;
- **a changed declared digest at an unchanged version label** — the content
  digest, not the version label, is what moves;
- **direct edits since the last materialization** — the document no longer
  matches the digest its `routing_source` header records, so the workspace's
  intent has to be stated rather than inferred from equal bytes;
- **a masked billing preference** — the new default moves a route, but a local
  `model-allocation.yaml` rail, window or override still resolves it to the
  model it already ran, so nothing a reader sees would change until the
  preference moves too. That is a choice, not a silent result: name the route
  (`--explicit routes.S.model=astra`) before applying.

The preview prints the token that describes exactly this plan:

    otto routing apply --workspace . --expect TOKEN

Reconcile it with one of the three intents, which are the workspace's own
contract:

| Intent | Result |
| --- | --- |
| Inherit | Follow the newly accepted default. |
| Customize named fields | Keep those fields, even a value equal to the old default; a field the workspace stops naming follows the current default again. |
| Replace | Keep the workspace's complete standalone table until inheritance is explicitly restored. |

The apply is atomic — the document is written whole and renamed into place — and
it refuses *before* writing a byte: a stale preview (the document or the
declared default moved since the review), a plan a blocker still stands against,
a dangling alias, an invalid role default and a default declared by a pack the
document did not come from. The bytes it replaces are recorded under
`.otto/state/routing-change.json`, so

    otto routing undo --workspace .

puts them back byte for byte. Undo is re-runnable: a document already at the
recorded state is a clean no-op, and one that has changed since the apply is
refused rather than reverted over. `otto upgrade --preview` names the same
change in its `routing` context and never rewrites the table itself: the pin
move and the effective table are one review, and only `otto routing apply`
writes it.

## Switching a live session

Steps 2–4 move a *binding*; a session already running under the old one has to be moved with it. `otto routing switch` does both in one command: it compacts the session on its **previous** model, then pins the route through the same override writer as `otto routing override` (one durable state format, never a second):

    otto routing switch --route <route> --to <model|alias|route> --session <jsonl> \
        [--reason "why"] [--expires 2026-12-31T00:00:00Z]

- **Compact before the pin.** A resumed session replays its transcript through the target model. Across providers that can be rejected outright, because assistant turns carry provider-bound thinking-block signatures the new provider cannot read. The switch therefore runs `omp --mode rpc --model <previous> --resume <session>`, sends `{"type": "compact"}`, and only then writes the pin — so the target starts on one provider-neutral summary. `--no-compact` skips the pass when the session is short or already renamed for the target.
- **A missing or unchanged session compacts nothing.** With no `--session`, or one already on the target model, the command just pins. A session with no recorded model is left alone rather than guessed at.
- **`--dry-run` decides nothing.** It reports the resolved target, whether the switch is cross-provider and whether it would compact, and writes no state.
- **Pair it with step 1.** `otto routing switch` cannot canary a transport for you: prove the destination first, then switch. The pin is released the same way as any override — `otto routing clear override <route>`.

## Completion

One routing file names the new binding; `sync-omp --check`, `otto check` and one live canary agree; and the switch reverts by one line, or happens automatically for a soft rail. The record names the route, the target, the reason and the file revision, and touches no other route.

Moving the declared default itself is reviewed the same way before it lands:
`otto routing preview` shows the old and new effective binding of every route for
local and EC2 (with any masked preference named), `otto routing apply --expect`
writes the one table atomically or refuses a stale plan, and `otto routing undo`
restores the prior bytes exactly.
