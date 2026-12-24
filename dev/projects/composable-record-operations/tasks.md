# Tasks — Composable record operations

[Plan](plan.md) · [Inputs](inputs.md) · [Acceptance cases](inputs.md#distinguishing-cases)

The first planning action is the [joint challenge](../linked-records/inputs.md#planning-evidence). These are proposed delivery rows. Confirm scope, allowance, file ownership, source revisions and actual assignments before dispatch.

**Task ids:** CO-1 through CO-8, RS1 and R.

**Critical path:** CO-1 → RS1 → CO-2 → CO-3 → CO-5 → CO-6 → R → CO-7. CO-4 runs alongside CO-3. CO-8 can start after RS1. Both join at CO-6. Both stops are proposals pending CO-D2.

**Test inventory:** Extend existing records, relationships, declarations, effects, transitions, public seams, send, pack transitions, views, upgrade and P2 apply tests at the selected revision. Package the new acceptance cases for external authors.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| CO-1 Prove the smallest public contract | S | — | Public contract in docs/contract.md and examples. Decide the minimum change to the current declaration and planning interfaces with their owners. | Reproduce the failing primary choice and scoped retry cases. Compare a declared guard alone with a typed proposal. Freeze examples of inputs, previews, results and refusals. | [ ] |
| RS1 Review the contract, proposed one round | S | CO-1 | Independent read-only judgement of the public interface and ownership. | Trace a third-party action and a denied write. Link verdict, exact candidate and dispositions. Publish accepted examples to LR-4. | [ ] |
| CO-8 Expose contextual actions from the selected inventory | X | RS1 | Extend the existing description, help and public client bindings with P3 and pack owners. Publish [shared interaction fixtures](tooling.md). | Add and remove an action once. Verify scoped discovery, missing-input hints, offline help, version refusal and hidden-action privacy in a reference client without editing client code. | [ ] |
| CO-2 Validate proposed record changes together | X | RS1 | Declared transition planning, record and relation checks, source rendering. Agree custody with the P1 and P2 owners. | Create and cite a new record in one proposal. Replace a required link. Reject a duplicate, dangling link and invalid role before writing. Retain all unrelated prose. | [ ] |
| CO-3 Integrate guarded commit and recovery | X | CO-2 | Connect the approved proposal to the existing commit and send boundaries. Route ledger or writer defects through P2. | Evidence for both workspaces, different payloads, stale dependencies, denied access, edited previews and ambiguous delivery. Inspect final state and receipts. No second writer. | [ ] |
| CO-4 Exercise schema evolution | X | CO-2 | Upgrade preview and project fixtures with the pack and view owners. Reuse existing recovery work. | Run the 100-project matrix, account for every input, compare meaning, refuse stale data and verify rollback. A repeated successful conversion changes nothing. | [ ] |
| CO-5 Exercise storage substitution | X | CO-3 | Adapter contract and isolated tests against a second store using different keys and no Markdown file dependency. | Run the same accepted and refused proposals on both stores. Rebuild incoming links, move a record and retain access, identities, evidence and pending outcomes. | [ ] |
| CO-6 Prove a new author can use it | X | CO-4, CO-5, CO-8 | Clean package install, public examples, pack discovery and help in a disposable receiving workspace. | A fresh author ships the studio example with no private imports or core edits. Verify identical CLI and library outcomes, safe deselection and continued readability. | [ ] |
| R Review the integrated candidate, proposed one round | S | CO-6 | Independent read-only review of the public package, adoption proof and remaining storage dependencies. | Link exact package, verdict and dispositions. Show what remains provider-specific and what can be removed. | [ ] |
| CO-7 Publish and hand off | X | R | Normal package release and compatibility notes. Pin the accepted examples and replace duplicate implementation paths. | Reinstall the immutable release, rerun external cases and hand the exact pin to LR-6 with rollback guidance. | [ ] |

## Cross-project dependencies

- CO-1 and LR-1 can start independently once authorised. LR-1 and LR-2 need no commit changes. CO-1 sends the two-workspace regression to P2 for its existing pre-live review. Until the responsible owner resolves it, keep affected shared writes out of live use.
- RS1 supplies examples for LR-4 to design against. CO-3 and CO-8 supply the working implementation and discovery fixtures for LR-5 in isolated copies. CO-7 supplies the release for LR-6. No CO task waits for LR delivery. A blocked interface leaves independent read work available.
- Recheck actual pack and P2 changes before editing shared paths. When another project owns an implementation, accept its versioned proof and remove duplicate work here. If no owner covers an essential dependency, escalate that specific gap to the Lead before committing to a date.
