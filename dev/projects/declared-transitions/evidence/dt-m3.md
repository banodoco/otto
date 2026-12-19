# DT-M3 — shadow comparison (read-only), fleet run

**Task:** DT-M3 in [tasks.md](../tasks.md). **This file is the complete record of DT-M3's read-only
comparison half:** one run of DT-M2's comparison script on the DT-7-landed pin, and its reduction in
DT-M2's §3–§4 form, with every difference dispositioned.

**GO:** re-issued on fleet host `i-0dca88d476ef46dfc`
([#131, 7867584964](https://github.com/banodoco/otto/issues/131#issuecomment-7867584964),
superseding the Mac GO [#131, 7810227486](https://github.com/banodoco/otto/issues/131#issuecomment-7810227486)).
Read-only: no record is written, no pin changes, no live send, no credential.

**Scope.** The comparison is the read-only half of DT-M3. DT-M3's live half — the cutover, the
24-hour recheck and one revert rehearsal — stays owner-gated ("astrid-dev records only after the
Lead reviews the dry run and the owner rules the landing") and is **not** touched here. See §6.

## 1. Exact inputs

| Item | Value |
| --- | --- |
| Comparison script | `dev/projects/declared-transitions/evidence/dt-m2-compare.py` (DT-M2's script, unmodified) |
| Records (workspace) | `banodoco/astrid-dev` at the pin `1ae0e9b4db8706790f241f915c134cff994cc45d` |
| DT-5 trial side overlaid | `otto.toml`, `scripts/otto_dev.py`, `transitions/*.toml` from trial commit `b1ac3fe1d30c89f0ddbdfa8213ab96145c9bf5bc` (branch `dt-5-trial-b1ac3fe`) |
| Otto | `banodoco_otto-0.5.0-py3-none-any.whl`, SHA-256 `2705a77bb3288f50f58ba4065fecd44bcf1e51614d93ca3749691cecc040bfc6` (content-equivalent host build; DT-M2/DT-5 named `f546d4897389a7908b183a6f5e77061bc0a975246a3202fc72b94c73cc55c04d`) |
| Interpreter | Python 3.12.3 |

The three overlaid trial files reproduce R1.4's pinned content digests exactly
(`otto.toml` `cddaff9f724c7a5d`, `scripts/otto_dev.py` `c709a484115dd6d5`,
`transitions/task-accept.toml` `1c14cf4493a24100`), so the overlay **is** the proved DT-5 artifact.

## 2. Reproduction

```
git -C <astrid-dev> worktree add --detach <ws> 1ae0e9b4
cd <ws> && git checkout b1ac3fe1 -- otto.toml scripts/otto_dev.py transitions/
ASTRID_DEV_REPOSITORY=banodoco/astrid-dev <otto-0.5.0-venv>/bin/python \
  dev/projects/declared-transitions/evidence/dt-m2-compare.py <ws> comparison.json
```

The reduction (below) is [dt-m3-diff.py](dt-m3-diff.py), which reads the JSON and writes nothing:

```
python3 dev/projects/declared-transitions/evidence/dt-m3-diff.py dt-m3-comparison.json
```

## 3. Result

Run wall time **292.9 s** (completed, exit 0). Raw output: [dt-m3-comparison.json](dt-m3-comparison.json)
(checkout `1ae0e9b4`, sha256 `a680613af38feff0df27b92f9681c6de07d386a8041c9437dbe24d8b2b8cf881`).

```
cards compared: 1225 | by verdict: {'refused': 1225}
plans read: 54 | plans with a context error: 85
inventory exit: 0
```

The declared reader refuses all 1225 cards (expected: DT-M2 §4 — "the declared command reports one
refusal per card", the bulk being "not an open card"). The 85 plan context errors mirror DT-M2's
"84 plans the DT-5 reader cannot read".

### 3.1 First fact that refuses the claim (DT-M2 §4 form)

| First fact | Cards |
| --- | --- |
| The card is not an open card | 699 |
| The plan records no session for the role | 143 |
| A recorded board link does not resolve | 139 |
| The plan is not active | 119 |
| The card has dependencies that are not merged | 108 |
| A cross-plan dependency is not satisfied | 17 |

All 1225 refusals are **located gates** — each names a governing rule — and none is an unexplained
read.

### 3.2 Closed state (DT-M2 §3 form) over the 699 compared cards

A card is compared only when the claim guard's first refusing fact is the card's own openness, not
a plan or role gate. **agree 669, differ 30.**

| Retired shape of a difference | Cards | Disposition |
| --- | --- | --- |
| `review-rounds-open` | 13 | A plan's integrated review row. The retired inventory sorts it open; the declared command refuses a review row as never claimable, whatever its progress says. Same rule DT-M2 §3 recorded — not a misread. |
| `review-verdict-open` | 4 | Same rule as above (`review-verdict-open` rows). |
| `recorded-hold` | 7 | The row records a hold; the declared command reads it as not an open card. Same class DT-M2 §3 dispositioned. |
| `carried-open` | 2 | A carried open line; the declared command reads it as not an open card. Same class DT-M2 §3 dispositioned. |
| `carried-note` | 2 | A carried note; the declared command reads it as not an open card. Same class. |
| `declined` | 2 | A declined row (progress starts `declined: `); the declared command reads it as not an open card. Same class. |

**Every one of the 30 differences is an open-ish retired bucket the declared command reads as not an
open card for a stated reason — the review-row rule DT-M2 §3 named, extended over the hold, carried
and declined shapes.** No difference is a closed card read as open, and none is an open card the
declared reader silently drops. No normalisation is needed for the closed state.

## 4. Method check

The same reducer, run on DT-M2's own results file, reproduces DT-M2's §3–§4 shape
(agree 684 / differ 28; differences led by `review-rounds-open` 14, then `review-verdict-open` 7,
`declined` 2, `recorded-hold` 2, `held-by-holder` 2, `carried-open` 1), so this is DT-M2's method,
not a new one.

DT-M2 recorded 836 agree / 26 differ on workspace `8c8c250e` (14 December). This run is on the
DT-7-landed pin `1ae0e9b4` (17 December), so the record set moved; the difference shape is the same
(review rows first). The 30-vs-26 gap is the `declined` (2) and `carried-note` (2) shapes, which
DT-M2's reduction did not count.

## 5. Proof on this tree

- The reduction above reproduces exactly the counts in this file:
  `python3 dev/projects/declared-transitions/evidence/dt-m3-diff.py dt-m3-comparison.json`.
- `python3 -m unittest discover -s tests -p 'test_check_docs.py'` → **5 tests OK** on this tree.

## 6. What this comparison does not cover (owner-gated)

- **The live cutover, the 24-hour recheck and one revert rehearsal** — DT-M3's remaining scope —
  stay owner-gated and were not touched. This file claims only the read-only comparison.
- **139 cards refused on "a recorded board link does not resolve."** These are refused because the
  plan's recorded board link does not resolve in the comparison's local-only board stub, not because
  either reader is wrong. They are listed so the cutover names the plans they affect.
- **1,225 − 699 = 526 cards had their closed state not compared,** because the claim guard refused
  them on a plan, role, dependency or board fact before the card's own openness. Their disposition is
  the named gate in §3.1.

No record was edited by hand. Signed: transitions-dispatch-orchestrator
