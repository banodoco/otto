---
description: Run the design-mode Craft Loop sidecar — a 7-field Probe Card, parallel 1-seam compression sketches, an adversarial break-test, blind cold-reads and four elegance tests that rule on seam beauty before Go.
skill: false
---

# Craft Loop — Testing for Elegance

*Evidence: Calibrated from Otto Pass 0 (@c2667fc1) + read-only Probe-Card dry run on astrid-dev (@d0eb3775).*

The Craft Loop is a **design-mode sidecar — not a fourth workstream.** It rules on whether a refactor's seams are *beautiful*: one model generating many behaviours. The loop runs *before* `Go` (Pass 0, on ≤3 pinned seams) and again *after* `P3` (the sidecar, parallel to `P4`). It writes no code in design mode, sits off the critical path, and never blocks a `P`-project merge. A ruling that generalizes graduates into a mechanical `otto check` lint.

## Why a sidecar, and not a check

Detectors find **what is present** — a cycle, a private reach, a long function. Elegance is defined against **something absent: a shorter design that does not yet exist.** Four consequences make a purely mechanical check the wrong tool:

- **Detectors are local; beauty is global** — one generating model explains many behaviours at once, and no per-file rule sees it.
- **Constraint satisfaction is not optimisation** — many ugly designs pass all nine invariants; passing them is necessary, not sufficient.
- **Goodhart bites the counts** — a per-function limit rewards *smeared complexity* (174 branches → eight 22-branch helpers).
- **Counts hide reading texture** — a screaming-hot module and a calm one can carry identical numbers.

So the loop replaces vanity scores with **named, falsifiable exit tests** and a **fixed role split**: `T` proposes (never measures) · `N` measures deterministically · `S` tries to break · a fresh `S` plus a fresh non-author `T` cold-read · `Main` applies the exit table. `T` cannot settle correctness and `S` cannot settle taste — which is what stops the loop degenerating into a bikeshed.

## The universal backbone

Seven steps, identical for every codebase:

1. **Probe Card** — `Main` fills the 7-field card below from the dossiers and the Technical Philosophy; never hand-invented, never a fresh exploration.
2. **Reading Packet** (`N`) — deterministic, ≤1,500 lines, every excerpt pinned `file:line@sha`; carries ONLY the `R1–R7` extractors the triggered questions need.
3. **Parallel 1-seam Compression Sketches** (`T`) — one call per seam, in parallel for speed (a monolithic multi-seam call stalls on output size). Each sketch writes: 1-sentence model, 1-screen core (types + main fn), branch-row accounting, before/after call sites, deleted concepts and homes, and 1 rejected alternative.
   - **Post-sketch cross-seam merge check (backstop).** After the parallel sketches, one brief `T`/`Main` read across *all* sketches at once pins the shared contracts nobody foresaw. Pass 0's isolated parallel sketches drifted into **three** different error shapes; the merge check is the safety net when the up-front pin misses one.
