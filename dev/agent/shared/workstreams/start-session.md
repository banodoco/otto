---
description: Prepare a fresh or replacement session for an authorized assignment.
parent: otto:workstreams/coordination
skill: true
---

# Start an Otto session

## When to use

Prepare a fresh or replacement session for an authorized assignment.

## Outcome

The intended recipient can recover the assignment and show that the handoff reached them.

## Inputs

The recorded run start, role, project pack, board, exact base, permissions, route and [host bindings](../../../hosts/README.md).

## Procedure

1. Match the latest owner decision and active stops against the actual task holder.
2. For a new managed run resolve the bindings with `python3 -B -m otto.managed_models --root dev` at the repository root; the routes and models come from [`model-routing.yaml`](../../../model-routing.yaml), so a route change is a YAML edit and never a code change. Use `--route NAME` (or `--role NAME`) to inspect one binding. Preserve accepted bindings and the [designated starter](../../../releases/managed-workers/dispatch.md).
3. Prepare the role, allowed paths, source, proof, limits, receiver and first action. For replacements include the [handoff](otto:workstreams/hand-over). Confirm the first STATUS identifies the recipient, current ref, assignment and board cursor. A missing receipt leaves the start unconfirmed.
4. **Bind the trusted entrypoint.** The run's accepted brief binds the trusted dispatcher entrypoint, and the launcher renders that binding into the execution-context block it prints; dispatch managed work only through the entrypoint the brief binds. An entrypoint that is only quoted — from a launch text, an issue comment or a policy default — with no accepted brief binding it is a stop: show the reason and start nothing, and never substitute or invent one.

## Completion

Record the session and receipt or the exact missing capability. A launch draft alone proves no start.

## Unsupported host

Report BLOCKED with the failed capability, intended receiver and manual launch or resume instructions. Include the current brief, task, ref, session and next expected receipt. Preserve existing grants and reconcile possible delivery before retrying. Continue independent work within the assignment.
