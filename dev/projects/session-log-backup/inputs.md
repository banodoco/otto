# Inputs — Main and subagent log backup

[Plan](plan.md) · [Tasks](tasks.md) · [Release](../../releases/managed-workers.md)

## Planning evidence

**Scope decision:** On 15 December 2026 the owner requested one dedicated Otto lane for Astrid Dev first, including AWS setup, managed startup, parent and child log backup and economical cleanup using worker and log evidence. [Release scope](../../releases/managed-workers.md#scope-and-cut-line) records that instruction. Implementation details and live activation are separate.

**Prior art:** Local OMP 17.4.0 and 19.6.1 trials with loopback models each wrote a main JSONL file and a sibling tree containing a distinct child JSONL and result file. The child parentSession field was present only in 19.6.1. [Otto usage](../../../otto/usage.py) measures calls. [Astrid session evidence](https://github.com/banodoco/astrid-dev/blob/41cf5e5eeb796aeaaeba413f92ebfb6995484539/agent/roles/optimiser/collect-session-evidence.md) consumes records that already exist. [ECS logging](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/using_awslogs.html) captures process streams. Verify existing collectors against a clean-machine restore before writing another one.

**Approach:** Reuse [OMP session pack and unpack](https://github.com/can1357/oh-my-pi/blob/main/packages/coding-agent/src/session/session-transfer.ts) for the final offline archive on 19.6.1 after the writer releases ownership. A disposable two-home test recovered all four parent messages and a byte-identical child transcript plus its result file. The parent header changed on restore. Check archive hashes before unpacking and compare message records afterwards. Treat reported missing blobs as incomplete. The 17.4.0 host lacks that command. Keep live collection portable across both versions. Run one collector per enrolled machine or container with a private root per assignment. Enable native persistence and record the actual session path. Subscribe to child lifecycle events before prompting and reconcile the recursively discovered tree. Capture temporary children before cleanup. Use a private local store in fixtures and encrypted S3 for the AWS trial. Publish immutable data first and a checksummed manifest last.

**Challenge:** Planning review, 15 December 2026. An activity stream can miss a failed child. A final upload can disappear with the host. Require an independent inventory, ongoing uploads, explicit gaps and restore from another machine before a backup can count as complete.

**Proof and limits:** On two clean Linux homes run concurrent main sessions, two children and a nested child. Lose one machine mid-write. Reconstruct the tree elsewhere with all complete records through the last acknowledged manifest, correct parentage and bounded or reported loss. Deny a different assignment access. Separate archive completeness from ability to resume. The joined result remains unproved.

**Review rounds:** One independent final R round focused on restore integrity, retention and sensitive data. Use a fresh read-only `completion_reviewer` for each verdict; the N row is evidence collection only. Allocation authorized by the owner's [standing direction](https://github.com/banodoco/otto/issues/174#issuecomment-7758921957); a reservation and the normal readiness checks are still required.

**Run start:** Pending — No lane appointment or live change. Record the authorized scope, holder, review limits and actual base at start.

## Owner decisions

- [ ] LB — Start with managed assignments only, private raw transcripts and sanitized operator summaries. Set the retention period, reader roles and loss target before live capture.

## Source identities

Planning baselines are [Otto ea2ed3c](https://github.com/banodoco/otto/tree/ea2ed3cc86107d5e76532da15b7ffbea8be7b52e) with dev pin v0.5.0 at 31249c4, and [Astrid 41cf5e5](https://github.com/banodoco/astrid-dev/tree/41cf5e5eeb796aeaaeba413f92ebfb6995484539) with Otto pin bea16be4. The issue-channel prototype builds on [4f1acd5](https://github.com/iamwrm/issue-channel/tree/4f1acd552d6be32dc7891b7d6ed3bdce29f9ec62). Record a portable diff and digest before relying on it. Refresh each consumed revision, package, host and open proposal at dispatch. External changes remain with their repository owner.

## References

[Component reuse](../../releases/managed-workers/reuse.md) · [Lane prerequisites and related proposals](../../releases/managed-workers/briefs/fleet-operations.md#existing-work-that-stays-with-its-owners) · [Qualification ladder](../../releases/managed-workers.md#what-counts-as-working) · [Consumer decisions](../../releases/README.md#consumer-decisions)
