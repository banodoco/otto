---
description: How a workspace answers the qualification-scope binding - the candidate, required cells, baseline and cleanup obligation a bundle is checked against.
---

# Find the qualification scope

This is the `qualification-scope` binding's instruction sheet. The pack asks the
question once; **the workspace owns the answer**, which lives in
`bindings/gpu-qualification/answer.json` and is never written by the pack, by an
upgrade or by a removal.

## What the answer must say

- `candidate` — the exact build under qualification: the app, the model, the
  build revision and the image digest. Name the build rather than the branch it
  came from; a moving ref is not an identity.
- `required_cells` — the matrix that must be covered, one cell per default
  generation slot and for `h3_av`. Name each cell explicitly rather than saying
  "everything": a cell that is not required is a cell nobody will miss.
- `baseline` — the build the candidate is compared against, with its own image
  digest. It must differ from the candidate; a run that compares a build to
  itself proves nothing.
- `cleanup` — whether the run must prove it released every resource it created.
  A qualification that leaves a pod running is not a qualification.

## How the tool reads it

The declared tool reads its bundle from its declared directory (`evidence/`
under its input root, unless `--bundle` names another) and nowhere else. It
opens no socket, reads no credential and reaches no provider, so the same bytes
produce the same verdict on any machine and in any checkout depth. The bundle's
declared facts are the ones this answer approves; a bundle that disagrees with
the candidate, the cells, the baseline or the cleanup obligation is refused by
name rather than quietly qualified.

## When the answer changes

A verdict is comparable only under the same candidate and the same required
matrix. Changing a slot, adding a model or moving the baseline is a new
qualification scope: re-run the matrix, record the new bundle, and let the check
gate on the new verdict. Never edit a result to match an expected build you did
not produce.
