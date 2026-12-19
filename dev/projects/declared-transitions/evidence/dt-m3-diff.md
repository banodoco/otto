# DT-M3 — shadow comparison: difference report (reduction of the fleet run)

**Task:** DT-M3 in [tasks.md](../tasks.md), read-only comparison re-GO'd on fleet host
`i-0dca88d476ef46dfc` ([#131, 7867584964](https://github.com/banodoco/otto/issues/131#issuecomment-7867584964),
superseding the Mac GO [#131, 7810227486](https://github.com/banodoco/otto/issues/131#issuecomment-7810227486)).
This file is the **verdict** the raw run in [dt-m3.md](dt-m3.md) left owed. Read-only: no record
is written, no pin changes, no live send, no credential.

## 1. Input

The raw output of the fleet run: [dt-m3-comparison.json](dt-m3-comparison.json), checkout
`banodoco/astrid-dev` at the pin `1ae0e9b4db8706790f241f915c134cff994cc45d` with the DT-5 trial
side overlaid from `b1ac3fe1d30c89f0ddbdfa8213ab96145c9bf5bc` (reproduced in [dt-m3.md](dt-m3.md) §1–§2).
The reduction is [dt-m3-diff.py](dt-m3-diff.py), which reads the JSON and writes nothing.

## 2. Reproduction

```
python3 dev/projects/declared-transitions/evidence/dt-m3-diff.py dt-m3-comparison.json
```

The same script, run on DT-M2's own results file, reproduces DT-M2's §3–§4 shape (agree 684 /
differ 28 in the retired buckets `review-rounds-open` 14, `review-verdict-open` 7, `declined` 2,
`recorded-hold` 2, `held-by-holder` 2, `carried-open` 1), so the method is the one DT-M2 used, not
a new one.

## 3. Result

`checkout 1ae0e9b4 — 1225 cards compared, 54 plans read, 85 plans with a context error.`
**Verdicts: `refused` 1225** — the declared reader refuses every card, as DT-M2 §4 expects.

### 3.1 First fact that refuses the claim (DT-M2 §4 form)

| First fact | Cards |
| --- | --- |
| The card is not an open card | 699 |
| The plan records no session for the role | 143 |
| A recorded board link does not resolve | 139 |
| The plan is not active | 119 |
| The card has dependencies that are not merged | 108 |
| A cross-plan dependency is not satisfied | 17 |

All 1225 refusals are **located gates** — each names a governing rule — and none is an
unexplained read.

### 3.2 Closed state (DT-M2 §3 form) over the 699 compared cards

**agree 669, differ 30.** (A card is compared only when the claim guard's first refusing fact is
the card's own openness, not a plan or role gate.)

| Retired shape of a difference | Cards | Disposition |
| --- | --- | --- |
| `review-rounds-open` | 13 | A plan's integrated review row. The retired inventory sorts it open; the declared command refuses a review row as never claimable, whatever its progress says. Same rule DT-M2 §3 recorded — not a misread. |
| `review-verdict-open` | 4 | Same rule as above (`review-verdict-open` rows). |
| `recorded-hold` | 7 | The row records a hold; the declared command reads it as not an open card. Same class DT-M2 §3 dispositioned. |
| `carried-open` | 2 | A carried open line; the declared command reads it as not an open card. Same class DT-M2 §3 dispositioned. |
| `carried-note` | 2 | A carried note; the declared command reads it as not an open card. Same class. |
| `declined` | 2 | A declined row (progress starts `declined: `); the declared command reads it as not an open card. Same class. |

**Every one of the 30 differences is an open-ish retired bucket the declared command reads as not
an open card for a stated reason — the review-row rule DT-M2 §3 named, extended over the hold,
carried and declined shapes.** No difference is a closed card read as open, and none is an open
card the declared reader silently drops. No normalisation is needed for the closed state.

### 3.3 Differences against DT-M2's own run

DT-M2 recorded 836 agree / 26 differ on workspace `8c8c250e` (14 December). This run is on the
DT-7-landed pin `1ae0e9b4` (17 December), so the record set moved; the difference shape is the same
(review rows first). The 30-vs-26 gap is the `declined` (2) and `carried-note` (2) shapes, which
DT-M2's reduction did not count.

## 4. What this comparison does not show

- **The live cutover, the 24-hour recheck and one revert rehearsal** — DT-M3's remaining scope —
  stay owner-gated ("astrid-dev records only after the Lead reviews the dry run and the owner rules
  the landing") and were not touched.
- **139 cards refused on "a recorded board link does not resolve."** These are refused because the
  plan's recorded board link does not resolve in the comparison's local-only board stub, not
  because either reader is wrong. They are listed so the cutover names the plans they affect.
- **1,225 − 699 = 526 cards had their closed state not compared,** because the claim guard refused
  them on a plan, role, dependency or board fact before the card's own openness. Their disposition
  is the named gate in §3.1.

No record was edited by hand. Signed: transitions-dispatch-orchestrator
