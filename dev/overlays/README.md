# Otto development guidance

[The workspace declaration](../otto.toml) selects the shipped software template. Its overlays add Markdown to the packaged procedure. Keep each fragment outside [the agent tree](../agent/) so discovery exposes one effective procedure. Use qualified links because fragments are appended after link rewriting.

In `dev/`, use the installed fallback named in [the declaration](../otto.toml). Inspect the combined procedure with `otto guidance show otto:workstreams/plan`. Run `otto skills build` and `otto check` after edits.

The source catalogue can advance while this fallback stays fixed. To test that change, follow the [source CI leg](../../.github/workflows/dev-workspace.yml) with the candidate installed and a clean checkout of the exact previous pin. From `dev/`, run `python -I ../scripts/ci_dev_workspace.py /path/to/previous`. It validates the previous selection and rehearses the upgrade on a disposable copy. Keep the revision and catalogue together when adopting a new fallback.

## Decisions for the thirteen original replacements

| Procedure | Shared behavior | Development addition |
| --- | --- | --- |
| [Improve](improve.md) | Choose the home of a fix and verify the failure. | Check the generator, fresh reader and a second consumer before claiming a shared fix. |
| [Hand over](hand-over.md) | Preserve the holder’s work, transfer custody and verify receipt. | Retain outstanding claims and distinguish a forwarded report from an acknowledged one. |
| [Iterate](iterate.md) | Diagnose, implement, prove and return a scoped candidate. | Rebuild derived files, preserve failed proof and record loop rounds and stopping decisions. |
| [Plan](plan.md) | Challenge the outcome, order dependencies and decide what would prove it. | Use Otto project directories and the task event ref. Keep registration separate from launch. |
| [Release qualification](release-qualification.md) | Verify the integrated candidate, approval, adoption and carry. | Prove wheel identity, installed RECORD and import origin outside the checkout. |

The other eight procedures still use full replacements. For each, the last column describes what a later change must demonstrate before removing it.

| Effective local source | Reason to retain | Test before retirement |
| --- | --- | --- |
| [Leader](../agent/roles/leader.md) | Release placement, lane assignments and the scope of the Lead’s pulse. | A cold launch chooses the correct release and preserves owner publication holds. |
| [Orchestrator](../agent/roles/orchestrator.md) | The brief selects a manager, dispatcher or fleet route. | Show a stopped project alongside an independent grant without moving the holder. |
| [Manager](../agent/roles/manager.md) | Loop, sweep and speed projects have different review and delivery paths. | Reopen a continuing task without spending another review round. |
| [Worker](../agent/roles/worker.md) | The assigned host dictates which checks need a second proof owner. | A connector-only worker returns the exact candidate and names unrun tests. |
| [Check in](../agent/shared/workstreams/check-in.md) | Pulse identity, schedule ownership and receipt rules affect live sessions. | Replay a repeated idle slot, a missed receipt and a changed cursor. |
| [Green](../agent/shared/workstreams/green.md) | The installed inherited guide has no standalone skill. Removing the local one drops `otto-dev-green`. | Preserve the published entry point, both CI legs and first-failure evidence. |
| [Merge](../agent/shared/workstreams/merge.md) | Repository routing, protected paths and owner stops govern landing. | Reject a stale head and route a workflow change to the owner. |
| [Start session](../agent/shared/workstreams/start-session.md) | Accepted managed-model bindings and the trusted dispatcher entrypoint govern launches. | Refuse an entrypoint supplied only by an issue comment and retain the accepted binding. |

[SW-8](../../tests/test_sw8_rehearsal.py) checks each inherited identity, its rendered addition, the published skills and the absence of the displaced documents. [Wheel acceptance](../../tests/test_foundation_acceptance.py) checks that the installed plan resolves to package assets and still describes the local event ref. Roll back each procedure as a unit with its callers, source, declaration and tests. No task, board or product release record needs conversion.
