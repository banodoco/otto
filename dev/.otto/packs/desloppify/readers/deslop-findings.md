---
description: The selected pack reader that normalises pinned Desloppify output into read-only finding records and binds each one to a stable Otto task identity.
---

# The deslop-findings reader

This is the `readers.deslop-findings` contribution. It is the **only** thing a
selected `desloppify` pack hands Otto: normalised facts. It is a reader, not a
writer, an authority or a dispatcher.

## What it reads

The pinned structured output named by the pack's declared tool — the `scan` and
`report` documents under the state directory the caller declares. Never an ambient
`.desloppify` directory, never a live provider, never the network.

## What it emits

One read-only record per finding, carrying:

- the **full source identity**, namespaced by repository and detector
  (`<repo>:<detector>`), so two detectors reporting one path are two findings;
- `path`, `symbol`, `zone`, `severity` and the state the finding is in
  (`open`, `fixed` or `wontfix`);
- nothing about order, priority, ownership or dispatch — those are decisions,
  and decisions are not facts.

## What it must never do

- **Tick a card.** A reader never writes `tasks.md`; only a guarded Otto intake
  transition admits a finding, and only `otto task queue` dispatches.
- **Bind identity loosely.** A bare path or a bare detector name is not an
  identity. An ambiguous match is refused by name rather than resolved by
  picking one.
- **Collapse `wontfix` into `fixed`.** An accepted risk stays visible: it
  resolves the objective score and lowers the strict score, and the reader
  reports both rather than a single softer number.
- **Re-score under a different scope.** Two runs are comparable only under the
  same tool identity and the same policy; the reader reports the identity it
  read under so a caller can tell.
