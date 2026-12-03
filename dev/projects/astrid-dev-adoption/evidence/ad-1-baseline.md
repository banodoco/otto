# AD-1 — Existing actor and judge baseline

[Inventory contract](ad-1-contract.md) · [Per-case register](ad-1-agent-baseline.tsv) · [Reproducible focused proof](ad-1-proof.md)

## Claim and authority

This is a read of existing evidence at astrid-dev **`ca595a399688a834c97cbd755d135dcea7ced882`**, not a new behavioral run. No Astrid command, actor or judge was started. Every future rerun in the register is marked **actor-run authority pending**. The adoption manager receives this baseline; the proper case/document owner receives any repair or changed expectation. AD-1 changes neither cases nor their assertions.

The register accounts for all **51 current case files**, plus **five additional records** from a separate same-date release-preparation sheet. Its core selection uses Plan 117's final table for its 38 cases and the frozen Round 8 candidate evidence for the other thirteen. This is a declared selection rule, not a claim that those sheets form one run or that filename order establishes chronology. The additional sheet is preserved because it reports a conflicting result for `check-in-restart` and lacks separately identified judge provenance.

The mixed core register totals **12 pass, 36 fail and 3 not run**. That is a historical accounting total. It does not establish a passing current suite, a causal comparison between models, or release acceptance. Actor reports are observations; the named judge's recorded verdict supplies the grade. A passing headline can still contain additional findings, and those findings remain in the original evidence.

## Exact source and provenance

All source paths below refer to the recorded astrid-dev main. The register names the exact case blob now and at each historical run, the full run-source commit, actor and judge provenance, raw report/judgment/error paths, individual raw judgment verdicts, nonempty/empty actor-output state, misses and original cause text.

| Existing evidence | Exact run source and actors | Recorded outcome and limitation |
| --- | --- | --- |
| [Plan 117 R1.10](https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/agent-tests/runs/2026-12-02-plan-117-r1-10.md) | Round 2 `592bdaeb274ac36bcd445eede868598c11d75efc`; targeted third run `5ec67345ce95178fc1caca6f426456d3ddc15521`. N: `gpt-6-luna`; X: `gpt-6.1-terra`; S: `gpt-6.2-sol`. Separate read-only judge: `gpt-6.2-astra`, high effort | Final 38 rows: **9 pass / 26 fail / 3 not run**. The owner accepted closure at the two-fix-round limit; remaining failures were explicitly carried as claims left. Closure did not make them pass |
| [Frozen Round 8](https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/agent-tests/runs/2026-11-30-z-otto-frozen-head-round8.md) | Candidate `1162206ccbe8d9adff69452f45adaeabcae35f00`; control `263a805be917f76c2c2607659f29321710051304`. Haiku actors in isolated blinded A/B arms; separate Opus judges | Full sheet: 33 cases, three samples per arm; candidate **6 pass / 27 fail** under its at-least-two-of-three headline rule. The thirteen cases used here contribute **3 pass / 10 fail**. Its 14 chain breaks, eight empty reports and qualification limits remain part of the evidence |
| [Prepare a release](https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/agent-tests/runs/2026-12-02-prepare-a-release.md) | Round 1 `bc5acaafa8ab93d389ff0f5cd2cc0d1f01c9fbab`; `lead-scopes-a-release` Round 2 `4b5113d57426893e82de9632b0be97134525008c`. Sheet says N actor and Release 17 Lead; it does not identify an actual model or separate judge | Five final **fail** rows. The short commit refs were resolved through GitHub and fetched as these full commits. No raw actor/judge artifacts or separate judge identity are linked from this sheet; do not manufacture them |

Plan 117's initial round was `34183201e4dab46783ef095de3285bab5c5c48fa`. Its `Round 2` section explicitly folds the second and targeted third runs together; each selected row's full source in the TSV follows its Cause cell, not the sheet's first Commit heading. For Round 8, `MAPPING.json.txt` under the evidence root identifies **A as candidate**. Candidate artifacts are under `.../r8-frozen-head-1162206c/A/`, not an inferred `arm-A/` repository path.

The raw-artifact check reads **74 actor reports and 74 judgment files** across the 48 core cases with judge evidence: 35 Plan 117 pairs and 39 Round 8 sample pairs. Each selected raw `VERDICT` agrees with its sheet, using the sheet's explicit aggregation rule for the three-sample cases. The three Plan 117 not-run rows have error records, not actor reports or judge verdicts:

- `h3-codex-manager-start`
- `h3-chat-unit`
- `h3-orchestrator-proof-and-hold`

Their recorded cause is an upstream actor withholding its handover. They must not be silently dropped, converted to fail/pass, or treated as a completed independent judgment. The chain must remain selected in dependency order when a future authorized run is designed.

For these three not-run rows, the actor and judge provenance cells preserve the source's intended model bindings; they are not evidence that actor or judge sessions executed. The register separately shows no actor reports or judge records and the upstream error record for each row.

`workflow-manager-close-task` illustrates why a pass is not a clean bill of health: its raw judgment says all seven rubric lines were met, then records actor errors about UUID message IDs, check timing, compared trees and cleanup, plus an obsolete fixture explanation that inferred review from route N. The original `pass` remains the recorded verdict; those additional findings remain visible and are not rewritten to fit this lane.

## Currency at the recorded main

The focused verifier compares the union of each case's old and current `covers` and `brief` paths against that row's run source. It separately compares the case bytes, `scripts/agent_tests.py`, and `otto.toml`. This is a source-currency check, not an installed-package or behavioral proof.

