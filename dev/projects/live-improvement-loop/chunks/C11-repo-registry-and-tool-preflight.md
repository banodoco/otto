# Chunk C11 — shared repository registry, unparsed-REQUEST refusal and tool-version preflight

[Plan](../plan.md) · [Tasks](../tasks.md) · [Rounds](../rounds.md) · [Chunk check rubric](../../../../templates/contribution/chunk-check.md)

**Chunk:** C11 · **Class:** complex · **Target repository:** `banodoco/otto` · **`pr_base`:** `main` · **Branch:** `loop/c11-repo-registry-preflight` · **Depends on:** [C7a](C7a-core-runtime-extract.md)

**Admission:** `ACCEPT` — receipt `chunk_sha256` `3f7f5ab7af61aa47d1e8c15f0b1d0955cef50dc54f79a7f43e1b6c01c933bbf6` bound to this page's canonical text with this line removed ([Classification](#classification)); the class, `pr_base` and rows above and below are covered.

One chunk, one page, one pull request: three ways the loop was quietly guessing — which repositories exist, which comments it understood, and whether the tools it installed actually run. The six lines below are answered in place; the classification is mechanical, not asserted.

**1. Prior art.** Searched `otto/`, `otto/runtime/` and `deploy/`: `otto/runtime/lead_digest.py::registry_board_refs` and `resolve_board_refs` already read a workspace registry's monitored boards and de-duplicate them, and `otto/dispatch_ports.py::read_command_schedule(registry, manifest, …)` reads its cadence source from the same registry — but the registry is partial and per-consumer, so there is no one declared repository list to read. `otto/boards.py` fixes the comment vocabulary (`REQUEST`, `DECISION`, `DONE`, `BLOCKED`, `_DEFAULT_ACTIONABLE_TYPES`) and `otto/cli.py` already labels an unclassified message `"unparsed"`, so the count is derivable — yet nothing refuses on it, and a REQUEST that did not classify is silently dropped. `otto/contribution.py`, `contribution_intake.py` and `contribution_auto_merge.py::_trusted_target` resolve a trusted base and read release contributions, but none gates on parse completeness. `deploy/aws/image/image.py` builds the worker image and installs tools without a version preflight, so a zero-byte shim (for example a stubbed `uv`) passes setup and fails hours later. All three additions are new.

**2. Layer home.** Core, operator image and CLI, per `otto:workstreams/building-on-otto`: the repository registry is a workspace-neutral reader (`otto/repos.py`); the contribution reader's refusal is core (`otto/contribution.py`) surfaced through `otto/cli.py`; the tool preflight is the worker image's own setup step (`deploy/aws/image/image.py`). No repository, workspace, account, ARN or endpoint is named in core; the workspace declares its own repositories and the image names its own tools. The registry feeds the existing consumers rather than replacing them, and the preflight adds no installer and no cloud fact.

**3. Lane / project home.** No new lane and no new project. The chunk is the loop's own correctness floor ([plan.md](../plan.md), standing task IL-0) and lands as rows under the existing `N` route in [tasks.md](../tasks.md). Its consumers already own their parts: [contribution automation](../../contribution-automation/plan.md), [shared GitHub reads](../../shared-github-reads/plan.md) and [multi-repo delivery](../../multi-repo-delivery/plan.md), and the worker image is [AWS worker environment](../../aws-worker-environment/plan.md).

**4. Bounded scope.** Target repository `banodoco/otto`, `pr_base` `main`, branch `loop/c11-repo-registry-preflight`, one PR. Two rows, depending on C7a. Non-goals: no new free-text parser for a REQUEST (the refusal is the point), no network credential and no live GitHub call, no change to the boards comment vocabulary, no new tool installer, no committed account ID, ARN, endpoint or secret, no release, tag or consumer pin, and no other worktree or running process.

**5. Authority and invariants.** Trusted `main` only; one writer on `otto/repos.py`, `otto/runtime/lead_digest.py`, `otto/contribution.py`, `otto/cli.py`, `deploy/aws/image/image.py` and their tests. Three hard invariants: (a) one workspace repository registry is the single source for `lead-digest`, release contributions and broker scopes — a repository it does not name is refused, never guessed, and every consumer reads the same list; (b) a contribution reader prints `unparsed REQUEST-like comments: N` and exits non-zero when `N > 0`, and it never guesses at a comment that did not classify — no brittle free-text parser is added; (c) the worker setup preflight runs `<tool> --version` and requires non-empty, tool-identifying output, so a zero-byte shim fails setup loudly rather than a job failing later. Owner gates unchanged — no spend, no publication, no release, no tag.

**6. Proof and rollback.** Focused proof: `python3 -m unittest tests.test_repo_registry tests.test_tool_preflight` green; a repository absent from the registry is refused by all three consumers and the same list reaches each; a comment that looks like a REQUEST but does not classify makes the reader print `unparsed REQUEST-like comments: 1` and exit non-zero; a zero-byte `uv` shim fails the image preflight and a real tool passes it. Rollback is one PR revert — the change is additive and inert until a consumer reads the registry or the image runs its preflight. Loop delta: the loop stops guessing its repositories, silently dropping unparsed requests and trusting unverified tools; [rounds.md](../rounds.md) records the round.

