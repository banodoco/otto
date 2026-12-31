# MQ-7 / MQ-8 live pilot receipt (COMPLETE)

- started: 2026-12-30T20:53:16Z
- finished: 2026-12-30T20:57:31Z

## Checks
- PASS: policy commit is an exact 40-char pin
- PASS: ledger read from the pinned commit, clean - commit=[hex] dirty=False
- PASS: lead explicitly go on fleet.lifecycle - explicit rule lead-allocate
- PASS: orchestrator explicitly go on fleet.lifecycle - explicit rule orchestrator-allocate
- PASS: owner-only spend fence intact for lead - owner_only NO-GO
- PASS: protected config loaded from its 0o400 file with production on
- PASS: inventory complete - 38 hosts
- PASS: migration reconciled with no blockers
- PASS: every existing host is registered PRE_EXISTING - {'pre-existing': 38} wrong=0
- PASS: PRE_EXISTING records are in the host book - 38/38
- PASS: successor holds the lease and every old writer is fenced with no spend - fenced=4 proofs=4
- PASS: generation-1 writer refused writer-fenced (reserve/stop/release) - writer-fenced/writer-fenced/writer-fenced
- PASS: zero AWS mutating calls while proving the fence - 0 -> 0
- PASS: Lead start through the real stack is started - started None 
- PASS: exactly one AWS launch - 1 launches
- PASS: alloc1 is active/booting on a recorded host and held by the Lead - state=booting holder=otto-lead
- PASS: host1 is not a pre-existing host
- PASS: describe_by_token finds host1 live - state=pending
- PASS: host1 is registered EXCLUSIVE_DISPOSABLE for alloc1 by the stack - None
- PASS: replay of the same operation_id returns the same alloc1 - reused/existing
- PASS: replay made zero AWS launches - 1->1
- PASS: replay made zero AWS mutations
- PASS: Hub authenticates as the authorized writer - peteromallet
- PASS: Hub repository visibility is private - private
- PASS: publisher.sync (after Lead launch) ok and current - fault=None pending=() created=1 edited=0 unchanged=0
- PASS: after Lead launch: #41 readback carries no instance id, client token, ARN or account id - leak=None exact=0
- PASS: #41 summary shows 1 machine(s) - 1
- PASS: #41 has exactly 1 allocation comment, held by Lead - [{'id': 8234356879, 'url': 'https://github.com/peteromallet/otto-hub/issues/41#issuecomment-8234356879', 'status': 'running', 'holder': 'Lead', 'author': 'peteromallet', 'updated_at': '2026-12-30T20:53:44Z'}]
- PASS: Orchestrator claims the lane appointment - None 
- PASS: claim hands alloc1 over in Fleet - {'alloc-1ccaa7ba44b104ab': 'recorded'}
- PASS: alloc1.holder is now pilot-orchestrator - pilot-orchestrator
- PASS: Orchestrator request reuses the SAME alloc1 and host1 - reused/existing
- PASS: reuse made zero new AWS launches - 1->1
- PASS: the reservation stays the Lead's, the holder is the Orchestrator - otto-lead/pilot-orchestrator
- PASS: publisher.sync (after Orchestrator handover) ok and current - fault=None pending=() created=0 edited=1 unchanged=0
- PASS: after Orchestrator handover: #41 readback carries no instance id, client token, ARN or account id - leak=None exact=0
- PASS: the SAME #41 comment was edited in place Lead -> Orchestrator - [{'id': 8234356879, 'url': 'https://github.com/peteromallet/otto-hub/issues/41#issuecomment-8234356879', 'status': 'running', 'holder': 'Orchestrator', 'author': 'peteromallet', 'updated_at': '2026-12-30T20:53:52Z'}]
- PASS: #41 still shows 1 machine(s) - 1
- PASS: second project in the lane is refused ceiling-reached - waiting ceiling-reached 1 of 1 machines are held
- PASS: cap refusal made zero AWS mutations - {'launch': 1, 'stop': 0, 'terminate': 0, 'mutations': 1, 'list': 9, 'describe_by_token': 2}->{'launch': 1, 'stop': 0, 'terminate': 0, 'mutations': 1, 'list': 10, 'describe_by_token': 2}
- PASS: cap refusal reserved nothing and queued nothing
- PASS: operator decision says NO ROOM: this request is not queued
- PASS: verified checkpoint stored for mq7-lead-pilot - sequence=1
- PASS: alloc1 is released (terminated) - released/terminated
- PASS: exactly one terminate call for host1 - 0->1
- PASS: reconcile_storage(host1) verified with 0 GiB retained - settle verified=True retained=0 reading=0/True
- PASS: describe_by_token(alloc1) still returns host1, terminated, from retained history - terminated
- PASS: one release in Fleet history - ['reserve', 'launch_attempt', 'launch_confirmed', 'host_observed', 'handover', 'release_requested', 'release_requested', 'release_requested', 'release']
- PASS: publisher.sync (after alloc1 release) ok and current - fault=None pending=() created=0 edited=1 unchanged=0
- PASS: after alloc1 release: #41 readback carries no instance id, client token, ARN or account id - leak=None exact=0
- PASS: alloc1 comment preserved as released (terminated), same comment id - [{'id': 8234356879, 'url': 'https://github.com/peteromallet/otto-hub/issues/41#issuecomment-8234356879', 'status': 'released (terminated)', 'holder': 'Orchestrator', 'author': 'peteromallet', 'updated_at': '2026-12-30T20:54:52Z'}]
- PASS: #41 summary shows 0 machine(s) - 0
- PASS: Orchestrator starts the replacement mq8-replacement - started None 
- PASS: replacement is a distinct allocation and host
- PASS: exactly one more AWS launch - 1->2
- PASS: host2 is not a pre-existing host
- PASS: describe_by_token finds host2 live - pending
- PASS: publisher.sync (after replacement) ok and current - fault=None pending=() created=1 edited=0 unchanged=1
- PASS: after replacement: #41 readback carries no instance id, client token, ARN or account id - leak=None exact=0
- PASS: alloc2 has its own comment and the alloc1 comment stays intact - [{'id': 8234356879, 'url': 'https://github.com/peteromallet/otto-hub/issues/41#issuecomment-8234356879', 'status': 'released (terminated)', 'holder': 'Orchestrator', 'author': 'peteromallet', 'updated_at': '2026-12-30T20:54:52Z'}, {'id': 8234391596, 'url': 'https://github.com/peteromallet/otto-hub/issues/41#issuecomment-8234391596', 'status': 'held (starting)', 'holder': 'Orchestrator', 'author': 'peteromallet', 'updated_at': '2026-12-30T20:55:07Z'}]
- PASS: #41 summary shows 1 distinct machine(s) - 1
- PASS: store reports starts paused
- PASS: current controller refuses with starts-paused - refused starts-paused
- PASS: fresh second controller refuses with starts-paused - refused starts-paused
- PASS: paused refusals made zero AWS mutations - {'launch': 2, 'stop': 0, 'terminate': 1, 'mutations': 3, 'list': 11, 'describe_by_token': 14}->{'launch': 2, 'stop': 0, 'terminate': 1, 'mutations': 3, 'list': 13, 'describe_by_token': 14}
- PASS: alloc2 stays intact under the pause - booting host=running
- PASS: verified checkpoint stored for mq8-replacement - sequence=1
- PASS: alloc2 released (terminated) under the paused store - released/terminated
- PASS: exactly one terminate call for host2 - 1->2
- PASS: reconcile_storage(host2) verified, 0 GiB retained - retained=0 reading=0/True
- PASS: new starts remain paused after cleanup
- PASS: publisher.sync (final) ok and current - fault=None pending=() created=0 edited=1 unchanged=1
- PASS: final: #41 readback carries no instance id, client token, ARN or account id - leak=None exact=0
- PASS: final #41 summary shows 0 machine(s) - 0
- PASS: final #41 keeps both retired comments - [{'id': 8234356879, 'url': 'https://github.com/peteromallet/otto-hub/issues/41#issuecomment-8234356879', 'status': 'released (terminated)', 'holder': 'Orchestrator', 'author': 'peteromallet', 'updated_at': '2026-12-30T20:54:52Z'}, {'id': 8234391596, 'url': 'https://github.com/peteromallet/otto-hub/issues/41#issuecomment-8234391596', 'status': 'released (terminated)', 'holder': 'Orchestrator', 'author': 'peteromallet', 'updated_at': '2026-12-30T20:57:21Z'}]
- PASS: neither host1 nor host2 is running (transport.list_hosts) - running pilot hosts=0
- PASS: this pilot made no stop/terminate/start/extend call on any pre-existing host - 2 guarded calls, all on pilot hosts
- PASS: ec2_cli list shows zero pilot hosts running - rc=0 listed=38 running_pilot=0

