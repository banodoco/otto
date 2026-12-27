# Sense-check — board communications quality (`BC-0`–`BC-5`)

[Plan](../plan.md) · [Inputs](../inputs.md) · [Tasks](../tasks.md)

Two independent, read-only planning sense-checks were run on the drafted board-communications amendment under [sense-check a proposal](../../../../guidance/workstreams/sense-check.md):

| Check | Input | Verdict | Effect on the amendment |
| --- | --- | --- | --- |
| Claude Opus 5.6 — audit of live agent board communications | `/tmp/opus-board-comms-audit.md` | **Amend `comms-lines-and-cli`; do not open a new project.** Four immediate live catches and seven invariants. | Direction accepted; scope kept inside this pack. |
| Codex GPT-6.3 Astra — formal sense-check (authoritative dispositions) | `/tmp/astra-board-comms-sensecheck.md` | **HOLD** — approve the direction, amend the implementation plan first. Five blocking findings, three non-blocking, seven complexity cuts. | All five blocking findings and all seven cuts adopted; cards rewritten accordingly. |

Neither check is a delivery review, neither consumes an `RS1` or `R` round, and neither authorizes a start. The amendment stays inside the pack's declared closing stop `R` (route `S`, `scripts/review-stops.toml:105`), so **the trusted review-stop manifest needs no change**.

**Rule 0 grounding.** Opus 5.6 worked from the pasted live corpus and did not open the repos or GitHub; its comment counts and incident timestamps are its observations. Astra inspected both codebases read-only (`O:` = Otto main mirror, `P:` = Personal Relay) and cited files and lines; the code symbols below are Astra's, not re-derived here. The Otto record revision this amendment is written against is `origin/main` `7899f33f` (24 December 2026).

## 1. Baseline: the 22-board mechanical sample (2026-12-24)

Opus 5.6's hand count over 84 shown comments on the live boards, retained verbatim as the pre-cutover denominator (`BC-0`).

| Measure | Observed | Reading |
| --- | --- | --- |
| Comments that could go with no loss | 34 of 84 (≈40%) | 19 standalone `CLAIM`, 9 no-change reports, 6 copies/digests/corrections |
| Standalone `CLAIM` posts | 19 | Filed as their own comment and repeated inside the `STATUS` seconds later |
| No-change reports | 9 (~25.4 KB) | e.g. two "0 lane writes" reports of 4,374 B and 4,369 B |
| Beacon bytes | ~34.4 KB over three posts | ≈90% of sampled bytes on RM#1; ≈5 MB/day at a 10-minute cadence |
| Untyped comments | 93 of 340 sampled (27%) | No machine-readable header at all |
| `check-in:` headers | 23 visible | — |
| Headers whose state reads `ok` | 22 of 23 | Including 9 carrying `blocked` at 1 or more and 6 with `did=0` |
| Headers with a valid `next=` | 1 of 23 | 15 carry prose, 7 say `none`; the one valid value came from the Otto Lead |
| Subagent block below a check-in | 0 visible | Although the guidance requires it |
| Stage-movement field | absent | The North Star appears only in `DEEP` posts |

The three defects this quantifies: the header is routinely greener than the prose beneath it; asks are filed as types that wake nobody; and a cleared gate does not reach the lane that is holding on it.

## 2. Opus 5.6 — four immediate live catches

These are live-read corrections, not permanent cards; the amendment encodes the mechanism behind each, and the remedies stay with the named owner.

| # | Catch | Evidence | Owner |
| --- | --- | --- | --- |
| L1 | **A merged prerequisite was still reported open.** `astrid-agent#999` merged 23:16:50Z, yet `#4074` still said Step 2 was held because #999 was "OPEN" 55 minutes later, and `#4080` said Step 2 had no PR at 00:37:59Z. | `#4074/8014108481`, `#4080/8014788441` | R19 Lead (`BC-4a` makes the stale hold visible in the holder's own list) |
| L2 | **A broker attach was addressed to the wrong authority.** The R18 Lead's `TOOL-FAULT` asks the Chairman to attach the Stage-B merge broker; if the attach is an IAM change, it is owner-only. | `RM#1/8014696252` | Owner |
| L3 | **One merge, two SHAs.** `astrid-runtime#183` is reported as `b9cf378a0b` and `ee56b544d1`. | `#5476/8013961967` | Chairman / Initiative Lead |
| L4 | **The Qualifier's independence is at risk.** `R340.1` waives the last failing ID, then dictates a "Whole-Run ACCEPT" verdict by 01:15Z. A Lead may waive a failure; it must not dictate the verdict. | `#4341/8014693834` | R18 Lead |

