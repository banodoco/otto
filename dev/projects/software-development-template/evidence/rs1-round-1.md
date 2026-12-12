# RS1 SW-1 review — sw1-rs1-reviewer-20261212a

Verdict: ACCEPT

## Candidate

- **Repository:** `banodoco/otto`
- **Base (O):** `2e3ab530dd7a2bf9f913f301693c81983263ca10`
- **Head (H):** `c4442fb87e82fe8169c38a46f9e183dacf9a8901`
- **Astrid witness (A):** `banodoco/astrid-dev` at `f3f390c9cca53c32b9cc3390fbf3bb42be305c63`
- **Reviewer:** `sw1-rs1-reviewer-20261212a`
- **Receipt:** `b48496901c74cc5d4577a33965658d45d63169d1cc82e8b0`
- **Round:** RS1, 1 of 1, consumed by this review.

Verified that H is detached, its parent is O, and the complete range adds only `dev/projects/software-development-template/evidence/sw-1.md` (351 lines). Both witness checkouts matched their respective revisions with no tracked differences.

Below, **SW** denotes that evidence file at H. Other paths use the repository and revision keys above.

## Criteria judgement

| Criterion | Judgement | Evidence |
|---|---|---|
| Read-only comparison starting with the design’s first sense-check finding | **Met** | SW:8–42 adopts the correction in O `dev/proposals/otto-only-organisation/evidence/sense-check.md:9–13` and `dispositions.md:13–20,34–39`. The range respects O `dev/projects/software-development-template/tasks.md:5,18`. |
| Each shared rule has its source, both witnesses and a negative example, or a reason to remain local | **Met** | SW:44–114,124–159,161–182,202–228. Spot checks confirmed readiness, custody, integrated proof and proportionate review against O `guidance/workstreams/release-lane-delivery.md:79–90` and A `scripts/otto_dev.py:518–603,2149–2175`, `agent/shared/workstreams/close-task.md:31–57` and `plans/122-release-17-friction-sweep/inputs.md:17`. The local `submit` disposition follows O `dev/projects/software-development-template/plan.md:29`. |
| Inherited settings and exclusions identified | **Met** | SW:184–228 distinguishes the empty base, selected software content, operating defaults and workspace bindings. This agrees with O `dev/projects/organisation-templates/plan.md:20–47`, `guidance/settings.md:7–42` and A `agent/shared/run-contract.md:7–26,57–94`. |
| Releases defined by commitment, independent of numbering | **Met** | SW:116–159 covers all seven required elements. O `dev/releases/workspace-delivery/evidence/closure.json:173–202,225–243` establishes the milestone and carry evidence. A `releases/16.md:83–91,244–257`, `releases/17.md:3–16,244–251` and `agent/shared/workstreams/release.md:66–68` support the distinction between commitment, numbering and product-specific publication. |
| Declared-transitions boundary preserved | **Met** | SW:230–258 retains the existing declaration engine, shared writer, safe-send and dispatch ownership. The close/accept distinction agrees with O `dev/projects/declared-transitions/contract.md:35–56,557–559` and `dev/projects/task-dispatch-and-flow/contract.md:300–312`. No additional core primitive is admitted. |
| Dependencies, joins and observed landing state accurate | **Met** | SW:260–311 agrees with O `dev/releases/organisations.md:47–56,72–78` and `dev/releases/dispatch-mechanism.md:50–60,112–117`. Independent ancestry checks confirmed the reported DT-2, DT-3a/b, DS-2 and HB-3 results. DT-3c `13cdf4b` is absent from O’s ancestry, and O `otto/declarations.py:1180,1360,1371,1856` retains the interim writer. TD-3 remains open in O `dev/projects/task-dispatch-and-flow/tasks.md:34`. |
| Unresolved decisions named with owners | **Met** | SW:329–343 identifies decision owners and closing evidence for the implementation joins, consumer differences, delivery compatibility, inheritance, automation, sparse evidence and route provenance. The allocation concern is substantiated by O `otto/delivery_guards.py:73–107,176–195` and A `otto.toml:148–154`, `scripts/otto_dev.py:6174–6188`. |
| Paths and commits recorded | **Met** | SW:16–31 records both immutable source identities and the sparse-checkout boundary. SW:287–305 records the relevant landing identities. The assigned witnesses suffice under O `dev/releases/organisations/briefs/templates.md:52–59`. |
| No overclaim of implementation, enforcement, qualification, adoption or review | **Met** | SW:88–96 correctly distinguishes Astrid’s permissive current close from the strict target. A `scripts/test_dev_transitions.py:1303–1342,1895–1906` confirms the divergence. SW:145–151,170–174,313–351 preserves the separate future obligations, consistent with O `otto/contribution_auto_merge.py:1–6` and `dev/projects/release-lane-delivery/evidence/rd7-transfer-receipt.md:186–196,213–222`. |

## Findings

**No blocking findings.** The candidate satisfies the SW-1 contract and focused proof within the reviewed range.

### Non-blocking notes

1. **Citation endpoints.** Three ranges extend beyond their source files. SW:157 cites A `docs/workflow-transitions.md:49–55`, which ends at 54. SW:196 cites O `dev/otto.toml:10–102`, which ends at 99. SW:246 cites O `otto/delivery_guards.py:634–764`, which ends at 762. The relevant evidence is present within each file.
2. **Publication terminology.** SW:139’s “published component tuple” could more precisely distinguish the qualified App SHA in A `releases/16.md:244–257` from the subsequently landed App SHA in A `releases/16/retrospective.md:18–20`. SW:151 and 342 already preserve the separate publication and served-verification obligations, so this wording does not defeat the criterion.

## Claims left

- **Author route provenance remains unresolved.** SW:343 records a discrepancy with O `dev/releases/organisations/references/astrid-execution.md:19–35` and `dev/projects/software-development-template/inputs.md:46`. The dispatcher must reconcile the actual launch receipt and any authorised amendment before asserting route compliance. This content verdict does not authenticate the author’s execution environment.
- **Dispatcher verification remains outstanding.** Pinned and source `otto check` results on the actual task and merged project heads belong to the dispatcher under O `dev/projects/software-development-template/tasks.md:5`.
- **Implementation and operational proof remain outstanding.** The D1 publication gate, outstanding main-branch joins, SW-2 through SW-11 proof, final R, T1 publication and consumer adoption retain their existing owners and conditions under O `dev/projects/software-development-template/tasks.md:20–30` and `dev/releases/organisations/briefs/templates.md:77–84`.

This verdict covers the specified SW-1 document and candidate range only. No checkout was changed, no product or consumer command was executed, and no additional review round or implementation authority is granted.