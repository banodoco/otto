# PER-6 — Reliability backstop and joined proof

**Card:** `PER-6` of [`pulse-escalation-and-reliability`](../plan.md) · **Route:** `X` · **Base:** `banodoco/otto` `main@e8c50eabe398c6b4a6f144a83d7653f7f0b7b234` · **Review stop:** `R` (read-only; nothing here merges, deploys or moves a pin).

**Dispatcher status:** `unproven`

The seven invariants (`OA-1`…`OA-7`) are accepted **as a joined set, here and nowhere earlier** — and only if `R` returns `ACCEPT`. This record joins the revisions that actually landed, shows what a machine checks about them together, and states the dispatcher's status as exactly what the evidence gives: **`unproven`, 0 of 2 consecutive distinct real tasks on the joined revision and binding.** It does not claim `proven`, and the test that guards this record fails if the status line ever disagrees with the committed ledger.

## 1. Joined revisions

Every row was resolved against its pull request or commit on 30 December 2026. The Otto rows are ancestors of the base above, or the base itself where the row says so.

| Card | Home | Revision | State |
| --- | --- | --- | --- |
| PER-1 | `banodoco/otto#1266` | `9500b7ddeb2b44b36771d866cd3de4623fa71e46` | merged; ancestor of base |
| PER-2 | `~/Documents/personal-relay`, branch `per-2/r-remediated` (supersedes `per-2/reproducible-candidate` `b7e4839517f0bc94b8f324d6a912dcb626450a67`, `per-2-durable-alert-path` and `dea4ab83d5fccc7dd0b6b473276cdbf5634ab14d`) | `4478a126433e40fc34a82b33b57c91925a9aa036` | committed, **not** a pull request; a brand-new clean clone passes `1409 / 1409` tests with no failure; **live deploy held** (§2, §6) |
| PER-3 | `banodoco/otto#1271` | `add3ae70c583384b0311695856da6c0705157439` | merged; ancestor of base |
| PER-4a | `banodoco/otto#1270` | `17f6d2b8d1e2844c230a27b60b130fc42a6fbb78` | merged; ancestor of base; **Lambda deploy held** |
| PER-4b | `banodoco/astrid-dev#6687`, remediating `#6675` (`427c261f48e9b6af6cba038afb2c4c76fde33f9a`) | `e085d02a46f2ae87a8665382f0a4ed0b17509890` | merged; commit on `astrid-dev` `main` |
| PER-5 | `banodoco/otto#1277`, remediating `#1269` (`6165fe36c87632c3309baecc5e5d09c0ffbbbfcf`) | `e8c50eabe398c6b4a6f144a83d7653f7f0b7b234` | merged; **is** the base; **`host-ops` deploy held** |
| Hub#33 | `peteromallet/otto-hub#33` | `c95d2bca703b2b06f1f47478f02aab4a5d2d59dc` | merged |
| Backstop role and `otto:workstreams/reliability-audit` | `banodoco/otto#1257` | `9e43a918029ff81c54470e36f6e5ffd15e5f800e` | merged; ancestor of base |
| Owner report table and verdict | `banodoco/otto#1264` | `ba99d60b1c91f74a9d56e0341a64634d3f99d31c` | merged; ancestor of base |

`PER-4b` lives in `astrid-dev`, not in this repository, so the Otto joined tests below do not exercise it; it is joined by revision only.

## 2. Live deployments staged pending `R` `ACCEPT`

Nothing below is deployed by this card. Each is held until `R` returns `ACCEPT` **and** that surface's own owner authorizes it (`PER-D3`; `/deploy/aws/**` owner approval from `.github/CODEOWNERS`).

| Card | Surface | Held until |
| --- | --- | --- |
| PER-2 | `personal-relay` live EC2 deploy (durable alert outbox, S3 `schedules.json` backup/restore, convergence loop deleted) | `R` `ACCEPT` and the relay owner's authorization |
| PER-4a | AWS Lambda `deploy/aws/github_lead_broker` | `R` `ACCEPT` and `/deploy/aws/**` owner approval |
| PER-5 | AWS `deploy/aws/host-ops` (`host-repin`) | `R` `ACCEPT` and `/deploy/aws/**` owner approval |

Until these are live, the verified behaviour is the repository's, not the fleet's: no real task has run on the joined revisions, which is why §5 reads `unproven`.

## 3. What is machine-verified together

