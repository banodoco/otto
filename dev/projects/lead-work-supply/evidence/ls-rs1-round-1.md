# LS-RS1 round 1 — Lead work supply

**Verdict: HOLD.** One blocking finding (Finding 1): a `blocks` target that names a **phase** — the form both effective starters document and the form this pack's own `LS-2` evidence rows use — matches no invocation scope, so a hold written that way is silently discarded at every installed command. Finding 2 is non-blocking; one further observation is recorded below without being raised as a finding. Everything else the stop was asked to disposition holds up under independent reading.

## Review identity

| Item | Exact review boundary |
| --- | --- |
| Reviewer | `boards-hosts-LS-RS1-1`; independent of `LS-1`'s and `LS-2`'s authors and of this pack's work |
| Review | `LS-RS1`, round 1 of the maximum 1 |
| Route / actual mode | Route `review`; run read-only and independently, taken **after `LS-2` and before any consumer advances**. No implementation was started, no product or test file was written, and no pull request was opened. |
| Repository | `banodoco/otto` |
| Base | `21bfb7ac761326f6ff71ecea9076b72c53cdfdfc` (`main`) |
| Candidate | `LS-1` merge `0eb0c55a4741ea3c66c7ec3730232081161e01a6` ([#1023](https://github.com/banodoco/otto/pull/1023)) and `LS-2` merge `3999d8f862e299e7c43d55a8984d1a667fe1853b` ([#1027](https://github.com/banodoco/otto/pull/1027)); both are ancestors of the base and neither is re-litigated here |
| Reviewed change | `otto/views.py`, `templates/project/inputs.md`, `dev/projects/templates/project/inputs.md`, `otto/software_lifecycle.py`, `templates/dispatch/project-ready.toml`, `templates/dispatch/project-claim.toml` and the three touched test modules; 372 insertions / 7 deletions in `LS-1` and 847 / 20 in `LS-2` |
| Report branch | `review/lead-work-supply/LS-RS1`, cut from the base above |
| Review budget | 1 of 1 |
| Authority | The review assignment for `LS-RS1`, the pack's [plan](../plan.md) and [tasks](../tasks.md), the owner's [ruling on `banodoco/otto#174`](https://github.com/banodoco/otto/issues/174#issuecomment-8129222749) that allocates the pack, and the declaration in [`scripts/review-stops.toml`](../../../../scripts/review-stops.toml) |

## Scope

The six questions this stop was asked to disposition, and what "independent" meant for each:

1. The neutral row grammar (actor reference / `blocks` / `status`) and whether **Core stays actor-neutral**.
2. The **configurable actor binding** and the refusal of a missing or unknown binding.
3. The **migration** of pre-existing `## Owner decisions` rows (baseline: 47 packs).
4. The **Lead/Owner boundary** and the exact scope of a hold (`blocks` card/phase only).
5. That **no second framework, ledger, state or review authority** was introduced.
6. Whether the **two stops are declared as expected**.

I read the pack's four records (`plan.md`, `tasks.md`, `inputs.md`, `evidence/sense-check-2026-12-27.md`), then the two merge diffs and the merged files at the base, then — because a diff is not a contract — the **consuming** side of every value the patch introduces: the guard built-in that reads the new evidence field, the manifest schema that admits the new guard, the reader registration that supplies the field, the organisation bundle that decides which workspaces ever install the two manifests, the review-stop guard that reads the declaration, and the workspaces' own adapter that already carries a same-named dispatch binding. I did not read the pack's prose as evidence for itself.

## Method and exact commands

All runs were at `/home/ec2-user/wt/bh-ls-rs1` (detached at the base) unless stated; nothing was edited.

- `python3 -B -m otto.cli --root dev skills build` → **exit 0**. It rewrote generated, git-ignored output under `dev/.generated/`; `git status --porcelain` was **empty** before and after, so no tracked file changed.
- `python3 -B -m otto.cli --root dev check` → **exit 0**. (A first attempt that ran `check` *concurrently* with `skills build` reported `ERROR skill-packages-current: generated skill packages are missing`; that was a race with the generator, not a finding — the serial re-run is green.)
- `python3 -B -m unittest tests.test_views tests.test_lifecycle tests.test_sw_r1_1_lifecycle_reader tests.test_templates tests.test_pack_checks tests.test_builtin_templates tests.test_permissions tests.test_ls2_software_authority tests.test_ls1_decision_rows tests.test_sw2_lifecycle` → `Ran 301 tests ... FAILED (errors=1)`. The single error is **not** a test failure: `tests.test_sw2_lifecycle` fails to *import* under the dotted-module form (`ModuleNotFoundError: No module named 'test_dispatch_admission'`, from its pre-existing `from test_dispatch_admission import ...`), so its own suite never ran in that invocation.
- `python3 -B -m unittest discover -s tests -p test_sw2_lifecycle.py` → `Ran 20 tests ... OK` (the form the repository documents, e.g. [`docs/dated-calendar.md`](../../../../docs/dated-calendar.md)).
- `python3 -B -m unittest discover -s tests -p 'test_ls*.py'` → `Ran 27 tests ... OK`.
- `python3 -B -m unittest tests.test_software_org_template tests.test_sw10_rehearsal` → `Ran 17 tests ... OK` — these are the two **unmodified** suites that consume `project-ready`/`project-claim`, so the added guard is exercised against its existing consumers.
- `python3 scripts/check_review_limits.py --base 3999d8f862e299e7c43d55a8984d1a667fe1853b` → **exit 0**, and `--base 21bfb7ac761326f6ff71ecea9076b72c53cdfdfc` → **exit 0**, both printing `lead-work-supply LS-RS1 0/1 LS-R 0/1`. `git merge-base --is-ancestor 0eb0c55a… HEAD` and `… 3999d8f8… HEAD` both succeed: the candidate merges are in the base.
- Provenance: `git log -1 -S 'lead-work-supply' -- scripts/review-stops.toml` → `4b6f1628 review(dev): declare lead-work-supply review stops` (POM, 27 Dec 2026), an ancestor of the base and a **separate** commit from the pack's records commit `5908eb93`. The pack writes no manifest.
- Migration probe (read-only, `/tmp`): every `dev/projects/**/inputs.md` carrying `## Owner decisions` (50 files; 70 top-level `- [ ]` rows) read through **both** readers — `otto.views._open_decisions` and `otto.software_lifecycle.owner_decision_findings` — with **zero** exceptions and **zero** rows `typed`: every pre-existing row still reads exactly as before.
- Boundary/authority probes (read-only, `/tmp`, built on the `LS-2` witness shape): a witness pack with a single unchecked owner row was driven through `project-ready`/`task-new`/`task-close`, and `decision-authority` read from the evidence record. Results are quoted in Finding 1.
- I did **not** run the whole test suite, and I ran no build, lint or formatter beyond the two `otto` commands above; the main agent owns whole-suite verification.

## Judgement on the six questions

**1. The row grammar, and Core's neutrality — sound.** `otto/views.py` parses one leading directive with `_DECISION_BINDINGS = ("actor", "blocks", "status")` (`otto/views.py:912`), resolves the actor through the packaged role vocabulary rather than a literal (`permissions._known_actor`, `otto/views.py:964`), and renders it in **both** generated decision views (`_render_now` and `render_now_lifecycle` both call the new `_decision_line`, `otto/views.py:1040`, `:1428`). `grep -c 'owner or lead' otto/views.py` → 0 and `grep -n '\blead\b' otto/views.py` → nothing; the patch adds no role literal, and the file's pre-existing `owner`-shaped identifiers (`_owner_body`, `entry.owner_role`) drive path ownership and obligations, not the decision grammar. A typed row is proved to render on the adapter-backed `projects`/`marketing`/`hub`-shaped non-software fixture, so the neutral semantics are not software-only. `status` is parsed and rendered but never consulted by either reader: the Markdown checkbox remains the open/closed signal, which matches `LS-1`'s stated observable ("declares … and renders"); recorded as an observation, not a finding.

**2. The configurable actor binding, and its refusal — sound.** A row whose directive omits `actor` raises a located `ValueError`; an actor outside `otto.permissions.ROLES` is refused through that module's own error; an empty actor is refused. Both the view path and the lifecycle path name the **file and the line**: my probe on a pack whose malformed row is on physical line 9 produced `ValueError line 9: decision row declares a typed binding but no 'actor'; write '[actor: <role>, blocks: <target>, status: <status>]' or leave the row untyped`, and the generated-view path prefixes it with the document (`projects/<name>/inputs.md: line 9 …`). Through a transition the reader exception becomes a located `state-error` refusal rather than a traceback. The actor vocabulary is the packaged one (no second list), and the key match is case-insensitive while the role value is exact, so a misspelt role fails closed rather than becoming the owner's row.

**3. The migration — sound, and stronger than the pack claims.** The baseline is 47 packs; the tree now carries **50** `inputs.md` files with the section and 70 top-level unchecked rows, and all 70 read untyped with no exception through both readers (see the probe above). `otto check` (which renders the generated views over the whole `dev/` workspace) is exit 0, and no `- [ ] [` row exists anywhere in `dev/projects`, so no pre-existing row can be mistaken for a directive. The migration is fail-closed in the right direction: an untyped row keeps reading as the owner's, so an old row can only over-refuse, never silently pass.

**4. The Lead/Owner boundary and the scope of a hold — one blocking defect.** The boundary itself is implemented as `LS-2` describes: a row bound to the lead is acted on **only** under an explicit, bounded, live grant read from the trusted effective ledger (`bounded_delegation`/`_explicit_grant`, `otto/software_lifecycle.py:262`–`306`), and every other declared role keeps its own decision, so an owner row still refuses (`_decision_row`, `:352`–`377`). Trusted effective authority is genuinely consumed, not duplicated: `otto/permissions.load_workspace_permissions` resolves the packaged defaults while the declaration is unenrolled, so a ledger-shaped `.otto/permissions.toml` a workspace merely carries is inert (the witness proves exactly that). The manifest-side consumer is real and correctly scoped: both manifests declare `decision-authority` as a `field-in` guard over `["", "lead"]` (`templates/dispatch/project-ready.toml:97`–`100`, `templates/dispatch/project-claim.toml:100`–`103`), `field-in` reads it from the evidence record (`otto/builtins.py:329`), and the reader always sets it (`otto/software_lifecycle.py:455`, defaulted at `:489`), so the guard cannot fire spuriously on a pack without the section. **The defect is in the target half of the grammar**: see Finding 1.

**5. No second framework, ledger, state or review authority — sound.** The two merges write exactly the six files the pack declares, plus three test modules; `scripts/review-stops.toml`, `otto/permissions.py`, `otto/dispatch_views.py`, `otto/runtime/launch.py` and `otto/runtime/brief.py` are untouched. `otto/permissions` is consumed through its public surface (`load_workspace_permissions`, `PermissionLedger.resolve`, `rule_content_hash`, `PermissionRule.live/actor_matches/action_matches`) — `_explicit_grant` re-derives no rule order and keeps no ledger of its own. No record type, state or finding kind is added beyond two finding codes on the existing `Gate`/`Decision` carriers. The new field and guard are **software-template scoped**, not Core: `templates/dispatch/*` is installed as transitions only by the `software` organisation bundle (`otto/templates.py:1334`–`1356`), and `tests/test_software_org_template.py` (unmodified, passing) pins that the `projects`/Foundation entry ships neither manifest. The same-named `otto-dev.decision-authority` in [`dev/transitions/dispatch/manifest.toml`](../../../transitions/dispatch/manifest.toml) is a **dispatch binding port** that predates this pack (it arrived with `#608`); it is a different namespace from the new evidence field and neither reads the other.

**6. The two stops are declared as expected — sound.** `scripts/review-stops.toml` declares `"lead-work-supply" = { stops = ["LS-RS1", "LS-R"], routes = ["review", "review"], counters = false }`, matching `tasks.md`'s two `review` rows with no counter, and `scripts/check_review_limits.py` exits 0 at both the base and the `LS-2` merge, reporting `LS-RS1 0/1 LS-R 0/1` (both unconsumed). The declaration landed as its own owner-approved commit (`4b6f1628`) ahead of the pack's records commit (`5908eb93`), so the pack did not widen its own coverage — the sequencing the guard is built to require.

## Finding 1 — a `blocks` target that names a phase holds nothing, at every command

**Classification: blocking.** **Priority: P2.** **Blocks: yes — disposition before `LS-3` starts.**

**Evidence.** `invocation_scope` can produce exactly two identities: `project:<name>` and, for the four card commands, `task:<name>/<task>` (`otto/software_lifecycle.py:309`–`319`). `_names` matches a target only against those forms — the scope itself, `project:<name>`, `task:<name>/<task>`, or a bare `<task>` (`:326`–`340`) — and `_decision_row` returns `(None, "")` for a row whose `blocks` does not match (`:356`–`357`), which drops both the finding and the deciding role, so the `decision-authority` guard sees `""` and passes. A target in the `phase:` namespace therefore matches nothing, and nothing in the reader, the manifests or the dispatch layer ever supplies a phase identity.

Measured on a witness pack (single unchecked owner row, `LS-2`'s own witness shape, read-only):

| Row `blocks` | `project-ready` | `task-new A-2` | `task-close A-2` | `decision-authority` |
| --- | --- | --- | --- | --- |
| `phase:credentials` | no-op, no findings | no-op, no findings | no-op, no findings | `''` |
| `project:alpha` | **refused** (`pending-scope`, `field-in-denied`) | refused | refused | `'owner'` |
| `task:alpha/A-2` | no-op (by design) | **refused** | **refused** | `'owner'` |

`pending-scope` above is the reader's own finding at every command; driving `project-ready` through `invoke` additionally reports the manifest's `field-in-denied` guard (`templates/dispatch/project-ready.toml:97`).

**Trigger and impact.** An author records an owner-only hold — credentials and security, permissions, spend, irreversible deletion, publication: exactly the classes `LS-2` promises stay with the owner — and names its phase: `- [ ] [actor: owner, blocks: phase:credentials, status: open] Rotate the deployment credential`. That is not a contrived input: both effective starters tell authors the target may be "the card, **phase** or scope it holds" (`templates/project/inputs.md:29`–`31`, `dev/projects/templates/project/inputs.md:27`–`29`), and this pack's own `LS-2` proof writes exactly that row: `tests/test_ls2_software_authority.py:58` declares `CREDENTIAL_ROW = "[actor: owner, blocks: phase:credentials, status: open] Rotate the deployment credential"`. The very same credential hold written in the card form (`tests/test_sw2_lifecycle.py:992`, `blocks: task:alpha/A-2`) **is** enforced — two identical decisions differing only in the target form, one of which is inert. The hold is then **silently discarded**: no finding, no gate, no message, at every installed command — while the same decision written `blocks: project:alpha` refuses. `_names`'s own docstring states the intended model ("a phase this identity is not in — holds nothing"), which presumes an identity *can* be in a phase; no such identity exists. So the pack's central guarantee — "an unresolved later-phase credential decision cannot prevent authorized earlier work" — is delivered only in its permissive half, because nothing gates the later phase either. The general form of the defect is wider than `phase:`: any unrecognised target (`lane:x`, a misspelt `project:alhpa`, a bare word) is silently inert.

**Outcome expected.** Either (a) refuse an unrecognised `blocks` target form at read time, named at its file and line, the same way a missing or unknown actor binding is refused — so a hold can never be written in a form that enforces nothing; or (b) give `invocation_scope` a phase identity and make `_names` match it, so the later-phase hold the pack advertises is actually enforced. Either way the grammar in both effective starters must agree with the reader.

**Route:** the parse/refusal half belongs to `LS-1` (`otto/views.py`, both effective starters); the scope-matching half belongs to `LS-2` (`otto/software_lifecycle.py`). **Scope:** those three files and their focused proofs only — no new record type, no new state, no manifest change. **Depends on:** `LS-1`, `LS-2`. **Focused proof:** a pack whose only unchecked row is an owner hold on a phase is refused (or the row is refused as an unknown target, at its line); a lead hold on the same phase is acted on only under a delegated ledger; and the non-software witness shows the same result. **First dependent consumer:** `LS-3`, whose supply read joins the ordered references to holds.

## Finding 2 — a comma-separated `blocks` value silently drops the whole binding

**Classification: non-blocking.** **Priority: P3.** **Blocks: no.**

**Evidence.** `_read_decision_row` splits the directive on `,` and treats any part whose key is not one of `actor`/`blocks`/`status` as "a Markdown link or plain prose", returning the row **untyped** (`otto/views.py:942`–`946`). `_targets` separately splits a `blocks` value on `,` **or** `;` (`otto/software_lifecycle.py:322`–`323`), so the reader is written to accept several targets — but no typed row produced from Markdown can ever carry a comma inside `blocks`. Measured: `[actor: owner, blocks: task:alpha/A-2, task:alpha/A-3, status: open] Approve` → `DecisionRow(text='…', actor=None, blocks=None, status=None)`, i.e. the row becomes the **owner's blanket hold** and refuses the whole project; the same row written with `;` between the targets parses as declared (`blocks='task:alpha/A-2; task:alpha/A-3'`).

**Trigger and impact.** The starter writes the target as `blocks: <card, phase or scope>` (`templates/project/inputs.md:31`), which reads as a comma-separated list; an author who writes two cards gets a silently widened hold instead of a scoped one. The failure is fail-closed (it over-refuses rather than under-refuses), which is why this is non-blocking, but the declared binding is discarded without a word and the `,` branch of `_targets` is unreachable for authored rows.

**Outcome expected.** Accept repeated targets in the directive (or document `;` as the only separator in both starters), and refuse a directive that mixes a binding key with a non-binding part rather than silently degrading it.

**Route:** `LS-1` (the directive parser and both effective starters); the `_targets` splitter is `LS-2`'s. **Focused proof:** a two-card hold refuses only those two cards, and a malformed mixed directive is refused at its line.

## Observations recorded without being raised as findings

- **`status` is declaration-and-render only.** Neither reader reads `DecisionRow.status`; the Markdown checkbox is the only open/closed signal, so `- [ ] [actor: owner, blocks: project:alpha, status: closed]` still refuses. This matches `LS-1`'s stated observable ("declares its actor, its `blocks` target and its `status` and renders"), so it is recorded rather than raised.
- **The delegation is all-or-nothing.** `bounded_delegation` requires an explicit bounded grant for **each** of `lane.dispatch`, `lane.sequence` and `repo.pr.review` before any lead row is acted on (`otto/software_lifecycle.py:262`–`285`), so a partial delegation refuses rather than delegating part of the programme. Conservative and fail-closed; the gate message states the requirement.
- **A `ceiling`-only bound is accepted as a bound but never compared.** No caller passes `amount` on this path, so a ceiling-bounded grant is "bounded" for the purposes of `_explicit_grant` (`:300`–`301`) with its ceiling unread. That is inherited `otto.permissions` semantics (a ceiling applies only when a caller supplies an amount, and these three actions are not numeric), so it is not raised against this patch.

## Remaining work and limits

`HOLD` dispositions only the blocking finding above; it authorizes no implementation start and implies no write path. Findings must be dispositioned by the pack's manager/router before `LS-3` starts; `LS-RS1` is **1 of 1** and is not re-run, so the close-out is a remediation amendment plus this stop's recorded `ACCEPT`/`HOLD`, not a second round.

Limits of this review: the proofs are read-only probes over local fixtures and the `dev/` workspace, not a production fleet; I ran the focused suites named in `tasks.md`, the two unmodified manifest consumers and the review-limit guard, not the whole suite; and I did not verify any consumer outside this repository. No file other than this report was written, and no pull request was opened.
