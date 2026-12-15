# Inputs — Recursive workstreams

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** On 15 December 2026 the owner requested preparation of recursive discovery with automatic direct-child lists and optional placement. The owner subsequently selected optional matching folders with underscore-prefixed support directories and requested migration of all three existing workspaces. The Artist example in the plan is the acceptance scenario.

**Prior art:** [Document classification](../../../otto/skills/documents.py#L123-L137) currently treats deeper files as references. [Graph validation](../../../otto/skills/documents.py#L508-L522) rejects grandchildren. [Role grouping](../../../otto/workstreams.py#L232-L310) assumes two levels. [Child navigation](../../../otto/workstreams.py#L445-L505) already derives immediate links. [Saved indexes](../../../otto/views.py#L741-L795) currently target the catalog and role files.

**Approach:** Infer a parent only through a matching procedure path. Retain flat explicit parents and resolve both forms through the selected inventory after replacements. Agreeing parents collapse to one edge. Reject conflicting, missing or ambiguous declarations and cycles with actionable paths. Preserve existing identities and ownership. No fixed hierarchy depth or separate registry.

**Challenge:** Flat metadata alone would solve navigation but leave authors maintaining links. Blind recursive discovery would turn supporting notes into procedures. Use the [classification and compatibility contract](migration.md) and report malformed procedures or missing intermediate documents. Test duplicate stems, relative links and replacement-induced cycles. Expose relevant shared or cross-role entry points without hiding applicable guidance. Review these boundaries together.

**Proof and limits:** Compare actual output and source diffs using the [Artist scenario](plan.md#outcome-and-scope). Test legacy opt-ins, quoted headings, handwritten introductions and generated output read back as input. Preserve authored links outside owned regions. Never erase ambiguous prose to migrate a list. A source checkout proves neither installed distribution nor downstream adoption.

**Review rounds:** Proposed one independent integrated review before rollout plus per-repo verification because discovery, selection and rendering share one contract. Confirm at start.

**Run start:** Pending — project preparation only. At launch record the accountable session, accepted scope, base, destination, review allowance and permissions. First assignment is RW-1.

## Owner decisions

None outstanding for preparation.

## Source identities

Planning baseline [banodoco/otto main](https://github.com/banodoco/otto/commit/ea2ed3cc86107d5e76532da15b7ffbea8be7b52e) on 15 December 2026. Recheck the accepted implementation base against this snapshot before assigning work. Intended integration is a reviewed change to Otto main.

Consumer baselines and required adoption evidence are in the [migration plan](migration.md). These are planning samples, not exhaustive inventories.

## References

[TM-5 regression cases](../../../tests/test_tm5_guidance.py) · [Operating contract](../../../guidance/operating-contract.md)
