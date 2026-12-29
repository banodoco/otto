# Evidence — Opus 5.6 planning sense-check (2026-12-27)

[Plan](../plan.md) · [Inputs](../inputs.md) · [Tasks](../tasks.md)

**Date:** 2026-12-27 · **Reviewer:** `opus-taste` / Claude Opus 5.6 · **Target:** `workspace-operating-practices` draft @ `5718022a` · **Verdict:** `HOLD` — a planning challenge: it spends no delivery review round and grants no run authority.

The report below is reproduced **verbatim**. Every finding's disposition is recorded under Planning evidence in [inputs.md](../inputs.md#planning-evidence); the fixes that did not await an owner decision were applied on 2026-12-27.

---

# Verdict: HOLD

I judged `plan.md`, `inputs.md`, `tasks.md` and the `review-stops.toml` entry against engine source and the six workspaces. This was a static read: I ran no commands or tests. Claims marked `[INFERENCE]` are not directly observed.

The direction is right, and the core measurement is real. All 26 nested `2nd-Renaissance-Man` procedures exist and carry all five required headings, and 0/6 workspaces nest roles. The pack holds for two reasons:
- Its central migration claim, "no existing workspace read changes" (`plan.md:66`), is false in four separate ways.
- It ties the best-proven piece (nested discovery) to the riskiest one (role extraction).

**Recommended split**

| Unit | Contents | Why |
| --- | --- | --- |
| **A. Nested procedures** (first) | WOP-4, RS1, WOP-5, WOP-6, plus a pin-bump rehearsal | Real evidence, and it needs nothing from WOP-2 |
| **B. Practices pilot** | WOP-1's authoring rule, WOP-3 | Prose only. Add a non-software witness |
| **C. Packaged procedures** | `gap`, `triage`, then role extraction | After A, because it needs A's ownership rule |
| **Cut** | WOP-7 as a card, and the vision-stub removal | No recorded failure supports either (Principle 8) |

## Blocking findings

**1. The fail-closed classifier would break every workspace, including Otto's own package.**
- WOP-5 must prove "an unrecognized nested document refused" (`tasks.md:20`; `inputs.md:17`).
- None of the 26 nested Markdown documents under `guidance/workstreams/*/` has the five headings, for example `battle-test/*.md` and `green/proof-receipt.md`. Every consumer loads them.
- These would be refused too:
  - `astrid-marketing`'s `script.md`, `mock-up.md` and `refine.md`
  - `astrid-dev`'s `manager-brief.md` and `release/sources.md`
  - `2nd-Renaissance-Man`'s `principles.md`
- Reusing today's flat rule also fails. One matching heading makes a document a workstream (`documents.py:129-140`), and six packaged documents have only `## Completion`, such as `narrow-facts-template.md:48`.
- **Fix:** all five headings means procedure. Explicit `parent`, `extends` or `applies_to` with missing headings is refused. Anything else stays a reference, with an optional advisory. Use the packaged tree and the three marketing guides as WOP-4 witnesses.

**2. Extracted role procedures leak into workspaces that replaced the role.**
- Ownership comes from the path (`documents.py:114`). `otto:roles/manager/whole-project` would therefore attach to the local Manager in `otto/dev` and `astrid-dev`, which both already have `roles/manager/whole-project.md`.
- Two procedures with the same title under one role is a hard error (`documents.py:601`). Packaging `## Separate Codex Cloud sessions` under its current title collides with `astrid-dev`'s `# separate Codex Cloud sessions`, because the first letter is capitalised before comparison.
- With different titles the check passes, and the Manager sees two competing procedures.
- An `[organisation]` software workspace cannot mask the new files either. WOP-2 adds only `triage` to `_SOFTWARE_REPLACEABLE`.
- **Fix:** WOP-4 adds one rule: replacing a role also masks its packaged companions unless the workspace names them. Extract only after that ships. **Touches WOP-D4.**

**3. `otto/dev` cannot reach "one route" within this pack.**
- CI checks `dev/` against both the v0.5.0 pin and source (`dev-workspace.yml:21`).
- Hiding the new packaged copies needs replacement entries in `dev/otto.toml`. Under the pin those IDs do not exist, and an unknown source is refused (`documents.py:547`; that v0.5.0 behaves the same is `[INFERENCE]`).
- The pack also says it moves no pin (`inputs.md:23`).
- **Fix:** limit WOP-2's `otto/dev` proof to "source is green". Name the replacement entries as a handoff that lands with the pin bump.

