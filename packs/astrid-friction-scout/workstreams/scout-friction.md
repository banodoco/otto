---
description: Scout a live run's raw frictions into one deduplicated ledger, give every entry exactly one owning home, sense-check the routing twice, and hand the lanes a labelled backlog.
skill: true
---

# Scout friction

## When to use

A long Astrid run, release battle-test or fleet sweep is producing frictions faster than the plans that own them can absorb them, and those frictions are not yet filed, deduplicated or owned. Stand the capture up before the run's first blocker and repeat the harvest on a 30-60 minute cadence while it continues. A run that ends with an unfiled blocker has not finished this workstream.

The six-step procedure is ours, not a template: it is what turned two live Minkhole runs into filed, owned, red-first issues instead of a chat transcript. Use it whole.

## Outcome

One dated ledger in which every observation carries an id, a severity, a category, one primary owning home, one disposition and the proof gate that closes it, plus one labelled issue or pull request on that home's repository. Nothing is counted twice, nothing is filed nowhere, no mergeable fix is posted behind a quarantined lane, and the entries that turn out not to be bugs are recorded as such rather than filed. At run close every friction id reconciles to a filed-issue link or a written reason, and the run hands back through one addressed `type: REQUEST` rather than a broadcast.

## Inputs

The live `frictions.md` and the run's agent transcripts; read access to every repository in the run; the active releases, board lanes, plan records and lane quarantines; the routing table that names the `N`, `T` and `S` routes; and the entry schema in [the friction log](../references/friction-log.md).

## Procedure

Run the six steps in order. Steps 1 and 2 repeat while the run is live; steps 3 to 6 repeat once per harvest. The guardrails that decide the awkward cases are in the [routing matrix](../references/routing-matrix.md).

1. **Capture while the run is live.** Append one entry per friction to `frictions.md` at the moment it is hit, in the schema of [the friction log](../references/friction-log.md): id, severity, category, symptom, root cause, fix or bypass, upstream repository and file, evidence, disposition. Write the symptom as the exact command and the exact error, and the root cause as the file and line that produced it. Never reconstruct a session's frictions from memory at the end of the day: the fix or the bypass is cheapest to record while the terminal still holds it.

   - Harvest on a schedule. Every 30-60 minutes during a long run, hand the whole file to the strongest available `N` route and ask for the ledger pass only: normalise the ids, reject duplicates and aliases, and flag every entry whose root cause is still unknown. Ask for no fixes in the harvest pass; a harvest that starts editing code stops being a harvest.
   - Keep the raw entries. A harvest rewrites the schema, never the evidence: the command output, hashes, frame numbers and measured values stay exactly as captured, even when the entry is later refuted.
   - Record the cheap frictions too. A cosmetic label and a credential leak fail differently, and the cosmetic ones are what make a run feel untrustworthy to its own operators.

2. **Ground every entry against the live repositories, and file as you find, not at run close.** For each entry, read the real state of the repositories it names instead of trusting the plan that mentions them: the active releases and their lanes, the plan records that own the touched files, the open pull requests and issues that already cover the same symptom, and every lane quarantine currently in force. Record on the entry the repository, branch and commit the observation was made against. An Astrid issue is filed and deduplicated the moment the entry is grounded, so a run that ends with a grounded but unfiled entry has not finished this workstream.
   - Confirm the file, symbol and line still exist at that commit. A friction that reproduces only in a transcript is an observation, not a finding.
   - Search before filing. An open issue that already covers the symptom is an alias for this entry, not a second entry.
   - Read the quarantine list before the plan list. A plan that looks like the right owner is often exactly the one currently fenced off.

