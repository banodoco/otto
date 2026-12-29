# Evidence — Astra practical sense-check (2026-12-28)

[Plan](../plan.md) · [Inputs](../inputs.md) · [Tasks](../tasks.md)

**Date:** 2026-12-28 · **Reviewer:** `astra` / GPT-6.3-Astra high · **Target:** `workspace-operating-practices` v2 draft @ `5718022a` · **Verdict:** `HOLD` — a read-only planning sense-check: it spends no delivery review round and grants no run, merge, publication, pin-change or external-repository authority.

The report below is reproduced **verbatim**. Every finding's disposition is recorded under Planning evidence in [inputs.md](../inputs.md#planning-evidence); the v2 findings that did not await an owner decision were applied on 2026-12-28.

---

**Verdict: HOLD.** Peter’s direction is practical, but the revised pack still assumes that moving a file changes only its location. In Otto today, location also determines document identity, ownership, activation, generated-skill provenance and several validation paths. Astrid has additional independent consumers of those paths.

This is a **read-only planning sense-check** against the supplied draft, Otto source and six local workspaces. It spends no delivery review round and grants no run, merge, publication, pin-change or external-repository authority. No files were edited and no tests or builds were run. Failure predictions below are architectural inferences from the cited source.

## Findings

### 1. **Blocking — The physical-folder contract does not distinguish inherited from local procedures.**

**Evidence:** WOP `inputs.md:27`, `tasks.md:15,18`; `interoperable-packs/plan.md:75`; `otto/skills/documents.py:480–498,518–530`; `otto/views.py:824–834`.

The pack contract says inherited procedures remain linked; only starter files are copied. A fresh workspace’s `intake/README.md` therefore cannot discover inherited triage by walking its own directory.

**Smallest fix:** Freeze a **composed folder projection** in WOP-1. The workspace holds real folders, authored policy and local procedures. Selected packs hold real corresponding folders containing inherited procedures. The generated list is a projection of the existing composed guidance inventory, not another loader or a filesystem union.

| Situation | What `intake/README.md` should list |
|---|---|
| Inherited triage | One entry targeting `otto:workstreams/triage`, with its installed-reader command |
| Local additional procedure | One entry linking its relative Markdown path |
| Local replacement of triage | One local entry, identifying the masked original |
| Unselected pack or masked companion | No entry |
| Conflicting public contributions | Refusal, not last-writer-wins |

Prove all five cases, including removal and re-selection. Do not copy inherited procedures merely to populate directories.

### 2. **Blocking — `pack:software` has two conflicting meanings.**

**Evidence:** WOP `tasks.md:18,32–41`; `interoperable-packs/contract.md:386–397`; `interoperable-packs/plan.md:75`; P3 `tasks.md:16–18,27`.

The frozen interoperability contract explicitly assigns **software starter values to `delivery`**. P3 assigns common roles and guidance to `guidance`. WOP instead reserves `otto/packs/software/**` and extracts procedures from common role documents.

**Smallest fix:** Treat `software` as the named development-template selection over the relevant first-party packs. Put software starter values in the P3-agreed home and procedures in their owning pack. If Peter specifically requires a separately addressable physical `pack:software`, record that as an amendment to the interoperability/P3 contract before implementation. Do not create a second loader or duplicate public contributions.

Require the actual post-P3-4a layout and P3-5 role vocabulary contract before freezing WOP-2’s implementation interfaces.

### 3. **Blocking — Stable IDs and skill names are not preserved by `parent:`.**

**Evidence:** `otto/skills/documents.py:105–126,490–498,538–547`; `otto/inventory.py:224–236,279–283,337–350`; `otto/skills/builder.py:367–385,401–407,466–478,541–553`; WOP `plan.md:71`.

Today:

- Canonical ID is origin plus relative path.
- Pack origin is `pack:<id>`; pack skill prefix is `<id>-`.
- Ownership is inferred from `roles/...`.
- Replacements require an `otto` original and matching owner and kind.
- Existing inherited skill markers require `otto:guidance/...`; builds refuse an unexplained origin change.

