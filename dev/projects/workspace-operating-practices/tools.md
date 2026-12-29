# A Python tool with an HTML review page

[Project templates](project-templates.md#one-pack-in-two-workspaces) · [Author rubric](organising-your-workspace.md) · [Migration](migration.md#project-and-template-migration) · [Tasks](tasks.md)

**What travels together?** The pack owns a reusable renderer, the documentation for using it and any supporting assets. The workspace owns its records, editorial choices, private inputs, output and permission to run the renderer. The guide links to the operation wherever a person needs it.

## Mycelial Hub today

At [91344571](https://github.com/banodoco/mycelial-hub/tree/91344571acd7feb37f155e79dff98d95a3942a23), the [weekly update workstream](https://github.com/banodoco/mycelial-hub/blob/91344571acd7feb37f155e79dff98d95a3942a23/agent/workstreams/bndc-weekly-update.md) leads to two Python files.

- [review.py](https://github.com/banodoco/mycelial-hub/blob/91344571acd7feb37f155e79dff98d95a3942a23/scripts/review.py) builds a self-contained page with candidate filters, picks, notes, editable draft cards and export. The generated `review.html` lives in a local run folder. Static edits stay in browser storage until exported.
- [bndc_update.py](https://github.com/banodoco/mycelial-hub/blob/91344571acd7feb37f155e79dff98d95a3942a23/scripts/bndc_update.py) provides the CLI, including render and loopback serve. In live mode saving edits rewrites only the messages block of the selected update. Its header and Sources remain intact. Collection, media refresh, validation and staging have other inputs and effects.
- [The workspace](https://github.com/banodoco/mycelial-hub/blob/91344571acd7feb37f155e79dff98d95a3942a23/otto.toml) declares channels, formats and updates. It needs no project just to review a draft. The owner remains the sole approver and poster.

## Proposed portable slice

Use this layout as an example. The declaration and approved executable path identify a tool. A folder name alone never registers or runs it.

```text
update-review/
  pack.toml
  workstreams/review-update.md
  references/review-page.md
  tools/update-review          Python executable with a narrow operation
  tools/review.py              rendering functions
  tools/assets/                optional HTML, CSS and JavaScript sources
  tests/                       synthetic draft and expected results
```

The existing renderer may keep the assets inline. The contribution excerpt below is illustrative. Use the existing pack manifest for the workstream and reference too.

```toml
[[contributes.tools]]
id = "update-review"
operations = ["render"]
```

After selection and a matching host grant the intended invocation in a prepared **synthetic** workspace is

```sh
otto tool update-review render --input-root . --out .local/example/review.html
```

The [runner](../../../otto/tool_runner.py) passes the operation, `--root` and declared `--out` paths. Resolve the renderer and assets relative to the installed pack. Treat the input root as data. Define the example's input as a prepared draft and synthetic shortlist in `.local/example/`. The host adapter maps real dated inputs to a declared run. No arbitrary passthrough of the current script's flags. See [Cost accounting's Python executable](https://github.com/banodoco/otto/blob/00ae53b28dceb940aa24c70e9dfecf951d7af19a/packs/cost-accounting/tools/reconcile) and [manifest](https://github.com/banodoco/otto/blob/00ae53b28dceb940aa24c70e9dfecf951d7af19a/packs/cost-accounting/pack.toml).

Keep channel IDs, format choices, voice, privacy rules, approvals, raw research, drafts, credentials and generated pages outside the distributed pack. Use the existing trusted-ref grant, checked pack digest, explicit operations and restricted child environment. This is permission control, not a filesystem sandbox. A new asset changes the approved bytes. Re-review before execution. A generated HTML page contains active content and potentially private data. Never auto-open, publish, index its contents or include real output in CI.

## Acceptance and migration

1. **Publisher rehearsal.** With synthetic inputs prove one selected pack can supply the template, guidance, role, document, executable and HTML source. Exercise the [mixed study](project-templates.md#one-pack-in-two-workspaces) with this rendering pattern. The same renderer must be usable without a project. Reading docs, inspecting a tool or previewing a template cannot start a process. Refuse missing trust, wrong operation and edited asset. An approved offline render writes only the intended local output. Inspect escaping, empty and multiple messages, local edits, export, stale draft handling and no publication.
2. **Receiver proof.** On Mycelial Hub compare the [current tests](https://github.com/banodoco/mycelial-hub/blob/91344571acd7feb37f155e79dff98d95a3942a23/tests/test_bndc_update.py) and real entry points against the proposed navigation. Keep both static and live paths reachable. On a disposable draft verify header and Sources preservation, loopback-only editing, explicit save destination, stop and recovery. No real staging, posting or external collection. Preserve existing CLI calls with a tested wrapper or retain their native implementation and link it.
3. **Boundary.** Share static rendering first where two independent uses justify it. Keep live editing, credential-dependent network calls and public staging separate. A later pack operation for any of these needs its own host decision and effect-specific tests. No general server runtime or new HTML document type. Retaining a local tool is a valid, recorded migration outcome if its guidance, callers and checks move with it.

**Observed in a disposable Otto fixture.** On source `00ae53b2` a local pack supplied a named project template pointing to its own procedure, a reference, a role, a Python executable and an HTML source. Project creation and the three guidance reads worked. The runner refused the unapproved operation, produced the expected HTML after a matching test grant and refused the same operation after an asset edit. This verifies the existing mechanism on synthetic data. The full Mycelial workflow and a shared workspace starter still need their own proofs.
