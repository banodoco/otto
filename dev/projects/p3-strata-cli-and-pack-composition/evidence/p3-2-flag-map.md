# P3-2 — per-verb flag mapping table (CLI standardization & flag allowlist)

<!-- Generated mechanically from the shipped parser (`otto.cli._parser()`) at the
slice base. Regenerate with the same walk; do not hand-edit the inventory. -->

**Card:** P3-2 (Dismantle `otto/cli.py` into thin per-noun `cli/` modules; CLI standardization & flag allowlist).
This is the card's **first** recorded artefact — the per-verb/role flag mapping table —
written before any rename. The rename plan (`Collapse the synonym clusters`) and the
mechanical allowlist test consume it.

This table records 167 verb paths including the root, the `board repair-root`, `board reset-reserved` and `board sender` additions, UP-5's `task-events sync|emit|show`, and project CI.
The mechanical allowlist checks the full current parser.
**Base:** `043c6da4dc726eef43df7d86482fcaefba683a5f`.

## Per-verb inventory

| Verb | Positionals | Flags | Notes |
| --- | --- | --- | --- |
| `(root)` | — | `--root`, `--version` | — |
| `new` | `directory`, `slug` | `--apply`, `--ci`, `--name`, `--pack-source`, `--pin-commit`, `--pin-tag`, `--preview`, `--repo-root`, `--root`, `--template`, `--title`, `--without-vision` | path/state; `--pack-source` (P3-R1.4) carries an existing workspace's declared `[[packs]]` selection into the fresh workspace |
| `setup` | — | `--apply`, `--candidate`, `--ci`, `--context`, `--intake`, `--owner`, `--protect-path`, `--repo-root` | role/actor, path/state |
| `settings` | — | — | — |
| `pin-instructions` | — | `--ack`, `--actor-session`, `--for`, `--json` | role/actor, output, local acknowledgement |
| `upgrade` | — | `--apply`, `--authority`, `--intake`, `--owner`, `--pin-commit`, `--pin-tag`, `--preview`, `--previous-package`, `--protect-path`, `--repo-root`, `--template-version` | role/actor, path/state |
| `list` | — | — | — |
| `guidance` | — | — | — |
| `guidance list` | — | `--json` | output |
| `guidance show` | `identity` | `--json` | output |
| `workstreams` | — | `--all`, `--format`, `--json`, `--no-shared`, `--role`, `--search`, `--shared` | role/actor, output |
| `agent-test` | — | — | — |
| `agent-test list` | — | — | — |
| `agent-test status` | — | — | — |
| `agent-test coverage` | — | — | — |
| `agent-test checkout` | `dest` | `--artifact-boundary`, `--blinded`, `--no-prior-artifacts` | — |
| `agent-test prompt` | `case` | `--checkout`, `--upstream`, `--upstream-report` | — |
| `agent-test judge` | `case` | `--checkout`, `--report` | — |
| `calibrate` | — | — | — |
| `calibrate probe` | — | `--arms`, `--arms-file`, `--mode`, `--out`, `--timeout` | path/state |
| `calibrate calibrate` | — | `--corpus`, `--out`, `--pin`, `--pin-repo`, `--repo`, `--tasks` | path/state |
| `calibrate run` | — | `--accept-nits`, `--allow-unknown-scope`, `--arms`, `--arms-file`, `--budget`, `--corpus`, `--fail-fast`, `--jobs`, `--ledger`, `--live`, `--mode`, `--no-ledger`, `--out`, `--pin`, `--pin-repo`, `--repeat`, `--repo`, `--require-judge`, `--seed`, `--subagent-arm`, `--tasks`, `--units` | path/state |
| `calibrate export-blind` | `run_dir`, `dest` | `--materialize-repo` | — |
| `calibrate judge` | `blind_dir` | `--allow-run-dir`, `--model`, `--out`, `--thinking`, `--timeout` | path/state |
| `calibrate review` | `blind_dir` | `--allow-run-dir`, `--judge-id`, `--out`, `--pre-review` | path/state |
| `calibrate card` | `run_dir` | `--accept-nits`, `--allow-unknown-scope`, `--format`, `--out`, `--require-judge`, `--reviews`, `--synthesis` | output, path/state |
| `calibrate post-issue` | — | `--accept-nits`, `--allow-unknown-scope`, `--dry-run`, `--issue`, `--repo`, `--require-judge`, `--reviews`, `--run`, `--synthesis` | — |
| `calibrate synthesize` | `run_dir` | `--model`, `--out`, `--thinking`, `--timeout` | path/state |
| `calibrate unblind` | `run_dir` | `--blind-id`, `--ledger`, `--no-ledger`, `--reviews` | — |
| `calibrate ledger` | — | `--db` | — |
| `calibrate ledger export` | — | `--csv` | — |
| `calibrate ledger status` | — | `--campaign` | — |
| `calibrate materialize` | `run_dir`, `task_id`, `arm_or_blind_id` | `--dest`, `--phase`, `--repo`, `--trial` | — |
| `calibrate ec2` | — | `--arms`, `--budget-minutes`, `--campaign-id`, `--collect`, `--corpus-ref`, `--dry-run`, `--host-name`, `--judge-model`, `--live`, `--max-job-minutes`, `--mode`, `--repeat`, `--repo-ref`, `--reserve-minutes`, `--size`, `--state-dir`, `--tasks`, `--tools`, `--workspace` | path/state |
| `calibrate capture` | — | `--base`, `--brief`, `--brief-file`, `--clean-config`, `--context`, `--hard-stuff`, `--hidden`, `--id`, `--kind`, `--no-verify`, `--out-dir`, `--overlay`, `--pin`, `--reference`, `--repo`, `--route`, `--rubric-summary`, `--visible`, `--watch-outs`, `--writable` | — |
| `packs` | — | — | — |
| `packs check` | `path` | `--external-start`, `--external-submission`, `--json`, `--run-batches` | output; the three governed blind-review flags are refused by name (PK-8) |
| `packs ratchet` | `pack`, `check` | `--floor`, `--json`, `--owner-approval` | output; lowering the ratchet needs `--owner-approval` (PK-8) |
| `packs remove` | `id` | `--apply`, `--expect`, `--json` | path/state; `--apply` commits the one multi-file transaction and `--expect` names the reviewed preview (PK-4b-core) |
| `packs update` | `id` | `--apply`, `--commit`, `--expect`, `--json`, `--repo` | output, path/state; preview only (`--commit`/`--repo` fetch a candidate off-tree) and `--apply --commit` lands the pin move and its bytes (PK-10, PK-4b-core) |
| `packs status` | — | `--json`, `--lease-store`, `--now` | output, path/state; refreshes and routes the durable adaptation queue (PK-11b) |
| `packs decline` | `id`, `pass_id` | `--authority`, `--json` | output; writes the one legal skip as a visible `declined` shard (PK-11b) |
| `packs reopen` | `id`, `pass_id` | `--json` | output; returns a declined pass to `selected` (PK-11b) |
| `check` | — | `--base`, `--body-file`, `--event` | — |
| `ci` | — | — | — |
| `ci plan` | `base`, `candidate` | `--github` | — |
| `ci run` | — | `--base`, `--projects`, `--receipt`, `--scope`, `--tree` | — |
| `ci audit` | `failures` | `--github`, `--receipt` | — |
| `impact` | — | `--base`, `--candidate`, `--full`, `--groups` | — |
| `gh` | — | — | — |
| `gh read` | `endpoint` | `--operation` | — |
| `gh checks` | `repository`, `number` | `--interval`, `--json`, `--operation`, `--timeout`, `--watch` | output |
| `graph` | — | — | — |
| `graph resolve` | — | `--graph`, `--json`, `--local` | output |
| `graph capture` | — | `--carried`, `--out`, `--release`, `--repo` | path/state |
| `contract` | — | — | — |
| `contract verify` | — | `--contract`, `--json` | output |
| `docs` | — | — | — |
| `docs grammar` | — | `--check`, `--path`, `--write` | — |
| `broker` | — | — | — |
| `broker schema` | — | `--out` | path/state |
| `broker verify` | — | `--decision`, `--json` | output |
| `run` | — | — | — |
| `run prepare` | — | `--authority`, `--board`, `--custody`, `--hold-clearance`, `--host`, `--json`, `--lane`, `--manager`, `--owner-decision`, `--project`, `--proof-command`, `--proof-owner`, `--proof-venue`, `--release`, `--reservation`, `--review-allowance`, `--run-start`, `--session`, `--source`, `--task` | role/actor, output |
| `run check-start` | — | `--json`, `--record` | output |
| `board` | — | — | — |
| `board read` | — | `--actionable-type`, `--board`, `--cache-dir`, `--fail-on-unparsed-requests`, `--issue`, `--json`, `--repo`, `--run`, `--scan`, `--tail`, `--to`, `--to-session`, `--trusted-author`, `--watermark` | role/actor, output, path/state |
| `board watch` | — | `--actionable-type`, `--binding-id`, `--board`, `--cache-dir`, `--capture-watermark`, `--generation`, `--issue`, `--json`, `--repo`, `--run`, `--state-dir`, `--to`, `--to-session`, `--trusted-author`, `--watermark` | role/actor, output, path/state |
| `board watermark` | — | `--board`, `--cache-dir`, `--issue`, `--json`, `--repo`, `--run` | output, path/state |
| `board post` | — | `--actor`, `--actor-session`, `--board`, `--interrupt`, `--issue`, `--json`, `--message-file`, `--project`, `--reason`, `--reconcile`, `--repo`, `--run` | role/actor, output |
| `board ensure` | `scope` | `--bindings`, `--body`, `--json`, `--reconcile`, `--repo`, `--title` | output |
| `board repair-root` | — | `--dry-run`, `--issue`, `--json`, `--poster`, `--repo`, `--run` | output |
| `board reset-reserved` | — | `--attempt-id`, `--dry-run`, `--evidence`, `--json`, `--operation-id` | output |
| `board sender` | — | `--actor-session`, `--for`, `--initialize`, `--install`, `--json` | role/actor, output, path/state |
| `board health` | — | `--board`, `--cache-dir`, `--fixture`, `--issue`, `--json`, `--now`, `--repo`, `--run`, `--settings`, `--tick-receipts`, `--trusted-author` | output, path/state |
| `board outstanding` | `ref` | `--board`, `--cache-dir`, `--fixture`, `--issue`, `--json`, `--missing-source`, `--now`, `--repo`, `--run`, `--settings`, `--snapshot`, `--source`, `--to`, `--to-session`, `--trusted-author` | role/actor, output, path/state |
| `comms` | — | — | — |
| `comms lines` | — | `--json`, `--role`, `--session` | role/actor, output |
| `comms show` | `message_id` | `--issue`, `--json`, `--repo`, `--run` | output |
| `comms send` | `line_name` | `--actor`, `--actor-session`, `--body-file`, `--for-ask`, `--issue`, `--json`, `--kind`, `--message-id`, `--reply-to`, `--repo`, `--run` | role/actor, output |
| `comms ack` | `message_id` | `--issue`, `--json`, `--repo`, `--run`, `--session`, `--state-dir` | role/actor, output, path/state |
| `comms resolve` | `message_id` | `--issue`, `--json`, `--note`, `--reply-to`, `--repo`, `--run`, `--session`, `--state-dir` | role/actor, output, path/state |
| `comms check-in` | — | `--ack`, `--actor`, `--actor-session`, `--blocked`, `--body-file`, `--did`, `--issue`, `--json`, `--next`, `--repo`, `--role`, `--run`, `--slot`, `--state`, `--to`, `--to-session` | role/actor, output, evidence |
| `comms dive-brief` | — | `--board`, `--json`, `--pass`, `--scope`, `--window` | output |
| `comms dive-record` | — | `--actor`, `--actor-session`, `--body-file`, `--json`, `--role`, `--run`, `--slot`, `--to`, `--to-session` | role/actor, output |
| `usage` | — | — | — |
| `usage record` | — | `--actor`, `--basis`, `--evidence`, `--host-binding`, `--input-tokens`, `--invocation-id`, `--json`, `--model`, `--observed-at`, `--output-tokens`, `--override`, `--provider`, `--reasoning-effort`, `--role`, `--route`, `--run`, `--store`, `--supersedes`, `--task`, `--total-tokens` | role/actor, output, path/state |
| `usage summary` | — | `--json`, `--store` | output, path/state |
| `permissions` | — | — | — |
| `permissions show` | — | `--json` | output |
| `permissions check` | — | `--action`, `--actor`, `--amount`, `--json` | output |
| `host` | — | — | — |
| `host capabilities` | — | `--adapter`, `--base-url`, `--binding-id`, `--generation`, `--json`, `--native-id`, `--session`, `--state-dir`, `--url` | role/actor, output, path/state |
| `host start` | — | `--actor`, `--adapter`, `--adopt`, `--base-url`, `--binding-id`, `--changes-evidence`, `--confirmation-evidence`, `--confirmed-by`, `--generation`, `--governing-owner`, `--json`, `--native-id`, `--predecessor-pid`, `--retirement-evidence`, `--run`, `--session`, `--state-dir`, `--url` | role/actor, output, path/state |
| `host controller-serve` | — | `--omp-executable`, `--state-dir` | path/state |
| `host controller-shutdown` | — | `--state-dir` | path/state |
| `host deliver` | — | `--adapter`, `--base-url`, `--binding-id`, `--digest`, `--generation`, `--json`, `--message-id`, `--mode`, `--session`, `--state-dir`, `--text`, `--text-file` | role/actor, output, path/state |
| `host reconcile` | — | `--adapter`, `--base-url`, `--binding-id`, `--digest`, `--generation`, `--json`, `--message-id`, `--session`, `--state-dir` | role/actor, output, path/state |
| `host observe` | — | `--adapter`, `--base-url`, `--binding-id`, `--generation`, `--json`, `--session`, `--state-dir` | role/actor, output, path/state |
| `host heartbeat` | — | `--adapter`, `--base-url`, `--binding-id`, `--generation`, `--json`, `--session`, `--state-dir` | role/actor, output, path/state |
| `host stop` | — | `--adapter`, `--base-url`, `--binding-id`, `--generation`, `--json`, `--session`, `--state-dir` | role/actor, output, path/state |
| `host artifacts` | — | `--adapter`, `--base-url`, `--binding-id`, `--generation`, `--json`, `--session`, `--state-dir` | role/actor, output, path/state |
| `host restart` | — | `--adapter`, `--base-url`, `--binding-id`, `--cap`, `--generation`, `--json`, `--kind`, `--session`, `--state-dir` | role/actor, output, path/state |
| `host schedule` | — | `--adapter`, `--base-url`, `--binding-id`, `--generation`, `--json`, `--readback`, `--session`, `--slot-table`, `--state-dir` | role/actor, output, path/state |
| `schedule` | — | — | — |
| `schedule add` | — | `--backend`, `--command`, `--dry-run`, `--interval`, `--json`, `--lock-path`, `--log-path`, `--name`, `--state-dir`, `--timeout`, `--unit-dir`, `--working-dir` | output, path/state |
| `schedule list` | — | `--backend`, `--json`, `--name`, `--state-dir`, `--unit-dir` | output, path/state |
| `schedule enable` | — | `--backend`, `--dry-run`, `--json`, `--name`, `--state-dir`, `--unit-dir` | output, path/state |
| `schedule disable` | — | `--backend`, `--dry-run`, `--json`, `--name`, `--state-dir`, `--unit-dir` | output, path/state |
| `schedule remove` | — | `--backend`, `--dry-run`, `--json`, `--name`, `--state-dir`, `--unit-dir` | output, path/state |
| `schedule doctor` | — | `--backend`, `--json`, `--name`, `--state-dir`, `--unit-dir` | output, path/state |
| `launch` | — | `--assignment`, `--backend`, `--board`, `--cadence`, `--claimant`, `--dispatcher-command`, `--dry-run`, `--fallback`, `--focus`, `--host`, `--json`, `--lane`, `--lane-mode`, `--lead-board`, `--model`, `--owner-hold`, `--profile`, `--project`, `--project-mode`, `--reference-doc`, `--release`, `--repo`, `--role`, `--role-guidance`, `--route`, `--run-id`, `--size`, `--state-dir`, `--target`, `--task`, `--test-cmd`, `--ttl-seconds`, `--workspace`, `--workspace-name` | role/actor, output, path/state |
| `claim` | — | `--appointment`, `--claimant`, `--json`, `--receipt-file`, `--state-dir` | role/actor, output, path/state |
| `routing` | — | — | — |
| `routing status` | — | `--allocation`, `--json`, `--project`, `--routing`, `--state`, `--target`, `--workspace` | output, path/state |
| `routing override` | `route`, `target` | `--for`, `--json`, `--project`, `--reason`, `--routing`, `--state`, `--until`, `--workspace` | output, path/state |
| `routing prefer` | `window`, `bindings` | `--json`, `--reason`, `--routing`, `--state`, `--until`, `--workspace` | output, path/state |
| `routing pause` | `billing` | `--for`, `--json`, `--reason`, `--state`, `--until` | output, path/state |
| `routing resume` | `billing` | `--json`, `--state` | output, path/state |
| `routing clear` | `kind`, `key` | `--json`, `--project`, `--routing`, `--state`, `--workspace` | output, path/state |
| `routing record-outcome` | — | `--billing`, `--for`, `--json`, `--observed`, `--quota-exhausted`, `--reason`, `--requested`, `--state` | output, path/state |
| `routing preview` | — | `--allocation`, `--candidate`, `--explicit`, `--intent`, `--json`, `--project`, `--routing`, `--state`, `--target`, `--template`, `--workspace` | output, path/state |
| `routing apply` | — | `--allocation`, `--candidate`, `--explicit`, `--expect`, `--intent`, `--json`, `--project`, `--routing`, `--state`, `--target`, `--template`, `--workspace` | output, path/state |
| `routing undo` | — | `--json`, `--routing`, `--state`, `--workspace` | output, path/state |
| `session` | — | — | — |
| `session history` | — | `--board`, `--json`, `--manifests`, `--run`, `--task`, `--usage` | output |
| `session tree` | — | `--board`, `--json`, `--manifests`, `--run`, `--summary`, `--task`, `--usage` | output |
| `transition` | `name`, `arguments` | `--dry-run` | — |
| `transitions` | — | — | — |
| `transitions list` | — | — | — |
| `transitions show` | `name` | — | — |
| `pulse` | `scope` or `respond handle decision` | `--actor-session`, `--at`, `--because`, `--by`, `--did`, `--expect`, `--for`, `--full`, `--interventions`, `--json`, `--managed`, `--possible-systemic`, `--proof`, `--recheck`, `--reviews`, `--window` | role/actor, output, evidence |
| `task` | — | — | — |
| `task ready` | `scope` | `--at`, `--free`, `--json`, `--window-seconds` | output |
| `task flow` | `scope` | `--at`, `--json`, `--window-seconds` | output |
| `task pulse` | `scope` | `--at`, `--full`, `--hours`, `--json`, `--window-seconds` | output |
| `task queue` | `scope` | `--at`, `--json`, `--owed-by`, `--window-seconds` | output |
| `task-events` | — | — | — |
| `task-events sync` | — | `--json`, `--plan`, `--remote`, `--repo` | output, path/state |
| `task-events emit` | — | `--actor`, `--board`, `--commit`, `--json`, `--kind`, `--meta`, `--plan`, `--reason`, `--remote`, `--repo`, `--route`, `--task` | role/actor, output, path/state |
| `task-events show` | — | `--json`, `--plan`, `--repo` | output, path/state |
| `wake-role` | — | `--account`, `--at`, `--attempt-id`, `--board-issue`, `--cache-dir`, `--comment-id`, `--deploy-root`, `--envelope`, `--event-secret-file`, `--exit`, `--health-observations`, `--instance-id`, `--json`, `--lease-store`, `--ledger`, `--manifests`, `--operation-id`, `--reason`, `--repo`, `--role`, `--run`, `--session`, `--state-dir`, `--tail-limit`, `--trusted-sender`, `--ttl-seconds` | role/actor, output, path/state |
| `lanes` | — | `--alert-command`, `--config`, `--control`, `--dry-run`, `--free-disk-gib`, `--json`, `--lane`, `--launch`, `--model`, `--resume`, `--session-root`, `--timeout`, `--workspace` | output |
| `schedules` | `briefs` | `--default-check-in`, `--format`, `--json`, `--out` | output, path/state |
| `adherence` | — | `--artifact-windows`, `--json`, `--lane`, `--now`, `--record`, `--window-seconds`, `--windows` | output |
| `host-profile` | — | — | — |
| `host-profile resolve` | — | `--json`, `--profile` | output |
| `views` | — | — | — |
| `views generate` | — | — | — |
| `skills` | — | — | — |
| `skills build` | — | — | — |
| `skills check` | — | — | — |
| `skills install` | — | `--destination`, `--dry-run` | path/state |
| `pipeline` | — | — | — |
| `pipeline list` | — | — | — |
| `pipeline show` | `pipeline`, `record` | — | — |
| `chat` | — | — | — |
| `chat start` | — | `--coordination`, `--holder`, `--issue`, `--json`, `--operation-id`, `--repo-id`, `--routes` | output |
| `chat attach` | — | `--coordination`, `--expected-generation`, `--holder`, `--issue`, `--json`, `--operation-id`, `--repo-id`, `--routes` | output |
| `chat next` | — | `--comments`, `--cursor`, `--issue`, `--json`, `--owner-id`, `--repo-id`, `--routes`, `--timeout`, `--wait` | output |
| `chat take-over` | — | `--coordination`, `--expected-generation`, `--holder`, `--issue`, `--json`, `--operation-id`, `--repo-id`, `--routes` | output |
| `chat directory` | — | `--assignments`, `--json`, `--liveness`, `--out` | output, path/state |
| `plan` | `when`, `value` | `--actor`, `--apply`, `--at`, `--audience`, `--block`, `--collection`, `--day`, `--dependencies`, `--due-only`, `--group-by`, `--initiative`, `--item`, `--json`, `--me`, `--org`, `--overdue`, `--priority`, `--project`, `--sort`, `--source`, `--view`, `--week`, `--workspace`, `--zone` | personal and granted planning, local change previews |
| `today` | — | `--actor`, `--at`, `--day`, `--json`, `--next-actor`, `--source`, `--view`, `--week`, `--zone` | private dated work |
| `work` | — | — | — |
| `work calendar` | `feed` | `--at`, `--json`, `--kind`, `--revision`, `--source`, `--stale-days`, `--zone` | private read comparison |
| `work edit` | `change` | `--apply`, `--at`, `--json`, `--source`, `--zone` | local preview and apply |
| `work insert` | `change` | `--at`, `--json`, `--source`, `--zone` | source proposal |
| `work event` | `item`, `kind` | `--actor`, `--apply`, `--at`, `--event-id`, `--evidence`, `--json`, `--offer`, `--recorded-at`, `--source`, `--subject`, `--zone` | attributed local evidence |
| `work portfolio` | `manifest` | `--at`, `--audience`, `--day`, `--json`, `--week`, `--zone` | audience-filtered read |