[INFERENCE] Moving `guidance/workstreams/plan.md` to `otto/packs/software/work/plan.md` under the current reader yields neither `otto:workstreams/plan` nor `otto-plan`. Setting `parent:` does nothing to correct that.

**Smallest fix:** Separate logical public identity from physical source location using the existing contribution ID/source distinction. Preserve established first-party `otto:` identities and `otto-` names through the P3 compatibility contract, not arbitrary pack-provided impersonation. Keep physical source and digest in provenance. Define local IDs unambiguously across roots and migrate local replacement targets atomically.

Require an existing-output rebuild, not just a clean build, and prove that foreign ownership remains refused. Include `otto/skills/__init__.py:43–75`, overlay resolution (`otto/config.py:1416–1463`) and portable link rewriting (`otto/skills/builder.py:193–225`) in custody.

### 4. **Blocking — The five-heading classifier is applied too late to make mixed-content roots safe.**

**Evidence:** `otto/skills/documents.py:160–203,222–246,279–296,490–498`; Astrid `otto.toml:58–66,92–102`; `vision/intro.md:1–9`, `vision/templates/subject.md:1–7`.

The reader already walks recursively. The problem is that it parses **every Markdown file** under the source tree as an agent document, requiring supported metadata and a valid description before classification. Even pack discovery parses the tree before filtering contributions.

[INFERENCE] Pointing that reader at Astrid’s `vision/` will reject ordinary vision records, generated indexes and templates, regardless of the new heading rule.

**Smallest fix:** Separate discovery eligibility from agent-document validation.

- Preserve strict validation of existing agent documents and declared procedures.
- In mixed foundations, discover eligible procedure sources without treating every README, record, template or reference as an agent document.
- Resolve declared pack contributions before parsing unrelated starter Markdown.
- Keep non-Markdown companions as contained resources: no procedure classification, skill generation or execution.
- Preserve existing malformed-procedure refusals, including incomplete `extends:` declarations, and root containment/symlink/output-overlap protections.

Prove this on actual Astrid vision records, not just synthetic five-heading fixtures.

### 5. **Blocking — Masking needs a precise, role-aware resolution order.**

**Evidence:** `otto/skills/documents.py:538–570,582–659`; `otto/workstreams.py:103–125,254–296`; Astrid `otto.toml:10–23`, `agent/roles/manager.md:65–75,133`; P3 `tasks.md:18`.

Astrid replaces four roles and nine shared procedures. Its Manager has eight distinct local procedures, while the shared packaged `review` remains useful. A role replacement must mask inherited **owned companions**, not every document with a matching stem or audience.

**Smallest fix:** Resolve declared role identities, replacements and companion masks before validating active ownership, duplicate titles and graph edges. Validate explicit opt-back-in against a named contribution. Keep qualified inspection of inactive originals separate from effective navigation.

Prove that Astrid retains exactly its eight Manager procedures, excludes the extracted packaged `whole-project`, retains shared `otto:workstreams/review`, and that a second vocabulary works without hard-coded role names. `owner:` must confer no permission.

Also specify default parent inference for existing nested documents: `2nd-Renaissance-Man/agent/shared/workstreams/hold-a-sitting/ask.md:1–10` has no `parent:`. Without inference, recursive discovery alone does not produce the promised hierarchy.

### 6. **Blocking — Freezing v1 constants does not freeze v1 digests, and upgrade does not install a new starter tree.**

**Evidence:** `otto/templates.py:1341–1352,1366–1377,1435–1502`; `otto/cli.py:2124–2156,2195–2239`; `otto-hub/otto.toml:83–95`; WOP `tasks.md:17–18`.

The bundle hashes resource **paths and bytes**, including `guidance/**/*.md`, not merely the dataclass constants. WOP-2 already edits `stand-up.md` and `review.md`; WOP-3 moves guidance and edits roles. Those changes affect historical resolution even with unchanged `_SOFTWARE_V1` and `_HUB_V1`.

