---
description: The declared projection of the required qualification matrix and its verdicts, read-only by construction and never a writable tracker.
---

# The gpu-qualification view

This is the `views.gpu-qualification` contribution. It **projects** the required
matrix — which cell is covered by which result, which build each was produced
from, and what cleanup the run owes. It is a rendering of facts the bundle and
the reader own, not a second place where those facts live.

## What it projects

- the required cells, each with the verdict the reader bound to it;
- the candidate and the baseline the run was compared under;
- the cleanup obligation and whether it was discharged;
- nothing else. No priority, no owner assignment, no score of its own.

## Why it is not a tracker

A writable matrix is a second ledger: two places record one fact, and they
drift. So the view is read-only by construction — the reader refuses a bundle
that does not agree with itself, and the view only renders the verdict the
reader produced. A cell is shown `missing`, `wrong-build`, `invalid-generation`
or `pass` exactly as the reader found it; the view never repairs or reorders it.

## Where the real state lives

The candidate and the required matrix live in the workspace's bundle and its
`qualification-scope` binding; the result of each run lives in the collector's
own `results.json`; the cleanup record lives in `cleanup.json`. The view only
reads them.

## What it must never do

- Never write, tick or advance anything — not even to "fix" a stale projection.
- Never invent a required cell, or drop one the bundle declared.
- Never show a `pass` for a cell the reader refused.
- Never present a candidate as qualified on the strength of a collector exit.
