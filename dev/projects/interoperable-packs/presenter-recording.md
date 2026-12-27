# Presenter recording pilot

[Plan](plan.md#presenter-recording-pilot) · [Decision](inputs.md#presenter-recording-pilot) · [PK-18](tasks.md#proposed-pilot-pk-18) · [Pack contract](contract.md)

Can an author record once, let an editor use the same section in two cuts, and replace a single line in only the short cut? Prove it offline with synthetic material. A valid manifest alone cannot answer that question.

## What travels

- **Pack.** One optional `presenter-recording` pack with `applies_to = "*"`. Ship the script template, document reader and checks, offline recorder and three workstreams for preparing speaking cards, recording a presenter and reviewing takes or requesting pickups. Reuse existing roles. Keep the editing service optional.
- **Workspace.** Opt in at a compatible Otto pin. The preparation workstream resolves [host answers](contract.md#9-bindings--packs-ask-the-workspace-answers) into explicit project inputs before invoking tools. Include workspace and project identity, page, revision and private output directory. Stop on a missing required value. Hide links when the optional repository URL is absent. Never default to another workspace. Tool grants follow [D-1](contract.md#trust-protocol-d-1).
- **Project.** Keep `presenter/cues.json` and `presenter/pickups.json` beside the project page. The first owns the stage order, exact wording by cue ID, points, picture, pacing and cuts. The second anchors each replacement to a cue and its affected cuts. Preserve the project's existing script. Keep raw media, transcripts and take markers in private storage.

## First use

After explicit approval, open the blank offline recorder included in the pack. Import a Markdown script, check the points and full wording, then save both documents with matching project and revision identifiers. Save an explicit empty pickup list when there are no requests. Distinguish an older single-file draft from a complete pair. Offer recovery before converting it. Further edits use these two documents. No server or third command is needed.

## Minimum tools

Declare a single `presenter-recorder` tool. The following operations are proposals for PK-18.

| Operation | Input | Required result |
| --- | --- | --- |
| `validate` | One named project | Identify the project and counts. Check cue and pickup IDs, section order and cut membership. A missing document, unknown cue or unrelated cut must fail with the file and a correction. Accept no output arguments and write nothing. |
| `build` | The same validated project and one explicit output | Create a private, standalone HTML file containing only this project's selected material. Refuse an empty project, an existing destination or a path outside the allowed project output directory. |

Use the [declared tool arguments](../../../otto/pack_cli.py) and [existing runner](../../../otto/tool_runner.py). A pilot workspace would run these commands from its root.

```sh
otto tool presenter-recorder validate --input-root projects/sample
otto tool presenter-recorder build --input-root projects/sample --out projects/sample/.local/Record.html
```

The child starts in the project directory. Use it as the input. Strip the matching project prefix from the declared output once. Require exactly one output for `build`. Verify the resolved paths remain inside the selected project and reject symlinks, mismatched identities and foreign paths before writing. Keep `.local/` ignored and disposable.

The grant must identify the approved launcher for this pack revision. Verify its runtime and assets are available offline. Run without writing caches inside the pack. Selection alone grants no tool execution.

The user opens the HTML and chooses devices. An explicit browser action starts capture. Support local folder saves and paired JSON export and reopen where folder access is unavailable. Leave a long-running server, transcription provider, upload and publishing outside the pilot.

## What the rehearsal found

At [Otto 205ff206](https://github.com/banodoco/otto/commit/205ff206266262f22d0d1927f0f66ebe49b25148) a temporary, local v1 manifest passed `otto packs check`. The inventory contained three workstreams and one tool. A test executable only reported its arguments and working directory. Missing trust, an undeclared operation and changed pack bytes were refused. No real capture or live installation was tested here.

| Observed gap | What PK-18 must do |
| --- | --- |
| A plain Markdown example inside the pack broke discovery. Moving it to `.md.txt` exposed broken workspace-relative links during skill packaging. | Treat sample text as data. Give the workstreams pack-local links. Both discovery and skills build passed with a text template and self-contained fixture guidance. See the [document reader](../../../otto/skills/documents.py). |
| The existing recorder rejected the runner's `--root` and `--out` arguments. Its own check and build succeeded with zero projects after relocation. | Adapt the two operations to the existing reader and renderer. An explicit project root loaded the fixture. Verify its identity in the opened file. |
| The standalone validator raised `NameError` on a missing `Path` import. The renderer still assumed the originating repository for links. | Run the actual validation entry point against a valid and a broken project. Prove links are correct or absent in both hosts. |
| A Python import created bytecode in the pack and changed its [digest](../../../otto/pack_manifest.py). Running with `-B` preserved it. | Repeat validate, build and validate under one grant. Verify the digest stays unchanged. |

## How to prove it

1. **Find the workflow.** Use two clean, offline fixtures with the same project slug, distinct content and different entry pages (`README.md` and `plan.md`). Include an unrelated sibling. Confirm no contribution before selection. Select the pack, find all three workstreams and build skills. Refuse tool use before a fixture grant.
2. **Build the right file.** Start from Markdown. Validate, build, then validate again with the real executable under one fixture grant. Check the digest after each run. Test both commands above, an empty project, an invalid pickup, missing bindings, linked paths and an existing or foreign destination. Each refusal must preserve the previous files. Open the result with networking off. Verify the project, cue count and source links. Verify the sibling’s unique text is absent from the file.
3. **Record and recover.** With device access denied, keep rehearsal available. With simulated devices, read points and full wording in Lens view. Advance once per stage. Save and replay a take with sound. Cancelled or failed saves leave the pickup open. Refuse cross-workspace draft reuse, stale overwrites and mixed pairs with the same slug. Recover the last complete pair after an interrupted save.
4. **Hand off two cuts.** Reuse the same section for voiceover in the short cut and on-camera excerpts in the long cut. Save a short-only pickup and reopen it in a fresh session. Pair media and markers in a private handoff by workspace, project, revision and take ID. Include cue IDs, time ranges, cuts and replacement targets. Reject swapped markers. The editor must locate the replacement without relying on filenames. Confirm the long cut is unchanged. Repeat through JSON export and import.
5. **Upgrade and remove.** Change the fixture pin, require a new grant for a changed pack digest and rerun. Deselect and remove. Verify discovery and execution disappear. Check the original script, both presenter documents, host answers and private take references against their pre-upgrade state. Keep only synthetic test results in review.

If this needs a new runner capability, document the failing fixture and refer it to the release Lead. Do not extend the core, change a live pin or add a new release gate under this task.
