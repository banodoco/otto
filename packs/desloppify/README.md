---
description: The flagship Desloppify example pack - one optional coordinator role, two workstreams, four rolling fences, an offline scan tool and a monotonic objective-score ratchet.
---

# Desloppify (example pack)

This is the flagship example pack (`PK-14`, route `X`). It combines
desloppify's CLI tooling with Astrid-grade multi-agent coordination: four rolling
slots, red-first checks, `N -> X -> S` escalation, `attempts/<item>.md`
dossiers, a wide comparison every four merges, governed parallel
`investigation_batches` blind reviews and a monotonic `objective_score` ratchet.

Per owner decision D-2 this pack ships **declared data and guidance only**.
Nothing here activates until a workspace names `desloppify` in its own
`[[packs]]` selection, and even then nothing here runs code, reads the network,
spends money, ticks a task or adopts itself.

Upstream: <https://github.com/peteromallet/desloppify>. This pack records the
repository it descends from and never a fabricated commit; the pin is recorded
by the adopting workspace's `[[packs]]` entry at adoption (PK-15), not here.

## What selecting it contributes

| Kind | Contribution |
| --- | --- |
| Role (optional) | `sweep-coordinator` — a delegation inside the existing Orchestrator/Manager/Worker permissions |
| Workstreams | `desloppify-triage`, `desloppify-sweep` |
| Reader | `deslop-findings` — normalises pinned output into read-only finding records |
| View | `deslop-board` — the read-only projection of the four fences |
| Board | `deslop-sweep` — four rolling fences, one guarded transition each, `writable = false` |
| Obligation | `deslop-sweep-due` (`weekly`, role `sweep-coordinator`, cleared by `sweep-item-landed`) |
| Tool | `desloppify` with operations `scan`, `report`, `board` |
| Check | `objective-score` — a `direction = "raise"` ratchet, floor `84.0` |
| Binding | `deslop-policy` — the workspace answers its own scoring scope |

`applies_to = "*"`: Desloppify is a **universal** pack, so any organisation
template may host it. It fails closed on a host that does not provide the
`releases`, `checks` and `boards` capabilities rather than switching on a
template name. It is **stacked**: it requires the `delivery` base pack, which is
resolved and checked but never auto-activated.

## The declared tool, offline by construction

`tools/desloppify` is a declared, not-a-passthrough executable. It opens no
socket, reads no credential, installs no timer and reads no ambient
`.desloppify` policy: it reads its declared state directory and writes only the
`--out` paths it is given.

```
otto tool desloppify scan   --out .otto/checks/desloppify/objective-score.json
otto tool desloppify report --out desloppify-report.json
otto tool desloppify board  --out desloppify-board.json
```

`--input-root` (default `.`, the workspace root) is the only directory a granted
run is scoped to, and `--state` names the state directory *inside* it (default
`state/`, which is exactly what this pack ships). The canonical run above reads
`state/` beside `otto.toml` and records its result where `otto check` reads it.

Running it needs a matching **ref-only trust grant** in `.otto/trust.toml`
naming `desloppify`, the pack id, the pack's exact `sha256` and the executable.
The runner refuses an ungranted tool, an undeclared operation and byte-mismatched
bytes before any process is created.

Standalone (no grant needed, still offline):

```
python3 packs/desloppify/tools/desloppify scan --root packs/desloppify
```

Inputs, relative to the state directory: `policy.toml` (the declared scope),
`findings.json` (the ledger), `board.toml` (the projected board) and
`items.json` (the sweep items). Exit status is `0` ok, `2` usage error and `4`
refused, with the reason always reported. `--state` is refused when it is empty,
absolute or climbs out with `..`, so no argv can read a directory the run never
declared.

## The measured ratchet baseline

`.otto/ratchet.toml` records one floor for `(desloppify, objective-score)`. The
value **84.0** was measured by running the tool against the state this pack
ships — never assumed — and the test that proves it measures it again rather
than reading this paragraph.

## The four refusals the board proves

The projected board refuses, by name: a board that declares itself writable, a
transition with no guard, a progression that is not one contiguous guarded chain
from `triaged` to the single terminal `landed`, and more open items than the
declared rolling slots.

## What is deliberately absent

No `otto/**` core change, no adoption in this repository's `otto.toml`, no
`tasks.md` tick, no pin, no tag, no publication and no live authority. The pack
declares; a workspace adopts.
