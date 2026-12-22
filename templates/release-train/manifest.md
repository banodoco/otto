# Manifest — Project name

**Template:** release-train

Replace the title with the project this train publishes. Keep this document beside the pack it governs, and record the frozen digest before any publication: `otto/release_train.py` reads the manifest, never rewrites it.

## Frozen

Record the digest returned by `otto.release_train.freeze` and the release graph document it binds, by digest rather than by copy. A frozen manifest is read, never rewritten: `read_manifest` refuses any later edit, because a body that no longer matches its digest is a second manifest, not a re-read one. Freeze again only as a new train, with a new digest and a new approval.

## Repositories

List every repository the train lands in: its name, its remote URL, its branch and the revision this train pins. The release graph document is the single copy of that set, so a locally forged branch is refused when the train resolves it against the remote.

## Readiness

Record the steps of the train in the order they can start, which steps are ready now, and which are blocked on which unfinished need. `ordering` derives this from the manifest's own `needs`; state the observation it was derived from rather than a second list that can drift.

## Chokepoints

Name every unfinished step that at least two other unfinished steps wait on. A chokepoint is the step to finish first, and a cycle among steps is refused rather than ordered: record what unblocked it, or the decision that removed it.

## Approval

Record the owner's approval of this exact digest: the actor, the decision and the digest. Publication is refused without it, and refused again while any declared gate — the release graph, the repo-qualified scope proof, the producer-consumer contract — reports a problem.
