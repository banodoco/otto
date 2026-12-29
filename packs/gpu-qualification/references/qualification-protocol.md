---
description: The declared GPU-qualification protocol - the evidence bundle format, the four refusals, and why a collector exit is never a verdict.
---

# The GPU qualification protocol

This is the `references/qualification-protocol.md` record. It fixes the bundle
format the reader reads and the four refusals it owes, so a workspace can author
evidence the reader will accept without guessing.

## The bundle

A bundle is one directory (default `evidence/`) holding three declared
documents:

| Document | Holds |
| --- | --- |
| `bundle.toml` | the candidate, the required cells, the baseline, the cleanup obligation and the collector's recorded exit |
| `results.json` | one result per required cell — the build, the frames generated and whether it fell back |
| `cleanup.json` | the resources the run created and the ones it released |

`bundle.toml` declares the matrix with a `required` list; every cell in it must
appear exactly once in `results.json`. The candidate and the baseline must name
different builds — a run that qualifies a build against itself is refused.

## The four refusals

| Code | Raised when |
| --- | --- |
| `missing-result` | a required cell has no result row |
| `wrong-build` | a result was built from something other than the candidate |
| `invalid-generation` | a cell generated zero or the wrong number of frames, or fell back |
| `missing-cleanup` | cleanup was required and a created resource was not released |

Two binding guards sit beside them, because the reader cannot normalise a bundle
that contradicts itself: a result for an **undeclared cell**
(`undeclared-result`), one cell reported **twice** (`duplicate-result`), and a
candidate equal to the baseline (`baseline-conflict`).

## Why a collector exit is never a verdict

A collector exits `0` when its process finished — not when its evidence is
complete. A run that produced three of four cells, built one result from a stale
revision, generated a fallback instead of the requested render, or left a pod
running can still exit `0`. The reader therefore records the collector's exit
**into** the verdict and refuses the four gaps above regardless of it. The only
thing an exit `0` proves is that the process stopped.

## Severity and scope

A verdict is comparable only under the same candidate and the same required
matrix. Moving a slot, adding a model or changing the baseline is a new scope: a
fresh bundle, a fresh verdict, and a check that gates on the new one. Never edit
a result to match an expected build you did not produce.
