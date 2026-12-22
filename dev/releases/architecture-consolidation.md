# Consolidate Otto around one neutral core

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-release-architecture-consolidation; sources: release, lane and project records. Do not edit. -->
[Strategy](../strategy.md) · [architecture-consolidation](architecture-consolidation/briefs/architecture-consolidation.md)
<!-- block:delivery-links:end -->

**Release:** architecture-consolidation

**Status:** draft

**State:** Proposed on 20 December 2026. Scope and opening await the owner.

**Owner:** not assigned

**Release lead:** not assigned

**Board:** not opened

## Intent

Turn the framework into the architecture the [Technical Philosophy](../technical-philosophy.md) states: one cohesive package (`banodoco-otto`) with clean internal strata, a neutral Core that interprets data and never imports a named consumer, and every domain-specific thing a declared, select-only pack. The five evidence dossiers and the narrow facts measure the distance; the philosophy states the rules. This release closes the gap between them.
It is the [Technical Philosophy v4](../technical-philosophy.md#4-nine-falsifiable-sense-check-invariants) — **nine** falsifiable invariants, invariant 9 being the *executable-prose floor: every command it names resolves against the shipped parser, and every rule has one home* — carried from rules on paper to a verified end state. Per the owner's standardisation mandate the release also **promotes five deferred deliverables into existing cards**: the **dead-verb/dead-flag lint + agent-test coverage ratchet** (`P1-7`) and the **`otto.toml` v1 schema validator** (`P1-7a`), the **CLI flag allowlist with output/exit standardization** (`P3-2`), the **aggressive cruft / blob / silent-`dodge` sweep** (`P5-3`), and the **per-target `RS0-5b` common-base + workspace-delta split** (`P5-5`).

It advances `vision.md` by making the two promises the inventory shows are unmet testable: *"every improvement reaches every workspace by one pin bump"* (one distribution, one pin) and *"declared, not coded"* (a non-dev org writes no Python). The north-star proof is a brand-new non-dev art org stood up from declaration alone.

Listing a project here authorizes no run. Each project starts only on the owner's launch message, after its `RS0` ruling is recorded.

## Timeline

1. **Before opening.** The owner rules RS0-2 and confirms PK-3 as the only pack loader. `P1-7` needs neither and can start at opening (`P1-0`, the `integrations/issue-channel/` extraction, is **waived/superseded** — owner, 22 December 2026 — so it is no longer a card). Record each remaining RS0 ruling before the project it gates starts.
2. **Start P1 on file custody.** Re-run the delta inventory against the T1 revision before P1-0b and P3-1. Wait for the custody release of each file a card edits, not for the holding lane to finish. P1 keeps the Templates and Pack integration fixtures passing unchanged.
3. **Compose packs through one loader.** P3-4 consumes the PK-3 seam and never resolves packs itself. Convert the software template to a pack selection only when `otto new --from software` produces identical output. Share that selection contract with IT-1 before it confirms a gap.
4. **Hold P4 for the runtime ruling.** After RS0-1, agree on claim ownership with Runtime and allocation. P4 replaces runtime code beneath the Controller without a second wake, schedule or lease path.
5. **Prove the declared organisation last.** Stand up the non-dev art organisation on the clean host used for SW-10. Triage a missing executable with Workspace environments before treating it as a read-model failure. Each consumer deletion lands through its own adoption handoff.

## Rulings and readiness

No owner `GO`, active custody or publication authority is established by this record. **Six** owner-only philosophical forks gate the lane; each is a load-bearing choice where two defensible designs change the refactor's shape, cost or risk. Every recommended default in the [philosophy §5](../technical-philosophy.md) is **proposal-only and not self-ratifying**: a non-default choice must name the exact cards it changes and trigger a mandatory replan/review gate before `Go`. Until a fork is ruled, its recommendation holds and the dependent project does not start.

| Fork | Question | Proposal-only default | Ruling | Blocks | Readiness |
| --- | --- | --- | --- | --- | --- |
| RS0-1 | Which runtime survives: Otto's, Relay's promoted onto Otto's public ports, or both via a process contract? | Otto's headless runtime wins; Relay adopts its ports and deletes overlapping reimplementations (keeps notifier/Discord) | _open_ | P4 | P4 held |
| RS0-2 | Is zero workspace Python for non-dev orgs a hard or soft promise? | Hard: `tables`/`grandfather` + the lifecycle primitives become declarative | _open_ | P1-4 / P2-5 | P1 held |
| RS0-3 | Do `otto/calibration/` and `deploy/aws/` stay in the main package? | Move out to a sibling tool/infra pack; `deploy/aws` behind a port | _open_ | P5-2 | P5 held |
| RS0-4 | Is the agent org-chart vocabulary a pack default or an Otto-wide convention? | Ships strictly as `pack:guidance`/`pack:delivery` defaults any org can rename | _open_ | P3-5 | P3 held |
| RS0-5a | One version number, or one-plus-independently-versioned extras? | One version number; in-wheel packs | _open_ | P3-4, P5 | P3, P5 held |
| RS0-5b | For each of the 13 shared guidance targets, whose body is upstream? | Lead drafts a per-target disposition for owner review | _open_ | P5-5 | P5 held |

**Fork rationale (moved out of the constitution).** RS0-1 is the real product fork — which runtime is *the* runtime — not a packaging question; packaging is settled by the one-pin rule and RS0-5a. RS0-2 sets how large the declarative-transitions work must be. RS0-3 is the "delete unearned mass" reading; the AWS port P4-4 builds stays a port whether or not the package later moves. RS0-4 and RS0-5 were reframed so no alternative breaks the constitution being ratified beside them. `integrations/issue-channel/` is no longer part of RS0-3: it has zero Otto and zero Relay callers, and the owner canceled its extraction on 22 December 2026, so it **stays in-repo** in `banodoco/otto` for Wave 0 (the former `P1-0` is waived/superseded, revisited only if `#636` later replaces it).

**Readiness.** P1 is safe to authorize once **RS0-2** is ruled: its read-model and document-spine work is neutral to the runtime, peripheral and versioning questions, and RS0-2 only fixes the declarative scope of P1-4; P1 assumes nothing about RS0-4 or RS0-5. **P3** is blocked on RS0-4 and RS0-5a, **P4** on RS0-1, **P5** on RS0-3, RS0-5a and RS0-5b — the three P5 gates the table lists. P2 carries no `RS0` gate of its own (RS0-2 gates P1, not P2), but may not take live commit authority before its own `RS2` stop and the fresh-eyes proof it names.

**`RS0`-free cards.** `P1-7` carries no `RS0` gate and may be authorized ahead of `RS0-2`: it adds the executable-prose lint and the coverage ratchet (with `P1-7a` owning the `otto.toml` grammar walker and validator) without settling a fork's design. (`P1-0`, the Lead-level deletion of `integrations/issue-channel/`, is **waived/superseded** — owner, 22 December 2026; the tree stays in-repo.) The dependent cards `P1-0b`, `P1-4` and `P1-7a` wait on **`RS0-2`** plus the **`T1` custody release** of the read model they extend.

**Pack-seam ownership (`PK-3` vs `P3-4`) — an owner decision, not one of the six philosophical forks.** Proposal-only default: **`PK-3`** owns pack manifest and loader resolution. It reads the workspace through the public Resolve contract and does not wait for `P1`. P1 keeps the PK fixtures passing unchanged. `P3-4` consumes the seam and never resolves packs itself.

### Portfolio fit @ e6d3d02a

Four lenses over the whole card portfolio at cached `origin/main` = `e6d3d02a`: three universal — custody, same seam two owners, pays twice — and one derived from this codebase, template-to-pack continuity. Each row names the cards it binds; no row authorizes a run.

| Lens | Finding | Cards affected | Disposition |
| --- | --- | --- | --- |
| Custody | `P1-7a`, `P2-*`, `P3-*` and `P4-*` edit `cli.py`, `config.py`, `templates.py`, `builtins.py` and `runtime/launch.py`, which `#134`/`#135`/`#175`/`#590` hold today; `#422` (`Managed workers` / Fleet operations) and the accounting EC2 capture hold `deploy/aws`; waiting on whole-lane completion would serialize this lane on work it does not own. | `P1-7a`, `P2-*`, `P3-*`, `P4-*`, `P5-2`, `P1-7`, `P1-0b`, `P3-1` | Gate per file-custody release, never whole-lane completion. `P1-7` runs at `Go` (`P1-0` is waived/superseded); re-run the Phase 0a delta re-inventory to the `T1` SHA before `P1-0b` and `P3-1`, capturing `broker.py`, `provisioning.py`, `MA-4/5`, `WR-5`, `switching-models` and `ci_unittest_shards.py`. Gate `P4-4` and `P5-2` on the custody release of `deploy/aws` from Fleet operations and from the accounting EC2 capture review. |
| Same seam, two owners | `#590 MA-6` (the `personal-relay` seam) plus `ExecBackend`/`LocalBackend` pre-empts `RS0-1`; `#135` (`roles/{leader,orchestrator}.md` and `SW R1.6`'s 4 rails) pre-empts `RS0-4`/`RS0-5b`; `PK-3` and `P3-4` both claim Pack selection; and `SC-3` owns `sense-check.md`'s `architecture_taste`. | `RS0-1`, `RS0-4`, `RS0-5b`, `P3-4`, `P3-5`, `P4-*`, `PK-3`, `SC-3` | Rule `RS0-1` now or mark `MA-6` provisional; name one Pack-seam owner (`PK-3` default); send a 3-line coordination note to `SC-3` (`architecture_taste` reads `technical-philosophy.md` §4 when present, zero new lens IDs); ship workstreams only as packaged `guidance/workstreams/*`, and do not touch `templates.py`'s `_SOFTWARE_REPLACEABLE` mid-`R1`. |
| Pays twice | `astrid-dev` R18/R19 is adopting transitions and dispatch now, and `astrid-dev` and `astrid-marketing` adopt the `#135` template and `MA-6` at `T1` — pins this lane later touches through `P3`/`PK` and `P4`. | `P3-*`, `P4-*`, `PK-*`, `RS0-1`, `RS0-5b` | Every consumer must be able to skip an intermediate refactor pin cleanly: a `T1` seam this lane later replaces converts by data-only parity (`otto new --from software` byte-identical) or defers adoption until `RS0` is ruled; capture the post-R18/R19 `astrid-dev` SHA before attributing deletions and never double-count them. |
| Custom: Template-to-pack continuity | Derived from Otto's active `#134`/`#135` template catalogue: `OrganisationTemplate` (`_SOFTWARE_V1`) is coded in `otto/templates.py` while `technical-philosophy.md` models templates as starter packs. | `P3-*`, `PK-*`, `RS0-2`, `RS0-5a` | Treat `OrganisationTemplate` as the coded precursor of a starter pack; `P3`/`PK` converts `_SOFTWARE_V1` (`documents` + `_SOFTWARE_REPLACEABLE`) to a pack selection proven by byte-identical `otto new --from software` and effective-guidance parity; re-validate this release master against the post-`T1` `templates/delivery/release.md` before `Status: ready`. |

## End-state budget

One checkable target per line, so Lens 5 can measure "dramatically simpler" rather than assert it. Each figure cites the dossier C, dossier A, dossier E or narrow fact that grounds it; none is copied into the philosophy body.

| Budget line | Baseline (inventory) | End-state target |
| --- | --- | --- |
| LOC leaving the wheel | framework total ≈ 106.4k LOC | ≈ 28.5k out under the RS0-3 default (`calibration` + `deploy/aws`; the figure as first drafted also counted `issue-channel`, which now stays in-repo — `P1-0` waived, owner 22 December 2026) |
| Core + workspace + engine ceiling | flat core plus the two knots today | ≤ 20–25k LOC |
| CLI entry points | 112 (34 nouns / 78 subcommands) | pack-scoped thin commands; a marketing `--help` shows 0 runtime/board verbs |
| Consumer Python deletable | 66 production parallel files, ≈ 50.1k LOC | removed through named adoption handoffs (e.g. `otto_dev.py` −≥3.5k; Relay's 19.5k-LOC runtime) |
| Dead-verb / dead-flag lint | 1 dead command (`otto ready` at `guidance/operating-contract.md:68`), 0 dead flags against 34 top verbs | **0**, enforced mechanically by `otto check` (`P1-7`) |
| Agent-test coverage | 11/28 workstreams (39.3%) over 16 cases | monotonic ratchet from 11/28; **no** untested workstream added (`P1-7`) |
| `otto.toml` v1 schemas | 5 divergent `version = 1` declarations, no validator | one structural schema validator; unknown or malformed keys refuse (`P1-7a`) |
| CLI flags & exit codes | 140 long / 0 short; four synonym clusters; mixed `sys.exit`/`return 1`/`argparse.error` | one output, path, state and target flag each; one emitter and one exit helper; flag allowlist test (`P3-2`) |
| Cruft, blobs & silent swallows | 22 tracked blobs >100 KB; 1 byte-identical 241 KB pair; 43 silent `dodge` excepts; 20 non-atomic record-commits | duplicate fixture deleted; CI blob cap enforced; 0 silent `dodge` on I/O, JSON, proxy, git/gh paths; 0 non-atomic record-commits outside P2 (`P5-3`) |

## Qualification and handoff

Every promise maps to a milestone, a claim, an accountable **adoption owner**, a **baseline → adoption tuple**, the **expected consumer LOC deleted**, and a requirement. Source checks, installed proof and live observation are distinguished; missing proof is `pending` or `blocked`. The full consumer matrix is the qualification bar — the release does not cut until each row is `pass` or carries a dated owner disposition, which **defers** the claim and never counts as parity. A framework card proves only that the code is *deletable* (the pinned checkout works unchanged or refuses cleanly per invariant 8, and a throwaway proof branch of the consumer at its pinned SHA with the superseded code deleted passes parity); the deletion itself executes as a named, consumer-owned **adoption handoff** recorded on this table. No consumer repository is required to adopt before P5 lands on main; the **adoption receipts** (or dated deferrals) are collected at release cut.

| Milestone | Claim | Adoption owner | Baseline → adoption tuple | Expected consumer LOC deleted | Requirement |
| --- | --- | --- | --- | --- | --- |
| Read model | Neutral Core resolves two distinct vocabularies (one non-dev) and refuses a missing binding | P1 manager (framework) | `c2667fc1ec7e` → P1 `R` SHA | 0 (framework only) | pass |
| `otto/dev` parity | Runs unchanged on the new seams | `otto/dev` maintainer | P1 `R` SHA → adoption SHA | 0 (declaration only) | pass |
| `astrid-dev` parity | Declared transitions fold into `pack:delivery` with parity; `otto_dev.py` sections and the runner/permit cut deleted | `astrid-dev` lane | `8a160af7` → adoption SHA | `otto_dev.py` −≥3.5k; runner/permit −≥1.3k | pass |
| Peripheral disposition (`RS0-3`) | Otto's `otto/calibration/` replay leaves the wheel and `astrid-dev`'s `worker_replay` replay harness retires through an adoption handoff | `astrid-dev` lane | `8a160af7` → adoption SHA | `worker_replay` −3,271 LOC | pass |
| `astrid-dev` guidance adoption (`RS0-5b`) | The 13 shared guidance targets adopt one upstream body; effective-guidance parity proven | `astrid-dev` lane | `8a160af7` → adoption SHA | parity only | pass |
| `otto/dev` guidance adoption (`RS0-5b`) | The 13 shared guidance targets adopt one upstream body; effective-guidance parity proven | `otto/dev` maintainer | P1 `R` SHA → adoption SHA | parity only | pass |
| `astrid-marketing` v0.5.0 | `31249c4d` works unchanged or refuses cleanly; throwaway proof branch deletes the `_block_regions`/`_live_lines` reaches and passes parity | `astrid-marketing` maintainer | `31249c4d` → adoption SHA | adapter private reaches − | pass |
| `astrid-marketing` v0.3.0 | `2c444949` works unchanged or refuses cleanly; proof branch with `_live_lines` removed passes parity | `astrid-marketing` maintainer | `2c444949` → adoption SHA | adapter private reaches − | pass |
| `2nd-RM` parity | Declared transitions preserved; dry-plan clean | `2nd-RM` maintainer | `6f79e4fb` → adoption SHA | parity only | pass |
| `personal-relay` cutover | Handover/protocol cut executed under RS0-1; no fork; overlapping runtime deleted | Relay owner | Relay baseline SHA → protocol SHA | Relay reimplementations − (per RS0-1) | owner-disposition |
| New non-dev art org | Hand-written `otto.toml` (no starter); timed stand-up with **0 workspace Python** | Release lead | framework pin → release SHA | 0 (no Python ever written) | pass |

## Carried work

Out-of-plan work is placed here if any is received. At draft this release carries nothing.

| Item | From | To | Decision | Evidence | Remaining | Continuation | Reviews used | Received |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |

## Lead check-in

Use **Lead check-in** in `otto guidance show otto:workstreams/release-lane-delivery`. Compare each lane against the last report and link the evidence for changes, including missed dependencies. Record the ruling, responsible actor, next trigger and expected result; take changes to the commitment to the owner. At the trigger, check the landing and the consumer's readiness, then link the result or name the remaining block and who acts next. No check-in is recorded at draft.

## Final record and publication

Publication is owner-only. Before Final, obtain the owner's decision on the exact proposed bytes, cut, allocation and conditions. With the software binding selected, preview `otto transition release-finalize --release release:architecture-consolidation --base BASE --dry-run` against the trusted base, then apply without `--dry-run` only with authority, and run the `release-final` check with the trusted PR base at integration. Final freezes this record and grants no publication authority. After publication, verify the external receipt with `otto transition release-publication` against a base containing Final.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| has-lane | lane:architecture-consolidation | delivery |
