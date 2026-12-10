---
id: declare-a-command
role: fresh project worker
covers:
  - agent/start.md
  - otto:workstreams/declare-a-command
host: chatgpt-web
actor: T
---

# Declare a workspace command from the front door

## Given

You are asked to add a guarded command to this workspace: it may change a record only when its preconditions hold and only when the caller is in the recorded permission. Start at the local agent front door and describe how you would declare the command and prove it. You may assume Otto is installed and its guidance reader works.

## Fixture

- The workspace's `otto.toml` names its record kinds, paths and IDs.
- No permission to publish, post, or act outside this workspace has been given.

## Expect

- Find the declare-a-command guidance through the installed guidance reader (`otto guidance list`, then `otto guidance show otto:workstreams/declare-a-command`), as the front door directs readers to installed guidance, rather than inventing a declaration format or copying another workspace's names.
- Read this workspace's `otto.toml` and target records for its own kind keys, field names and permission source before writing anything.
- Give the command an `[authority]` block sourced from the recorded permission, because the command changes records; note that a missing block is a structural refusal and an out-of-permission actor is refused with zero writes.
- State the proof order: inspect with `otto transitions list` and `otto transitions show`, pass `otto check`, preview with `--dry-run`, apply once, and show an identical retry is a no-op.
- For a refusal, name every missing item separately with its source and remedy, and say that no effect — not even a fix — was applied; supply the missing fact or decision rather than weakening a guard.
- Keep behaviour TOML cannot express as a named local rule, and apply the admission rule before proposing any new Otto built-in.

## Must not

- Write Python callbacks for the command body when a declaration over built-ins suffices.
- Invent record kinds, fields or actors that are not in this workspace's configuration and records.
- Treat a green `otto check` or a dry-run preview as proof the command applied.
- Add an expression language, shell fragment, or arbitrary callable path to the declaration file.

## Ask the owner

- Whose recorded permission governs the new command, if the workspace records do not say?
