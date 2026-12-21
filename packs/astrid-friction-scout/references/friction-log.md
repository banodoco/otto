---
description: The canonical entry schema, non-bug tags and deduplication rules for a live friction log, so one pass of the scout pipeline can trust it.
---

# Friction log

The live log is the input to every later step, so its shape is fixed here rather than improvised per run. One file per run, one entry per friction, appended at the moment the friction is hit.

## Entry schema

Nine fields, in this order. A field that is genuinely unknown says so — `unknown` plus what would have to be run to find out — and is never left blank, because a blank is indistinguishable from an omission.

| Field | What it holds |
| --- | --- |
| `id` | `F<n>` for a product or behavioural friction, `H<n>` for host and fleet, `P<n>` for pre-flight and process, `B<n>` for a post-run finding. Ids are allocated once and never reused. |
| `severity` | `BLOCKER`, `MAJOR`, `MINOR`, `COSMETIC` or `INFO`, plus the status in parentheses: `fixed`, `fixed in place`, `operator pin`, `open`, `auditing`. |
| `category` | One of `bug`, `structural_gap`, `design_boundary`, `agent_mistake`, `external`. |
| `symptom` | The exact command and the exact error or observed result. No paraphrase, no summary. |
| `root_cause` | The file and line that produced it, with the mechanism in one sentence. |
| `fix_or_bypass` | What was done, in the order it was done, including the workaround that was rejected. |
| `upstream_repo_file` | Every repository and file that must change, `owner/repo` style, even when the fix is filed elsewhere. |
| `evidence` | Command output, hashes, frame numbers, measured values, run ids and log paths. This is what a later reader checks instead of re-running the run. |
| `disposition` | `filed <url>`, `referred <plan>`, `operator pin`, `duplicate of <id>`, `refuted`, `design boundary` or `held for next harvest`. |

A captured entry looks like this:

```markdown
## F2 — `astrid cloud_tools --help` crashes with `ModuleNotFoundError: No module named 'modal'` (BLOCKER, fixed)
- **Symptom:** every `astrid cloud_tools` subcommand, including `--help`, exits with an
  unstructured traceback (`original_type: ModuleNotFoundError`, `No module named 'modal'`).
- **Root cause:** `packs/cloud_tools/cli.py:27` eagerly imports `modal_worker`, which imports
  `modal` at top level (`modal_worker.py:49`); the pack's graceful refusal at `cli.py:128-137`
  is therefore unreachable.
- **Fix/bypass:** installed `modal[api-proxy-support]==1.7.0` into the release venv by hand.
- **Upstream:** `banodoco/astrid-agent` — `astrid/packs/cloud_tools/cli.py`,
  `astrid/packs/cloud_tools/modal_worker.py`, `pyproject.toml`.
- **Evidence:** `astrid/dev#5282`, exit 1 traceback in `/tmp/action-r18-work/logs/cloud-tools.log`.
- **Disposition:** filed banodoco/astrid-agent — merge candidate, gated on the owning plan.
```

## Non-bug tags

Most of what a long run produces is not a defect. Tag it, keep the evidence, and do not file it.

- `design_boundary` — the behaviour is deliberate and documented: a machine ceiling, a payload cap, a host-only approval path, an import-first verb. Record where it is documented and what the operator is expected to do instead.
- `refuted` — the observation looked like a bug and is not. Record the exact reason it is not, because the same observation will be made again by the next agent, and a refutation with a reason is what stops the second filing.
- `agent_mistake` — the friction was caused by the agent's own procedure, not by the product. Fix the brief or the skill and record which one; these are the cheapest high-value entries in the log.
- `external` — the cause sits outside every repository in the run: a harness, a hosted model, a third-party library. Name the owner and keep the entry, but do not open it as a product issue.

## Deduplication and aliases

The same friction is observed from several angles in one run, so the count of entries is a count of *distinct* frictions, not of sightings.

- **One id per friction.** A second sighting appends evidence to the existing entry; it does not allocate a new id.
- **Aliases are declared, not implied.** When two ids turn out to name the same friction, one becomes the canonical id and the other is recorded as an alias in a single alias line on the ledger: `H2-F1 ≡ H3-F2`. The alias line is what makes the arithmetic checkable.
- **Closed arithmetic.** The ledger states its own total and the sum that produces it, so a reader can add up the classes and get the same number. A count that cannot be re-derived is treated as wrong.
- **Search before allocating.** Grep the log for the symptom's key phrase and for the file the root cause names. A two-minute search is cheaper than an alias line and much cheaper than two owners fixing one thing.
- **A closed issue is not a duplicate.** An issue closed as fixed whose friction reproduces is a recurrence: reference the original, and let the owning plan decide whether to reopen it or file the recurrence. Never silently file a fresh id.

## Fields the harvest may rewrite

The harvest normalises ids, merges aliases, sharpens categories and fills dispositions. It never rewrites `symptom`, `root_cause`, `evidence` or `upstream_repo_file`: those four are the record of what was actually observed, and a harvest that edits them has destroyed the only evidence the run produced.
