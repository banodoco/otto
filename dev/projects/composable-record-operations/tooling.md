# How one action reaches every client

[Project](plan.md) · [Test cases](inputs.md#distinguishing-cases) · [First consumer](../linked-records/plan.md)

This is the proposed interaction to challenge in the joint review. Operation names and payloads are examples. Prefer the existing public interfaces and retire any equivalent paths.

## Start with the record

A producer opens a brief. It shows the selected take, A, and an action called **Choose take**. The producer selects B. The preview says “Replace A with B on Opening scene. The cut and publication status stay unchanged.” It links to both takes. Confirmation returns the changed brief and its new revision. If another editor selected C, show the current selection and offer a fresh preview. Never silently replace C.

An author opens a chapter and chooses **Cite memory**. Search shows only accessible sources. The author can add one more, select a pinned excerpt or follow the latest source. The preview shows the actual sentence, source, audience and any external delivery. This action neither starts a discussion nor asks anyone to act.

These are two declared actions. The domain owns their names, inputs and rules. Otto owns discovery, planning, validation, commit and the receipt. Clients own presentation.

## One contract, different presentations

| Step | Shared result | Human and agent experience |
| --- | --- | --- |
| Inspect | A visible record, current revision, source and coverage. Include a small set of applicable actions with stable IDs, short labels and availability. | Hub shows contextual actions. CLI help is scoped to the selection. Agents see compact descriptions and can request more. Opening a record has no side effects. |
| Describe on demand | Selected action version, help, parameter types, bound inputs, permitted target kinds, required capabilities and possible external effects. | The current brief is already bound. Ask only for the missing take. A picker, CLI completion and an agent lookup use the same permission-filtered query. Never send the whole workspace to populate a menu. |
| Plan | Resolve inputs and produce one candidate with a human summary, exact changes, cited sources, relevant revisions, validation failures, audience, required decisions and side effects. | Hub renders the difference. CLI renders text or JSON. The agent can explain or return the same proposal. An invalid action reports the offending input and permitted remedy. Edit an input and replan. |
| Apply | A trusted host verifies approval where required and commits the exact reviewed proposal against current authority and revisions. | Reuse existing permissions for routine work. Use the existing confirmation path for consequential effects. A preview token is never a credential. A changed action definition or stale target requires a new plan. |
| Read back | Stable operation identity, outcome, changed record references, revisions and any unresolved external effect. | Reopen the result from any client. On timeout recover the receipt. Distinguish pending delivery from a completed write. No automatic resend on an unknown result. |

Keep a small number of stable tool entry points. Bind record lookup, search and traversal to the existing read model. Discover actions through workspace and pack descriptions. Plan a named action and apply an accepted plan through the existing transition and commit machinery. Read status from the existing receipt. Avoid generating one permanent command or agent tool per action.

## Example for implementers

A selected pack supplies one action definition. Only the choice is missing in this context.

```json
{
  "id": "studio.choose-take",
  "version": 1,
  "label": "Choose take",
  "subject": "brief:opening",
  "inputs": [{"name": "take", "type": "reference", "kind": "take", "required": true}],
  "effects": ["edit-record"]
}
```

This is an illustrative description projected from existing declarations, not a second file format. Use a typed effect summary during discovery and confirm exact destinations when planning. A client submits the selected action and bound inputs. It cannot provide trusted authority or arbitrary file patches. A specialised renderer may improve a picker, but every supported action must have an intelligible default presentation.

## What must stay aligned

- **Discover once.** Use the composed workspace inventory for action identity, argument schemas, defaults, help, examples and supported versions. Structural discovery and CLI help stay offline and side-effect free. Contextual availability uses an authorised snapshot. Separate an unavailable yet visible action from one the viewer is not allowed to know exists.
- **Decide once.** Validation runs on the complete proposed result. A client can suggest a value. The workspace decides whether it is valid. The same choice made in Hub, CLI or an agent yields the same changes, refusal code and next available step on the same inputs. Compare meaning independently of rendering, request ID or time.
- **Route GitHub edits through the same rules.** Render ordinary links and Markdown. A manual GitHub edit enters through refresh and validation. If it violates the declaration, locate the conflict for repair. Never claim Otto can prevent an out-of-band edit or treat free text as an authorised transition.
- **Keep upgrades boring.** Install a new action in a disposable pack. Verify it appears after selection and the appropriate grant in all clients without modifying a renderer, hard-coded menu, command parser or agent prompt. Rename its label, then add an optional input. Old callers still work. An incompatible action version or missing capability fails before mutation. Deselect it and remove it from discovery while keeping historical records readable.

CO-8 owns the shared description and test vectors. CO-6 verifies independent authoring through a clean install and a reference client. LR-3 and LR-4 consume the results. LR-5 proves parity in candidate clients. LR-7 through LR-12 verify the released version through actual entry points. Keep one fixture set and cite it from receiving repositories.
