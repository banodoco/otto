# DT-7 recovery PR evidence — astrid-dev board writer restored

**Task:** DT-7 recovery (records GO #131/7819171177, reissued; Lead ruling
#174/7817138845 item 1). Prepared and held ready to merge until the owner
approves (astrid-dev issue 2696); the dispatcher merges nothing.

## Pull request

- banodoco/astrid-dev#5073 "Recover the board writer: pin back to
  bea16be4 (DT-7)", head
  `855d3e11c585b5e7f871ac345b08a8bacedd4d26`, base main
  `4ea7c93d50b0010455bb1e5ab22e14e2f72a49a6` (read before branching).
- Opened by the dispatcher from a scratch clone; opened 2026-12-17
  ~21:35Z (first push) / superseding heads 23:12Z and 00:18Z.

## Changes (exactly the directed restoration, plus regenerated views)

1. `otto.toml`: `[otto] commit` `31249c4d…` → `bea16be4712545516aba154361527b965ca00f13`.
   Blob `aeb17ccdc7aebe4933733fb448053e9b2a154526` (matches the
   Release-17 verified expected blob).
2. `scripts/otto_dev.py`: request block restored to its `592b792`
   content by content, not whole-file: `_dev_api_credentials` removed,
   `_api(method, endpoint, payload)` called without the credentials
   kwarg. Blob `03cd9f48934dda4a9b0e168418cbc2cbe8a23c87` (matches).
   All other landing work (canonical selection, release-state
   migration, DT-5 adapter/test landing) kept.
3. `scripts/test_skill_builder.py`: restored byte-for-byte to `592b792`
   (both orphan paths carry the `skills` component; an earlier
   dual-depth lookup change was replaced on the orchestrator's
   direction, #131/7824188355). `git diff 592b792 -- <file>` is empty.
4. Regenerated agent views (`agent/README.md`, `agent/roles/*.md`,
   8 files) regenerated under the recovered pin, following necessarily
   from the pin revert (first push failed workspace-validation on
   `otto:workstreams/building-on-otto` guidance identity absent in the
   old pin; regenerated under bea16be4 they validate).

## Proof

Consumer CI on the exact head `855d3e11` (run 50191150876): SUCCESS —
workspace-validation PASS, vision-consumer-contract PASS, and all six
documentation-tests shards PASS (0: 1h06m, 1: 55m41s, 2: 1h50m54s
including both skill-builder crash tests, 3: 1h40m57s, 4: 1h16m37s,
5: 1h01m42s). Clean GitHub environment; DT-7.d invocation conditions
hold by construction in CI.

## Recovery note

This PR is the revert rehearsal's real counterpart only in part: it
restores the pin and request block on a branch; the previous pin
`bea16be4…` is thereby shown readable by astrid-dev's own check
(workspace-validation green under it). Merging it returns astrid-dev's
board writer to its pre-landing form; the landing itself (#5028+#5051)
stays merged and re-landable by re-pin once the board-send store and
permitted poster exist on the Cloud host.

Signed: transitions-dispatch-manager (records execution, merges nothing)
