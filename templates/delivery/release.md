# Release — $release

**Release:** $release

**Status:** queued

**Owner:** not assigned

**Release lead:** not assigned

$draft_start
**Record state:** Draft

**Commitment:** pending

**Cut line:** pending

**Cut:** pending

**Decision:** pending

**Publication receipt:** pending
$draft_end

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| has-lane | lane:$lane | delivery |

## Intent

Agree the commitment and cut line with the owner. Name the outcomes that must ship, what can move and who decides. Keep release identity separate from package versions.

Software releases start in Draft. If the headers above appear as a fenced example, select the software binding before using them. Give the publication receipt a stable external location while publication is pending.

For each lane link its brief and canonical projects. For each cross-lane dependency name the supplier, waiting consumer, required landing or proof, and the gate it controls.

## Rulings and readiness

No owner GO, active custody or publication authority is established by this template. It sets no schedule. Link the actual decision, delegation, holds and accepted run binding here when available.

## Lead check-in

Use **Lead check-in** in `otto guidance show otto:workstreams/release-lane-delivery`. Compare each lane with the last report. Link the evidence for changes, including missed dependencies and contested reservations. Record the ruling, responsible actor, next trigger and expected result. Take changes to the commitment to the owner.

## Lead Merge Broker

**Merging is the Release Lead's act, not the Chairman's.** Wire one merge identity per Lead before the first Stage-1/Stage-2 merge, so a Lead host merges its own release under the Ruleset's one required approval and the Chairman is never pulled into a product merge — reaching for a product merge is the altitude violation the Chairman's own role forbids (`otto guidance show otto:roles/chairman`).

- **One broker identity per Lead, named in the release record.** Attach an instance profile that maps to the Lead's role, and register that role in the broker's `LeadRoleMapJson` against exactly the repositories and base branches this release may merge (`main`, `release/*`). An entry with no repository or no base branch is refused, so a half-written entry fails closed.
- **The Lead host holds no GitHub token.** The Privileged verbs — approve-and-auto-merge, close, mark-ready — go through the token-free broker overlay; the Ruleset's required approval and `CODEOWNERS` remain the only merge gate, and the broker supplies just that one approval.
- **Pin the reviewed head.** Every merge pins the exact `expected_head_sha` (taken from `gh pr view --json headRefOid`, never the local checkout); a head that has moved since review is refused, so an approval can never bless unread commits.
- **What this saves.** When the broker is wired per Lead, Stage-1 (the lane's designated merger) and Stage-2 (the Release Lead) merges are the Lead's act, and no product merge reaches the Chairman. Once the per-Lead broker is live, the Owner Proxy's emergency Stage-2 carve-out is retired — the Lead is the single owner of its release's merge. The Otto repository's `deploy/aws/github_lead_broker/README.md` carries the deployment, the role map and the `gh` PATH shim this onboarding refers to.

At the trigger, check the landing and the consumer's readiness against the ruling. Link the result or name the remaining block and who acts next.

## Miscellaneous contributions

Out-of-plan work contributed to this release keeps one standing intake row here from the moment it is placed, so no contribution is left as an unowned comment or a stray branch. It is a derived state, not a second checklist beside `tasks.md`: the row reflects the source branch/PR, proof and accountable receiver. Ownership moves to the Release Lead (or the active sweep/fixes lane) on placement, and routine base drift and failing CI are the Lead's, never returned to the contributor. The release closes only when every row is terminal — `landed`, `carried` or `declined` with reason and receiver. See **Lead-owned miscellaneous contributions** in `otto guidance show otto:workstreams/release-lane-delivery`.

| Item | Source branch/PR | Proof | Disposition | Receiver |
| --- | --- | --- | --- | --- |

## Qualification and handoff

For each promise, enter its milestone, claim, accountable receiver and requirement (`pass` or `owner-disposition`). Distinguish source checks, installed proof and live observations. Mark missing proof as pending or blocked. Link the results and limitations here. Cut identifies the exact integrated inputs, including any component or artifact pins.

| Milestone | Claim | Receiver | Requirement |
| --- | --- | --- | --- |

## Carried work

An outgoing row names this release under From. The receiving release shows the same row under its incoming work with its own identity under To. Use canonical references such as `task:client/T-1` or `project:client`. For an explicitly unassigned destination use `backlog` and cite its disposition under Received. Keep the continuation head, holds and reviews used against the original allowance. A row records evidence only. Use `project-move` separately for a whole-project transfer.

Both sides of one carry land in the **one atomic carry PR** the source Release Lead authors inside one Fast Pulse; see **One Atomic Carry PR** in `otto guidance show otto:workstreams/release-lane-delivery`. The outgoing and incoming rows move together, so a one-sided row is a defect `delivery-invariants` reports. **Received** names the *live* receiving side, never a bare date: the receiving Release Lead's session ID plus its schedule ID (`<session-id> · schedule:<schedule-id>`), or `backlog` with the disposition that placed it there. A carried project leaves this release's active work — it is no longer allocated under a lane here, and `open_uncarried(release)` is empty once the carry lands.

| Item | From | To | Decision | Evidence | Remaining | Continuation | Reviews used | Received |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |

## Final record and publication

Obtain the owner's decision on the exact proposed Final bytes, cut, allocation and conditions. Close the delivery run separately. With the software binding selected, preview `otto transition release-finalize --release release:$release --base BASE --dry-run` against the trusted base. Apply the same command without `--dry-run` only with authority. Run the `release-final` check with the trusted PR base at integration.

Final freezes this record. It grants no publication authority. After publication, use `otto transition release-publication --release release:$release --base BASE` with a base containing Final to verify the external receipt. Record adoption or service separately.
