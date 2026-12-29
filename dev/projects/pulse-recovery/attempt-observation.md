# Portable attempt observation v1

The dispatcher provides the redacted snapshot and owns every release, archive, grant, reply and launch. The authorized workspace adapter resolves the exact binding and verifies the immutable source reference and SHA-256 digest before passing the bytes to Otto. A digest claimed by the report itself does not establish authority. A consumer that cannot resolve the reference, determine the current binding or verify the source reports a coverage gap.

[The frozen examples](../../../tests/fixtures/pulse_recovery/attempts.json) show the complete JSON shape. Each fixture wrapper names its provenance and reference and supplies the digest of the observation encoded as UTF-8 compact JSON with keys in sorted order. The decoder verifies the actual bytes and does not require producers to use that serialization. The UTC observation time precedes or equals the read cutoff, which precedes the validity bound. The original task deadline may already have passed.

The binding names a stable workspace, canonical managed run, distinct board mailbox run, qualified board issue and task. An existing attempt requires its exact holder and authoritative integer generation. A verified empty slot supplies explicit nulls for all three attempt fields. A linked replacement also names its full predecessor and that predecessor's original recovery operation. An existing attempt's operation is the Otto recovery event ID. The adapter verifies its mapping from scoped reservation and handoff evidence.

The observation describes board custody, receipt state, relay state, process liveness, runtime capability, charge, worktree, proof, permission and the existing or unknown launch effect as separate facts. The adapter attests these facts independently of the holder's free-text report. A current grant names the operation it authorizes. A replacement's transfer and admission must name that same operation and the admission must name the exact successor's strictly newer generation. A restart needs a supported runtime and a complete checkpoint whose restored identity, holder, generation and manifest digest match the observation. Pending proof, dirty work, an unresolved charge or unclear launch status keep the next action bounded.

An admitted live reply can satisfy its delivery duty. An exited worker with saved work may need proof inspection. When only one recovery effect remains visible after interruption, the result names the missing release or archive for an authorized dispatcher to recheck. An accepted launch effect calls for original receipt reconciliation. The shared recovery ledger serializes the first claim for the predecessor operation, returns the prior receipt on a duplicate and refuses a competing restart or replacement. The ledger is local durable state. The adapter must hold authoritative custody before resolving a cross-host action.

The review outcome requires independently verified start and later progress for the current attempt, holder, generation, and observed work revision. The trusted execution read must name separate immutable references. A result from the prior holder stays unmatched after replacement, even on the same task and issue. For work with no attempt use the existing independent expected-dispatch inventory. Preserve its original due time. Unknown observations, missed relay takes, successful empty exits and accepted replies do not establish progress.

The checked adapter must persist the observation digest and immutable reference for a clean reader to resolve. Exports contain opaque stable IDs, UTC times, revision digests and redacted references. They exclude checkout paths, credentials, raw logs and unchecked handoff bodies. Unsupported versions, duplicate keys, partial identity and changed bytes are gaps.

Run the offline proof from the Otto root.

```sh
PYTHONPATH=tests python3 -B -m unittest test_worker_recovery test_pulse_attempt_outcomes test_pulse_recovery
```
