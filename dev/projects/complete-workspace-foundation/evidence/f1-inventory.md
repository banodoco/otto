# F-1 — Inherited workspace identity and migration inventory

[Plan](../plan.md) · [Inputs](../inputs.md) · [Task](../tasks.md) · [Accepted operating layer](operating-layer.md)

## Status and authority

This is F-1 evidence, authored by `otto-foundation-f1-author` through the GitHub connector. It is an inventory and a proposed interface contract for RS1, not implementation, migration, independent review or publication. The accepted operating-layer shape is fixed; names and metadata remain for the declared design stop.

Authority: [GO F-1](https://github.com/banodoco/otto/issues/57#issuecomment-7361043743), the [lane brief](../../../releases/workspace-delivery/briefs/workspace-delivery.md), and the connector-only author assignment. No Astrid command, local command, test, actor or judge scenario was run. Baseline actor and judge verdicts are **actor-run authority pending** for all four required scenarios: Lead check-in, worker hand-off, owner-go refusal and review-stop selection. A future migration must obtain authority and capture those baselines before moving guidance.

The manager [recorded its proof venue](https://github.com/banodoco/otto/issues/57#issuecomment-7362090766): its own Otto checkout on the owner's computer. A pushed branch is not executable proof. The first handoff below is prepared for that host while the detailed inventory is completed.

## Exact source identities

| Surface | Immutable identity / observation | Use |
| --- | --- | --- |
| Otto task base and observed main/project branch | `67502ac087263b859605f64278458abacc9cab20`; commit tree `ce7f76df23d1ff32bc49806fb515e46c53161757` | Sole parent of this task branch; source/configuration inventory |
| Otto dev's declared released pin | tag `v0.3.0`, commit `2c444949cf8a691431345c2199ca7df08ca8b65c` in `dev/otto.toml` | Compare installed identity separately from current source |
| Worker procedure / Astrid source binding | `banodoco/astrid-dev@7d7fea983e689240a2d9abc9c1770a98e358024f` | Read through Otto bindings; no Astrid command or consumer write |
| Marketing observed main | `c05b6c73394e83f2993bcbc033a0951e8de84b35`; tree `ca27ff62eb269eaf6d0df037fc0fe563772dbc1c` | Contrasting workspace; read-only |
| Navigation PR #53 | merged `e19b0857c89daa8685c691d54934dd97de8991c4` | Consume existing indexes; do not build a parallel navigation engine |

The connector successfully read all three repositories. Otto metadata reports pull/push access, and creating `task/complete-workspace-foundation/F-1` from the exact base succeeded. This does not claim a local clone, installed distribution, local dirty-state census or live actor capability.

## First observed seam

Otto dev's [configuration](../../../otto.toml) declares namespace `otto-dev-` and the released pin, while its [front door](../../../agent/start.md) explicitly says workstream search uses the configured local source root and directs common reading to the installed package's guidance directory. Its local agent tree has only `start.md`, `stand-up.md` and `triage.md`; no local roles or discoverable workstreams. The accepted plan identifies the same local-only search/build seam. Marketing also uses the installed guidance locator and local skill build.

The required correction is one identity-bearing inventory over packaged and local documents, consumed by discovery, full reading, skill publication and existing views. Local overrides must be explicit, provenance visible, role ownership independent of publication, and collisions or foreign installation ownership must refuse. No consumer pin or source tree changes are proposed in F-1.

## Delivery interface handoff

The F-1 draft must be reconciled with RD-1 before F-3/F-4 interfaces finalize. Foundation owns common resolution, startup/setup and project-template mechanisms; delivery owns release/lane/project workflow content and rules. The join must carry the actual workspace root, release/lane/project/task identities, canonical paths, board and session bindings, start authority, review consumption, exact source and proof ownership. It must preserve existing records and avoid a second importer/template engine.

F-3/F-4 are held behind foundation RS1. RD-7 retains final populated-workspace adoption, preservation, second-run no-op and bootstrap retirement. F-5's first-handoff proof cannot retire the bootstrap. AD-1's additional generic structures remain a required input, with vision enabled by default and optional opt-out as already decided.

RD-1/AD-1 response is pending their GO after the first real handoff and manager proof. This document does not claim those sessions ran or interfaces were mutually accepted.

## Manager reproduction and proof handoff

Run from the Otto source checkout root on the exact pushed task head, capture each command's actual exit and output, then record the head/tree and environment on board #57:

~~~sh
python3 -m otto.cli --root dev skills build
python3 -m otto.cli --root dev views generate
python3 -m otto.cli --root dev check
python3 -m otto.cli --root dev pipeline show delivery release:workspace-delivery
git diff --check
~~~

These are the lane's proof commands, not an author execution receipt. Task pushes trigger no proof workflow, no PR is opened by this author, and no fabricated CI run ID or exit is provided. Local-only search/build reproduction and exact deterministic controls will be specified from the actual CLI and test source in this same evidence file. The final candidate requires the manager's proof on that head, even if an earlier slice passed.

## Remaining work in this F-1 evidence

Complete the tagged/source and workspace census, Dev/Marketing comparison, decision-to-home and live-link-to-decision tables, exact identity/metadata/read/template contract, issue/Plan 114/117 ownership map, named collision and unsafe-install cases, and the focused reproduction specification. All changes remain in this project's evidence and inputs.
