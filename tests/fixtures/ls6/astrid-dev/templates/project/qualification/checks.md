# Checks — Release NN qualification

**Standing task:** QP-1

Replace the example ID with the exact ID of the standing checklist task in `tasks.md`. This board is the qualification plan's one record of each check. The [release qualification workstream](../../../agent/shared/workstreams/release-qualification.md) defines the bar, the coverage map, the phases and the harness. Authority lives in `plan.md` and `inputs.md`; the Qualifier's owner decisions go in `inputs.md` under Run start.

## The bar

The release's tiers, written when its scope is agreed and edited only with the owner.

- **Tier 1, blocks shipping:** one numbered item each, as the workstream's [bar](../../../agent/shared/workstreams/release-qualification.md#the-bar) lists them, with this release's promises named.
- **Tier 2, should pass or ship as a known issue with the owner's OK:** the items.
- **Tier 3, not this release:** the items.

State the scope (platforms and tuples that are qualified, and those marked unqualified).

## Previous-release reference

What "new failure" is measured against: the previous release's published heads and the manifest served when the bar was written.

| Repository | Previous-release head | Reference set |
| --- | --- | --- |
| | | |

## Checklist

A row closes only on evidence. `Kind` is `re-run`, `new` or `N/A` (with the reason in Gap). A `new` row names the task in `tasks.md` that builds it. `State` is `not run yet`, `ready`, `failing`, `missing`, `passed` or `named limit`, each with the run id or evidence link.

| ID | Item | Tier | Covered by | Kind | Gap | State |
| --- | --- | --- | --- | --- | --- | --- |
| | | | | | | |

### Rulings

Rulings that bind this release's qualification only, one bullet each, with who decided and when. Anything wider belongs in the workstream.

## Claims and support matrix

The claims plans hand up (`claims left:`), each joined to a row or named as a limit, and the support matrix the owner agrees. Pending agreement is not proof: PASS, FAIL, UNKNOWN and NOT RUN stay distinct.

| Claim or matrix row family | Owner and proof join |
| --- | --- |
| | |

## Verdict

No verdict yet. At the freeze, the Qualifier writes the one-page verdict against the previous release here: each Tier 1 row's result, the named limits, and the Lead's recommendation. Acceptance is the owner's call.
