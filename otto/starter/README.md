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
