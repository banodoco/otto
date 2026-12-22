# P1-0 readiness audit — `integrations/issue-channel/` retirement

**Status: WAIVED — superseded (owner `@peteromallet`, 22 December 2026).** The sibling-repo extraction this audit prepared is **canceled**: `banodoco/otto-issue-channel` is **not** created, and `integrations/issue-channel/` **stays in-repo** in `banodoco/otto` for Wave 0. Extraction/retirement is revisited only if `#636` later replaces it. Owner decision [`#174/7937068383`](https://github.com/banodoco/otto/issues/174#issuecomment-7937068383); Lead ACK delegating this record update to `#175` [`#174/7937338506`](https://github.com/banodoco/otto/issues/174#issuecomment-7937338506). `P1-0` is removed as a prerequisite for `P1-4+` and every downstream P1 card, and nothing under `integrations/issue-channel/` is touched or deleted. The audit below is retained as the historical readiness evidence at its base.

**Card:** P1-0 (Lead-level). **Type:** read-only readiness audit, run 21 December 2026 before the waiver; **no** file under `integrations/issue-channel/` was touched (`banodoco/otto-issue-channel` was never created), per the earlier Lead DECISION `#175/7928266965`, point 3.
**Base:** `banodoco/otto` @ `a38ae500a9e26aa2857e3b637d9939f02975e5cd` (2026-12-21).

## Claim audited

`plan.md` P1-0: *"move `integrations/issue-channel/` (0 Otto, 0 Relay callers) to a sibling repo; one-line notice to the `astrid-dev/env/dev/omp-issue.sh` owner"* and the focused proof *"No Otto or Relay caller remains; the sole reference is re-pointed"*.

## 1. Caller census — 0 Otto, 0 Relay (confirmed)

| Check | Command | Result |
| --- | --- | --- |
| Otto/Relay/framework import of the package | `grep -rnE '(from\|import)[[:space:]]+integrations' --include=*.py otto/ deploy/ tests/` | **0 matches** |
| Framework code naming the package | `grep -rn 'issue-channel' otto/ deploy/` | **0 matches** |
| Repo-wide code references outside the package itself | `grep -rn 'issue-channel' --include=*.py --include=*.sh --include=*.mjs --include=*.js .` (excluding `.git`, the package dir, and the `codebase-inventory` tooling) | **4 matches, all in one file:** `tests/test_idle_detection_experiments.py:227,230,233,268` |

The four `tests/test_idle_detection_experiments.py` hits are the string literal `source="issue-channel"` passed as a `WakeEvent(...)` fixture label (a free-text source name, not an import, subprocess call or module reference). It is the **sole reference** the focused proof names; it is a data label, so "re-pointing" it is a no-op rename of a fixture string, not a code dependency. No Relay (`personal-relay`) reference exists in this repository at the base.

Remaining `issue-channel` mentions in the repo are inventory metadata (`guidance/workstreams/codebase-inventory/tools/*`) and `dev/` project prose — neither is executable code.

## 2. Tree that would move

`integrations/issue-channel/` at `a38ae500a9e26aa2857e3b637d9939f02975e5cd`: **75 tracked files**, content digest `sha256 = 22c22b0328644ebe…` (over `sorted(path NUL blob NUL)`, see reproduction below). By extension: `.mjs` 50, `.md` 10, `.sh` 4, `.py` 4, `.ts` 2, `.json` 2, no-ext 3. By directory: `adapters/` 30, `tests/` 24, `integrations/` 11, `examples/` 3, `core/` 2, `server/` 2, root files 3.

Reproduce: `git ls-tree -r --name-only HEAD -- integrations/issue-channel | sort` and sha256 over `git show HEAD:<path>` per row.

## 3. Drafted one-line notice (to the `astrid-dev/env/dev/omp-issue.sh` owner) — not sent

> `integrations/issue-channel/` is being retired out of `banodoco/otto` into the sibling repo `banodoco/otto-issue-channel`; when that repo lands, re-point the `astrid-dev/env/dev/omp-issue.sh` hook at the new location — no action is required until then.

_(Not sent. The owner canceled the extraction on 22 December 2026 — see **Status** above — so this notice was never issued and the hook needs no change.)_

## 4. Verdict

The P1-0 preconditions held at `a38ae500a9e26aa2857e3b637d9939f02975e5cd`: **0 Otto callers, 0 Relay callers**; the single reference is a test fixture string label. `P1-0` was **ready** for the Lead to execute the extraction the moment `banodoco/otto-issue-channel` existed — but the owner canceled the extraction on 22 December 2026 (see **Status** above), so this readiness finding is now moot. This card made no code change and deleted nothing.
