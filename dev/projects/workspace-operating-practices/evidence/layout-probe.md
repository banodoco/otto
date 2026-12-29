# What breaks when the guide moves

[Design](../design.md) · [Migration](../migration.md#move-the-guide-safely) · [Tasks](../tasks.md)

**29 December 2026 · Baseline experiment with the existing software v1 consumers.** A workspace can already name the source directory. Changing that setting alone cannot migrate links, generated skills or tests.

| Consumer and installed Otto | Unchanged `agent/` | Renamed `agents/` | Nested `docs/playbook/` |
| --- | --- | --- | --- |
| [Otto Dev](https://github.com/banodoco/otto/commit/b7a4fd8f31168a7d7a8f2c4c11eb9292bf7251bc) · `fb38a210` | 162 entries, build and check pass | 162, build passes, check fails | 162, build and check fail |
| [Astrid Dev](https://github.com/banodoco/astrid-dev/commit/7ab24193e600a06e14460b01dc32693849e4e706) · `05ebd45e` | 164 entries, build and check pass | 164, build passes, check fails | 164, build and check fail |

All six inventories matched their own control by qualified ID, kind, owner, parent, skill name, audience and replacement. That comparison excludes the path. It does not establish that callers still work.

- **Same depth.** Otto reported 40 Markdown link failures and 21 agent test failures. Astrid reported 1,807 Markdown link failures and 404 agent test failures in the corresponding checks. Its own validators also report these errors. Count each check family once. For example, callers still pointed at `agent/start.md`. These counts describe diagnostics, not the number of documents that need editing.
- **One level deeper.** Both skill builds failed on a link from `roles/leader.md` to an outside target. Otto could no longer reach `../../releases/README.md`. Astrid lost `../../docs/task-dispatch.md#inspect-without-starting`. Replacing the text `agent/` everywhere would miss both links.

## Reproduce

1. Export each revision with `git archive` to three separate disposable directories. Use `dev/` as the workspace in Otto and the repository root in Astrid. Install each workspace's [exact Otto pin](../inputs.md#source-identities) separately and invoke it from the workspace. Set `ASTRID_DEV_REPOSITORY=banodoco/astrid-dev` for the Astrid checks, as in its docs CI. Without that identity even the control export has unrelated record errors.
2. Leave one copy untouched. In each other copy move only the `agent/` directory and set `agent` in the workspace's `[paths]` table to the new relative path. Preserve the rest of the table and every caller. Do not repair links in this experiment.
3. Run `otto guidance list --json`, `otto skills build` and `otto check` separately, saving outcomes even after a failure. Compare active, effective entries by the fields above. WOP-3a must reproduce the broken-caller cases, then demonstrate the repaired move and rollback. This experiment makes no claim that v2 is installed or the migration has passed.
