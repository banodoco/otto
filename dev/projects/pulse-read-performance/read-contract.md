# Which Pulse reads can be shared

## Scope and evidence

Use one coordinator inside a trusted broker process. A caller names an endpoint and representation. The authenticated request context determines the reader and effective permissions on that endpoint. A caller cannot supply an access group. An unresolved actor gets no shared response. Keep ordinary authorized reads available independently. Leave cross-host deployment off until the operator verifies that group resolution and measures overlapping requests.

The reference workload at 2026-12-26 04:50 UTC has 50 callers and three pages each. For one board this gives 150 independent requests, 15 with five independent processes, or three with one authorized coordinator. Two access groups cost six pages even on the same board. Fifty distinct boards still cost 150. These are fixture counts. Actual cross-machine overlap is unknown. A distributed body cache adds retention and authorization work and cannot remove distinct-board fan-out. The initial deployment target is the process already holding the authenticated request.

## Read and quota rules

- Resolve a current actor, visibility group, revision, charge owner and expiry on each read. A local CLI label carries no cross-host authority. Use a new revision whenever access changes. Recheck at delivery and around a fetch. A revoked request cannot receive the value.
- Key an observation by schema version, visibility group, revision, charge owner, full endpoint including query and page, and representation. Different principals may see the same page only if the broker proves the same access. Charge the installation or user independently of the read group. Keep cursors, answers, grants, journal entries and confirmation reads private.
- Only successful bounded JSON observations are reusable. Return a separate decoded copy to each reader. Expire after 60 seconds in the fixture, measured from the start of collection. An older response cannot overwrite a new generation. A caller must treat missing, expired or incomplete evidence as unknown. Do a full sweep by 15 minutes or immediately on a coverage hole. Keep direct reads for verification, approvals, spend, send readback and new custody.
- Coalesce identical requests before spending quota. Preserve the control reserve. Limit routine calls by remaining capacity and in-flight work. A reset admits a single bounded probe. Readers that time out retain their obligation. A refusal, stale retry or incomplete page never becomes a clean result.

## First isolation review

The independent review of [a14c3272](https://github.com/banodoco/otto/commit/a14c3272a699e7d137544d93ce56a92db8872081) returned **HOLD**. A follower could inherit another reader’s transport exception. Unqualified JSON could be taken for a complete page. An abandoned partition could retain data indefinitely.

The corrected broker requires the authenticated adapter to return an explicit HTTP 200 result with a complete page and collection timestamp. Each reader receives a separate value and can request the original cutoff with `observe`. Grant checks bracket delivery, including the decode step. Timeouts and failed flights leave coverage unknown. An independent timer expires unused pages even after the last reader leaves. A coordinator keeps at most 128 authorized pages of at most 4 MiB each. The 60-second default applies to the age of the source. A shorter grant lifetime also bounds retention. The 900-second ceiling does not replace the consumer’s full sweep.

An exhausted bucket admits one single-page probe after reset. In-flight probes exclude competitors. A failed probe backs off. Older windows cannot overwrite newer observations, and out-of-order replies cannot increase the balance within a window. A retry must pass admission again.

Keep deployment off until parity, cross-process fairness, measured benefit and authoritative fallback have been verified.

## Measurements and residual load

Run `PYTHONPATH=tests python3 -m unittest test_pulse_read_cost test_pulse_read_parity test_shared_reads test_github_budget`. The cost fixture executes Otto’s board-page and portfolio paths against synthetic GitHub responses. The four profiles replay board walks, including a fourteen-board mix. They exclude live authentication, service queues, local graph construction, proof discovery and branch lookups. Report these as unmeasured stages, separate from the page timings. The full pending and rollout decisions still require parity and a real traffic sample.

Astrid at [9b9e24cd](https://github.com/banodoco/astrid-dev/commit/9b9e24cd644bdf7194c491401df05a843a865508) has separate paths. [boards.py](https://github.com/banodoco/astrid-dev/blob/9b9e24cd644bdf7194c491401df05a843a865508/scripts/boards.py#L57-L80) walks pages on token or missing CLI, and uses the pagination wrapper when its cache is active. [otto_dev.py](https://github.com/banodoco/astrid-dev/blob/9b9e24cd644bdf7194c491401df05a843a865508/scripts/otto_dev.py#L2454-L2481) uses a conditional GET cache or its authorized transport, retaining broker fallback and independent writes. Count both as residual traffic until their own measurements show adoption.
