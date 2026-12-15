# Migrating existing guidance

[Plan](plan.md) · [Tasks](tasks.md) · [Decisions](inputs.md)

## Directory contract

- A role or procedure named `x.md` may own `x/`. No empty directory, index or extra metadata is required. Add a child without editing its parent source. Only opt-in saved views need regeneration.
- Apply this below configured guidance roots, including shared procedures. Keep the existing distinction between role files, role procedures, shared procedures and package guidance. Do not scan projects or reserve underscores across the repository.
- Prune underscore directories at every depth for procedural discovery, including Markdown that looks exactly like a procedure. Continue checking links, resolving anchors and packaging referenced resources under existing path safety rules. Do not follow symlinks out of scope. An excluded example must never appear in a skill list.
- Preserve the existing schema for a procedure. A nested full procedure remains discoverable with `skill: false`. That flag controls separate skill generation. Keep plain legacy notes readable. Report partial procedures for classification before switching pins. Move supporting material to a suitable underscore folder only when needed. Never silently drop an old reference or activate a sample.
- The folder is a navigation relationship. Preserve numbered steps, conditional branches, review points and cross-role handoffs in prose. An index cannot replace them. Use explicit parents for inherited or remote relationships that a local directory cannot express. Keep shared procedures single-sourced.
- Resolve through the existing effective inventory. Compute the path index and children once, detect cycles after replacements and traverse deep trees without a fixed depth cap. Exercise deep and wide fixtures. Avoid repeated whole-inventory scans per child. Diagnose missing parents, ambiguous short names and case-only collisions before writing.
- Path changes affect canonical IDs. Preserve existing published skill names, which currently derive from the filename. Two branches may each have a non-exported `setup.md`. Reject colliding exported names before generation and resolve ambiguous references by qualified ID. Check path length and portable casing on the actual targets. Never silently overwrite or rename an installed skill.

## Planning samples

Refresh these snapshots at RW-1. Inventory every existing role, local and shared workstream, reference and generated binding, including files already in the right place. The examples below are regression cases, not the migration boundary.

### [peteromallet/2nd-Renaissance-Man](https://github.com/peteromallet/2nd-Renaissance-Man/tree/ef7a3bf145b34d894a383a1fbe32f6bf794de0da)

The sampled Otto pin is v0.3.0. Under `agent/roles/producer/compose-an-audio-visual-poem/`, interpretation, visual-score and build-animatic already have procedure sections and `skill: false`. Preserve their paths and the authored stage order. Verify the Producer to Artist handoff, the shared create-project procedure, `templates/audio-visual-poem/template.toml` and the project-type helper against an existing project and a disposable new one.

### [banodoco/astrid-marketing](https://github.com/banodoco/astrid-marketing/tree/6f79e4fb48bb46abce85da1ce64d4ecde7f4359b)

The sampled Otto pin is v0.3.0. `agent/roles/producer/block-out-a-story.md` links script, mock-up and refine in order. Refine uses a bespoke stage format. Normalize genuine procedures without losing instructions. Keep supporting notes distinct. Test Producer and Studio Lead entry points, the video production template, existing production links and regeneration.

### [banodoco/astrid-dev](https://github.com/banodoco/astrid-dev/tree/508388abdfd5c69d5b8be30c9135485e713be3d2)

The sampled Otto pin is `bea16be4712545516aba154361527b965ca00f13`. Audit `otto.toml` replacements first. `agent/roles/orchestrator/advise.md` names the local lane-orchestrator parent. `agent/shared/workstreams/hand-over.md` names packaged coordination. Nest local children where applicable and retain the packaged edge. Verify all four replacement roles, installed skills, CI and active release links. Keep historical evidence immutable and provide compatible resolution for still-used paths.

## Rollout and evidence

1. Record each source SHA, pin, install method and baseline checks. Produce a per-file old → new path and ID inventory with classification, owner, parent, skill export, inbound references and reason to keep or move. Include manifests, anchors, generated indexes, scripts, automation and external entry points. Resolve uncertain cases before moves.
2. On disposable copies compare old layout on old pin, old layout on candidate pin and migrated layout on candidate pin. Separate unrelated upgrade failures. Preview moves, verify a second pass is empty and preserve unrelated edits. Use one reviewed change per consumer with matching CI and local pin updates. Keep the three independent.
3. Run each repository’s own configured checks plus installed Otto guidance, search, skill build, link and view checks. Compare role → parent → leaf and reverse navigation. Verify no lost or duplicate procedures, new exports or broken anchors. Rebuild generated artifacts from source. Check a second generation has zero diff.
4. Rehearse reverting files and pin together on a disposable checkout. Rebuild and compare with baseline. Record the approved release, migration PR, landed SHA, counts, exceptions, commands, results and rollback revision per consumer. If a target is blocked, leave its task open. Planning grants no release or merge authority.