## 3. Opus 5.6 — seven invariants (the amendment's rule set)

1. Facts available from GitHub or the scheduler are **computed, not self-reported**.
2. A board post carries a **delta, ask, ruling, cause or handoff**; an unchanged pulse goes by `omp-send` only.
3. **An ask uses an interrupt type.**
4. **Every block names a checkable gate or an open ask.**
5. **The system supplies the time and the message IDs**, not the author.
6. **Each message has one home**; other boards get a link.
7. **The header's state is derived, never chosen.**

## 4. GPT-6.3 Astra — five blocking dispositions

Astra found that several of the drafted fixes would break the existing scheduler contract, duplicate planned architecture, or enforce rules at a boundary the fleet bypasses. Its most important discovery: **Personal Relay explicitly instructs agents to produce the standalone `CLAIM`s the draft wanted Otto to reject** — so the single highest-volume defect is a producer defect.

| # | Astra finding | Disposition adopted by the amendment | Card |
| --- | --- | --- | --- |
| 1 | **Producer, not parser.** `P:otto_tools/aws_tick.py:1404–1406` generates `gh issue comment {target} -b "CLAIM {actor};"`; `:331–336` makes `"gh issue comment"` a required post-launch prompt integrity marker; `P:tests/test_aws_tick.py:2336,2343,2397,2797` assert the command survives rendering. Separately, Otto's checked boundary is `O:otto/boards.py:415–441`, which a raw `gh` post never inherits. | **Remove the generated standalone CLAIM and replace its integrity marker in the producer first** (`BC-2`), keep `otto board post`'s checked use cases, then **instrument the residual path** rather than promising exclusive enforcement (`BC-5` counts nonconforming and unattributed posts, not proven CLI bypasses). | `BC-2`, `BC-5` |
| 2 | **`did=<refs>` breaks both parsers.** `O:otto/checkin.py:43–47,57–69` requires `did=(\d+)`/`blocked=(\d+)`; `:72–83` calls `int(...)`; `O:otto/cli.py:427–433` is integer-typed; `P:otto_tools/aws_tick.py:431–435,448–480` is numeric and selects the last eligible receipt; `P:relay/scheduler.py:1025–1048,1269–1285` settles nothing from a malformed check-in. `P:otto_tools/aws_tick.py:346–352` already documents a prior incident where nonnumeric `did` placeholders made a completed wake look silent. | **Keep the first line byte-compatible and numeric**: `check-in: blocked \| slot=… \| did=2 \| blocked=2 \| ack=<id> \| next=<UTC>`. Attach structured evidence as **optional lines below**: `did-ref:`, `gate:`, `ask:`. Counts derive from distinct declared actions where evidence exists, multiple links to one action count once, and legacy lines stay readable with coverage marked incomplete rather than invented. No parser migration. | `BC-2`, `BC-3` |
| 3 | **`BC-3` conflated delivery, interrupt eligibility and semantic validation.** `INTERRUPT_TYPES` is authoritative at `O:otto/boards.py:489–501`; declared `(line, kind)` governs delivery at `O:otto/comms.py:78–87,149–153`; posting versus waking is distinguished at `O:otto/boards.py:481–488`; escalation is already a **line tier** (`O:otto/comms.py:175–190,396–424,478–480`), and `ESCALATION` is not in the vocabulary. Authored-body validation already lives at the shared seam `_check_authored_body` (`O:otto/cli.py:3040–3056`, called at `3083,3415,3688`). | **Apply the new `BC` lint as a warning-only advisory at `_check_authored_body`** on routine check-ins; preserve every existing mandatory check (envelope, task, run, actor binding, fault schema, identity, deduplication, authority) and never suppress an interrupt. `expect:` stays restricted to `DECISION` (`O:otto/boards.py:246–247,348–350`) — a `STATUS` omits the header rather than declaring `expect: none`. Do not introduce `ESCALATION` as a message type. | `BC-3` |
| 4 | **The edited, exceptions-only beacon breaks the tail-only reader and the fleet fallback.** `P:relay/daemon.py:977–1008` embeds the complete JSON rollup; `:1806–1829` posts a new idempotent comment on fingerprint change; `P:otto_tools/chairman_status.py:600–638` recovers the latest beacon from **one tail page** and expects a `hosts` mapping. | **Repair writer and reader together**: at most one created beacon then zero new comments on a healthy 24h run; stable lookup with safe rediscovery after state loss and verified ownership before editing; ≤2 KB of human-visible exceptional content with an explicit overflow count while the full machine-readable contract is kept; cadence-aware freshness so a 2-hourly schedule whose latest eligible result is 20:00Z is not GREEN at 00:31Z; scheduled obligations past grace with no matching settlement are flagged; the laptop fallback still works once the beacon leaves the tail. **Settlement requires exact slot identity** — `P:relay/scheduler.py:1034–1044` checks the parsed slot's owner before closing the owed slot while `:1277–1282` parses without a slot constraint, so a previous receipt for the same owner but a different slot must not settle. | `BC-1` (relay-owned, below) |
| 5 | **`BC-4` assigned gate resolution to the wrong layer.** `outstanding` is not in `otto/boards.py`; it is the existing `OC-3` reader (`O:otto/cli.py:339–342`, `O:otto/correspondence.py:336–355,443,534`). Momentum already owns machine-checkable `unblocks_when` (`dev/projects/momentum-and-stall-visibility/plan.md:12–15,39,71`), Actor Agenda owns the holder's actionable obligations (`dev/projects/actor-agenda/plan.md:10–18,32–35`), and `dev/projects/comms-lines-and-cli/plan.md:38` already excludes a second outstanding-mail reader. | **Split into `BC-4a` (shared gate predicates)** and **`BC-4b` (holder actionability)**. `BC-4a` consumes the `MV-1` predicate contract, reuses `OC-3` as the sole correspondence reader for asks, and returns `pending \| cleared \| unknown` with authoritative evidence — a merge must be **merged**, not merely closed; an API error, missing page or insufficient permission yields `unknown`, never `cleared`; a cleared prerequisite makes the next action due but does not prove the downstream task complete, and must not depend on refusing a stale post to create the obligation. `BC-4b` joins the planned `AG-2`/`AG-3` reader and creates no parallel implementation. | `BC-4a`, `BC-4b` |