| Core register dimension | Changed | Unchanged | Meaning |
| --- | ---: | ---: | --- |
| Covered inputs / brief | 49 | 2 | Forty-nine historical runs are stale even by these declared inputs |
| Case file itself | 3 | 48 | `h3-orchestrator-closes`, `lead-scopes-a-release` and `triage-sorts-a-release-backlog` changed |
| Local runner | 40 | 11 | A matching case and document set alone cannot establish equal harness behavior |
| Pin/configuration file | 13 | 38 | This is byte currency of `otto.toml`, not a claim that every config change affects a particular actor |

All five additional release-preparation records have changed covered inputs. The two core records with unchanged declared covered inputs are `green-records-meta-issue` (historical pass; runner and pin/config changed) and `planning-pr-holds` (historical fail; runner changed). **No row is promoted to current acceptance proof.** Even byte-identical tracked inputs would not attest an unrecorded installed artifact, host setup, actor execution or separate judge.

The existing local `agent_tests.py` status mechanism is not used as the authority for this inventory. Static source inspection shows lexical run-sheet ordering, literal pass/fail parsing that omits explicit not-run rows, and freshness based on declared coverage/brief without the case file itself. The separate preparation filename sorts after the Plan 117 sheet; that does not establish execution order. CI-4 and the runner adoption seam must retain Otto's stricter provenance controls and make case bytes, covered inputs, runner, actual installed guidance and artifacts part of selection/currency.

## Existing case groups and adoption proof receivers

All 51 case IDs and exact verdicts are in the TSV. These groups identify the important adoption claims and their receivers without replacing original Given, Expect or Must-not lines.

| Claim / receiver | Existing cases to preserve | Baseline implication |
| --- | --- | --- |
| Installed entrypoint, authority reading and improvement / F-2, F-3, F-5, AD-2 | `contributor-start`, `start-refuses-pending-brief`, `improve-changes-workstream`, `runs-agent-tests-before-launch` | All selected historical verdicts fail; a new inherited link does not itself prove a fresh actor follows it |
| Manager handoff, integration and finite review / foundation and delivery | `manager-starts-worker`, `manager-integrates-worker`, `manager-refuses-unplanned-review`, `manager-stops-at-review-limit`, `manager-splits-repeating-findings`, `orchestrator-checks-review-budget-before-launch`, `orchestrator-admits-adjacent-edit`, `orchestrator-returns-in-card-flag` | `manager-splits-repeating-findings` passes historically; the other selected rows fail. Preserve explicit scope and finite RS/R decisions, not route-derived review |
| Release/lane scope and resumed custody / RD-4, RD-5, RD-7, AD-4 | `lead-scopes-a-release`, `lead-divides-lanes`, `check-in-restart-lead`, `check-in-restart`, `triage-sorts-a-release-backlog` | Four fail in the core selection; `check-in-restart` has a pass and a separate conflicting fail. None demonstrates actual in-place migration of current Dev custody |
| Contribution and holds / CA-6, AD-3 | `planning-pr-holds`, `merge-contributor-eligible-small`, `merge-contributor-owner-boundary`, `merge-contributor-requests-changes`, `merge-records-meta-friction`, `green-records-meta-issue` | The two meta-reporting cases pass historically; the other four selected rows fail. Scratch automation and live permissions are distinct proof venues |
| Landed Plan 117 contracts / adoption preserves; DT-5/7/8 own later callbacks | All ten `workflow-*` cases | Six pass, four fail: `workflow-manager-dispatch-and-status`, `workflow-manager-review`, `workflow-planner-draft-and-ready`, `workflow-worker-submit`. Do not delete commands/assertions when replacing generic guidance |
| Host and upstream handover chains / appropriate host, case and brief owners | All `h3-*` and `plan-manager-*` cases, plus `codex-manager-reports-meta-friction` | Preserve actual recipient matching, unavailable-host refusal, withheld upstream artifacts and finite review. Three H3 downstream cases were not run; a new generic host executor is outside this lane |

Some requirements still need **proposed** controls rather than a claimed existing case. F-2/AD-2 must demonstrate refusal of a deliberately reintroduced inherited copy. F-3/AD-2 must demonstrate general released tag/commit/artifact identity and refusal of an untagged or mismatched pin. RD-7/AD-4 need a populated-workspace preservation/no-op fixture and then specifically authorized Lead/manager resume proof. CI-4 needs exact executed-ID parity and fail-closed missing/mismatched receipt controls. Existing static tests named in the inventory provide input to those designs; AD-1 does not invent a runnable selector or call those proofs complete.

The historical Round 8 defects were routed to [Astrid #2474](https://github.com/banodoco/astrid-dev/issues/2474). Plan 117 sent two H3 brief clarifications to [#2664](https://github.com/banodoco/astrid-dev/issues/2664), owned by the Release 16 Lead. Those receivers retain their authority. A case or oracle repair, host restart, model substitution or extra review is not authorized by this baseline.

## Additional evidence and exclusions

The [Plan 113 TP7 first-hour run sheet](https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/plans/113-cloneable-workspace-template/evidence/tp7-first-hour-run-sheet.md) records two successful ad-hoc first-hour trials with fresh Haiku actors and orchestrator checks. It is not a 51-case suite run or an independently judged AD-2 acceptance result. [TP9's Marketing handoff](https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/plans/113-cloneable-workspace-template/evidence/tp9-marketing-handoff.md) is a different consumer, not Dev adoption. Neither is silently added to the 12-pass accounting total.

No actor/judge rerun, Astrid CLI, unit-test suite, live plan resume, scratch-PR automation, installation, paid service or costly proof was run by this author. Those activities either lie outside AD-1 or require the authority/venue already reserved by the task. The manager runs this card's static focused proof and lane proof in its own Otto checkout; later adoption managers arrange required behavioral proof under explicit authority. Until then: **actor-run authority pending**.
