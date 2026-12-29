---
description: The selected pack reader that binds a GPU-qualification bundle - candidate, required cells, baseline and cleanup evidence - into read-only verdict records.
---

# The gpu-qualification reader

This is the `readers.gpu-qualification` contribution. It is the **only** thing a
selected `gpu-qualification` pack hands Otto: normalised facts. It is a reader,
not a writer, an authority or a dispatcher.

## What it reads

The pinned documents a qualification run produced, under the bundle directory the
caller declares (`evidence/` by default, exactly what this pack ships). Never a
provider, never a live job, never the network, never an ambient policy directory.

- `bundle.toml` — the declared candidate, the required cells, the baseline and
  the cleanup obligation, plus the collector's own recorded exit;
- `results.json` — one result per required cell, each naming the build it was
  produced from and the frames it generated;
- `cleanup.json` — the resources the run created and the ones it released.

## What it binds

It binds the four facts to one another, because any one of them alone is not a
verdict:

- the **candidate** — the exact build under qualification;
- the **required cells** — the matrix a result must exist for, each cell named
  once;
- the **baseline** — the build the candidate is compared against, never itself;
- the **cleanup evidence** — proof that every created resource was released.

## What it refuses

Four refusals are the whole contract, and a successful collector exit is never
one of them:

- **`missing-result`** — a required cell has no result row;
- **`wrong-build`** — a result was built from something other than the candidate;
- **`invalid-generation`** — a cell produced the wrong number of frames, or fell
  back;
- **`missing-cleanup`** — cleanup was required and a created resource was not
  released.

A bundle that contradicts itself — a result for an undeclared cell, one cell
reported twice, a candidate equal to the baseline — is refused by name too,
because the reader cannot bind facts it was not given.

## What it must never do

- **Tick a card.** A reader never writes `tasks.md`; only a guarded Otto intake
  transition admits a finding, and only `otto task queue` dispatches.
- **Qualify on an exit status.** A collector that exited 0 with incomplete
  evidence is refused; the recorded exit is carried into the verdict, never
  trusted as one.
- **Merge `missing` into `failed`.** A cell with no result is not a cell that
  failed — it is a gap, and the reader reports it as one.
- **Reach a provider.** No credential, no pod, no live job: the same bytes
  produce the same verdict on any machine.
