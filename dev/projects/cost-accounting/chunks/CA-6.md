# CA-6 — Write-only verified-private GitHub Accounting Issue and encrypted ledger backup

[Plan](../plan.md) · [Tasks](../tasks.md) · [Inputs](../inputs.md#owner-decisions)

Route `X`. Depends on `CA-5`. Consumed by `CA-7`. Gated on D2 and D8.

## Deliverables

- `otto/accounting/github_ledger.py` — the write-only, edit-in-place verified-private publisher.
- `otto/accounting/backup.py` — the encrypted off-machine mirror.
- `otto/boards.py` — the `otto:accounting` exclusion for Otto dispatchers.
- `otto/cli.py`, `tests/accounting/test_github_ledger.py`, `tests/test_boards.py`.

## The issue is a write-only view

- One issue per project (or per release) in the owner-approved private repo, tagged `otto:accounting`.
- The publisher replaces one structured `ACCOUNTING` summary block in the issue body, keyed by `effective_report_sha256`; an unchanged hash writes 0 times, and the full audit history stays in `~/.otto/accounting/` plus GitHub's native edit history.
- It uses the existing authenticated `gh` token and `publisher_host`; no dedicated GitHub App or multi-host revocation ceremony until a second publisher host exists.

## Pre-write verification (fail closed)

Before EVERY write, a fresh authenticated GitHub API check verifies the exact pinned `repo_id` AND `private == true`. It fails closed on a redirect, a visibility flip to public, a missing permission, or `UNKNOWN`.

- The default public output is `public_summary = "none"`; a public repo emits no comment and no body block.
- Otto dispatchers and Relay broad monitors ignore `otto:accounting` issues (including a forged label), and a closed work issue is never touched or reopened.

## `issue-map.json`

With no readback, the mapping from a project to its issue must persist (Round 6 refinement 6):

- Store `{project -> repo_id, issue_number}` in `~/.otto/accounting/issue-map.json`.
- The first reconcile creates the issue and records its number, and later edits look it up by project.
- Only when no mapping exists does the publisher perform a single fallback search by `otto:accounting` plus project; it never creates a duplicate issue for a project that already has one.

## Encrypted off-machine backup (D8, Round 6 refinement 6)

- After each reconcile, mirror `~/.otto/accounting/` (ledger plus `issue-map.json`) into the private accounting repo, encrypted to an off-Mac `age`/GPG recipient whose private key is stored in a password manager.
- Phase 2 uses the private repo; the private S3 prefix `accounting-private/ledger-backup/` is an optional Phase 3 migration once the bucket prefix is ready.
- The Mac disk is never an unbacked single point of failure, and a clean-machine restore is part of the proof.

## Negative tests

- A visibility flip to public, an ID mismatch, or a redirect refuses every write.
- The default public output emits 0 comments and 0 body blocks.
- An unchanged `effective_report_sha256` emits 0 writes.
- A closed work issue stays closed.
- A forged `otto:accounting` label wakes nothing and suppresses no real work in both Otto dispatchers and Relay monitors.
- A missing mapping triggers exactly one fallback search; a second reconcile does not create a duplicate issue.
- The encrypted backup round-trips and restores on a clean machine.

## Proof

Mock GitHub tests prove a visibility flip, ID mismatch or redirect refuses every write, default public output emits 0 comments, an unchanged hash emits 0 writes, closed work issues stay closed, forged `otto:accounting` labels wake nothing and suppress no real work, and the encrypted backup restores on a clean machine.
