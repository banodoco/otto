# P1-0 readiness audit — `integrations/issue-channel/` retirement

**Card:** P1-0 (Lead-level, runs at `Go`). **Type:** read-only readiness audit; **no** file under `integrations/issue-channel/` is touched, and the tree is **not** deleted until `banodoco/otto-issue-channel` exists and holds the extracted bytes (Lead DECISION `#175/7928266965`, point 3).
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

## 3. Drafted one-line notice (to the `astrid-dev/env/dev/omp-issue.sh` owner)

> `integrations/issue-channel/` is being retired out of `banodoco/otto` into the sibling repo `banodoco/otto-issue-channel`; when that repo lands, re-point the `astrid-dev/env/dev/omp-issue.sh` hook at the new location — no action is required until then.

## 4. Verdict

The P1-0 preconditions hold at `a38ae500a9e26aa2857e3b637d9939f02975e5cd`: **0 Otto callers, 0 Relay callers**; the single reference is a test fixture string label. `P1-0` is **ready** for the Lead to execute the extraction the moment `banodoco/otto-issue-channel` exists. This card makes no code change and deletes nothing.
