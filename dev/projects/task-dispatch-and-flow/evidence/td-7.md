# TD-7 — implementation evidence

Base: `0b313a12fe18fb316eb8c46043b7b3f9f467764c`. Third GO: [board #177, comment 7592133659](https://github.com/banodoco/otto/issues/177#issuecomment-7592133659). Same author/holder. RS1.12 governs typed validation and provenance. This document records **expected** outputs and source checks, not a successful runtime test run.

## Implementation boundary

The dispatch files own the manifest, immutable snapshot, event schema registry, TD/HB bridge and reduction. The workspace opt-in is the only change in config; docs append the Task dispatch and flow section. HB is unchanged. The typed validator runs before the board port; HB checks presence only. On observation, provider original provenance and exact digest are required. The reader retains verified original bytes and can accept those same observations on subsequent invocations, but never invents them from edited bodies. It performs no store or board write. Capacity observer and authority/proof ports are named bindings; the real custody/admission effects remain later cards' work.

## Worked fixture proof matrix

The complete unmodified worked oracle from TD-1b is copied to `tests/fixtures/task_dispatch/contract.json`; fixture test code uses it rather than changing normative expected values. E10 uses the amended provider-provenance contract, not fabricated HB receipts. E14 is a behavior oracle rather than a canonical wire-body fixture: the test adapter expands its known stop/action/branch facts into the registered typed form.

### E01 — Late delivery never hides a newer stop

Expected oracle (not an executed result):

```json
{
  "base": {
    "state": "proof",
    "next_mover": "actor:alpha/orchestrator/session-orch-a/g1",
    "writer_charge": 0,
    "current_stop": "proof-p2"
  },
  "variant": {
    "state": "blocked",
    "next_mover": "actor:alpha/orchestrator/session-orch-a/g1",
    "writer_charge": 0,
    "current_stop": "proof-p2"
  },
  "delivery_for_resume_r1": "accepted"
}
```

### E02 — The holder can attest its own start

Expected oracle (not an executed result):

```json
{
  "state": "active",
  "next_mover": "actor:alpha/worker-1/session-worker-1/g1",
  "writer_charge": 1,
  "starts": 1,
  "base": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
}
```

### E03 — Verified board close precedes generated record tick

Expected oracle (not an executed result):

```json
{
  "task": {
    "state": "done",
    "next_mover": null,
    "writer_charge": 0
  },
  "dependency_satisfied": true,
  "dependent_readiness": "READY",
  "finding": "projection-stale",
  "claim_refusal": "task-closed"
}
```

### E04 — Removed row keeps releasable custody and notes

Expected oracle (not an executed result):

```json
{
  "state": "released",
  "writer_charge": 0,
  "row_writes": 0,
  "notes": [
    "retain the old head",
    "see fixture-note-1"
  ],
  "tombstone_retained": true
}
```

### E05 — Old or different-holder release cannot free a new attempt

Expected oracle (not an executed result):

```json
{
  "state": "active",
  "writer_charge": 1,
  "accepted_releases": 0,
  "findings": [
    "stale-attempt",
    "holder-mismatch"
  ]
}
```

### E06 — Verified terminal main record ends an unanswered reservation

Expected oracle (not an executed result):

```json
{
  "readiness": "DONE",
  "writer_charge": 0,
  "open_reservations": 0,
  "terminal_evidence": "historical-closure-1"
}
```

### E07 — Wrong body type refuses before post

Expected oracle (not an executed result):

```json
{
  "status": "refused",
  "code": "event-form-mismatch",
  "required_form": "RESERVE/task+attempt+holder+base+route+operation",
  "provider_posts": 0,
  "positive_counterpart": {
    "status": "valid",
    "code": "form-valid",
    "required_form": "RESERVE/task+attempt+holder+base+route+operation",
    "failed_field": null
  }
}
```

### E08 — Actor aliases resolve by scoped trusted bindings

Expected oracle (not an executed result):

```json
{
  "same_actor": [
    true,
    false,
    false
  ],
  "unregistered": "actor-unresolved",
  "self_holder_proof_author_gate": "pass"
}
```

### E09 — Scope union counts once and shows unassigned projects

Expected oracle (not an executed result):

```json
{
  "release_unique_tasks": 2,
  "workspace_unique_tasks": 3,
  "unassigned": [
    "project:orphan"
  ],
  "alpha_admission": "scope-owner-ambiguous"
}
```

### E10 — Original receipt survives replay/edit; a fresh reader cannot promote an unverified edit

Expected oracle (not an executed result):

```json
{
  "unique_initial_events": 1,
  "replays": 1,
  "finding": "event-identity-conflict",
  "affected_task_readiness": "CHECK",
  "new_allocations": 0,
  "original_receipt_retained": "hb-receipt-1",
  "authoritative_event_digest": "digest-1",
  "authoritative_base": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
  "edited_event_reductions": 0,
  "edited_receipt_reuses": 0,
  "edited_host_signals": 0,
  "conflict_has_named_resolver": true,
  "variants": {
    "unchanged_only": {
      "unique_initial_events": 1,
      "replays": 1,
      "authoritative_event_digest": "digest-1",
      "finding": null
    },
    "fresh_edited_only": {
      "finding": "event-provenance-unknown",
      "authoritative_events": 0,
      "authoritative_replacement": false,
      "affected_task_readiness": "CHECK",
      "new_allocations": 0,
      "edited_receipt_reuses": 0,
      "edited_host_signals": 0
    },
    "fresh_edited_unverifiable_receipt": {
      "finding": "event-provenance-unknown",
      "authoritative_events": 0,
      "authoritative_replacement": false,
      "affected_task_readiness": "CHECK",
      "new_allocations": 0,
      "edited_receipt_reuses": 0,
      "edited_host_signals": 0
    },
    "fresh_edited_reachable_receipt": {
      "finding": "event-identity-conflict",
      "original_receipt_retained": "hb-receipt-1",
      "authoritative_events": 0,
      "authoritative_replacement": false,
      "affected_task_readiness": "CHECK",
      "new_allocations": 0,
      "edited_receipt_reuses": 0,
      "edited_host_signals": 0
    },
    "append_only_correction": {
      "accepted_event_ids": [
        "reserve-a1",
        "release-a1"
      ],
      "retained_original_receipt": "hb-receipt-1",
      "correction_receipt": "hb-receipt-3",
      "accepted_releases": 1,
      "state": "released",
      "writer_charge": 0
    },
    "correction_wrong_actor": {
      "accepted_event_ids": [
        "reserve-a1"
      ],
      "accepted_releases": 0,
      "authority_check": "refuse",
      "original_receipt_retained": "hb-receipt-1"
    },
    "correction_missing_cause": {
      "accepted_event_ids": [
        "reserve-a1"
      ],
      "accepted_releases": 0,
      "finding": "cause-unresolved",
      "original_receipt_retained": "hb-receipt-1"
    },
    "correction_missing_reply_to": {
      "accepted_event_ids": [
        "reserve-a1"
      ],
      "accepted_releases": 0,
      "correction_reference_check": "refuse",
      "original_receipt_retained": "hb-receipt-1"
    }
  }
}
```

### E11 — Incomplete board is unknown, not empty

Expected oracle (not an executed result):

```json
{
  "coverage": "partial",
  "finding": "board-incomplete",
  "empty_queue": false,
  "pool_new_allocations": 0,
  "cursor_advanced_by_state_reader": false
}
```

### E12 — Causal references and task IDs are exact

Expected oracle (not an executed result):

```json
{
  "foreign_merge_ends_hold": false,
  "resume_finding": "cause-unresolved",
  "dependency_finding": "dependency-cycle",
  "readiness": "CHECK"
}
```

### E14 — Observed progress after a stop is not admission

Expected oracle (not an executed result):

```json
{
  "variants": [
    {
      "id": "baseline-full",
      "a_state": "blocked",
      "a_holder": "actor:alpha/worker-1/session-worker-1/g1",
      "a_attempt": "reserve-a1",
      "a_next_mover": "actor:alpha/orchestrator/session-orch-a/g1",
      "a_current_stop": "block-a1",
      "a_permitted_worker_action": false,
      "a_observed_possible_writer": false,
      "a_writer_charge": 0,
      "allocation_unknown_reason": null,
      "active": 1,
      "reserved": 0,
      "unknown": 0,
      "total_charge": 1,
      "free": 0,
      "charge_ids": [
        "alloc-b1"
      ],
      "over_cap": false,
      "new_allocation_allowed": false,
      "used_starts": 3
    },
    {
      "id": "no-ticket",
      "a_state": "blocked",
      "a_holder": "actor:alpha/worker-1/session-worker-1/g1",
      "a_attempt": "reserve-a1",
      "a_next_mover": "actor:alpha/orchestrator/session-orch-a/g1",
      "a_current_stop": "block-a1",
      "a_permitted_worker_action": false,
      "a_observed_possible_writer": true,
      "a_writer_charge": 1,
      "allocation_unknown_reason": "missing-ticket",
      "active": 1,
      "reserved": 0,
      "unknown": 1,
      "total_charge": 2,
      "free": 0,
      "charge_ids": [
        "alloc-a1",
        "alloc-b1"
      ],
      "over_cap": true,
      "new_allocation_allowed": false,
      "used_starts": 3
    },
    {
      "id": "stale-ticket",
      "a_state": "blocked",
      "a_holder": "actor:alpha/worker-1/session-worker-1/g1",
      "a_attempt": "reserve-a1",
      "a_next_mover": "actor:alpha/orchestrator/session-orch-a/g1",
      "a_current_stop": "block-a1",
      "a_permitted_worker_action": false,
      "a_observed_possible_writer": true,
      "a_writer_charge": 1,
      "allocation_unknown_reason": "stale-ticket",
      "active": 1,
      "reserved": 0,
      "unknown": 1,
      "total_charge": 2,
      "free": 0,
      "charge_ids": [
        "alloc-a1",
        "alloc-b1"
      ],
      "over_cap": true,
      "new_allocation_allowed": false,
      "used_starts": 3
    },
    {
      "id": "wrong-attempt-ticket",
      "a_state": "blocked",
      "a_holder": "actor:alpha/worker-1/session-worker-1/g1",
      "a_attempt": "reserve-a1",
      "a_next_mover": "actor:alpha/orchestrator/session-orch-a/g1",
      "a_current_stop": "block-a1",
      "a_permitted_worker_action": false,
      "a_observed_possible_writer": true,
      "a_writer_charge": 1,
      "allocation_unknown_reason": "wrong-attempt",
      "active": 1,
      "reserved": 0,
      "unknown": 1,
      "total_charge": 2,
      "free": 0,
      "charge_ids": [
        "alloc-a1",
        "alloc-b1"
      ],
      "over_cap": true,
      "new_allocation_allowed": false,
      "used_starts": 3
    },
    {
      "id": "uncommitted-ticket",
      "a_state": "blocked",
      "a_holder": "actor:alpha/worker-1/session-worker-1/g1",
      "a_attempt": "reserve-a1",
      "a_next_mover": "actor:alpha/orchestrator/session-orch-a/g1",
      "a_current_stop": "block-a1",
      "a_permitted_worker_action": false,
      "a_observed_possible_writer": true,
      "a_writer_charge": 1,
      "allocation_unknown_reason": "unverified-ticket",
      "active": 1,
      "reserved": 0,
      "unknown": 1,
      "total_charge": 2,
      "free": 0,
      "charge_ids": [
        "alloc-a1",
        "alloc-b1"
      ],
      "over_cap": true,
      "new_allocation_allowed": false,
      "used_starts": 3
    },
    {
      "id": "repeated-observation",
      "a_state": "blocked",
      "a_holder": "actor:alpha/worker-1/session-worker-1/g1",
      "a_attempt": "reserve-a1",
      "a_next_mover": "actor:alpha/orchestrator/session-orch-a/g1",
      "a_current_stop": "block-a1",
      "a_permitted_worker_action": false,
      "a_observed_possible_writer": true,
      "a_writer_charge": 1,
      "allocation_unknown_reason": "missing-ticket",
      "active": 1,
      "reserved": 0,
      "unknown": 1,
      "total_charge": 2,
      "free": 0,
      "charge_ids": [
        "alloc-a1",
        "alloc-b1"
      ],
      "over_cap": true,
      "new_allocation_allowed": false,
      "used_starts": 3
    },
    {
      "id": "b-stopped-a-unresolved",
      "a_state": "blocked",
      "a_holder": "actor:alpha/worker-1/session-worker-1/g1",
      "a_attempt": "reserve-a1",
      "a_next_mover": "actor:alpha/orchestrator/session-orch-a/g1",
      "a_current_stop": "block-a1",
      "a_permitted_worker_action": false,
      "a_observed_possible_writer": true,
      "a_writer_charge": 1,
      "allocation_unknown_reason": "missing-ticket",
      "active": 0,
      "reserved": 0,
      "unknown": 1,
      "total_charge": 1,
      "free": 0,
      "charge_ids": [
        "alloc-a1"
      ],
      "over_cap": false,
      "new_allocation_allowed": false,
      "used_starts": 3
    },
    {
      "id": "valid-slot-freed",
      "a_state": "resume-waiting",
      "a_holder": "actor:alpha/worker-1/session-worker-1/g1",
      "a_attempt": "reserve-a1",
      "a_next_mover": "actor:alpha/dispatcher/session-dispatch-a/g1",
      "a_current_stop": "block-a1",
      "a_permitted_worker_action": false,
      "a_observed_possible_writer": false,
      "a_writer_charge": 0,
      "allocation_unknown_reason": null,
      "active": 0,
      "reserved": 0,
      "unknown": 0,
      "total_charge": 0,
      "free": 1,
      "charge_ids": [],
      "over_cap": false,
      "new_allocation_allowed": true,
      "used_starts": 3
    },
    {
      "id": "valid-admitted",
      "a_state": "resume-admitted",
      "a_holder": "actor:alpha/worker-1/session-worker-1/g1",
      "a_attempt": "reserve-a1",
      "a_next_mover": "actor:alpha/worker-1/session-worker-1/g1",
      "a_current_stop": "block-a1",
      "a_permitted_worker_action": true,
      "a_observed_possible_writer": false,
      "a_writer_charge": 1,
      "allocation_unknown_reason": null,
      "active": 0,
      "reserved": 1,
      "unknown": 0,
      "total_charge": 1,
      "free": 0,
      "charge_ids": [
        "alloc-resume-a1"
      ],
      "over_cap": false,
      "new_allocation_allowed": false,
      "used_starts": 3
    },
    {
      "id": "valid-progress",
      "a_state": "active",
      "a_holder": "actor:alpha/worker-1/session-worker-1/g1",
      "a_attempt": "reserve-a1",
      "a_next_mover": "actor:alpha/worker-1/session-worker-1/g1",
      "a_current_stop": null,
      "a_permitted_worker_action": true,
      "a_observed_possible_writer": false,
      "a_writer_charge": 1,
      "allocation_unknown_reason": null,
      "active": 1,
      "reserved": 0,
      "unknown": 0,
      "total_charge": 1,
      "free": 0,
      "charge_ids": [
        "alloc-resume-a1"
      ],
      "over_cap": false,
      "new_allocation_allowed": false,
      "used_starts": 3
    }
  ],
  "invalid_variants": [
    "no-ticket",
    "stale-ticket",
    "wrong-attempt-ticket",
    "uncommitted-ticket",
    "repeated-observation",
    "b-stopped-a-unresolved"
  ],
  "invalid_progress_creates_events_or_allocations": 0,
  "invalid_progress_clears_stop": false,
  "unknown_finding_code": "allocation-unknown",
  "unknown_finding_reason": "resume-without-current-admission",
  "unknown_finding_owner": "admission-coordinator",
  "repeat_creates_extra_charge": false,
  "valid_admission_allocation_id": "alloc-resume-a1",
  "valid_progress_new_allocations": 0,
  "valid_progress_proves_unrelated_delivery": false
}
```

### E13 — Native Lead-board messages become exact scope signals without a task

Expected oracle (not an executed result):

```json
{
  "roots": {
    "ask": {
      "identity": [
        "fixture/workspace",
        "fixture-run",
        "release:fixture",
        "unanswered-ask",
        "board:lead",
        "ask-1"
      ],
      "signal_kind": "unanswered-ask",
      "scope": "release:fixture",
      "subject": {
        "logical_board": "board:lead",
        "event_id": "ask-1",
        "native": {
          "repository": "fixture/workspace",
          "issue": 900,
          "comment": 9101
        }
      },
      "owner_role": "role:release-fixture/lead",
      "opening_event": {
        "logical_board": "board:lead",
        "event_id": "ask-1"
      },
      "opening_native": {
        "repository": "fixture/workspace",
        "issue": 900,
        "comment": 9101
      },
      "clearing_action": "answer-ask",
      "resolution": null,
      "coverage": "complete",
      "opening_actor": "actor:alpha/orchestrator/session-orch-a/g1",
      "opening_authority": "authority:orchestrator",
      "owner_authority": "authority:lead",
      "opening_evidence_refs": []
    },
    "fault": {
      "identity": [
        "fixture/workspace",
        "fixture-run",
        "release:fixture",
        "tool-fault",
        "board:lead",
        "fault-1"
      ],
      "signal_kind": "tool-fault",
      "scope": "release:fixture",
      "subject": {
        "logical_board": "board:lead",
        "event_id": "fault-1",
        "native": {
          "repository": "fixture/workspace",
          "issue": 900,
          "comment": 9102
        }
      },
      "owner_role": "role:release-fixture/lead",
      "opening_event": {
        "logical_board": "board:lead",
        "event_id": "fault-1"
      },
      "opening_native": {
        "repository": "fixture/workspace",
        "issue": 900,
        "comment": 9102
      },
      "clearing_action": "repair-fault",
      "resolution": null,
      "coverage": "complete",
      "opening_actor": "actor:alpha/orchestrator/session-orch-a/g1",
      "opening_authority": "authority:orchestrator",
      "owner_authority": "authority:lead",
      "opening_evidence_refs": [
        "evidence:fault-report"
      ]
    }
  },
  "resolved_roots": {
    "ask": {
      "identity": [
        "fixture/workspace",
        "fixture-run",
        "release:fixture",
        "unanswered-ask",
        "board:lead",
        "ask-1"
      ],
      "signal_kind": "unanswered-ask",
      "scope": "release:fixture",
      "subject": {
        "logical_board": "board:lead",
        "event_id": "ask-1",
        "native": {
          "repository": "fixture/workspace",
          "issue": 900,
          "comment": 9101
        }
      },
      "owner_role": "role:release-fixture/lead",
      "opening_event": {
        "logical_board": "board:lead",
        "event_id": "ask-1"
      },
      "opening_native": {
        "repository": "fixture/workspace",
        "issue": 900,
        "comment": 9101
      },
      "clearing_action": "answer-ask",
      "resolution": {
        "event": {
          "logical_board": "board:lead",
          "event_id": "answer-1"
        },
        "native": {
          "repository": "fixture/workspace",
          "issue": 900,
          "comment": 9111
        },
        "evidence_refs": [
          "evidence:answer"
        ],
        "actor": "actor:release-fixture/lead/session-lead/g1",
        "authority_ref": "authority:lead",
        "disposition": "answer"
      },
      "coverage": "complete",
      "opening_actor": "actor:alpha/orchestrator/session-orch-a/g1",
      "opening_authority": "authority:orchestrator",
      "owner_authority": "authority:lead",
      "opening_evidence_refs": []
    },
    "fault": {
      "identity": [
        "fixture/workspace",
        "fixture-run",
        "release:fixture",
        "tool-fault",
        "board:lead",
        "fault-1"
      ],
      "signal_kind": "tool-fault",
      "scope": "release:fixture",
      "subject": {
        "logical_board": "board:lead",
        "event_id": "fault-1",
        "native": {
          "repository": "fixture/workspace",
          "issue": 900,
          "comment": 9102
        }
      },
      "owner_role": "role:release-fixture/lead",
      "opening_event": {
        "logical_board": "board:lead",
        "event_id": "fault-1"
      },
      "opening_native": {
        "repository": "fixture/workspace",
        "issue": 900,
        "comment": 9102
      },
      "clearing_action": "repair-fault",
      "resolution": {
        "event": {
          "logical_board": "board:lead",
          "event_id": "repair-1"
        },
        "native": {
          "repository": "fixture/workspace",
          "issue": 900,
          "comment": 9112
        },
        "evidence_refs": [
          "evidence:repair"
        ],
        "actor": "actor:release-fixture/lead/session-lead/g1",
        "authority_ref": "authority:lead",
        "disposition": "repair"
      },
      "coverage": "complete",
      "opening_actor": "actor:alpha/orchestrator/session-orch-a/g1",
      "opening_authority": "authority:orchestrator",
      "owner_authority": "authority:lead",
      "opening_evidence_refs": [
        "evidence:fault-report"
      ]
    }
  },
  "checkpoints": [
    {
      "prefix": 2,
      "accepted_event_ids": [
        "ask-1",
        "fault-1"
      ],
      "diagnostic_event_ids": [],
      "open": [
        "ask-1",
        "fault-1"
      ],
      "resolved": []
    },
    {
      "prefix": 4,
      "accepted_event_ids": [
        "ask-1",
        "fault-1"
      ],
      "diagnostic_event_ids": [],
      "open": [
        "ask-1",
        "fault-1"
      ],
      "resolved": []
    },
    {
      "prefix": 5,
      "accepted_event_ids": [
        "ask-1",
        "fault-1"
      ],
      "diagnostic_event_ids": [
        "ask-wrong-scope"
      ],
      "open": [
        "ask-1",
        "fault-1"
      ],
      "resolved": []
    },
    {
      "prefix": 6,
      "accepted_event_ids": [
        "ask-1",
        "fault-1"
      ],
      "diagnostic_event_ids": [
        "ask-wrong-scope",
        "ask-wrong-actor"
      ],
      "open": [
        "ask-1",
        "fault-1"
      ],
      "resolved": []
    },
    {
      "prefix": 7,
      "accepted_event_ids": [
        "ask-1",
        "fault-1"
      ],
      "diagnostic_event_ids": [
        "ask-wrong-scope",
        "ask-wrong-actor",
        "ask-wrong-subject"
      ],
      "open": [
        "ask-1",
        "fault-1"
      ],
      "resolved": []
    },
    {
      "prefix": 8,
      "accepted_event_ids": [
        "ask-1",
        "fault-1"
      ],
      "diagnostic_event_ids": [
        "ask-wrong-scope",
        "ask-wrong-actor",
        "ask-wrong-subject",
        "fault-wrong-scope"
      ],
      "open": [
        "ask-1",
        "fault-1"
      ],
      "resolved": []
    },
    {
      "prefix": 9,
      "accepted_event_ids": [
        "ask-1",
        "fault-1"
      ],
      "diagnostic_event_ids": [
        "ask-wrong-scope",
        "ask-wrong-actor",
        "ask-wrong-subject",
        "fault-wrong-scope",
        "fault-wrong-actor"
      ],
      "open": [
        "ask-1",
        "fault-1"
      ],
      "resolved": []
    },
    {
      "prefix": 10,
      "accepted_event_ids": [
        "ask-1",
        "fault-1"
      ],
      "diagnostic_event_ids": [
        "ask-wrong-scope",
        "ask-wrong-actor",
        "ask-wrong-subject",
        "fault-wrong-scope",
        "fault-wrong-actor",
        "fault-wrong-subject"
      ],
      "open": [
        "ask-1",
        "fault-1"
      ],
      "resolved": []
    },
    {
      "prefix": 11,
      "accepted_event_ids": [
        "ask-1",
        "fault-1",
        "answer-1"
      ],
      "diagnostic_event_ids": [
        "ask-wrong-scope",
        "ask-wrong-actor",
        "ask-wrong-subject",
        "fault-wrong-scope",
        "fault-wrong-actor",
        "fault-wrong-subject"
      ],
      "open": [
        "fault-1"
      ],
      "resolved": [
        "ask-1"
      ]
    },
    {
      "prefix": 12,
      "accepted_event_ids": [
        "ask-1",
        "fault-1",
        "answer-1",
        "repair-1"
      ],
      "diagnostic_event_ids": [
        "ask-wrong-scope",
        "ask-wrong-actor",
        "ask-wrong-subject",
        "fault-wrong-scope",
        "fault-wrong-actor",
        "fault-wrong-subject"
      ],
      "open": [],
      "resolved": [
        "ask-1",
        "fault-1"
      ]
    }
  ],
  "rejected_resolution_reasons": {
    "ask-wrong-scope": "scope mismatch",
    "ask-wrong-actor": "authority mismatch",
    "ask-wrong-subject": "subject/cause mismatch",
    "fault-wrong-scope": "scope mismatch",
    "fault-wrong-actor": "authority mismatch",
    "fault-wrong-subject": "subject/cause mismatch"
  },
  "per_invocation": {
    "dispatch_reader_calls": 1,
    "logical_board_observations": 1,
    "task_count": 0,
    "reservation_count": 0,
    "writer_charge": 0,
    "task_lifecycle_metric_delta": 0,
    "provider_posts": 0
  }
}
```

### A08 — Coordinator and uncertain allocation are explicit

Expected oracle (not an executed result):

```json
{
  "preview_allowed": true,
  "new_commit": "capacity-coordinator-unavailable",
  "unknown_charge": 1,
  "automatic_new_send": false,
  "retry_identity_unchanged": true,
  "cap_one_trace": {
    "observations": [
      {
        "step": "fresh-after-unknown-post",
        "active": 0,
        "reserved": 0,
        "unknown": 1,
        "total_charge": 1,
        "free": 0,
        "allocation_ids": [
          "alloc-a1"
        ],
        "visible_reservation": false,
        "used_starts": 1,
        "other_preview_refusal": "shared-cap",
        "other_commit": "refused",
        "other_commit_effects": 0
      },
      {
        "step": "event-visible-before-store-reconcile",
        "active": 0,
        "reserved": 1,
        "unknown": 0,
        "total_charge": 1,
        "free": 0,
        "allocation_ids": [
          "alloc-a1"
        ],
        "visible_reservation": true,
        "used_starts": 1,
        "other_preview_refusal": "shared-cap",
        "other_commit": "refused",
        "other_commit_effects": 0
      },
      {
        "step": "after-reconcile-reopen-store",
        "active": 0,
        "reserved": 1,
        "unknown": 0,
        "total_charge": 1,
        "free": 0,
        "allocation_ids": [
          "alloc-a1"
        ],
        "visible_reservation": true,
        "used_starts": 1,
        "other_preview_refusal": "shared-cap",
        "other_commit": "refused",
        "other_commit_effects": 0
      },
      {
        "step": "reconciled-store-earlier-board-frontier",
        "active": 0,
        "reserved": 0,
        "unknown": 1,
        "total_charge": 1,
        "free": 0,
        "allocation_ids": [
          "alloc-a1"
        ],
        "visible_reservation": false,
        "used_starts": 1,
        "other_preview_refusal": "shared-cap",
        "other_commit": "refused",
        "other_commit_effects": 0
      },
      {
        "step": "confirmed-start",
        "active": 1,
        "reserved": 0,
        "unknown": 0,
        "total_charge": 1,
        "free": 0,
        "allocation_ids": [
          "alloc-a1"
        ],
        "visible_reservation": true,
        "used_starts": 1,
        "other_preview_refusal": "shared-cap",
        "other_commit": "refused",
        "other_commit_effects": 0
      }
    ],
    "negative_variants": {
      "capacity_coverage": "unknown",
      "known_receipts_remain_charged": true,
      "exact_free_claim_allowed": false,
      "new_allocation": "refused",
      "speculative_identity_merge": false
    },
    "original_operation_post_count": 1,
    "reconciliation_additional_posts": 0,
    "reader_writes": 0,
    "observation_calls_per_pool_per_read": 1
  }
}
```

### D05 — Preclaim manual condition stamp binds exact task, gate, clause, source and checker

Expected oracle (not an executed result):

```json
{
  "base_readiness": "READY",
  "satisfied_by": "decision-condition-1",
  "base_holder_state": "unheld",
  "reservation_created": false,
  "all_variants_readiness": "CHECK",
  "variants": {
    "wrong-task": "CHECK",
    "wrong-gate": "CHECK",
    "wrong-source": "CHECK",
    "card-source-changed": "CHECK",
    "wrong-checker": "CHECK",
    "wrong-authority": "CHECK",
    "condition-changed": "CHECK",
    "evidence-missing": "CHECK",
    "evidence-ref-missing": "CHECK",
    "expired": "CHECK",
    "invented-reservation": "CHECK"
  }
}
```

## Source behavior inventory

The following crosswalk references the numbered pinned inventory rows in [TD-1b tests](td-1b-tests.md). Shared semantic cases are grouped rather than duplicating source-specific Astrid parsing or later effects. Crosswalk entries are related coverage, not a claim that the original source nodes were executed or individually recreated.

| Inventory # | Exact source node | Target behavior / boundary |
| --- | --- | --- |
| 16 | `scripts/test_dev_transitions.py::DevDependsRangeTests::test_a_range_names_every_card_between_its_ends` | E12; normalized dependency input, legacy range parsing deferred |
| 17 | `scripts/test_dev_transitions.py::DevDependsRangeTests::test_a_range_whose_ends_are_not_cards_stays_prose` | D05/E12; unresolved condition, not legacy parser |
| 49 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_a_card_depending_on_a_proof_only_card_counts_it_done` | E03/E06; verified closure |
| 50 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_task_ready_counts_a_closed_card_whose_tick_is_not_on_main` | E03 |
| 51 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_task_ready_counts_a_proof_only_card_closed_on_the_board` | E03 |
| 61 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_a_recorded_hold_is_neither_ready_nor_claimable` | D05; gate/readiness evidence |
| 67 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_task_ready_held_lists_a_board_reservation_main_does_not_show` | E02/E03 |
| 68 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_task_ready_plan_view_holds_a_board_reservation_main_does_not_show` | E02/E09; view rendering deferred |
| 69 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_task_ready_never_offers_unreserved_worker_evidence_as_a_fresh_start` | E12/E14; exact custody |
| 74 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_task_ready_reads_card_ids_out_of_prose_depends_cells` | D05/E12; legacy prose normalization deferred |
| 75 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_task_ready_shows_unclosed_cross_plan_card_as_waiting` | E03/E12; exact dependency |
| 76 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_task_ready_reads_a_dependency_id_that_ends_its_sentence` | E12; punctuation normalization deferred |
| 84 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_whole_plan_dependencies_and_bracketed_notes` | E09/E12; normalized references |
| 86 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_dependencies_require_recorded_closure_on_plan_branch` | E03/E06; verified closure port |
| 87 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_a_dependency_closed_line_with_an_unknown_cleanup_clause_still_counts` | E06; opaque cleanup text not authoritative |
| 88 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_a_dependency_row_note_after_the_approval_does_not_break_its_closed_line` | E03/E06; closure port |
| 89 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_a_dependency_postscript_cannot_change_the_closed_claims` | E10; immutable original evidence |
| 91 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_task_ready_held_and_free_send_each_identical_read_once` | one-read assertions in E01/E13; actual view use deferred |
| 92 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_task_ready_held_skips_a_card_closed_on_main_with_its_reservation_unanswered` | E06 |
| 107 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_task_ready_a_board_release_of_mains_holder_frees_the_card` | E04/E05 |
| 108 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_task_ready_another_holders_board_release_frees_nothing` | E05 |
| 109 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_task_ready_a_board_release_older_than_the_holders_reservation_frees_nothing` | E05 |
| 127 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_accept_takes_the_proof_of_an_orchestrator_holding_the_card_as_its_own_holder` | E08; accept consumer deferred |
| 128 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_accept_takes_the_proof_of_an_orchestrator_on_a_local_session_id` | E08 |
| 133 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_accept_takes_a_ruling_from_an_orchestrator_recorded_by_a_bare_session_uuid` | E08 |
| 150 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_a_card_closed_by_accept_frees_the_card_that_depends_on_it` | E03 |
| 151 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_task_ready_counts_an_accepted_card_closed_before_its_tick_reaches_main` | E03 |
| 159 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_a_release_or_merged_reply_frees_the_reservation` | E04/E05/E03 |
| 160 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_a_reservation_is_not_answered_by_a_release_or_merged_for_a_longer_card_id` | E12 |
| 173 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_legacy_closed_dependency_must_be_on_the_plan_branch` | E06; closure port |
| 174 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_cross_plan_dependencies_require_closed_card_without_local_board_proof` | E03/E06; no bare tick substituted |
| 175 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_external_otto_release_dependency_uses_recorded_source` | D05/E12; source-specific resolver deferred |
| 176 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_review_and_declined_dependency_dispositions` | D05; disposition decisions later |
| 177 | `scripts/test_dev_transitions.py::DevWorkflowTransitionsTests::test_review_dependency_accepts_only_exact_record_correction_pr` | D05; exact subject; correction-PR policy later |
| 209 | `scripts/test_dev_transitions.py::DevTaskReadyHoldersTests::test_task_ready_held_reads_a_start_ack_the_holder_posted_itself` | E02 |
| 211 | `scripts/test_dev_transitions.py::DevTaskReadyHoldersTests::test_task_ready_held_reads_a_start_ack_that_names_its_chat_as_a_link` | E02; normalization deferred |
| 212 | `scripts/test_dev_transitions.py::DevTaskReadyHoldersTests::test_task_ready_held_ignores_a_resume_from_anyone_but_the_orchestrator` | E08/E14; exact authority |
| 213 | `scripts/test_dev_transitions.py::DevTaskReadyHoldersTests::test_task_ready_held_release_or_merged_reply_ends_the_hold` | E03/E04 |
| 214 | `scripts/test_dev_transitions.py::DevTaskReadyHoldersTests::test_board_closures_read_only_the_tools_merge_marker_and_rebuild_its_tick` | E03/E06; regenerate effect later |
| 215 | `scripts/test_dev_transitions.py::DevTaskReadyHoldersTests::test_task_ready_held_a_merged_longer_card_id_does_not_end_the_hold` | E12 |
| 218 | `scripts/test_dev_transitions.py::DevTaskReadyHoldersTests::test_task_ready_held_a_holder_status_after_blocked_is_active_again` | E14; no unadmitted resume |
| 219 | `scripts/test_dev_transitions.py::DevTaskReadyHoldersTests::test_task_ready_held_a_delivered_ruling_on_a_blocked_card_is_active_again` | E01/E14 |
| 222 | `scripts/test_dev_transitions.py::DevTaskReadyHoldersTests::test_task_ready_held_a_holder_status_after_blocked_keeps_an_undelivered_resume` | E01/E14 |
| 223 | `scripts/test_dev_transitions.py::DevTaskReadyHoldersTests::test_task_ready_held_a_late_delivered_ack_does_not_hide_the_holders_next_stop` | E01 |
| 224 | `scripts/test_dev_transitions.py::DevTaskReadyHoldersTests::test_task_ready_held_reads_acks_that_reply_by_message_id` | E13; exact reply aliases |

## Proof and claims left

Connector-only authoring: pinned contract/card and source inventory read; landed HB/DT signatures inspected; fixture JSON parsed; branch is based on the exact repinned SHA. The following runtime commands are **not run by this author** and must be run by the dispatcher on the published candidate (then again on the merged project head):

- `python3 -m unittest discover -s tests -p test_dispatch_events.py`
- `python3 -m unittest discover -s tests -p test_dispatch_state.py` (includes A08)
- `python3 -m unittest discover -s tests -p test_dispatch_config.py`
- `python3 -m unittest discover -s tests -p test_config.py`
- `otto check` in `dev/`

No production deployment, board edit, admission effect or source-repository command was executed. No runtime exit code is claimed. The exact branch and commit comparison are reported in the board handoff.