Furthermore, current upgrade writes the declaration and an absent allocation example, not a new foundation tree. `projects@1` explicitly requires previous-package evidence for omitted guidance.

**Smallest fix:** Require a real historical-resource strategy before the first guidance edit: immutable versioned resource snapshots or equivalent verified prior inventories and bytes. Exercise the actual hub digest `c31f5fa7…`, not a freshly recomputed v1 fixture.

Separate:

1. Safe pin/template upgrade with locally authored files preserved.
2. Explicit reviewed adoption of the v2 starter layout.
3. Migration of unchanged versus modified `agent/triage.md`.

Keep `hub` and `projects` opt-in unless Peter explicitly expands the rollout. WOP `inputs.md` finding 7 currently contradicts that boundary.

### 7. **Blocking — The coverage gate can pass after losing the entire packaged procedure inventory.**

**Evidence:** `otto/checks.py:2113–2187`; `dev/agent-tests/coverage-floor.json:2–23`; `otto/agent_tests.py:155–172,505–530`; `dev/agent-tests/cases/checkin-bias-to-action.md:5–7`; `templates/standard/template.toml:3`, `templates/loop/template.toml:3`.

`workstream_coverage` enumerates only `guidance/workstreams/*.md`. Its caller returns no findings if that directory disappears. It also uses filenames and stem matches, which cannot reliably distinguish a shared review from a Manager’s review.

**Smallest fix:** Move coverage onto the canonical shipped contribution inventory, preserve the existing tested floor by identity, and require a negative test that relocation cannot silently empty it. Distinguish package-wide coverage from active workspace skill coverage. Update agent-test `covers`, manifests, reverse navigation and retained human links together.

A packaged procedure masked in `dev/` needs an unmasked software fixture for behavioral proof; a local replacement passing its own case is not proof of the packaged procedure.

### 8. **Blocking — WOP-4 needs an actual two-commit dependency, not optional pin coordination.**

**Evidence:** `.github/workflows/dev-workspace.yml:21–46`; `dev/otto.toml:6–34`; `otto/config.py:1774–1789,1840–1872`; WOP `inputs.md:79`, `plan.md:75,90–91`.

CI installs both source and a verified canonical tag or reachable main SHA. The current declaration does not admit `guidance_roots`. The existing dev workspace has replacements but no organisation selection.

**Smallest fix:** Require the compatible engine and pack commit to land on canonical main first. Then update the dev pin, roots, replacement targets, procedures and dependent artifacts in the adoption change. A source-only WOP-4 is not a valid alternative.

Explicitly test legacy replacement-only inheritance: introducing roots must not accidentally activate or deactivate the whole software operating model.

For vision, **retain `dev/vision.md` as the canonical direction record** and add `dev/vision/README.md` as the operating index linking it. `tests/test_readme.py:16,21–38`, `README.md:12–15` and `otto/runtime/launch.py:1667–1668` depend on the root file. Moving it wholesale expands scope beyond `dev/**`.

### 9. **Blocking — Astrid’s view adapter will reject or overwrite the proposed folder views.**

**Evidence:** Astrid `scripts/views.py:186–226,229–277,311–335,352–355`; `scripts/otto_dev.py:347–385`; `scripts/export_public_vision.py:281–296`; `vision/README.md:1`; `otto.toml:193–211`.

There are three independent conflicts:

1. Astrid’s block scanner treats `block:procedures` as a copied rule, requires a `block-source`, and forbids copies in the new roots.
2. Its legacy local role-index registrations must match Otto’s **sources, marker, region and rendered bytes** exactly.
3. `vision/README.md` is already a generated whole-file target. Adding another independent region writer is unsafe.

**Smallest fix:** Use one shared Otto procedure-list renderer and registration path. Reserve the exact `procedures` marker pair from Astrid’s copy scanner without disabling genuine shared-block checks. Let Astrid’s existing vision generator embed the same rendered list, or convert that whole-file view into non-overlapping regions.

