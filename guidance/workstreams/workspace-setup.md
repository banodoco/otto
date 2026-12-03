---
description: Preview and apply bounded fresh or populated workspace file setup using exact source and package evidence.
---

# Set up a workspace

## When to use

Create a new workspace from the canonical package or explicitly propose bounded repository wiring for an existing workspace. Use the actual repository and workspace roots. This procedure does not enroll a project, start an agent, attest another host, install a release or publish.

## Outcome

A read-only preview names the bounded file effects and exact source evidence; apply records every outcome and preserves caller-owned bytes. Refusals and partial effects have a safe, inspectable recovery path without implying authority, custody or live installation.

## Inputs

The exact authorized local file delta, the package and source identity, actual owner and intake record references (not a fabricated owner GO), selected optional structures, and the consumer's independently confirmed canonical context and current custody evidence. The owner of delivery resolves actual receipt and custody references; this setup boundary transports those references unchanged.

## Procedure

- Follow the fresh and populated commands in the starter README. Fresh creation refuses an existing workspace path, even if it happens to contain Otto. For a nested fresh workspace specify the existing Git root; the GitHub intake and any selected workflow live at that root.
- A populated setup preserves the local declaration and governing records. The package's contribution form and delivery composition consumers use the same local setup boundary: the two functions `otto.cli.preview_setup` and `otto.cli.apply_setup`. Supply the actual repository/workspace roots, a mapping of repository-relative paths to desired bytes, owner/intake references, package identity and selected context. Use the exact returned `preview_id` for apply. The CLI's ordinary explicit new operation accepts its immediately observed preview.
- The result enumerates every proposed target's before/after digest, owner and state, along with preserved tracked and non-ignored untracked content, exact local Git head/tree/ref and index digest where present, and owner/intake record identities. A package version, import path, resource digest and advertised tag identity are separate from installed VCS provenance and release qualification; no full artifact digest is inferred. A source-only/candidate package remains labeled as such. A candidate may propose a workflow against a separately verified advertised release pin, without implying the candidate is installed from that commit.
- Apply re-observes the local source and requested targets and binds the caller-supplied context to the preview ID. A remote checkout or a context document alone does not attest another host's local state. The consumer must re-observe actual custody immediately before passing those references to apply. Refusal performs no file effects. Setup creates only absent paths by default; matching files remain untouched without asserting ownership. Different content and symlinked parents refuse. A consuming composer may explicitly propose an owned regular-file update with `reviewed_updates`: each target names its exact prior identity (`before`), its owner record (`owner`) and the existing authority receipt reference (`authority`). This does not authenticate that receipt or custody; the authorized consumer must confirm both independently. Never infer an update from a create request. The CLI's ordinary populated setup remains create-only.
- Apply stops after the first failed effect. Inspect its actual completed, failed, uncertain and unattempted effects. A refreshed adoption preview skips already-equal files but refuses changed bytes. For a partial fresh creation, inspect the exact receipt and independently authorize any cleanup; the fresh operation still refuses an existing workspace. For a reviewed update, retain its prior bytes outside the operation for possible restoration; restore only after separately authorized confirmation that the current content still matches the reviewed result. Do not remove later authored work. A replacement rechecks the old identity immediately before publication, and the result checks preserved paths; these checks depend on confirmed cooperative custody, not a global atomic operation or a hostile-concurrent-filesystem sandbox.
- Root CI is optional and proposes read-only checks, verifies the release tag independently before installing its immutable commit, verifies VCS metadata and builds generated local skills before check. The setup commands do not execute that installation or workflow or change settings. No bot, refresh or planning auto-merge is enabled.

## Completion

A fresh repeat over converged populated inputs is a no-op, preserving all authored files. Every refusal or partial result names the exact conflicting path or missing source. The next receiver verifies live authority, current custody, actual release installation and qualification independently before making those claims.

## Consumable fixture

The focused `tests/test_setup.py` setup fixture exercises a root and nested scratch repository, foreign destination, pin mismatch, exact preview and apply, preservation of a held project and historical receipt, stale preview, interrupted application, observed recovery and repeat no-op. It also covers a nested contribution fixture with a separately reviewed config update, a preserved authored root intake and a converged repeat. It consumes the same file effect functions as the CLI. Its startup/replacement reader case proves access to the stated positive and refusal rules, not a real session launch or behavioral actor/judge result.

## Source trace

The pin/bootstrap source comparison is Astrid Dev's [setup](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/env/otto-setup.sh) and [documentation CI](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/.github/workflows/docs.yml), also read at [4e3c2b0d](https://github.com/banodoco/astrid-dev/tree/4e3c2b0d). Otto keeps product-specific commands, settings, publication, and live custody out of the generic setup.