### Non-blocking findings (also adopted)

| # | Finding | Disposition |
| --- | --- | --- |
| A6 | A global message-ID uniqueness check conflicts with existing retry and deduplication semantics (`O:otto/comms.py:547–554`; `O:otto/cli.py:3689–3703`). | **Removed from `BC-3`.** Keep stable operation IDs, one canonical evidence home plus links, and measure duplicate payloads as diagnostics only. |
| A7 | Several acceptance criteria require facts that cannot be inferred from a comment alone. | Each card now separates **computed** facts (provider timestamps, merge state, slots and settlements), **declared** evidence counts, and **unknown** coverage, and never infers the third. |
| A8 | The existing project records describe an earlier implementation baseline. | This amendment **reconciles the landed `CL-*` rows** against the actual merged pull requests and rebases new cards on the real symbols; see [tasks.md](../tasks.md#landed-baseline). |

## 5. GPT-6.3 Astra — seven complexity cuts

| # | Cut | Adopted |
| --- | --- | --- |
| 1 | **Do not replace the check-in protocol.** Keep integer counts, field order, spelling and receipt settlement; add evidence underneath. | Yes — avoids a coordinated parser migration (finding 2). |
| 2 | **Do not reject every `did=0` post.** Zero progress can accompany a new failure, discovered blocker, acknowledgement, first observation or terminal outcome. The real defect is that the pulse comparison includes `slot`, so consecutive scheduled slots always differ. | Yes — fix **semantic pulse suppression excluding `slot`**, compare normalized blocker identities (not only counts), keep printing the current slot in the settlement receipt, and suppress only routine unchanged pulses, never substantive reports or scheduled `DEEP` (`O:otto/checkin.py:86–104`, `O:otto/comms.py:557–569`, `O:otto/cli.py:3657–3682`). |
| 3 | **Do not introduce global message-ID uniqueness.** | Yes — removed (non-blocking A6). |
| 4 | **Do not assume every ask must wake somebody immediately.** | Yes — require a correctly typed, correctly addressed ask and let line policy decide urgency; delivery, acknowledgement, resolution and interruption stay separately observable. No new interrupt type (`BC-2`, `BC-3`). |
| 5 | **Do not pretend the system derives every fact.** | Yes — derive only provider timestamps, merge state, scheduled slots and settlements, declared evidence counts, structured blocker identity and confirmed operations; never whether prose is meaningful work or whether a paragraph asks for a ruling. |
| 6 | **Do not make `BC-4b` a prerequisite for noise reduction.** | Yes — the producer, beacon and check-in fixes ship independently; holder actionability joins Actor Agenda's planned reader. |
| 7 | **Replace ID-only replay tests with evidence-bearing fixtures.** | Yes — every fixture carries its original full body, envelope, workspace type declarations, preceding relevant receipt, bound assignment and authoritative observation at evaluation time. Acceptance of a structurally valid message never implies approval of its instruction (L4). |

## 6. Cross-boundary homes (this pack does not own these)

| Card | Home | Why it is not this pack's card |
| --- | --- | --- |
| `BC-1` — beacon writer **and** reader repair, with exact slot-identity settlement | **`personal-relay`** (`relay/daemon.py:910–1008,1806–1830`; `relay/github_io.py:685–716`; `relay/spawn.py:247`; `otto_tools/chairman_status.py:600–638`; `relay/scheduler.py:1009–1048,1277–1282`) | The beacon is relay-owned state and needs relay owner approval plus its own deploy authorization. Astra confirmed this is **not** a `P4` runtime handover: `P4` scopes runtime extraction, protocol cutover and execution-authority transfer (`dev/projects/p4-headless-runtime-and-relay-boundary/plan.md:10,29,78`), and editing the existing relay's beacon transfers no authority. This pack records the card, its acceptance and its mechanism; the relay owner implements and deploys. |
| `BC-4b` — holder actionability | **`actor-agenda` `AG-2`/`AG-3`** (`dev/projects/actor-agenda/plan.md:32–35`, planned `otto/agenda.py`, `otto/agenda_discharge.py`) | A cleared gate must produce the correct current holder's obligation independently of whether another message is posted. `actor-agenda` is `Status: queued`, `Owner: Unassigned`, and already consumes `OC-3` once as its message-trigger source (`dev/projects/actor-agenda/inputs.md:12,26,37`). **Non-blocking for noise reduction**: per cut 6, `BC-2`/`BC-3` and `BC-1` ship without it. |

Also out of this pack: `ORG-STRUCTURE.md` — not located in the Otto or Personal Relay trees, so it stays an **externally owned document reference** until its canonical repository and revision are established. No competing copy is created here.

## 7. Delivery order and evidence

```text
BC-0 baseline
    ├── BC-1 relay beacon repair ────────────────────────┐
    └── BC-2 producer + reporting contract → BC-3 ───────┤
                                                         ▼
                                                   BC-5 comparison

BC-4a shared gate facts → BC-4b Actor Agenda integration
```

`BC-0` takes the baseline first and publishes the same metrics `BC-5` compares against; deployment authorization stays **separate** from implementation approval for every card, and Astra did not independently verify the reported controller deploy freeze, so neither a relay prompt rollout nor a beacon deployment may be assumed authorized.

**Recorded baseline, for `BC-5`.** The mechanical sample in §1 is the pre-cutover denominator at this revision. `BC-5` must measure the same quantities over a matched 24-hour post-cutover sample and report realized coverage, invalid receipts, redundant posts, stale holds, untyped posts and missed obligations, with excluded or deferred wakes and unknown provenance shown **separately** rather than folded into a success rate.