Use actual `<!-- block:procedures:start -->` / `<!-- block:procedures:end -->` pairs, not a literal singleton marker (`otto/views.py:45–54`).

Require sync twice, byte stability, and a deep source-only change with an untouched README. Astrid currently checks touched generated regions rather than source dependencies (`scripts/checks.py:723–736`; Otto `views.py:80–133`).

### 10. **Blocking — Astrid’s migration surface is much larger than the agent directory.**

**Evidence:** Astrid:

- `scripts/agent_documents.py:26–38` reconstructs replacement targets under a single agent root.
- `scripts/rule_homes.py:24–50,58–71` enforces the old layout and restricts policy checks to old roots.
- `scripts/otto_dev.py:6581–6585,6593–6668` constructs transition rule references relative to `agent/`.
- `scripts/agent_tests.py:192–194,419–427` teaches actors the old layout and reconstructs skill coverage paths.
- `scripts/ember_runner.py:320` emits an old worker path.
- `.github/workflows/docs.yml:39–76,435–453` builds and checks skills, runs PR-boundary checks, and refuses sync outputs not present in static `VIEWS`.
- `otto.toml:178–191,223–224` checks Markdown broadly but limits anchor validation to the old target pattern.

A read-only path inventory also found old procedure references in **318 plan files, 58 release files and 13 template files**, outside the frozen ledger/handoff exclusions. These are candidate references to classify, not 389 presumed broken links.

**Smallest fix:** Add an explicit WOP-5 consumer migration inventory covering adapters, transition guards, skill ownership, tests, CI allowlists, live documentation, historical evidence and external mutable URLs. Preserve frozen evidence and immutable revision links; migrate live references under their actual owners.

There are external users already: Otto `packs/astrid-friction-scout/workstreams/scout-friction.md:65` and `supervise-battle-test.md:62` point to Astrid’s mutable `main` procedure paths. Coordinate those changes separately. An Astrid-only PR cannot establish external compatibility by itself.

### 11. **Blocking — The closing gate is ordered after prerequisites that require landing.**

**Evidence:** WOP `plan.md:64–75,90–91`, `tasks.md:18–22`; `software-development-template/tasks.md:11,32,44–46`; `interoperable-packs/plan.md:22`.

WOP-4 needs a reachable Otto commit; WOP-5 explicitly pins a landed commit. Yet WOP-R is described as reviewing the integrated candidate **before landing**, and the limits say the pack moves no consumer pin.

**Smallest fix:** Distinguish approved prerequisite integration from final project acceptance. Require evidence before the engine/pack lands, then authorized dev and external adoption PRs, then a closing review of the exact resulting revisions and remaining promotion decisions.

WOP must not claim SW-9’s Astrid workflow adoption, SW-11’s next owner workspace or T1-SW publication. Those remain separate deliverables and authority boundaries.

### 12. **Non-blocking — The migration counts and UX claims need correction.**

**Evidence:** Astrid `agent/start.md:12–38,42–59`; `agent/shared/workstreams/improve.md:36–60`; WOP `tasks.md:19–21`.

The supplied Astrid tree contains **29 shared procedures and 23 role-owned procedures = 52**, plus two supporting Markdown references and five shell companions. Otto dev contains **38 shared and 32 role-owned = 70**. Astrid’s “Where things go” table has 21 data rows, not 18.

Six routes are a useful design constraint, not evidence of fewer hops. Several existing routes already go directly to a procedure. Measure wrong turns, first correct action, documents opened and assigned-role regressions against a fixed scenario set; do not require fewer hops on every already-direct route.

## Practical Astrid placement

The following is my recommended one-home mapping of all 52 procedures, using the actual filenames. This is a design recommendation, not an observed migration.