**4. WOP-1 and WOP-2 strand `otto upgrade` for template-selected workspaces.**
- Upgrade rebuilds the old digest using the **current** entry whenever the version is unchanged (`templates.py:1441`, `cli.py:2153`).
- Removing `agent/triage.md` from `starter_paths` or stubs from `_VISION_PATHS` drops files from that digest. Changing `replaceable` also alters it for non-legacy entries (`templates.py:1447-1450`, `1502`).
- The user then sees "supply the matching --previous-package" even after supplying the right one (`cli.py:2156`).
- `otto-hub` (`hub@1`) is the live case. It also has no `[otto]` pin, which upgrade requires (`cli.py:2185`).
- **Fix:** freeze the version 1 entries **and** their vision paths, and ship version 2. Otherwise leave those lists alone, as findings 5 and 6 recommend. Add an `otto-hub` upgrade rehearsal.

**5. Retiring `agent/triage.md` leaves existing workspaces with two routes and removes a file users need.**
- `otto-hub/agent/start.md:18` links its local copy. Upgrade never edits or removes that copy, so `otto check` stays green with two triage procedures.
- If the packaged version keeps the same body, the check fails instead with "copied inherited guidance" (`documents.py:580`).
- `otto setup` requires a local intake file (`cli.py:2255`), and ten test files name this path. The plan migrates one.
- **Fix:** keep `agent/triage.md` as a short local page: where intake lives, who decides, and a link to `otto:workstreams/triage`. Give existing copies an explicit manual step.

**6. Removing the vision stubs breaks a fresh workspace and touches an owner ruling.**
- The generated `vision.md` links both READMEs (`templates.py:1575`), so removing only the files fails `markdown-links`.
- `test_starter.py:242-246` writes into those folders without creating them.
- `_VISION_DECLARATIONS` and `vision_summary_view` tolerate missing folders. Existing workspaces keep their files.
- The stubs are not empty: they explain how to write a pillar.
- The Templates brief records that the empty base keeps "vision, pillars, goals, gaps" (owner, 5 December), and no WOP decision reopens that.
- **Fix:** cut it. Otherwise add an owner decision and update the link text, tests and finding 4's versioning together.

**7. The Practices shape is never delivered to anyone outside the pilot.**
- The goal promises four pages (`plan.md:10-11`, `82`). WOP-3 writes only `intake.md` and `improve.md`. No card owns `work.md` or `review.md` if WOP-7 is skipped.
- WOP-1 does not mention Practices in the stand-up guide, so `otto new --template software|projects|hub` users never learn of them.
- **Fix:** add one short stand-up paragraph: "Your front door should answer four questions: how things come in, how work runs, how it is judged, how we improve. A section is enough; split out a page when it outgrows one." Drop the four-file promise.

**8. The pilot over-fits software workspaces.**
- Both witnesses are software development workspaces.
- `2nd-Renaissance-Man/agent/start.md` already covers most of this as sections: "Bring something in", "Start or resume a project" and "Change how we work". `astrid-marketing/agent/studio.md` has "Delivery flow" and "Where knowledge belongs". `mycelial-hub` needs none of it.
- Four root files would split working front doors, against Principle 1 (one way in).
- In `otto/dev`, `improve.md` would join a local and a packaged `improve` workstream. The "Where things go" map it is meant to own exists in `astrid-dev` (`improve.md:30`), not in `otto/dev`.
- **Fix:** treat practices as questions, not filenames. Add `2nd-Renaissance-Man` or `astrid-marketing` as a read-only witness. Compare the pilot against simply improving `dev/agent/start.md`.

**9. The WOP-7 gate cannot be decided.**
- It needs at least two drift or discovery failures across both workspaces (`inputs.md:34`).
- One-off routing tests cannot show drift over time. The `astrid-dev` half is "handed off, not executed here" (`tasks.md:17`), and no card collects its result.
- **Fix:** cut WOP-7 to one line: "reopen if two dated failures are recorded". **Closes WOP-D2.**

**10. The custody rules make the pack refuse its own cards.**
- `tasks.md:30` says a card writing `views.py`, `otto/skills/*`, `guidance/roles/*` or `stand-up.md` "is refused". It then lists those areas as written by this pack.
- WOP-D4 recommends going **ahead** of P3-5, while WOP-2 says **behind** it (`inputs.md:36`, `tasks.md:16`).
- The holders are also wrong:
  - Every p1 card is complete, although its plan still says queued.
  - P3-5's scope does not list `guidance/roles/*`. The real collision is P3-4, which relocates guidance into packs.
  - P3-4a holds `templates.py` and requires byte-identical starters. The draft never names it.
  - `guided-organisation-design` is deferred, so waiting on it could be indefinite.
- **Fix:** replace the paragraph with a table of file, current holder and "starts after". **Touches WOP-D1 and WOP-D4.**

**11. The landing order fails the review guard.**
- The guard reads the manifest from the base commit and rejects an undeclared pack (`check_review_limits.py`, `manifest_at` and `spec_for`). The exemption and the pack cannot land in one pull request.
- The draft puts only the later WOP-D3 allowance "ahead of the records pull request" (`inputs.md:47`).
- **Fix:** state three steps: exemption entry, then pack records, then the WOP-D3 allowance before launch.