## Steps
### AWS baseline (read-only)
- pre_existing_hosts: 38
- states: {"running": 24, "stopped": 14}
### Protected config
- mode: 0400
- sha256: [redacted]
- ceilings: {"lane:otto-dev/pilot": 1, "portfolio:otto": 40, "release:otto-dev/organisations": 3, "workspace:otto-dev": 4}
- cost_bounds: {"host_class": "medium", "hourly_rate_usd": 0.0416, "max_lease_seconds": 7200, "max_machine_hours": 24.0, "max_storage_gib": 2100, "max_total_lifetime_seconds": 28800, "storage_gib_month_usd": 0.08}
- allowed_host_classes: ["medium"]
### MQ-7 reconcile
- existing_hosts: 38
- classes: {"pre-existing": 38}
- reported_storage_gib: [50]
- blockers: []
- history_events: 0
### MQ-7 legacy writer fencing
- proofs: [{"effects": false, "release": "writer-fenced", "reserve": "writer-fenced", "stop": "writer-fenced", "writer": "legacy-fleet-baseline-controller/1"}, {"effects": false, "release": "writer-fenced", "reserve": "writer-fenced", "stop": "writer-fenced", "writer": "legacy-calibration-ec2/1"}, {"effects": false, "release": "writer-fenced", "reserve": "writer-fenced", "stop": "writer-fenced", "writer": "legacy-ec2-operator-cli/1"}, {"effects": false, "release": "writer-fenced", "reserve": "writer-fenced", "stop": "writer-fenced", "writer": "fleet-quota-live/1"}]
- aws_before: {"describe_by_token": 0, "launch": 0, "list": 2, "mutations": 0, "stop": 0, "terminate": 0}
- aws_after: {"describe_by_token": 0, "launch": 0, "list": 6, "mutations": 0, "stop": 0, "terminate": 0}
- enforcement_gaps: ["deploy/aws/fleet-baseline/controller/index.py (archived-controller) is fenced at the Fleet lease; its own code is not changed here, so it must be removed or routed through admission by the AP-D2 / Fleet #422 rollout", "otto/calibration/ec2.py (direct-calibration-launch) is fenced at the Fleet lease; its own code is not changed here, so it must be removed or routed through admission by the AP-D2 / Fleet #422 rollout", "deploy/aws/driver/ec2_cli.py (operator-start-attach-restart) is fenced at the Fleet lease; its own code is not changed here, so it must be removed or routed through admission by the AP-D2 / Fleet #422 rollout"]
### MQ-7 Lead launch
- allocation: alloc-1ccaa7ba44b104ab
- state: booting
- holder: otto-lead
- history: ["reserve", "launch_attempt", "launch_confirmed"]
- host_state: pending
- aws: {"describe_by_token": 0, "launch": 1, "list": 7, "mutations": 1, "stop": 0, "terminate": 0}
- lane_appointment: apt-27a4f54ccbec
### MQ-7 replay
- status: reused
- outcome: existing
- aws_before: {"describe_by_token": 1, "launch": 1, "list": 7, "mutations": 1, "stop": 0, "terminate": 0}
- aws_after: {"describe_by_token": 2, "launch": 1, "list": 8, "mutations": 1, "stop": 0, "terminate": 0}
### Hub binding
- destination: peteromallet/otto-hub#41
- audience: private (verified against the repo)
- writer: peteromallet
- note: approved_audience is the GitHub visibility literal 'private' because AudiencePolicy.verify compares it with the visibility the Hub reports
### #41 readback: after Lead launch
- machines: 1
- fleet_revision: 4
- comments: [{"author": "peteromallet", "holder": "Lead", "id": 8234356879, "status": "running", "updated_at": "2026-12-30T20:53:44Z", "url": "https://github.com/peteromallet/otto-hub/issues/41#issuecomment-8234356879"}]
- body_chars: 2027
### #41 readback: after Orchestrator handover
- machines: 1
- fleet_revision: 5
- comments: [{"author": "peteromallet", "holder": "Orchestrator", "id": 8234356879, "status": "running", "updated_at": "2026-12-30T20:53:52Z", "url": "https://github.com/peteromallet/otto-hub/issues/41#issuecomment-8234356879"}]
- body_chars: 2027
### MQ-8 reuse
- status: reused
- aws_before: {"describe_by_token": 2, "launch": 1, "list": 8, "mutations": 1, "stop": 0, "terminate": 0}
- aws_after: {"describe_by_token": 2, "launch": 1, "list": 9, "mutations": 1, "stop": 0, "terminate": 0}
- holder: pilot-orchestrator
- comment_id: 8234356879
### MQ-8 cap refusal
- status: waiting
- code: ceiling-reached
- detail: 1 of 1 machines are held
- aws_before: {"describe_by_token": 2, "launch": 1, "list": 9, "mutations": 1, "stop": 0, "terminate": 0}
- aws_after: {"describe_by_token": 2, "launch": 1, "list": 10, "mutations": 1, "stop": 0, "terminate": 0}
- operator_decision: NO ROOM: this request is not queued
Nothing was changed.

