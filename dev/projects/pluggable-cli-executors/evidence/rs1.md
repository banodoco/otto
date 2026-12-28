# RS1 — independent architecture sense-check of `pluggable-cli-executors` CE-1

**Verdict: `ACCEPT`** — no blocking findings; no open blockers. `CE-2` may start on its own `GO`.

**Candidate:** `banodoco/otto` `main@83364d6e99c3c06895555ad18a115354040f4772` (`83364d6e`).
**CE-1 landed via:** [PR #869](https://github.com/banodoco/otto/pull/869), merge `195cfc9e` (carrying `8a59a82` and the D1 `[delivery]` freeze `c6d12fe`).
**Stop / allowance:** `scripts/review-stops.toml` → `"pluggable-cli-executors" = { stops = ["RS1", "R"], routes = ["review — read-only independent route", …], counters = false }` (policy amendment [#988](https://github.com/banodoco/otto/pull/988)); this is the mandatory read-only sense-check the Astra ruling requires **before any seam moves**.
**Read-only worktree:** `/home/ec2-user/wt/rs1-ce1` (detached HEAD). `git status --porcelain` → only an untracked `uv.lock` from the reviewer's own test invocation and an untracked `.venv`; **no tracked file was modified, staged, stashed, committed or pushed**, and no existing test was weakened, skipped or xfailed. All ad-hoc probes were authored under `/tmp`.

## Commands run and observed results (at the candidate)

```
$ uv run --python 3.12 --with pytest --with pytest-timeout python -m pytest tests/test_executor_manifest.py -q
.........................................                                [100%]
41 passed in 0.15s

$ python3 -m unittest tests.test_executor_manifest -v     # 41 tests, OK (0.031s)
$ python3 -m unittest tests.test_strata_dag               # 15 tests, OK (4.714s)
$ git show --stat 195cfc9e    # otto/executor_manifest.py +936, tests/test_executor_manifest.py +385, tests/test_strata_dag.py ±1
$ grep -rn ExecutorPort otto/ tests/ scripts/ deploy/     # (no matches)
```

## The five Astra rulings, the §B.4 P4 join, the D1 matrix, and the CE-1-holder reconciliation

| Check | Verdict | Evidence (observed at the candidate) |
|---|---|---|
| **§A.1** trusted-executors-only / digest-as-approval-not-sandbox | **PASS** | `parse_executor_manifest` enables a pack only when the caller-supplied `ApprovedExecutors` record matches *both* `manifest_sha256` and `artifact_sha256`; an unapproved pack loads `enabled=False, key_env=()` (`test_unapproved_pack_is_disabled_and_receives_no_credentials`). `_parse_security` intersects `key_env` with `CORE_CREDENTIAL_POLICY` and refuses GitHub/fleet names first — `GITHUB_TOKEN`, `OTTO_FLEET_TOKEN`, `GH_TOKEN`, `BOGUS_TOKEN` each refused with its own message. "A PR adds a pack, never enables one" holds: enabling is the out-of-band digest record alone. |
| **§A.2** metered needs an enforceable basis; missing usage `unknown`, never `0` | **PASS** | `metered=true` with `basis=process_timeout`/`declared_budget` refused; `observable_billing` accepted. `normalise_usage(None)` → every key `'unknown'`; `receipt_scalar(None)='unknown'`, `receipt_scalar(0)=0` (`test_missing_values_read_unknown_never_zero`). |
| **§A.3** resume is custody-fenced | **PASS** | `resume_refusal` + `RESUME_REFUSALS` yield `cold-only`, `live-session`, `principal-mismatch`, `workspace-mismatch`, `executor-mismatch`, `stale-generation`, `incompatible-format` (`test_resume_refusal_matrix`). A recipe without `{session}`, without `[capabilities].supports_resume`, or without the `session` output pointer is refused. |
| **§A.4** subagents: explicit permission + inherited enforceable budget; child-attribution XOR inclusive-parent | **PASS (CE-1 portion)** | The `[capabilities]` gate is real — any flag set `true` before its probe is refused; `supports_subagents` is a known flag and stays inert. The budget-inheritance and attribution-XOR rules are the runner/receipt's job under CE-2/CE-4 (plan §A.4 enforcement home = CE-1/CE-2/CE-4); see O2. |
| **§A.5** pointers + closed core-owned reducers, zero executable pack logic | **PASS** | `REDUCER_REGISTRY` is a closed `MappingProxyType` of pure functions; `[output.pointers]` values must be JSON pointers; `[output.reducers]` roles ⊆ `OUTPUT_POINTERS` and names ∈ `REDUCERS` (`test_registry_is_closed_and_core_owned`). No module under `packs/` is imported. |
| **§B.4** P4 join — zero second `ExecutorPort` | **PASS** | `grep -rn ExecutorPort` across `otto/ tests/ scripts/ deploy/` → no matches; no second registry or runner. The join binds at `otto/executor_manifest.py` (`ExecutorManifest`, `ExecutorReceipt`) — the resolved-execution interface/receipt P4 imports. |
| **D1 `[delivery]` refusal matrix** | **PASS** | Optional `resume_argv`; `{session}` (a `RESUME_PLACEHOLDERS`-only member) refused in launch/`version_argv` and accepted only in `resume_argv`; the recipe requires the declared `supports_resume` capability **and** the `session` output pointer; empty/absent `[delivery]` = cold-only. The rejections all fire: `[delivery].live`, `[delivery].hook`, `event=…`, and the `supports_live_delivery` capability. |
| **CE-1-holder reconciliation** | **PASS** | Exactly one schema home: `SCHEMA = "otto-cli-executor/1"` declared once in `otto/executor_manifest.py`; `grep otto-cli-executor` finds only that file and its test. The D1 freeze arrived as commit `c6d12fe` **inside** PR #869's own branch — a contract amendment to the card CE-1 already owns (`inputs.md` "D1 reconciliation"), not a competing schema; the amendment did not fork it. |

## Findings

**Finding 1 — `binary` "bare executable name" contract is not enforced (path traversal / absolute path accepted).** `[non-blocking]` — P2 — confidence 0.9.
`otto/executor_manifest.py:611` (regex `_BINARY` at `:233`). The loader states `binary = "muse"  # required; a bare name, resolved by probe` and refuses with `"binary must be a bare executable name"`, but the guard is `if not _BINARY.fullmatch(binary) or " " in binary:` with `_BINARY = re.compile(r"[A-Za-z0-9._+/-]+")`, whose class includes `/` and `.`. **Independently reproduced by the orchestrator at `83364d6e`:** `binary = "../../evil"`, `"/usr/bin/sh"`, `".."` and `"muse/../evil"` each parse successfully, while `"muse"` also parses. Impact: the loading boundary accepts a relative/absolute filesystem path (including traversal) where the contract promises a bare name, so CE-2's "resolve pack id → binary by probe" would resolve an attacker-chosen path instead of refusing at load time. The error text contradicts the behaviour — unintentional and discrete.
*Disposition:* non-blocking for the frozen contract (the owner-approval **digest** record is the gate that grants credentials and is not reachable from `binary`; the resolution happens in CE-2/CE-3). **Carry to `CE-2`'s `GO`** as a contract erratum: tighten `_BINARY` to `r"[A-Za-z0-9._+-]+"` (or refuse `/` and `..`), with one refusal test.

### Non-blocking observations (P3 — no fix demanded by this gate)

- **O1** — `install.source` is only `_text`-checked, so no URL/scheme validation; acceptable for v1 given the digest pin, noted for CE-2's probe.
- **O2** — `ExecutorReceipt`'s docstring references a `child_usage` field that does not exist in the dataclass; the attribution-XOR rule is CE-2's to enforce. Documentation-only; the stale reference risks CE-2 populating a non-existent field.
- **O3** — `normalise_usage` forwards unknown keys unvalidated (known keys are strictly validated; extras pass through verbatim).
- **O4** — `load_executor_manifest` hashes newline-normalised text, not exact bytes (`read_text` → universal newlines), so a CRLF-on-disk manifest is hashed in LF form, contradicting `manifest_digest`'s "exact manifest bytes" docstring. Reachable only via CRLF checkouts; lowers to a spurious-mismatch risk, not a false accept.
- **O5** — Declared-scope surfaces not exercised by PR #869: `tasks.md` lists `otto/pack_manifest.py` (the `cli-executor` pack-kind join) and `tests/test_executor_receipts.py` in CE-1's scope, but the merge touches neither. Neither creates a second schema/registry/runner, so §B.4 still passes; **disposition:** confirm the `cli-executor` kind join lands no later than CE-2's `GO`.
- **O6** — `tests/test_strata_dag.py` was edited (the `executor_manifest` module registration) outside the "creates new files only" scope in `inputs.md`; it is a required test-registry registration on a test-only surface, not a core surface. **Disposition:** accept.

## Route and provenance

Route: **read-only independent review** (the `RS1` stop's declared route `"review — read-only independent route"`), run as a reviewer subagent with no repository writes. Model family: **DeepSeek-V4.1** (`modal-deepseek-nf/deepseek-ai/DeepSeek-V4.1-1216`). Deviations, disclosed: (1) the host has no system `pytest`, so the suite ran via `uv run --python 3.12 --with pytest --with pytest-timeout …`, cross-checked with `python3 -m unittest`; (2) that `uv run` created gitignored/untracked `.venv` and `uv.lock` in the worktree — no tracked file changed; (3) all refusal probes were authored under `/tmp`, none in the repository. Nothing in any repository was modified by the verification.

Signed: boards-hosts-orchestrator
