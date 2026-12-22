Project: REPLACE_WITH_CANONICAL_WORKSPACE_RELATIVE_PROJECT_RECORD
Chunk: REPLACE_WITH_CANONICAL_CHUNK_RECORD
Review request: chunk

## Chunk check — one chunk, before admission

One page, one chunk: the smallest bounded piece of work, one repository, one pull request. The planner answers every line in place and a reader who did not write it challenges the same line before admission; both boxes are ticked or the chunk is not admitted. Record the chunk's immutable SHA-256 over this text — a later edit invalidates the acceptance. A blank, unknown or ambiguous line is `complex`: `routine` is only what these six lines prove.

**1. Prior art** — the cheapest read-only search that could plausibly have found this work already done, run as a `scout` over this repository and the sibling workspaces; cite the paths checked and the nearest existing mechanism. `[ ] planner` `[ ] sense-checker`

**2. Layer home** — the layer this chunk belongs in, citing Otto's `otto:workstreams/building-on-otto` and the workspace's declared boundary document: core, template or workspace. Strictly those three layers; say why no nearer layer can carry it. `[ ] planner` `[ ] sense-checker`

**3. Lane / project home** — the existing lane or project that already owns this outcome, and the route to it; never open a shadow lane for the same outcome. Name the owner, or state why no lane or project exists yet. `[ ] planner` `[ ] sense-checker`

**4. Bounded scope** — the one to three exact `tasks.md` rows (every column), the target repository, `pr_base`, the dependencies already verified `[x]`, and the non-goals that keep it bounded. `[ ] planner` `[ ] sense-checker`

**5. Authority and invariants** — what the chunk may change: trusted `main`, single-writer custody of every file it touches, permissions that do not widen, and the owner gates for spend, publication and release that still apply. `[ ] planner` `[ ] sense-checker`

**6. Proof and rollback** — the focused tests or observable readback, the one-PR revert, and the canary or `rounds.md` delta where the loop measures one. `[ ] planner` `[ ] sense-checker`

The immutable chunk SHA covers this page including its rows, target repository and `pr_base` (`otto/chunks.py::chunk_sha256`). A `routine` chunk is admitted by its classification alone; a `complex` chunk is admitted only by an `ACCEPT` receipt that binds that SHA. Admission is not activation, integration or publication authority.
