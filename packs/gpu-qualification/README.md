---
description: The GPU qualification example pack - an offline evidence reader that binds candidate, required cells, baseline and cleanup into one verdict, plus a check and a binding.
---

# GPU qualification (example pack)

This is the second example pack (`PK-26`, route `N`). It turns the evidence a
GPU qualification run already produces into **one read-only verdict** a check
can gate on: the candidate's build, the required matrix, the baseline it is
compared against and the cleanup record it owes.

Per the pack-integration contract this pack ships **declared data and guidance
only**. Nothing here activates until a workspace names `gpu-qualification` in its
own `[[packs]]` selection, and even then nothing here runs code, reads the
network, spends money, ticks a task or adopts itself.

## What selecting it contributes

| Kind | Contribution |
| --- | --- |
| Reader | `gpu-qualification` — binds candidate, required cells, baseline and cleanup into read-only verdict records |
| View | `gpu-qualification` — the read-only projection of the required matrix and its verdicts |
| Tool | `gpu-qualification` with operations `verify`, `report` |
| Check | `qualification-complete` — a `provider_call` gate, floor `100.0` |
| Binding | `qualification-scope` — the workspace answers its own candidate, cells, baseline and cleanup obligation |

`applies_to = "*"`: GPU qualification is a **universal** pack, so any
organisation template may host it. It fails closed on a host that does not
provide the `checks` capability rather than switching on a template name. It is
**stacked**: it requires the `delivery` base pack, which is resolved and checked
but never auto-activated.

## The declared tool, offline by construction

`tools/gpu-qualification` is a declared, not-a-passthrough executable. It opens
no socket, reads no credential, installs no timer and reaches no provider: it
reads its declared bundle directory and writes only the `--out` paths it is
given.

```
otto tool gpu-qualification verify --out .otto/checks/gpu-qualification/qualification-complete.json
otto tool gpu-qualification report --out gpu-qualification-report.json
```

`--input-root` (default `.`, the workspace root) is the only directory a granted
run is scoped to, and `--bundle` names the bundle directory *inside* it (default
`evidence/`, which is exactly what this pack ships). The canonical run above
reads `evidence/` beside `otto.toml` and records its result where `otto check`
reads it.

Running it needs a matching **ref-only trust grant** in `.otto/trust.toml`
naming `gpu-qualification`, the pack id, the pack's exact `sha256` and the
executable. The runner refuses an ungranted tool, an undeclared operation and
byte-mismatched bytes before any process is created.

Standalone (no grant needed, still offline):

```
python3 packs/gpu-qualification/tools/gpu-qualification verify --root packs/gpu-qualification
```

Inputs, relative to the bundle directory: `bundle.toml` (the declared candidate,
required cells, baseline and cleanup obligation), `results.json` (one result per
required cell) and `cleanup.json` (the resources created and released). Exit
status is `0` qualified, `2` usage error and `4` refused, with the reason always
reported. `--bundle` is refused when it is empty, absolute or climbs out with
`..`, so no argv can read a directory the run never declared.

## The four refusals, and why an exit status is not one

The reader refuses the evidence — whatever the collector's own exit says — when:

1. a required cell has **no result** (`missing-result`);
2. a result was built from **something other than the candidate** (`wrong-build`);
3. a cell produced the wrong number of frames, or fell back (`invalid-generation`);
4. cleanup was required and a created resource was **not released** (`missing-cleanup`).

A collector that exited `0` with a missing result, a wrong build, an invalid
generation or a missing cleanup is still refused: the recorded exit is carried
into the verdict, never trusted as one.

## What is deliberately absent

No `otto/**` core change, no adoption in this repository's `otto.toml`, no
`tasks.md` tick, no pin, no tag, no publication, no provider call and no live
job. The pack declares; a workspace adopts.
