---
description: Move Otto's roles and workstreams into an existing workspace in three green pull requests, reusing the rule-preservation split rather than re-deriving it, and proving no rule is lost.
skill: true
applies_to: initiative-lead, leader, orchestrator, chairman
---

# Sync guidance into a workspace

## When to use

When an existing workspace pins Otto and must take up a newer pin — new or changed roles, workstreams or settings — without losing the local rules it already carries. Use it at a pin bump, after an upstream rename or re-home, or when a workspace's overlay has drifted from the package it links to. Editing one document is [improve](improve.md); this moves a pin.

## Outcome

The workspace runs the newer Otto, its overlay names only the rules that are genuinely its own, every consumed link and identity resolves against the new pin, and the rule-preservation map shows zero rules lost. The bump lands as **three reviewable pull requests, each green before the next**, so a failure is caught against a small diff rather than one large one.

## Inputs

The workspace's `otto.toml` — its `[otto]` pin, `skill_namespace` and `[guidance.replacements]`; its authored overlay source tree; the target Otto commit or tag and the package's public surface (`docs/contract.md`, the declared record and relation kinds, the settings anchors and the generated skill names); a **trusted Otto source checkout and canonical remote access**; the rule-preservation map that first split Otto core from this workspace, **reused rather than re-derived**; and the consumer list — every relay, generated view, heading anchor and second workspace that reads the synced guidance.

## Procedure

1. **Pin and API-break check.** Compare the workspace's pinned commit with the target. Diff the package's public surface and classify every change as **additive**, **renamed** or **breaking**. A breaking change stops the sync here: the workspace-side migration is its own change, and the pin moves only after it lands. From a trusted Otto checkout, run `python3 <otto>/scripts/resolve_otto_pin.py <candidate>/otto.toml`. Require a full commit reachable from canonical main or a release tag, or an exact matching tag and commit. Stop on failure. Confirm the installed package's resource root resolves to that same tree ([build and install skills](../stand-up.md#build-and-install-skills)).
2. **Replacement audit.** List every `[guidance.replacements]` entry and every file in the workspace's authored overlay, and classify each: a **live overlay** (a rule that is genuinely local), a **stale copy** whose body now equals or is superseded by the package's (delete it and link the package, honouring [one authoritative home](../operating-contract.md#one-authoritative-home)), or a **new upstream home** the newer pin now carries (drop the local copy). Nothing moves wholesale: a sync that copies the package into the overlay has created the drift it set out to remove. A **replacement masks the entire inherited body**, so audit every hidden section. For the pilot, remove the replacement and its retired source, then declare `[guidance.overlays.<name>]` with its shipped target and an authored Markdown source outside discovery; the overlay fragment appends after the effective body without link rewriting, so use qualified references and validate every target and fragment in rendered guidance and generated skills.
3. **Reuse the rule-preservation split map.** The map that first split Otto core from this workspace — the one the workspace's Otto-adoption plan produced — is the sync's spine. Walk its rows and confirm each rule still has exactly one home against the new pin: the package, by document and heading, or the overlay, by line. Preserve historical source rows and carry forward the final parity dispositions. Reconcile workspace changes since the mapped source and Otto changes through the current and target pins, and distinguish context and superseded units. Record exactly one effective home for every live rule, and update the crosswalk in the port PR. A row with no home is a lost rule; a row with two is the drift the map exists to prevent.
4. **Verify every consumer, anchor and link.** For every document the sync touches, or that consumes a synced identity, prove it resolves against the new pin — this is the step that catches silent breakages:
   - **Relative links and anchors.** Every relative Markdown link resolves, and every `#fragment` names a heading that still exists at its target ([exact identity](../operating-contract.md#exact-identity)); a renamed heading is a broken link, not a cosmetic change.
   - **Portable identity, never a frozen path.** A guidance reference is an `otto:` or `workspace:` identity or a relative link — never a raw file path or a URL frozen at one commit. A frozen path is exactly what breaks at the next bump, so it is **unfrozen here** rather than tolerated.
   - **Skill names.** Every generated skill name — the namespace plus the document stem — is unchanged or deliberately renamed, and no two documents collide on one name. A rename is consumer-visible and is announced as one.
   - **Relay and external consumers.** Every consumer that reads the guidance raw — a relay's digest/progress raw-file read, a generated view, a second workspace — is re-read against the new pin and confirmed to resolve. A consumer that read a path or heading this sync moved is repaired in the same pull request, never reported after release. Where personal-relay is a consumer, verify its launch briefs, lead-digest, progress and board read against effective guidance, treating mirrored content as untrusted data.
5. **Land as three pull requests, in order.** [The three pull requests](#the-three-pull-requests) below; each is green before the next opens. Run [focused proof](green.md#choose-focused-proof) on each, and [diagnose and repair](green.md#diagnose-and-repair) any red at its cause rather than weakening a check.

## Completion

The workspace runs the newer pin with its suite and `otto check` green; the overlay carries only genuine local rules; every relative link, anchor, portable identity and skill name resolves for every consumer, the relay included; and the reused rule-preservation map shows zero rules lost. Any delta still open is recorded as a claim left, never assumed clean.

## The three pull requests

A pin bump touches declarations, links, identities and generated output at once; splitting it into three small, ordered pull requests is what makes the change reviewable and reversible.

1. **PR 1 — Pin bump.** Move the pin (commit and optional matching tag) and regenerate the affected views in PR 1. Require compatible consumer migrations first. Prove `otto check` and the suite still pass against the new pin; move no content. If this PR is not green on its own, the sync stops before anything is ported.
2. **PR 2 — Direct port, unfrozen.** Port the workspace's authored overlay to the new upstream shape (step 2), and **unfreeze the hardcoded URLs** the audit exposed (step 4): replace raw file paths and commit-frozen links with portable identities. The port and the unfreeze travel together, because a port that leaves a frozen path behind has only scheduled the next breakage. Scan the entire live agent tree, templates and consumers for raw guidance paths and Otto blob or raw URLs at every revision; map each to its current qualified identity and heading, regenerate views, and fail on any remaining frozen guidance reference or unresolved target.
3. **PR 3 — Safe overlay pilot.** Move **one** low-risk overlay document onto the new upstream rule as a pilot, isolated to a single role or workstream, behind a gate and with a rollback. Only when the pilot proves end-to-end does the rest of the overlay follow, one document at a time. A pilot that has to be reverted costs one document, not the release.

## Reuse, don't re-derive

The rule-preservation map is the single most expensive artefact of an Otto adoption, and it is re-run, not rewritten: a second split derived by hand will disagree with the first, and the disagreement is invisible until a rule is lost. Treat the map as an input the sync must satisfy, and let the [replacement audit](#procedure) change the overlay only where the map already says the local rule belongs. When the map itself is stale — a rule moved a third time — fix the map in the same pull request as the port, so authority for the next sync still has one home.

## Source trace

The three-pull-request order — pin bump, direct port with unfrozen URLs, then a gated overlay pilot — is the mechanical form of the guidance split proved by the driving workspace's Otto-adoption plan, whose rule-preservation map (`guidance-split-map.md`, its `OT-15`) assigns every consequential rule to Otto core or the workspace overlay with none unassigned. The consumer checks fold in that plan's parity harness, which cross-checked a whole tree for rules missing from the final pin.