## Collapse the synonym clusters (the owner-ordered rename plan)

Each cluster collapses to one convention. The **kept** convention is the one already
in the majority; every other spelling becomes a hidden alias that resolves to it, so a
pinned consumer invocation still replays (or refuses before any effect).

| Cluster | Members measured | Keep | Rename to a hidden alias | Verbs carrying a member |
| --- | --- | --- | --- | --- |
| output | `--json`, `--format` | `--json` (one output flag) | `--json`, `--format` | `guidance list`, `guidance show`, `workstreams`, `calibrate card`, `packs check`, `gh checks`, `graph resolve`, `contract verify`, `broker verify`, `run prepare`, `run check-start`, `board read`, `board watch`, `board watermark`, `board post`, `board ensure`, `board repair-root`, `board reset-reserved`, `board sender`, `board health`, `board outstanding`, `comms lines`, `comms show`, `comms send`, `comms ack`, `comms resolve`, `comms check-in`, `comms dive-brief`, `comms dive-record`, `usage record`, `usage summary`, `host capabilities`, `host start`, `host deliver`, `host reconcile`, `host observe`, `host heartbeat`, `host stop`, `host artifacts`, `host restart`, `host schedule`, `schedule add`, `schedule list`, `schedule enable`, `schedule disable`, `schedule remove`, `schedule doctor`, `launch`, `claim`, `routing status`, `routing override`, `routing prefer`, `routing pause`, `routing resume`, `routing clear`, `routing record-outcome`, `session history`, `session tree`, `task ready`, `task flow`, `task pulse`, `task queue`, `wake-role`, `lanes`, `schedules`, `adherence`, `host-profile resolve`, `chat start`, `chat attach`, `chat next`, `chat take-over`, `chat directory` |
| path | `--out`, `--destination` | `--out` (one path flag) | `--out`, `--destination` | `calibrate probe`, `calibrate calibrate`, `calibrate run`, `calibrate judge`, `calibrate review`, `calibrate card`, `calibrate synthesize`, `graph capture`, `broker schema`, `schedules`, `skills install`, `chat directory` |
| state | `--state`, `--state-dir` | `--state-dir` (one state flag) | `--state`, `--state-dir` | `calibrate ec2`, `board watch`, `comms ack`, `comms resolve`, `comms check-in`, `host capabilities`, `host start`, `host controller-serve`, `host controller-shutdown`, `host deliver`, `host reconcile`, `host observe`, `host heartbeat`, `host stop`, `host artifacts`, `host restart`, `host schedule`, `schedule add`, `schedule list`, `schedule enable`, `schedule disable`, `schedule remove`, `schedule doctor`, `launch`, `claim`, `routing status`, `routing override`, `routing prefer`, `routing pause`, `routing resume`, `routing clear`, `routing record-outcome`, `wake-role` |
| recipient | `--to`, `--to-session` | `--to` (one recipient flag (`--actor-session` stays distinct where actor != recipient)) | `--to`, `--to-session` | `board read`, `board watch`, `board outstanding`, `comms check-in`, `comms dive-record` |

`--actor-session` is **not** collapsed into the recipient flag: where an actor and a
recipient name different sessions the two stay distinct.

## Exit-code and output conventions

- One helper owns every exit path (no mixed `sys.exit` / `return 1` / `argparse.error`).
- One emitter owns every migrated CLI write (no bare `print()`).
- The mechanical allowlist test (`tests/test_cli_flag_allowlist.py`) fails on any flag
  outside the recorded allowlist, so flag proliferation is caught at review.

