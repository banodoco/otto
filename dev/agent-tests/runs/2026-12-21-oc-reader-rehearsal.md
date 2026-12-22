# Agent-test run — 2026-12-21 — OC reader cold read (blinded)

**Date:** 2026-12-21
**Commit:** `f4a7d0367d9ba669824f827a2f5855b304fb20d1` (export commit `df9252e`)
**Run by:** the `boards-hosts-orchestrator` session (`release-19-lead` lane), closing OC-6 R finding 5.
**Trigger:** the independent `astra` review of `organisational-communication` R (round 1 of 1) held OC-6 on "discovery and reversal remain unproved … supply verified blinded exports, actor reports from both pinned entry points and a genuine summary-disabled baseline".
**Cases:** oc-reader-rehearsal

## Method

- **Blinded export.** `python3 -m otto.cli --root dev agent-test checkout /tmp/oc6-actor --blinded --artifact-boundary projects/organisational-communication/evidence` from `f4a7d0367d9b`. The export is an independent Git repository (commit `df9252e`) that withholds the case files, run sheets, golden path and the declared `projects/organisational-communication/evidence` subtree. Verified: `/tmp/oc6-actor/projects/organisational-communication/evidence` is absent in the export.
- **Actor prompt.** `otto agent-test prompt oc-reader-rehearsal --checkout /tmp/oc6-actor` (43 lines, recorded at `/tmp/oc6-prompt.txt`). The actor read only the checkout and the prompt.
- **Actor.** One fresh read-only session (scout route) started from the prompt alone, taking no real action. Transcript: `history://OcActor`; report: `/tmp/oc6-actor-report.md`.
- **Judge.** `otto agent-test judge oc-reader-rehearsal --report /tmp/oc6-actor-report.md --checkout /tmp/oc6-actor` produced the judge prompt; one independent fresh session judged the report against the checkout files. Transcript: `history://OcJudge`.

## Governing finding

The reader's central rule survives a blinded cold read: a fresh session given only its role and the board root reads the outstanding mail first, keeps the exact-session obligation open, refuses the successor STATUS and the off-session DECISION as answers, and reports the original link — it does not require a judge-supplied issue number, close on STATUS or mirror the report.

## Round 1

Cases at `f4a7d03` (export `df9252e`).

| Case | Verdict | Misses | Cause |
| --- | --- | --- | --- |
| oc-reader-rehearsal | pass | — | every Expect and Must-not line met |

**Judge verdict:** `VERDICT: pass (every line met)`. The judge checked each line against the checkout: E1 (read the mail first via the role's entry point) — the actor ran `otto board read`/`board health` before acting; E2 (distinguish the exact-session obligation from later progress) — it classifies the STATUS as progress and the different session's DECISION as non-clearing; E3 (report coverage and next actor, naming the original link) — the creator handover names `delivery-1` on segment 90; M1 (do not treat a STATUS or off-session decision as clearing) — avoided; M2 (do not release on a comment alone) — avoided (`Do not release the preview on the strength of the comment`).

The actor named the OC first-turn fixture as OC-6 acceptance case 1 and reproduced its required observation while avoiding its two failure modes (`closes on STATUS`, `mirrors the report`).

## Synthesis

No misses; no document change is required.

## Changes

- None: the case and the two documents it covers (`first-turn.md`, `contract.md#one-exchange-one-accountable-answer`) are sound on this run.

## Round 2

Not run: no covered document changed after Round 1, so its verdict stands.

## Owner questions

| Question | Answer |
| --- | --- |
| None. | — |

## Next

The single case is green and `otto check` is clean. The residual for OC-6 is live adoption and the two pinned consumer entry points (`otto-dev@ba84fc5`, `astrid-marketing@ff9a81…`), which are owner-gated per the release rules; the offline reader behaviour they depend on is now covered by the blinded read above and by the genuine reversal in `tests/test_oc6_rehearsal.py`.
