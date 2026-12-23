---
description: Contribute work already done outside a release to a release, through an issue, a fix branch and the release's normal landing.
---

# Contribute work to a release

## When to use

Work exists before anyone placed it: it was built while doing something else, and now it should ship. For a finding not yet worked on, use [Follow up](follow-up.md); for someone else's pull request, [Merge](merge.md); for a planned row or plan changing release, [Move work](move-to-release.md).

## Outcome

The work is named by one issue or plan task, placed in one release, sits on a branch whose name says what it belongs to, is visible on that release's board, and lands through the release's normal steps — integrated by the Release Lead, who takes custody as soon as it is pushed.

## Inputs

The finished commits and their proof, the release brief, its plan list, lanes and Branches table, and the open issues.

## Procedure

Find what it belongs to, move the commits to an honest branch, ask the Lead to place it, then hand its integration to the Lead, who lands it like any other fix.

## Completion

The issue or task links the branch and the proof, the release record has its Branches row, the Lead's board has its request, and the pull request into the release branch names the issue and shows, against its base, that it adds no failing test. Custody never returns to the contributor: every row ends `landed`, `carried` or `declined` in the release's standing contributions view ([release and lane delivery](otto:workstreams/release-lane-delivery#lead-owned-miscellaneous-contributions)), which reads the Lead board: nothing is typed in twice.

Enter through [Start](../../start.md). Terms follow the [glossary](otto:glossary).

## Custody

Finished work is the contributor's to prove and the **Release Lead's to integrate**. Custody transfers the moment the contributor pushes the branch or pull request and adds one row to the release's standing contributions or sweep plan (or posts the REQUEST in step 3), and it never moves back: the Lead and the release's active `fixes` or `contributions` lane own landing it, and the contributor is not asked to merge the release branch or chase CI.

- **Clean and green.** When the row's pull request is green and its declared base has not moved, the Lead merges it directly, in the order the row declares — one pull request per repository, the one others depend on first — and as a **merge commit** (`--no-ff`, never a squash), so the SHAs the other repositories were proved against stay on the release branch.
- **Moved base or red CI.** When the release branch moved under the branch (a merge conflict) or CI is red, the Lead **does not hand the row back**. The Lead, or the `fixes` / `contributions` lane on the Lead's behalf, dispatches a worker on the row: merge the release branch into the branch, resolve the conflict or the failing job by cause, re-run the branch's proof on the combined tree, and land it. Each attempt is recorded on the row's `Attempts` table, and custody stays with the Lead until the row is `landed`, `carried` or `declined`.
- **One home per release.** Every release names its standing contributions home — the REQUESTs on its Lead board, read by the release's contributions view, or, when it runs a sweep, that sweep's items board — on its first day, assigned to an active lane. The Lead's check-in advances and merges its open rows ([Check in](check-in.md)).

## Steps

1. **Find what it belongs to.** Search as [Follow up step 1](follow-up.md#procedure) does. If an included plan's own scope covers it, hand the commits to that plan's manager and stop: it lands on that plan's project branch. If a plan covers only part of it, keep the branch whole and ask the Lead in step 3 where that part lands. If it is structural enough to need a plan, file an `idea` issue. Otherwise file the issue the change answers, with the evidence and the check that proves it: a `bug` for a failure, an `observation` for something wrong, slow or awkward. A finished improvement is an `observation`, not an `idea`. Work that answers several issues takes one umbrella issue for the branch, plus a comment on each answered issue naming its commits, red test and what proves it.
2. **Branch it honestly, locally.** Cut `<release branch>/<topic>` from the release branch and merge your commits into it, unchanged: one combined branch per repository, however many issues it answers, so each repository lands once. Don't rebase: merging keeps every reviewed commit and needs no force-push ([operating contract](otto:operating-contract)). A branch named for another plan, such as `task/<P>/...`, says it is that plan's work; leave it unpushed or delete it. Prove it there: tests that fail without the change, plus the existing tests in the files it touched ([Prove and repair checks](green.md)). When the work spans repositories, run each side's tests against the other side's branch, and compare against the base with the base's own tooling so the row declares what moved.
3. **Ask for it.** Finished is not placed: it is in a release only by the release's placement decision, set by the owner or the release Lead ([Deliver an Otto release](release.md)). Post one REQUEST to the Lead on the Lead's board ([coordination](otto:workstreams/coordination)): the issue, the branch, its proof, and the placement it needs. It carries one fixed line per branch and repository, which is how the release's contributions view tracks it to landing:

   ```text
   contribution: <repository> <branch> <sha> issues: #a #b
   ```

   Post it through the workspace's declared contribution-request command, which writes those lines and the mailbox header; the body file holds the proof and the placement decision. The recorded command's own `--dry-run` prints it without posting. `<repository>` is the workspace's repository name from the local declaration, the branch is `<release branch>/<topic>`, and `<issues>` is comma-separated (`#3264,#3265`). A pull request from any other branch names the REQUEST's id in its body. The Lead rules on it within the hour — an hour without a ruling is flagged `CONTRIBUTION UNPLACED`. An agent may record the placement only when the owner asked it to; say so in the REQUEST, and the work counts as placed.
4. **Once it is placed,** push the branch; the REQUEST is its row, and a release whose home is a sweep plan records it on that plan's items board. In one pull request to the release record, refresh its Issues block and add its Branches row (role `fix #<issue>`); the check refuses a row whose issue isn't listed. Open it even while the main line is frozen; it merges after the freeze.
5. **The Lead lands it** by [Deliver an Otto release](release.md). From the push on, the Lead owns integration ([custody](#custody)): it merges the release branch in whenever the branch moves (or has a worker do it on the row), re-runs the branch's proof on that combined tree, and lands the pull requests, one per repository, each body led with that step's comparison with its base. It opens the one others depend on first (usually the lowest-level repository) and names it in the rest, merges it first and as a merge commit (`--no-ff`), not a squash, so the SHAs the other repositories were proved against stay on the release branch.
