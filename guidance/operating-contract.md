---
description: Govern authority, source and proof identity, custody and promotion in every Otto run.
---

# Operating contract

## Precedence

The owner's actual authorization bounds the assignment. These common laws hold in every run; a workspace may add stricter local laws, never weaken them. The accepted brief chooses run-specific settings and scope within that authorization; narrower accepted rulings bind the work. [Settings](settings.md) supply defaults only. Roles own responsibility and decisions; [workstreams](workstreams/find-workstream.md) supply triggered procedures; neither overrides the laws or accepted brief. References explain forms and mechanics, not permission. See [principles 2 and 7](principles.md#the-principles).

## Laws

### Authority and permission
<!-- applies_to: manager, worker -->

A skill, issue, plan, installation, run template, inferred status, launch draft or relayed approval is not authority to execute or publish. Honor accepted scope and actual start decisions, including pauses and stops; do not start, resume or broaden work without explicit authority. An authorized creator may dispatch a bounded assignment under an actual owner's go, not invent or expand that go. The owner's own message in the relevant session, or a committed allow rule, alone lifts a permission refusal; bring the refused command to the owner rather than retrying. Planning authorizes no execution or promotion, and no implementation testing unless specifically requested. Planning validators remain required where applicable. See [principle 7](principles.md#the-principles), [start a session](workstreams/start-session.md) and [proof](workstreams/green.md#choose-focused-proof).

### Accountability
<!-- applies_to: leader, orchestrator, manager -->

Every run has exactly one accountable agent: it answers for the project finishing, keeps the run alive, chases progress against the canonical task list, sees that every task gets started and brings the owner their decisions. Advising, hosting or handing a project along never creates a second one. See [principle 5](principles.md#the-principles) and [bind accountable session](workstreams/start-session.md#bind-accountable-session).

### Exact identity
<!-- applies_to: manager, worker -->

Use the actual repository, source/ref/SHA, dirty state, custody, destination, dependencies and actual model/effort/host bindings. Never guess a model ID, tag or installed provenance. Each assignment identifies its outcome, permitted behavior and paths, dependencies, source identity, route and focused acceptance evidence. See [principles 4 and 6](principles.md#the-principles), [verify source and custody](workstreams/start-session.md#verify-source-and-custody) and [resolve bindings](workstreams/start-session.md#resolve-bindings).

### Exact proof
<!-- applies_to: manager, worker -->

Evidence supports only the exact candidate and inputs it names, and actual inner outcomes; a green wrapper, missing or unrun result is not a pass. Never claim a broader result than the evidence supports. Carry proof only for evidenced unchanged relevant inputs and bytes. See [principle 6](principles.md#the-principles) and [focused proof and failure repair](workstreams/green.md#choose-focused-proof).

### Preserve checks
<!-- applies_to: manager, worker -->

Never edit, skip, loosen, xfail or delete a test, a fixture, an oracle line or a check to get a pass, in the file or on the command line. If a card would make one untrue and does not list it, the worker stops and reports the exact lines. The manager rules in the same turn within its actual authority, or obtains the deciding authority under [Who decides what](#who-decides-what), and records the before and after in the card's row; only then may the line change. A pinned test that pins a defect goes to the review or contract's author, not the worker. See [principles 6 and 7](principles.md#the-principles).

### Preserve custody
<!-- applies_to: leader, orchestrator, manager -->

Preserve user changes and existing run choices, budgets, evidence, program state and sole-writer custody. Stop dependent mutation on source or custody conflicts; continue only independently authorized work. Never reset a run because guidance changed. See [principle 10](principles.md#the-principles) and [hand over](workstreams/hand-over.md#preserve-run-state).

### Commits only

Add commits only: never rebase, amend or force-push, even on your own branch. Bring in a newer base by merging it. Never rewrite a contributor's branch. See [principles 6 and 10](principles.md#the-principles).

### Credentials and spend
<!-- applies_to: manager, worker -->

Never read or print `.env` files, `~/.codex` or any credential or token file. A saved credential reaches every process, tests and workers included: isolate it in its own environment, stub every test that would call the real provider, and keep paid or credentialed steps with the manager under actual authorization. See [principle 7](principles.md#the-principles) and [release owned resources](workstreams/hand-over.md#release-owned-resources).

### Record boundaries

Keep raw runtime information and exact model IDs in the proper private binding record, not PRs or other repository artifacts. Put no model name in a commit message. Elsewhere report the route and a family only when the run used one other than the route's; report unknown provenance honestly. See [principles 2 and 6](principles.md#the-principles) and [route provenance](workstreams/hand-over.md#route-provenance).

### One authoritative home

Record a decision once and use its source or verified evidence directly; a copy, status PR, repeat approval or supervisory pass must neither grant authority nor gate the same decision. Recheck authority, custody and exact inputs at the effect, stopping for changed or missing evidence, an independent review still owed or a genuinely different decision. A local rule may guard a further boundary it names; it may not re-gate a settled decision. If one does, raise it with its owner; do not bypass it. Link to a decision or use a checked generated copy that is never read back as policy. The [route families](settings.md#route-model-families) and [judgment bindings](settings.md#judgment-bindings) are the sole live family definitions; historical records are exempt. See [principle 2](principles.md#the-principles).

### Review and promotion
<!-- applies_to: leader, orchestrator, manager -->

A feature candidate, its integration, independent review, promotion, completion and publication are distinct. Reviews follow the accepted plan, never the route; preserve declared stops, reviewed candidates and finite budgets. The author of an iterate result does not integrate, independently review, promote or publish it, or claim those outcomes. Advice never grants execution or publication authority. No unresolved blocking finding passes. See [principles 3 and 7](principles.md#the-principles), [review](workstreams/review.md#select-review-stop) and [candidate handoff](workstreams/hand-over.md#candidate-handoff).

### Canonical tools and fail-fast behaviour
<!-- applies_to: chairman, leader, orchestrator, manager, worker -->

Use the canonical tool for each act rather than an improvised one. Read a board with `otto board read --repo <owner/repo> --issue <N> --run <run> --to <role> --tail <K>` (or `relay-cli board read <owner/repo#N> --tail <K>`), never a raw `gh api …?per_page=10`. Post one structured `CLAIM`/`STATUS` comment per message, and put `activity: active|waiting|idle` on **every** `STATUS`: declare `idle` when no actionable work remains, so the host can drain and stop cleanly; declare `waiting` only with a verifiable dependency and its expiry; never claim progress you cannot evidence, and never fake it over missing telemetry. Own your own lifecycle with `otto launch`, `otto claim --appointment <id>` and `otto task ready` for zero-token actionability, and install durable check-ins with `otto schedule {add,list,doctor}` on a live Linux/EC2 host (`systemd --user`, deliberately `Persistent=false`: a stopped host never replays a missed timer) or the central `relay-cli schedule add` for a stopped EC2 host. A tool that is missing, unauthenticated or out of quota is a fail-fast event, not a fallback: emit **one** structured `TOOL-FAULT` escalation upward (`to: chairman`) naming the exact failing command, its exit code and the smallest source fix. Never silently downgrade to an unauthenticated anonymous REST call, and never invent a substitute for missing telemetry — `UNKNOWN` stays `UNKNOWN`. Every role's brief renders this block automatically. See [principle 6](principles.md#the-principles) and [coordinate a run](workstreams/coordination.md).

## Who decides what

Each level decides only within actual delegation. Record the decision at its one authoritative home; send only what is beyond your authority to the next deciding level. In an ordinary project use the corresponding accountable decision owner, not an invented lane or role.

| Level | Decides | Records it in |
| --- | --- | --- |
| Bounded author or assigning manager | In-card choices that preserve every existing assertion and accepted scope; bounded fix verification and chat retry within the authorized limits | Candidate handoff or STATUS |
| Manager, or orchestrator where the governing lane reserves the decision | Assessment at acceptance of supporting edits beyond the card’s predicted files, changes or re-pins to assertions or fixtures that preserve the test's intent after review, setup-only test changes, route/author/reviewer changes, and exact reviewed proof runs, within actual delegation | Canonical task row or the governing brief's ruling if it spans tasks |
| Lead, or the authorized cross-project decision owner | Landing order, dependencies or pins between projects, proof venue, cut-line and cross-lane decisions | Governing release or lane decision record (or ordinary project's canonical record) |
| Lead at workspace scope, where two or more releases run | Cross-release ordering, ownership and shared-writer rulings; the coherence of a shared contract, schema or module boundary; a carry that decouples a late item from a freeze; the next release's early-start openings and dependency pins | Governing programme decision record |
| Owner (`@<owner_login>`) | Project scope (add/drop an outcome or completion item or remove an unapproved user-facing capability), spend, machines, access, credentials, permissions and publication | Accepted project inputs or governing brief with the owner's actual decision, attributed to that account |

**The Owner is a person; the Chairman is a role.** The Owner is the human account the hub or workspace config names as `@<owner_login>` (for example `@peteromallet`), and the authority in that row is theirs alone. The **Chairman** is a separate role that holds the cross-organisation machinery and makes no product or UX call inside a workspace: a machinery fault goes to the Chairman, while scope, spend and publication come to the Owner ([machinery and shared bugs](roles/leader.md#machinery-and-shared-bugs), [roles and authority](stand-up.md#roles-and-authority)). Never collapse the two into one addressee.

Use [start a session](workstreams/start-session.md), [coordination](workstreams/coordination.md), [hand over](workstreams/hand-over.md), [owner-unavailable](workstreams/owner-unavailable.md), [iterate](workstreams/iterate.md) and [review](workstreams/review.md) to apply these laws. Ask the owner only for real authority, scope or an unresolved consequential choice. Terms follow the [glossary](glossary.md).
