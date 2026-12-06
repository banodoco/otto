# Workspace

## Direction

The [vision](vision.md) records where we are going. Use [gaps](gaps/templates/gap.md) to record what stands in the way and [projects](projects/README.md) to organise bounded work.

## Now

<!-- block:now:start -->
<!-- block:now:end -->

## Front door

Start with [the agent front door](agent/start.md). It describes how to work in this folder. The project templates are under [projects](projects/README.md).

The now block reflects active projects and open decisions using the [project record conventions](projects/README.md). Regenerate it with `otto views generate` after editing sources. The rest of this README is yours to edit.

The installed Otto version at creation is recorded in [otto-version.txt](otto-version.txt). Run `otto check` to verify the workspace and `otto skills build` to regenerate local skills.

The version file is creation evidence only, not a verified release commit. Before a run, record the actual owner decision, authority, intake route and selected source in the local governing records. A fresh workspace has no owner GO, active release, automatic publication or live skill installation.

## Repository setup

Read `otto guidance show otto:workstreams/workspace-setup` for the common setup and recovery contract.

For fresh creation, use `otto new PATH --preview` to inspect the proposed bytes, then `otto new PATH --apply PREVIEW_ID` with the same options. `--without-vision` omits the structured direction scaffold. The ordinary explicit `otto new PATH` command accepts its immediately observed preview. It never adopts an existing destination. For a fresh nested workspace in an existing Git repository, supply its actual `--repo-root REPOSITORY`; the GitHub intake form and an explicitly selected CI workflow go to the repository root. `--pin-commit SHA --pin-tag TAG` declares a verified advertised tag target without claiming the local candidate is installed from that commit; `--ci` requires this pin. For an existing Git repository at the workspace root, use populated setup rather than fresh creation.

For a populated Git repository, select its actual repository root separately from the workspace. Identify the existing governing owner record and intake record (workspace-relative paths, optionally with a heading). After recording the authority separately, preview:

~~~sh
otto --root PATH setup --repo-root REPOSITORY --owner OWNER_RECORD --intake INTAKE_RECORD --candidate
~~~

This does not create owner authority, start work, enroll delivery, install skills or enable automation. The preview identifies the local source and current package and preserves existing content. Use `--apply PREVIEW_ID` with the same options only after reviewing the exact delta. For delivery composition, supply accepted canonical context and current custody references through `--context JSON_FILE`; the consumer must confirm those references independently. Candidate evidence is explicitly unqualified. Existing destinations with different content refuse; local owner and intake records are never rewritten.

To propose a root CI workflow, use `--ci` with an exact Otto release pin already declared in the workspace configuration: `[otto]`, `commit` (full SHA) and `tag`. Setup compares the exact advertised tag with the commit, never a version string. CI independently verifies the tag, installs by immutable commit, builds local skills and checks. With a nested workspace the workflow and issue template are still at the Git repository root. Without `--candidate`, setup requires matching installed VCS provenance. No setup command installs a package or changes live settings.

If apply fails, inspect the completed, failed, uncertain and unattempted effects. Never remove someone else's content or retry uncertain effects blindly. For adoption, refresh the preview: exact equal bytes are skipped, different bytes refuse. For a partially created new workspace, inspect the reviewed creations before any separately authorized cleanup; another `new` refuses that destination. There is no global rollback.

## Release delivery (optional)

Ordinary project-only workspaces need no release. For explicit release → lane → existing-project composition, locate the installed delivery resource instructions with:

~~~sh
python3 -c 'from otto.delivery import RESOURCES; print(RESOURCES / "README.md")'
~~~

The delivery composer uses the same reviewed preview/apply boundary above, preserves existing records and local policy, and does not start a run. Do not recreate existing packs or treat structural membership as authority.

## Updating a pre-operating-layer front door

Changing the Otto pin does not rewrite a workspace's authored agent files. If an
existing pre-F6 `agent/start.md` still sends readers to the retired contract, do
not recreate the workspace, copy the new starter over it, or add a replacement
page for the retired contract. Locate the starter shipped with the **selected
installed Otto** (not a moving checkout) using that environment's Python:

~~~sh
python3 -c 'from pathlib import Path; import otto; print(Path(otto.__file__).resolve().parent / "starter/agent/start.md")'
~~~

Compare it with the local front door. Propose only the guidance paragraphs:
replace the retired governing-reader command with `otto guidance show
otto:operating-contract` and add `otto guidance show otto:settings`; update
the physical-file instructions to `operating-contract.md` and `settings.md`,
and the rules paragraph to the operating contract and settings. Carry the
current inherited startup/handoff/check-in and role-reader instructions.
Preserve local wording, decisions, rules, links and unrelated bytes. If the
local text or custody differs, stop for the owner to resolve it. A known old
starter or matching contents do not confer permission to overwrite it.

For a repository consumer using the existing setup API (the ordinary
`otto setup` CLI does not select this authored update), keep the exact prior
and proposed bytes outside the workspace and review their minimal diff with
the actual owner. Use the existing `otto.cli.preview_setup` and
`otto.cli.apply_setup` boundary, not a migration importer:

1. Use the actual repository and workspace roots, local owner/intake records,
   current installed package evidence from `otto.cli._setup_package` (with the
   actual declared pin and required qualification), and any additional
   `protected_paths`. If these cannot be safely observed, stop. Select only
   the repository-relative path to the workspace's `agent/start.md` in
   `files`, with the reviewed proposed regular-file bytes. An initial
   `preview_setup(repo, workspace, files, **options)` without
   `reviewed_updates` refuses a different existing file. Do not apply it.
2. Confirm that the preview's effect `before` is a non-executable regular
   file and its SHA-256 matches the retained prior bytes, that `after` matches
   the proposed bytes, and that no other destination is selected. After an
   actual owner decision and custody confirmation, set
   `reviewed_updates = {relative_path: {"before": effect["before"], "owner":
   owner_record_reference, "authority": decision_receipt_reference}}` in
   the options. Preview again with these options. Inspect the exact package,
   source, effect, preservation observations and preview ID; refuse any
   unexpected effect or refusal. A receipt reference is not itself proof of
   authority.
3. Only after accepting that exact preview call
   `apply_setup(repo, workspace, files, preview_id=preview["preview_id"],
   **options)`. It re-observes the exact identities and refuses a stale or
   refused proposal. Inspect the result; only the selected front door may
   change. Preview and apply the same reviewed proposal again to confirm
   `no-op`. If any bytes or custody changed, do not renew approval
   automatically; inspect and obtain a new decision.
4. Follow the updated guidance reader commands in the selected installed
   environment and verify the operating contract, settings, and linked
   workstreams actually resolve. Rebuild local skills and check the workspace
   only after the reviewed edit. The front-door edit does not install a pin,
   authorize a run, qualify a release or assert an actual handoff.