| Home | Shared procedures |
|---|---|
| `vision/` | `gap` |
| `intake/` | `triage`, `follow-up`, `release-contribution` |
| `work/` | `bugfix`, `iterate`, `plan`, `scope-release`, `move-to-release`, `release`, `land` |
| `review/` | `green`, `gpu-validate`, `measurement`, `merge`, `release-qualification`, `sense-check` |
| `improve/` | `improve`, `create-or-update-workstream` |
| `agent/workstreams/` | `check-in`, `close-task`, `flags`, `hand-over`, `start-session`, `switch-to-deployer`, `chatgpt-browser-relay`, `codex-app`, `codex-in-claude-cloud`, `run-in-claude-code-cloud` |

Role-owned procedures should live in identifiable role subdirectories beneath the relevant foundation, with explicit `owner:`:

| Owner | Recommended placement |
|---|---|
| `leader` | **Work:** `add-a-plan-to-a-running-lane`, `lane-orchestrators`, `take-over-as-lead`. **Review:** `adherence`. **Improve:** `retrospective`, `zoom-out`. |
| `manager` | **Work:** `whole-project`, `speed`, `sweep`, `live-loop`, `chatgpt-chats`, `ai-studio-packet`. **Review:** `review`, `astra-reflection`. |
| `orchestrator` | **Work:** `advise`, `codex-cloud-sessions`, `lane-orchestrator`, `orchestrate-deployer-lane`, `start-project`, `supervise-check-in`. |
| `deployer` | **Work:** `chatgpt`, `ember`. |
| `worker` | **Work:** `chatgpt-task`. |

The awkward cases are meaningful:

- **`triage.md`** is a multi-issue sweep in Astrid, not generic issue disposition (`agent/shared/workstreams/triage.md:10,28`). Make the distinction explicit rather than presenting two interchangeable triage routes.
- **`release-contribution.md`** begins as intake but ends in delivery. Give it one home and cross-link from work.
- **`land.md` versus `merge.md`** is own work versus somebody else’s review, not two synonyms.
- **`measurement.md` versus Manager `speed.md`** separates independent evidence from running the improvement loop.
- **`codex-in-claude-cloud.md`** is host infrastructure, not an intake, work or review stage. Keep it with its five executable companions and `manager-brief.md`. The latter contains a generated `who-decides` block (`manager-brief.md:54–66`).
- **`release/sources.md`** remains a supporting reference beside `release.md`, not a procedure.
- **Manager `review.md`** and packaged `otto:workstreams/review` are different operations. Preserve both identities.

Keep `agent/shared/run-contract.md`, glossary, domains and pipeline as references. Update `agent/README.md:13–17` and `create-or-update-workstream.md:25–30` so future authors do not recreate the retired folder structure.

## Recommended pack adjustment

The smallest practical delivery architecture is:

1. **WOP-1:** Freeze a physical-source/logical-identity contract, composed folder projection, mixed-content eligibility rules, masking order and exact migration inventories. Resolve the software/delivery pack ownership decision.
2. **WOP-2:** Extend the existing reader, renderer, skill ownership, checks and coverage inventory together. Preserve legacy behavior where roots are undeclared. Prove the existing nested personal procedures and marketing references without changing either workspace.
3. **WOP-3:** Ship the new layout through the software template’s agreed pack selection, after P3 parity. Verify an installed wheel, fresh creation with and without structured vision, retained v1 resources, reviewed upgrade and existing skill outputs.
4. **WOP-4:** Adopt in Otto dev against an already reachable compatible pin. Keep `vision.md` canonical; add the physical `vision/` operating index.
5. **WOP-5:** Under Astrid’s own authority, migrate its adapters and all live consumers alongside the procedure moves. Reuse its existing public-vision generator. Exercise its real PR and main-sync paths.
6. **WOP-6/R:** Compare exact before/after inventories, routing observations, generated bytes, authority boundaries and rollback evidence across all six witnesses.

**Bottom line:** Keep the physical folders. Keep `strategy.md` a file. Keep ownership independent of location. Ship the shape through the software selection, but generate each folder’s list from **active, composed guidance**, never from the workspace directory alone. That delivers Peter’s intended experience without forcing copied upstream procedures or inventing a fourth architectural layer.