3. **Route each entry to exactly one home.** Assign one primary home per entry. The buckets below run from cheapest to most consequential, and an entry belongs to the first bucket that can honestly own it.

   - **Cross-release entries land on the single front door.** A friction that spans more than one release or lane, or that no single release owns, is filed **exclusively** on the active Astrid Initiative Lead board — the workspace-scope role Otto ships as [Initiative Lead](otto:roles/initiative-lead) and routes by [Programme triage](otto:workstreams/programme-triage) — resolved at run time from the workspace board roster (`otto board health --json`) or `personal-relay` (`relay-cli board read`, `relay-cli lead-digest`) where those are available, and verified as [banodoco/astrid-dev#5476](https://github.com/banodoco/astrid-dev/issues/5476) when they are not. Never take the board from its `board:` title prefix alone: the prefix matches neither the workspace scope nor release membership, so a board renamed for another workspace or another release still matches. Do not spray it across release or lane boards, and never write a contributor proposal into a `plans/*/inputs.md`; the front door is its one home, and every other mention is an alias that points at it.

   - **Bucket 1a: a mergeable fix.** The friction is a defect in a repository whose release is open, the fix fits inside one owner's scope, and a focused test can prove it. Split it again. `1a-i` is a real change a release lane can merge. `1a-ii` is an operator workaround that is correct precisely because it is never merged: a pin bump, an environment export, a workflow verb, a documented paid-call approval. Record `1a-ii` with the operator step that performs it and do not turn it into a merge candidate.
   - **Bucket 1b and 1c: bootstrap and fleet.** `1b` is repository bootstrap that decides whether the run is reproducible from a clean machine; `1c` is fleet behaviour on the managed worker — timeouts, artifact upload, leases, credential minting, IAM. Both go to the repository that owns the script or the worker, never to the release that happened to surface them.
   - **Bucket 2: the friction sweep, conditionally.** Frictions that only need triage and a hosted regression go to the release's friction-sweep plan, but only while that plan accepts intake. A sweep that has closed its intake gets a referral note with a date and waits; reopening it is its owner's decision.
   - **Bucket 3: an existing plan.** The friction is real but the change belongs to a plan that already owns the file. Route it there as a referral, respect that plan's single-writer seam, and express any cross-release hand-off as a one-way forward join that records the commits consumed — never as an in-place edit of the next release.
   - **Bucket 4: a new project.** Open a new project only when the entry is an unowned structural invariant that no existing plan, lane or repository owns, and say in one sentence why buckets 1 to 3 could not take it. "It feels big" is not a reason, and a new project is the most expensive outcome on the list.

4. **Sense-check the routing twice, in order.** Before anything is filed, hand the routed ledger to two independent routes in sequence. Neither is optional, and they are not the same question.

   - First `T`, the logic and bloat check: does every entry have exactly one home, is a mergeable fix hiding behind a plan that will never merge it, does the split conflate a workspace deployment with release custody, and is the ledger adding scope the run never had?
   - Then `S`, the engineering and process end-state check: does each routed change reach a state a later reader can verify — the check, the test, the owner and the proof gate that closes it — and does the routing respect ownership, single-writer seams and quarantines?
   - Fold every finding in before filing and record both verdicts on the ledger. A routing change after the sense-checks restart the sense-checks; a verdict recorded against a different split is not evidence.

5. **Execute the routed work in parallel.** File the `N`-routed work as labelled, self-contained issues on their owning repositories **as each entry is grounded, not swept up at run close**, and run the merge candidates as separate pull requests beside the records. Keep one track of records and referrals — the evidence ledger, the dated referral notes and the one addressed request — and a second track of code, and never let one carry the other's files.

   - Prove red first. A fix arrives with the failing test or command captured against the base commit, then green; a run that only shows green has not shown that the friction existed.
   - Split by ownership, not by convenience. A fix that spans a quarantined file is filed as a request, not patched around.
   - Escalate the hard ones with their evidence attached: the reproduction, the base commit, the measured numbers and the exact refusal. An escalated entry keeps its home and its id; it does not become a new entry.

6. **Hand the run back through the single front door.** Publish the ledger and the referrals where the receiving organisation actually reads them: **one** addressed `type: REQUEST` to the Initiative Lead on the front door resolved in step 3, written with the canonical header the board uses so it is machine-readable and linking every issue the pass filed. `REQUEST` is an interrupt type that wakes the Lead; a `type: NOTE` waits for the next scheduled tick, so an intake hand-off is never a `NOTE`. Cross-release findings land there and nowhere else — never a spray across release or lane boards, and never a contributor proposal written into a `plans/*/inputs.md`.

   - Name the branch, the commit, the issue ids and the quarantine status in the request. A contribution that does not state what it does not touch will be read as touching everything.
   - Post nothing to a quarantined lane, and say so explicitly in the request so the receiver does not have to check.
   - Close the pass with the ledger's own summary: what was fixed, what was filed, what was refused and what is waiting for the next harvest.
   - Expect the Lead's six receipt-backed outcomes, one per entry, and record the receipt against the entry: an **existing project** (a linked task or authorising row), a **bug sweep** (a named sweep plus an accepted row, not a referral), a **new idea** (an `idea` with its options and a recommendation, visibly pending the owner, not a scope pull request), **another workspace** (an Astrid `backlog` issue carrying `Waiting on:`, `Recheck:` and `If still stuck:` until it is usable or consciously declined), **later backlog** (a reason and the release opening it revisits at), or **close with reason** (the maintainer's fix commit and proof, a duplicate link, or a not-planned reason). `planned` is recorded only on real take-up and `claimed` only for active work; an acknowledgement is not a receipt.
   - Route immediate **harm** straight to the Release Lead through [release-contribution.md](https://github.com/banodoco/astrid-dev/blob/main/agent/shared/workstreams/release-contribution.md) even before a fix exists, and keep Lane 1 contributions on that same document. The front door is for cross-release intake, not for a blocker that is currently doing damage.

## Completion

The ledger is deduplicated and every entry has one home, one disposition and the proof gate that closes it; both sense-checks have returned their verdicts and every finding is folded in; each merge candidate is a pull request with its red-first evidence, each referral is an issue on its owning repository, and each design boundary is recorded as deliberate rather than filed; every friction id reconciles to a filed-issue link or an explicit reason, and each carries one of the six receipt-backed outcomes from the Lead; and the hand-off is one addressed `type: REQUEST` on the front door, carrying its quarantine status, rather than a broadcast. The next harvest is scheduled rather than implied.

## Cadence and stopping

A pass is cheap and a run is long, so prefer more passes over a perfect one. Stop when the ledger's open entries are all owned and either scheduled or explicitly declined — not when the file stops growing, because a run that has stopped producing frictions has usually stopped exercising the product.

## What this workstream never does

- It never merges. Routing, filing, proving and handing over are the whole job; merging belongs to the lane that owns the code.
- It never edits a plan's records as a side effect of filing a referral. A referral is a dated note that names its source, not a rewrite of another owner's task table.
- It never files a second home for an entry to keep two lanes happy. One entry, one primary home, and aliases that point at it.
- It never sprays a cross-release finding across release or lane boards, or writes a contributor proposal into a `plans/*/inputs.md`. That finding has one home, the single front door ([banodoco/astrid-dev#5476](https://github.com/banodoco/astrid-dev/issues/5476)), and every other mention is an alias pointing at it.
- It never upgrades a design boundary into a defect to make the ledger look complete. Deciding that something is deliberate is a result.
- It never posts the intake hand-off as a `type: NOTE` (which waits for the next scheduled tick instead of waking the Lead), and it never selects the front-door board from a `board:` title prefix alone.