`tests/test_per6_joined_reliability_proof.py`, run against the installed candidate (the package's own `otto:` documents and the disposable `dev/` copy rebound to this candidate, exactly as `scripts/ci_dev_workspace.py` rehearses it; `dev/otto.toml` is not moved):

- **Backstop wiring (`#1257`/`#1264`).** `otto:roles/mr-backstop`, `otto:workstreams/reliability-audit`, `backstop-report` and `backstop-system-fix` resolve from the package and from the dev candidate; the audit's parent and both roles that run it resolve; the role links every workstream and every target exists; none routes to the retired `owner-proxy`; and step 6 of the audit states the six links and the two-distinct-task, same-revision-and-binding rule that `scripts/dispatcher_proof.py` implements — including the exact list of material changes (`revision`, `binding`, `configuration`, `host`).
- **`PER-1` + `PER-3` custody.** In the frozen worked loop, a former holder's stale `resolved:` (`gp-14`, `gp-15`) never clears the successor's obligation, alone or together; the successor's check carries the original due time; the current holder's `resolved:` (`gp-17`) closes it.
- **`PER-5` pause beside the ledger.** A paused lane is suppressed and needs a resume; a stalled lane is retried and never read as a pause; neither closes or re-dates the loop, which stays open at its original due time.
- **`PER-5` verb vs the permission example.** `gp-ea-2` names `start` (absent) and `host-repin` (present, gap owner `PER-5`); `ACTION_SPEC`/`MUTATING_ACTIONS` declare exactly that, with a caller surface of the action and one host id, and no pin field; the packaged ledger's `go`/`ACT+FLAG` for the Chairman is a resolver answer, and the actuator is what binds.
- **Dispatcher rule.** See §4.

## 4. The dispatcher verification contract and the streak

`scripts/dispatcher_proof.py` is the one pure implementation of the audit's step 6 (it reads no clock, host or file of its own). A **real task** is proven on the dispatcher only when all six links carry machine evidence and hold:

| Link | Machine evidence a task must carry |
| --- | --- |
| `assignment` | the reservation or card assignment naming base, route and model on the lane board |
| `authorized_launch` | the dispatcher's acknowledgement and a passing permit preflight |
| `worker_process` | a real host PID with start time and its isolated worktree |
| `result` | the returned head or artifact the worker produced |
| `independent_verification` | a hosted run or an audit by a **witness that is not the worker**; a self-check is refused |
| `released_reservation` | the canonical `RELEASE` record, never a late hand release read as success |

**Streak semantics.** The verdict is `proven` only when the trailing streak is **two consecutive, distinct, clean real tasks** on one dispatcher identity (`revision`, `binding`, `configuration`, `host`; revision and binding must be stated on every task) and on exactly the deployed identity, which must itself state all four fields — a ledger that does not say what is deployed certifies nothing live. Otherwise it is `unproven`:

- no task, one task, or an **exact replay** of a task (the identical record, field for field, is one task and changes nothing) — `unproven`;
- evidence is judged before any deduplication: a missing link (no evidence reference) makes the task `incomplete`, and a link that did not hold (including an unverified result, an unreleased reservation, an unnamed worker, or a verification by the worker itself or by no named witness) makes it `failed`; either **resets** the streak to zero, so `clean A → failed A → clean B` reads `unproven` (1 of 2);
- a record that holds but reuses an earlier, *different* record's task id, assignment or result is `conflicting` evidence and also resets the streak;
- a clean task on a **different** identity than the running streak restarts the streak at that one task (`rebased`);
- a streak on a stale identity is `unproven` against the deployed one.

Run it: `python3 scripts/dispatcher_proof.py dev/projects/pulse-escalation-and-reliability/evidence/per-6-dispatcher-ledger.json` — exit `0` only when `proven`.

## 5. Current dispatcher status: `unproven` (0 of 2)

The committed ledger, [`per-6-dispatcher-ledger.json`](per-6-dispatcher-ledger.json), carries no task and no deployed identity, because **no joined revision is deployed** (§2). The verifier reads it as `unproven`, 0 of 2, and the status line above is checked against that verdict by the test.

The latest independent read of real tasks, `/tmp/backstop-0518-pass.md` (`BACKSTOP-0418Z-3H-PASS-2`, `NOW = 2026-12-30T05:18:00Z`, Mr. Backstop, read-only), reached the same verdict — *"NOT YET PROVEN — 0 of the 2 consecutive clean tasks required"* — even though every one of the six links then carried machine evidence for at least two distinct tasks. Those tasks cannot count toward this proof because:

1. **Both named chains began with a failure.** `R1.4-agent` and `R1.5-agent` each returned `RECONCILE` and needed a bounded repair before going green; a failure resets the streak.
2. **Two dispatcher passes were refused for infrastructure reasons** in the same window (a dirty shared checkout at `:27Z`; `main` advancing mid-pass at `:42Z`).
3. **The busiest lane's integration side was flat** (`release/19/plan-91` unchanged for about 4h20m, dead `BLOCKED` holders blocking re-admission, `AG-C1y` red-on-proof).
4. **Otto's own dispatcher was unexercised** (`transitions-dispatch-manager` posted nothing; `fleet-operations` could not admit a task).
5. **The binding moved in the window** (hub pin `00ae53b2 → bfca69af`, `#33` → `c95d2bca`, `otto` and `astrid-dev` `main` advancing), so any streak would have reset anyway.

Above all, those tasks ran **before** the joined revisions existed on any deployed surface, so they are not tasks on the deployed joined revision and binding. They are `0/2` for this proof by construction.

### What post-`R` live verification will collect

Only after `R` returns `ACCEPT` and each surface's owner authorizes its deploy:

1. Record the deployed identity once: the Otto revision the dispatcher runs, the `dispatcher_guard` binding (role, generation, session), the configuration digest and the host. Write it as `current` in the ledger.
2. Observe two real tasks, back to back, each assigned and launched by the dispatcher itself, and append one record per task with a machine reference for each of the six links (§4) and the independent witness, in time order.
3. Run `scripts/dispatcher_proof.py`. A failure, an incomplete link, or any change of revision, binding, configuration or host before the second clean task resets the count; the outcome stays `unproven` until two consecutive clean distinct tasks land.
4. Update the status line only to the verdict the command prints. Do not edit the verdict by hand; the test refuses a mismatch.

## 6. Limits and findings carried to `R`

- **`PER-2` reproducibility — repaired, then re-proved from a clean checkout.** This record first carried `PER-2` as the owner's `388/388` report, and the commit it named (`b886f1809863487f08a0f9e421f99f94b958e693`) was **not** reproducible: it left its prerequisites uncommitted, so a clean clone runs 303 tests with 16 failures and 7 errors. An intermediate repair, `b7e4839517f0bc94b8f324d6a912dcb626450a67`, committed the measured tree, and `R` then returned five relay findings (#8–#12) against it, which `dea4ab83d5fccc7dd0b6b473276cdbf5634ab14d` remediated. The joined candidate is **`4478a126433e40fc34a82b33b57c91925a9aa036`** on `per-2/r-remediated`, which supersedes `dea4ab83` with three more repairs: the state backup writes the alert outbox **before** the cursor that depends on it, so a newer cursor can never outrun an older outbox in the backup; a sync seeds the shipped schedules **only** into a store confirmed absent, so an existing store — empty or not — is never reseeded; and an **unknown SNS audience fails closed**, so a publish whose subscribers cannot be read is refused instead of reported as a delivery. A **brand-new clean clone of that SHA with nothing overlaid** passes **`1409 / 1409` tests, 0 failures** (§7), the launch `UserData` is `2,762` bytes (was `28,447`), and `relay/controller_fence.py` is **committed** and in sync with Otto's copy.
- **`PER-2`'s earlier full-suite red is gone, not explained away.** Earlier passes flagged `test_the_shipped_canaries_name_distinct_cursors`, `test_the_roster_folds_the_rows_into_the_documented_ladder`, `test_cli`'s orphan-check pair, `test_the_two_sides_share_a_ref_namespace_and_a_document_shape` (which exercised `relay/controller_fence.py`, then **uncommitted** — that statement is withdrawn: the module is now committed and synced with Otto) and eight `test_progress` cases against the earlier commits. The remediated commit's full discovery has **no failure**.
- **`PER-2` still has no hosted run.** `~/Documents/personal-relay` configures no git remote, so the remediated SHA has no CI result; the `per-2/r-remediated` branch is kept locally in that repository. `R` should read `PER-2` as machine-verified from a clean checkout and hosted-unverified.
- **`R` remediation (this record, after `HOLD`).** The verifier now judges every record on its own evidence before it deduplicates (only an exact replay is ignored, so `clean A → failed A → clean B` is `unproven` 1 of 2), requires a named worker distinct from a named witness, and certifies nothing live without a complete deployed identity. A window that starts after a loop's handover keeps the loop open instead of reverting to "any line closes it", and a stale same-role whole-ledger `STATUS` can neither replace nor drop the holder's entry. `host_healthy` is a narrow host observation carried by the dispatcher snapshot Pulse already reads (no extra read) and read by no task judgment. The `PER-4a` verified-rerun supersession rule is frozen in `plan.md`.
- **Not claimed.** No live SNS/Discord delivery, schedule restore, Lambda or `host-ops` behaviour is claimed; each needs its held deployment. The invariants `OA-1`…`OA-7` are a candidate for acceptance at `R`, not accepted by this record.
- **No second mechanism.** The verifier is a pure rule over records in `scripts/`; it adds no authority, lifecycle or persistence, and imports nothing from `otto/` (the strata DAG is unchanged).

## 7. Checks run on this candidate

Recorded in the pull request description with the exact head SHA and the full CI result.

### `PER-2` fresh-checkout proof

A brand-new clean clone of `4478a126433e40fc34a82b33b57c91925a9aa036` (`git clone --branch per-2/r-remediated`, working tree clean, nothing overlaid), reported by the `PER-2` remediation owner:

```console
$ git rev-parse HEAD && git status --porcelain | wc -l
4478a126433e40fc34a82b33b57c91925a9aa036
0
$ python3 -m unittest discover -s tests
Ran 1409 tests

OK
```

The earlier intermediate commit `b7e4839517f0bc94b8f324d6a912dcb626450a67` ran `Ran 388 tests` / `OK` on seven modules and `Ran 1363 tests` / `FAILED (failures=13)` under full discovery; the superseded `b886f18…` ran `Ran 303 tests` / `FAILED (failures=16, errors=7)`. Neither is the joined revision.