4. **Adversarial Break-Test** (`S`) — correctness and invariants only: hand-trace the 3 hardest real inputs per seam and every branch row; returns `HOLDS` | `HOLDS-WITH-PATCH` | `BREAKS`. An unpatched `BREAKS` auto-defers the seam. *(Pass 0's MVP: 98 seconds, caught 4 + 4 exact patches and 3 fatal model breaks before a line of code was written.)*
5. **Blind Cold-Read & Differential/Empirical Proof** — a fresh `S` plus a fresh non-author `T` from different model families read Screen 1 before *and* after; then `N` runs the Probe Card oracle for behavioural equivalence on the real corpus.
6. **4-Test Exit Table** (`Main`) — the four tests below, zero partial credit; only a recorded **owner override** can bypass them.
7. **Graduation** — a ruling that recurs on 2 jewels becomes a mechanical `otto check` lint.

## The Reading Packet extractors

`N` fills only the extractors the triggered questions fire; an extractor is a deterministic artifact, never prose.

| Extractor | Contents |
| --- | --- |
| **`R1` Reading packet** | First 60 lines verbatim per jewel, public signatures, the hottest function verbatim (≤150 LOC) or a branch skeleton (conditions kept, bodies elided). |
| **`R2` Branch-row table** *(critical)* | Every AST-extracted `predicate → action` row for the seam's dispatch functions. |
| **`R3` Vertical traces** | 2 end-to-end traces; per hop: signature, 5–15 doing lines, and the actual `repr` crossing the boundary. |
| **`R4` Caller digests** | Top 5 call sites of each public seam (±3 lines). |
| **`R5` Vocabulary map** | Crown-jewel public symbols grouped by verb/noun, with shadowed classes side by side. |
| **`R6` Knowledge-home map** | Every line in the parser, validators, docs and `otto.toml` that encodes the same fact. |
| **`R7` Shapes at rest** | Field lists of the key types crossing the seam. |

## The 7-field Probe Card

| Field | What it holds |
| --- | --- |
| **Generating claim** | The 1-sentence model from `technical-philosophy.md`. |
| **Crown jewels** | ≤8 core-boundary units ranked by centrality, churn and decision points; **≤3 for Pass 0**. |
| **Shared contracts & owner seam** | Who owns each shared type, error family and pin **before** any sketch is written — the physical form of the cross-seam pin. |
| **Triggered questions** | The top 2–3 of the fixed 6 below, chosen mechanically by how many jewels they fire on. |
| **Packet shape** | The `R1–R7` extractors the triggered questions need — and no more. |
| **Equivalence oracle** | What counts as "same behaviour", plus the real input corpus. |
| **Concept baseline `C0`** | `N`'s named list (public types, boundary fns, status/kind string sets, error and refusal families, knowledge homes, distinct public verbs) with `file:line`. |

**Scope rule.** Exclude engine-internal packs and adapters — but a **workspace's own adapter module is a first-class jewel**: a consumer workspace *is* its declaration plus the adapter modules that bind it (astrid-dev's `scripts/otto_dev.py` is its #1 unit, and it is a registered adapter).

**Owner-seam rule.** A seam is pinned by the **engine registration contract** *or* by **downstream consumers**; surface the pin itself (`otto.toml`'s four registered entrypoints and its `commit` SHA) as a first-class seam anchor.

**`C0` rule.** On a consumer workspace, `R6` runs a TOML/declaration companion scan (`[boards.types]`, `[[record_kinds]]`, `[[relation_kinds]]`, `[check_policies.*]`, `[views]`) — a `.py`-only AST walk misses the workspace's real grammar, so the Dog-food trigger under-fires. `craft_counts.py` stays in `craft/pass0/` until it is reused unchanged across ≥2 post-`P3` jewels.

## The fixed 6-row Trigger Table

| Question | Fires when | Packet |
| --- | --- | --- |
| **Compression** | high module decision points + many public names | `R1 + C0` |
| **Representation** | a function with ≥15 predicate→action rows, or string-kind dispatch | `R2` |
| **Derivation** | 1 fact encoded in ≥3 homes, or prose drift | `R6` |
| **Dog-food** | ships declarative user language while the core hand-codes the same concept | `R6 + R7` |
| **Caller-first** | consumer-exported seam with verbose/asymmetric call sites | `R4` |
| **Earn-your-keep** | 1-impl ports, pass-through layers, never-toggled flags | inventory + missing-ports |

The oracle column spans the workspace classes: **compiler** → golden IR/diagnostics; **agent runtime** → event-log replay; **UI/creative studio** → DOM/screenshot diff + scripted interaction; **data pipeline** → row/byte-equal output + idempotent rerun; and a **declared-records workspace** → `check`-output parity + generated-view byte-equality + transition `--dry-run` receipts (astrid-dev: `astrid_dev.py check`, `sync`, `golden.py`, `--dry-run`).

## Four operational elegance tests

### Test 1 — Concept-Count Delta

`N` lists `C0` with `file:line` (public named types, public boundary fns, status/kind string sets, error/refusal families, knowledge homes, distinct public verbs). `T` declares a deleted set `D` and an added set `A`. **Pass iff `|A| < |D|`** and `N`'s grep confirms every item in `D` is gone after the spike. LOC alone never counts — an abstraction must kill more concepts than it adds.

### Test 2 — Module-Level Decision-Point Delta + 100% `R2` accounting

A fixed AST counter (`if/elif`, loops, `try/except`, `match`, `BoolOp`, ternaries, comprehension `if`s; callables inside table rows still count) summed over **all touched modules** — never per-function, which would reward complexity smearing (174 branches → eight 22-branch helpers). **Pass iff the total falls** and every `R2` branch row maps to exactly one of `table row | type | rule | deleted | genuinely special`.

**Flat-DP exception.** A valid compression can delete many concepts while leaving DP ~flat (Pass 0's Seam 2: `12 → 4` concepts, ~`−2` DP). Allow flat DP **only if all four hold**:

- (i) Concept counts come from `craft_counts.py` or an independent `S` check — **never self-reported by `T`**.
- (ii) Every concept counted as deleted dies in the same card or a named card — **shims do not count**.
- (iii) `R2` accounting is 100% and `S` returns `HOLDS`/`HOLDS-WITH-PATCH`.
- (iv) DP **never rises**.

*(The 50% concept-deletion figure is provisional, fitted to `n=1`.)*

### Test 3 — Blind Cold-Reader Screen-1 Round-Trip

One fresh `S` and one fresh non-author `T` (different model families) see Screen 1 **ONLY**, before *and* after, then state the 1-sentence model and answer 3 concrete behaviour predictions scored against the oracle. **Pass iff** both score ≥2/3 right, both readers agree, the named primitives match `T`'s sentence, and the **before** screen scores *strictly worse*.

Two calibrations stop the test punishing renamed/generic AFTER screens:

- Derive the prediction questions from `R2` **behaviour rows** (e.g. *"what does a stale started from active return?"*), so they are behaviour-phrased by construction and never name a BEFORE-only renamed symbol or an off-screen data instance.
- Allow a 1-line `old → new` entrypoint header, and show the canonical default instance on Screen 1 for a vocabulary module. *(A screen that hides concrete data is a real legibility defect.)*

**A calibrated question that still scores `0/3` is a real FAIL.**

### Test 4 — Caller Ergonomics + Differential/Empirical Proof

- **(4a)** Rewritten `R4` top-5 call sites are ≤ before in lines and tokens, add no new internal imports, and sibling calls share argument order and verb.
- **(4b)** The Probe Card oracle proves equivalence across the real corpus (`otto/dev`, `astrid-dev`, `astrid-marketing`, `2nd-RM`, art org).

**4a is exercised in Pass 0; 4b is kept, not yet exercised** — design-mode Pass 0 writes no code, so it uses `S` hand-traces, and the post-`P3` spikes run 4b.

## Pass 0 vs the post-`P3` sidecar

- **Pass 0 (now, design mode).** 1 round, 0 code, on **≤3 pinned seams**, pre-`Go` — because Invariant 8 freezes adopted seams, and seam beauty cannot wait. It rules on the seam-shaping algebras (grammar-as-data, one outcome type, transitions dog-food) and hands `Main` a `craft-pass0.md` packet with an `ADOPT` / `DEFER` / `DECLINE` choice per seam, plus a **Meta Section** recording which tests actually changed a decision.
- **Post-`P3` sidecar.** `craft/craft-ledger.md` lives **outside `--lane-dir`** (so `verify_lane.py` stays untouched), runs **parallel to `P4`** on throwaway spike branches, and lands `ADOPTED` rows as cards **inside the existing owning projects** — never as a new project.

## Eight anti-bloat guardrails

1. **Hard scope:** ≤8 crown jewels (≤3 Pass 0); never engine-internal packs/adapters.
2. **Hard rounds:** 1 for Pass 0, ≤2 per jewel; reopening requires a new packet at a changed SHA.
3. **Net-negative concepts** (`|A| < |D|`) or nothing.
4. **Mechanical adoption:** all 4 tests plus `S` `HOLDS` or `HOLDS-WITH-PATCH` (with the patch applied); `Main` may decline; only an owner override can force adoption.
5. **Off the critical path:** never blocks a `P`-project merge.
6. **Freeze after adoption:** no second beautification pass in the same release.
7. **Graduate or stop:** recurs on 2 jewels → an `otto check` lint; 2 jewels `DECLINED` in a row → stop the loop for the release.
8. **Zero 0–100 scores, ever.**