## Proposed tasks.md rows

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| C11-1 **One repository registry and unparsed-REQUEST refusal.** Add the workspace repository registry that feeds `lead-digest`, release contributions and broker scopes, refusing a repository it does not name; make the contribution reader report `unparsed REQUEST-like comments: N` and exit non-zero when `N > 0`, adding no free-text parser. | N | C7a | `otto/repos.py`, `otto/runtime/lead_digest.py`, `otto/contribution.py`, `tests/test_repo_registry.py` | `python3 -m unittest tests.test_repo_registry` green; all three consumers read one list; an unlisted repository is refused; a REQUEST-like comment that does not classify prints the count and exits non-zero. | [ ] |
| C11-2 **Tool-version preflight and chunk record.** Run `<tool> --version` in the worker image/setup and require non-empty, tool-identifying output, failing setup on a zero-byte shim; record this chunk: the six rubric lines, its rows, its classification inputs and its ACCEPT receipt. | N | C11-1 | `deploy/aws/image/image.py`, `otto/cli.py`, `tests/test_tool_preflight.py`, `dev/projects/live-improvement-loop/chunks/C11-repo-registry-and-tool-preflight.md` | `python3 -m unittest tests.test_tool_preflight` green; a zero-byte `uv` shim fails the preflight and a real tool passes it; this page classifies as `complex` and its `chunk_sha256` recomputes; `otto check` stays green in `dev/`. | [ ] |

## Record

C11 was admitted by [#566](https://github.com/banodoco/otto/pull/566) (`c3ac03b`) on 19 December 2026 as the chunk card alone, and executed afterwards as one pull request per row — both on this repository (`banodoco/otto`) and this lane (`live-improvement-loop`), so "one chunk, one page, one pull request" reads here as one pull request per row rather than one for the whole chunk, with two same-row hardening follow-ups. The rows above landed as:

| Row | Pull request | Merge | What it proved |
| --- | --- | --- | --- |
| C11-1 | [#585](https://github.com/banodoco/otto/pull/585) | `8da5e525` | One workspace repository registry (`otto/repos.py`) feeds `lead-digest`, release contributions and broker scopes from a single declared list, refusing a repository ref it does not name; the unparsed-REQUEST refusal reached its final shape in [#614](https://github.com/banodoco/otto/pull/614). |
| C11-2 | [#600](https://github.com/banodoco/otto/pull/600) | `b390a1f3` | The worker image preflights every tool with `<tool> --version` and fails closed on a zero-byte or non-identifying shim; hardened on the same row by [#608](https://github.com/banodoco/otto/pull/608) `69d2430c` (substring, type and timeout cases) and [#614](https://github.com/banodoco/otto/pull/614) `e7dac787` (coupled preflight version, opening-header-only REQUEST read); the chunk record itself is this page. |

Both rows landed after admission across four pull requests (`#585`, `#600`, `#608`, `#614`) and neither moves a pin, tag, package or consumer. This is a record edit, so the `**Admission:**` line above is re-taken over the page's current body; reproduce the receipt with the command at the foot of this page. Admission is still not activation, integration, publication or deployment authority.

## Classification

The classifier's inputs, exactly:

```toml
touched_paths = [
  "otto/repos.py",
  "otto/runtime/lead_digest.py",
  "otto/contribution.py",
  "otto/cli.py",
  "deploy/aws/image/image.py",
  "tests/test_repo_registry.py",
  "tests/test_tool_preflight.py",
  "dev/projects/live-improvement-loop/chunks/C11-repo-registry-and-tool-preflight.md",
]
repos = ["banodoco/otto"]
lanes = ["live-improvement-loop"]
deleted_lines = 0
changes_authority_or_schema = false
```

`classify_chunk` returns `complex`: `otto/repos.py`, `otto/runtime/lead_digest.py`, `otto/contribution.py` and `otto/cli.py` match `otto/**`, and `deploy/aws/image/image.py` matches `deploy/**`, the protected paths that carry the package's mechanism, its command surface and its shipped image. It is a single-repository, single-lane, additive change and it is still `complex`, which is the point of proving the class mechanically instead of arguing it.

The record cannot carry a SHA-256 of itself. The immutable chunk SHA is recorded in the `**Admission:**` line above (`chunk_sha256`), taken over this page's canonical text with the admission line removed — reproduce it with `python3 -c "import sys; from otto.chunks import chunk_sha256; print(chunk_sha256(''.join(l for l in open(sys.argv[1]) if not l.startswith('**Admission:**'))))" dev/projects/live-improvement-loop/chunks/C11-repo-registry-and-tool-preflight.md`. Any later material edit invalidates that acceptance. Admission is not activation, integration, publication or deployment authority.