Why         1 of 1 machines are held [ceiling-reached]

Next safe action
  1. Wait for a verified release in lane pilot, or post one addressed REQUEST to the
     approver with run the run, the shortfall, duration, reason and operation the original
     operation; the approver consults the responsible Lead.
  2. Then retry with the same operation ID.
Nothing retries, upgrades or evicts automatically.

### #41 readback: after alloc1 release
- machines: 0
- fleet_revision: 9
- comments: [{"author": "peteromallet", "holder": "Orchestrator", "id": 8234356879, "status": "released (terminated)", "updated_at": "2026-12-30T20:54:52Z", "url": "https://github.com/peteromallet/otto-hub/issues/41#issuecomment-8234356879"}]
- body_chars: 2027
### MQ-7/MQ-8 verified drain and release
- close: closed
- final_state: released
- disposition: terminated
- retained_storage_gib: 0
- history: ["reserve", "launch_attempt", "launch_confirmed", "host_observed", "handover", "release_requested", "release_requested", "release_requested", "release"]
- aws_before: {"describe_by_token": 2, "launch": 1, "list": 10, "mutations": 1, "stop": 0, "terminate": 0}
- aws_after: {"describe_by_token": 11, "launch": 1, "list": 10, "mutations": 2, "stop": 0, "terminate": 1}
### #41 readback: after replacement
- machines: 1
- fleet_revision: 12
- comments: [{"author": "peteromallet", "holder": "Orchestrator", "id": 8234356879, "status": "released (terminated)", "updated_at": "2026-12-30T20:54:52Z", "url": "https://github.com/peteromallet/otto-hub/issues/41#issuecomment-8234356879"}, {"author": "peteromallet", "holder": "Orchestrator", "id": 8234391596, "status": "held (starting)", "updated_at": "2026-12-30T20:55:07Z", "url": "https://github.com/peteromallet/otto-hub/issues/41#issuecomment-8234391596"}]
- body_chars: 2028
### MQ-8 single live replacement
- allocation: alloc-b55be5db5c6892a6
- state: booting
- holder: pilot-orchestrator
- aws_before: {"describe_by_token": 13, "launch": 1, "list": 10, "mutations": 2, "stop": 0, "terminate": 1}
- aws_after: {"describe_by_token": 13, "launch": 2, "list": 11, "mutations": 3, "stop": 0, "terminate": 1}
### MQ-7 rollback proof
- current_controller: refused/starts-paused
- second_controller: refused/starts-paused
- aws_before: {"describe_by_token": 14, "launch": 2, "list": 11, "mutations": 3, "stop": 0, "terminate": 1}
- aws_after: {"describe_by_token": 14, "launch": 2, "list": 13, "mutations": 3, "stop": 0, "terminate": 1}
### #41 readback: final
- machines: 0
- fleet_revision: 21
- comments: [{"author": "peteromallet", "holder": "Orchestrator", "id": 8234356879, "status": "released (terminated)", "updated_at": "2026-12-30T20:54:52Z", "url": "https://github.com/peteromallet/otto-hub/issues/41#issuecomment-8234356879"}, {"author": "peteromallet", "holder": "Orchestrator", "id": 8234391596, "status": "released (terminated)", "updated_at": "2026-12-30T20:57:21Z", "url": "https://github.com/peteromallet/otto-hub/issues/41#issuecomment-8234391596"}]
- body_chars: 2028
### MQ-7/MQ-8 final cleanup
- close: closed
- final_state: released
- aws_before: {"describe_by_token": 15, "launch": 2, "list": 13, "mutations": 3, "stop": 0, "terminate": 1}
- aws_after: {"describe_by_token": 37, "launch": 2, "list": 13, "mutations": 4, "stop": 0, "terminate": 2}
### Pre-existing hosts after the pilot
- count_before: 38
- missing: 0
- state_changes_by_other_fleet_users: []
- note: any state change listed here was not made by this pilot (the SafeTransport call log shows only pilot-host terminates)
### #41 comment permalinks
- alloc1_started: https://github.com/peteromallet/otto-hub/issues/41#issuecomment-8234356879
- alloc1_released: https://github.com/peteromallet/otto-hub/issues/41#issuecomment-8234356879
- alloc2_started: https://github.com/peteromallet/otto-hub/issues/41#issuecomment-8234391596
- alloc2_released: https://github.com/peteromallet/otto-hub/issues/41#issuecomment-8234391596
### AWS call totals
- calls: {"describe_by_token": 38, "launch_host": 2, "list_hosts": 13, "reconcile_storage": 8, "terminate_host": 2}
- pilot_hosts_left_running: 0

## Notes
- alloc1 close attempt 1: pending disposition-unverified
- alloc1 close attempt 2: pending disposition-unverified
- alloc1 close attempt 3: closed None
- alloc2 close attempt 1: pending disposition-unverified
- alloc2 close attempt 2: pending disposition-unverified
- alloc2 close attempt 3: pending disposition-unverified
- alloc2 close attempt 4: pending disposition-unverified
- alloc2 close attempt 5: pending disposition-unverified
- alloc2 close attempt 6: pending disposition-unverified
- alloc2 close attempt 7: closed None