## Non-blocking findings

**12. WOP-4 does not need WOP-2.** Procedures one level below a role are already recognised (`documents.py:140`), so "the recursion contract is what makes the extraction safe" (`inputs.md:7`) is wrong. The dependency makes the 26-procedure fix wait on role work. Remove it.

**13. Nested steps could flood role pages.** `your-workstreams` lists every shared procedure (`workstreams.py:333`), so the Artist would see all 13 sitting and technical-art steps. Show top-level procedures on role pages, and full depth in search and `show`.

**14. Grandchildren vanish between WOP-5 and WOP-6.** The role list renders only one child level (`workstreams.py:278-291`). Land the two cards together.

**15. "A link gives force" has no reader.** Packaged `review.md:43` treats workspace principles as an optional helper. Add one sentence: open the criteria the project links and cite them in the verdict.

**16. New workstreams need test coverage.** In a source checkout, `otto check` rejects a new packaged workstream with no agent-test case (`checks.py:2164`). Add cases for `gap` and `triage` to WOP-2.

**17. Contract text and tests are missing from scope.** `stand-up.md:87` calls `parent` "shallow". `test_tm5_guidance.py:262` and `test_inherited_guidance.py:377,417,419` pin the one-level refusal. List them, and check `docs/contract.md`.

**18. The task graph has loose ends.** Nothing depends on WOP-1, and WOP-8 does not wait for WOP-7. WOP-8 says six archetypes, lists seven, and omits fresh `projects`, `hub` and `marketing`.

**19. The rehearsal comes too late.** Run a read-only pin-bump check on all six workspaces before WOP-4 freezes. It would have exposed findings 1 and 4.

**20. WOP-2 is under-rated at `N`.** It changes published IDs, template constants and digests. Rate it `X`.

**21. "Taste check: none required" is wrong** (`inputs.md:21`). The pack adds an interview question, front-door pages and longer role lists. Add one uncounted `T` read.

**22. Receipt timing conflicts.** `inputs.md:19` saves it when WOP-RS1 lands, while `plan.md:60` says when this sense-check is saved. Use the latter.

**23. Preference: drop `Rules out:` and `Learned from:`.** The subject template already asks for constraints, tradeoffs and boundaries.

## Migration by workspace

| Workspace | On the pin bump as drafted |
| --- | --- |
| `otto/dev` | Duplicate or colliding role procedures; pinned and source checks conflict (2, 3) |
| `astrid-dev` | Same leak or collision (2). Its links to Otto's Manager and Orchestrator use fixed commits, so extraction does not break them |
| `astrid-marketing` | Three stage guides refused (1) |
| `2nd-Renaissance-Man` | 26 procedures unlock, but `principles.md` is refused (1) |
| `otto-hub` | Upgrade cannot resolve its old template; two triage routes (4, 5) |
| `mycelial-hub` | No local change needed, but the packaged documents still fail (1) |

Staying on an old pin is safe. That is the only part of "zero breakage" that holds.

## Strongest assumption

**Assumption:** nesting and packaging are purely additive on a pin bump.
- **Success case:** `2nd-Renaissance-Man`'s 26 procedures become searchable with no file moved.
- **Failure case:** `astrid-dev` bumps its pin and gets a duplicate-title error, or a second Manager procedure it never chose.

**Alternatives**
- **Leave it alone:** viable for now. Parent pages already link these steps, and the pack counts invisible files, not failed sessions.
- **Smaller change:** unit A with finding 1's rule. This is the best value.
- **Reuse:** the front door plus the existing `triage` and `improve` workstreams may already meet the Practices goal.

**Passes `otto check` but fails a real user:** `otto-hub` with two triage procedures, or an `astrid-dev` Manager shown two whole-project procedures with different titles.

## Non-goals

I agree with all of them, with two adjustments:
- **No belief folder or kind:** say that existing homes, such as `2nd-Renaissance-Man`'s `philosophy/`, remain valid.
- **No external pull requests:** keep this, but name who collects the `astrid-dev` evidence.

The project-template projection non-goal matters only to WOP-7, so it can go when WOP-7 does.

## Owner decisions needed

1. **New:** accept the A/B/C split, or keep one pack.
2. **New:** keep the vision stubs (recommended), or reopen the 5 December ruling.
3. **WOP-D4:** defer all role extraction until the masking rule ships.
4. **WOP-D2:** close by cutting WOP-7.
5. **WOP-D1 and WOP-D3:** decide after the custody table and landing order are corrected.

**To reach ACCEPT:** resolve findings 1–11. The split and cuts remove most of 2–6 and 9 from the first unit. This verdict spends no delivery review round and grants no authority to run.
