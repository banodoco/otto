# Inputs — Decision and commit boundary

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Adopt "one commit seam, generic lifecycle into a pack." Alternatives: (a) leave each consumer's transition sections in place — rejected, three consumers keep three copies of one grammar; (b) move the commit authority into the CLI — rejected by `S`, it inverts the layer order. Proposed for the `S`+`T` convergence; `RS2` is the plan-judgment stop on route `S`. The three-argument `application.apply(change_set, authority, expected_revision)` signature is retained verbatim from the [technical philosophy §4](../../technical-philosophy.md); the amendment is to what `authority` **carries**, not to the signature.

**Prior art:** Observed in code — `otto/effects.py` private reaches `_api` / `_board_binding` from `astrid-dev/scripts/otto_dev.py`; `otto_dev.py`'s seven `*-transition` sections total the transition LOC named in Dossier A §A3; the same-format-parser and same-cli-noun overlaps at Dossier B §B3. The relay's dispatch pull is a CLI literal, not an import (narrow-facts §4), so it is unaffected by this seam. The permission decision shape already exists — `otto/permissions.py:322–328,374–395` (the `Decision` type and its resolver) and `:622–702` — and is consumed here rather than re-invented; [`otto/broker.py`](../../../otto/broker.py) `verify`/`decision_schema` is the identity/custody pattern P2 requires **independently validated** (a trusted-ref read at the base, not a session-movable ref). **Ownership:** the permission policy is `standing-permissions`' (the ledger, the resolver and the four `owner_only` gates); P2 **consumes** its decisions and adds **no new policy store and no new claim store**. The consumed `Decision` carries neither a trusted policy revision nor a custody generation, so `authority` must supply those, validated independently, where the resource needs custody — this is why P2 separates the four identities rather than overloading one.

**Approach:** Name the seam first, then move behaviour to it. `checks.evaluate()` / `transitions.plan()` become pure; `application.apply(change_set, authority, expected_revision)` becomes the single writer — **extending the existing `otto/application.py` beside its current `describe` entry point rather than adding a new module**; the generic lifecycle becomes `pack:delivery` declarations. Nothing new is invented that the code does not already do. `P2-2` defines `authority` as resource-scoped **permission evidence plus independently validated holder/generation where required**, keeping **revision, authorization, custody and replay identity separate**, and proving an **expired/revoked grant**, a **stale holder**, a **valid permission with the wrong holder** and the **inverse refusal** (holder without permission) all refuse. It reads `otto/permissions.py`'s decisions rather than re-deciding policy; **permission policy is not authorization by possession**, and no distinct policy or claim store is added. A **trusted-provenance prerequisite** is recorded: enforcement consumes trusted, independently attested evidence, and the presence of the module is not itself proof of deployed enforcement.

**Challenge:** `RS2` stress-tests the risk that "fold health into checks" hides a second engine, and that the lifecycle fold re-invents an engine. The correction: health must be a pure projection over the declared checks with no state of its own; and P2-5 runs on the existing `transitions.plan()` engine, building only the primitives the seven sections need, each mapped 1:1 to the section it replaces.

**Taste / UX check:** The reader is an org author who declares a task lifecycle and expects one write to happen once. The criterion `T` will apply: a replayed or stale write is **refused with a reason**, never silently merged — the refusal is the UX.

**Proof and limits:** Proof is `otto/dev` → `astrid-dev` → `2nd-RM` dry-plan parity, the Authority Map proof (competing writers, same normalized name in different homes, foreign spans, denial/malformed board, a crash between effects and a lost acknowledgement across restart), a stale-patch refusal, and a lost-ack replay refusal. Limit: parity proves the three consumers, not the CLI (P3); the consumer deletion itself is an adoption handoff, not a framework edit.

**Review rounds:** `RS2` at most 1 round on route `S`, then `R` at most 1 round on route `S`. Agreed number recorded with the launch.

**Run start:** Recorded and running. The accountable manager is `boards-hosts-manager`; the lane orchestrator `boards-hosts-orchestrator` holds temporary P2 custody on [#176](https://github.com/banodoco/otto/issues/176) (per the Lead's [#175](https://github.com/banodoco/otto/issues/175)/8032442477 ruling) and runs each card as its own branch `task/p2-decision-and-commit-boundary/<id>` off `main`, commits-only, one author. Merged receipts: P2-1 [#907](https://github.com/banodoco/otto/pull/907) `1432241`; P2-2 [#912](https://github.com/banodoco/otto/pull/912) `911dd80`; P2-3 [#925](https://github.com/banodoco/otto/pull/925) `16348c6`; P2-4 [#949](https://github.com/banodoco/otto/pull/949) `40bbcfcd`; P2-5 [#951](https://github.com/banodoco/otto/pull/951) `d6f65ac9`; RS2 round 1 of 1 [#955](https://github.com/banodoco/otto/pull/955) `389cc6ca` (HOLD). Limits: `RS2` 1 round (spent), then one uncounted read-only `RS2-verify` after the `P2-6` correction merges; `R` 1 round on route `S`.

## Owner decisions

None new. P2 is governed by the already-ruled RS0-2 (its declarative scope) and by the [release master](../../releases/architecture-consolidation.md#rulings-and-readiness) for the run; it assumes nothing about RS0-1, RS0-3, RS0-4 or RS0-5. If the convergence surfaces a commit-boundary fork, it is recorded here before the first live write.

## Source identities

| Source | Identity |
| --- | --- |
| `banodoco/otto` framework | `c2667fc1ec7e` (pin as-of 2026-12-20) |
| `astrid-dev` (`otto_dev.py`) | `8a160af7` (as-of 2026-12-20) |
| `2nd-RM` | `6f79e4fb` (as-of 2026-12-20) |

## References

[Technical Philosophy](../../technical-philosophy.md) · Narrow facts · Dossier A · Dossier B · Dossier D · [Release master](../../releases/architecture-consolidation.md) · [Lane brief](../../releases/architecture-consolidation/briefs/architecture-consolidation.md)

## Holistic Surfaces Appendix

Surface C (narrowed effect sites) is P2's commit-safety input: 182 rows over `otto/**` + `deploy/aws/**`, classified into writes (`record_commit` vs `scratch`), excepts (`intentional_decision` vs `dodge`) and env (`user_config` vs `secret` vs `test_hook`).

**Non-atomic `record_commit` sites — the ratchet list.** 20 sites write a durable record with a plain `.write_text(...)` and no temp+rename; each is an invariant-4 violation and must route through `application.apply` or be explicitly marked `scratch`:

- `deploy/aws/image/image.py:489`, `:500` (`install`)
- `otto/calibration/cli.py:539` (`_card`); `otto/calibration/controller.py:102`, `:1090`, `:1201`, `:1202`, `:1208`, `:1213`; `otto/calibration/ec2.py:309`
- `otto/calibration/providers.py:1576`, `:1694` (`run_omp_turn`)
- `otto/cli.py:2243` (`_graph`); `otto/release_graph.py:209`; `otto/release_train.py:237`
- `otto/runtime/launch.py:1607` (`claim_role`); `otto/runtime/routing.py:1007` (`sync_omp_config`)
- `otto/session_logs/inventory.py:388`; `otto/snapshot.py:123`; `otto/views.py:240`

(The 25 `os.replace` sites are already atomic: 20 `record_commit` + 5 `scratch`.)

**Silent-`dodge` summary.** 82 handlers swallow or decide; **43 are `dodge`** (a failure silently swallowed) and 39 `intentional_decision`. These are read-only classifications, but any `dodge` on a commit path is a P2 review item.

Full detail: Dossier E §E3.
