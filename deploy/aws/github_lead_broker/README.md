# Lead-only GitHub broker

A single AWS Lambda that performs the three privileged GitHub operations a
Lead needs — **approve and queue auto-merge**, **close**, and **mark ready for
review** — so a Lead host never holds a GitHub token of any kind.

GitHub stays the only place a merge gate can be enforced. The repository's
Rulesets and `CODEOWNERS` decide what may merge; this broker only supplies the
one approval the ruleset requires, and can do nothing else.

| File | Purpose |
| --- | --- |
| `index.mjs` | The Lambda: identity, allow-list, kill switch, atomic quota, audit log, GitHub calls |
| `test_lead_broker.mjs` | `node:test` proof of every security invariant, fully offline |
| `template.yaml` | CloudFormation: function, `AWS_IAM` Function URL, per-Lead roles, quota table, audit bucket, kill switch |
| `gh_lead_overlay.sh` | The token-free `gh pr merge\|close\|ready` a Lead host runs |
| `../../tests/aws/test_github_lead_broker.py` | Runs the Node suite, validates the template, proves nothing private is baked in |

## How identity works

`lambda:InvokeFunction` does not tell a function who called it, so the broker
is not reached that way. It sits behind a **Lambda Function URL with
`AuthType: AWS_IAM`**: AWS SigV4-verifies the request and writes
`event.requestContext.authorizer.iam.userArn` from the signature it just
validated. The caller cannot forge, omit or override that field, and the
broker reads identity from nowhere else — a `lead_id`, `role`, `lead_role_arn`
or `x-lead-role` travelling in the body or headers is inert data.

The verified ARN is normalised to its IAM role
(`arn:aws:sts::…:assumed-role/<Role>/<session>` → `arn:aws:iam::…:role/<Role>`)
and looked up in `LEAD_ROLE_MAP_JSON`, so an instance profile can only act as
the one role that maps to its own repositories and base branches.

The deployment matches that. `lambda:InvokeFunctionUrl` is granted to each Lead
role ARN and to nobody else — **no Lambda permission in the stack carries a `*`
principal** — and every `lambda:InvokeFunction` grant is conditioned on
`lambda:InvokedViaFunctionUrl: "true"`. That condition key is written by the
service only when a request arrived through the Function URL, so a direct
`InvokeFunction` API call cannot reach the broker at all, and
`requestContext.authorizer.iam.userArn` remains unforgeable.

## Decision order (every branch fails closed)

| # | Check | Refusal |
| --- | --- | --- |
| 1 | Verified IAM caller ARN present | `403 unauthenticated` |
| 2 | Caller role registered in `LEAD_ROLE_MAP_JSON` | `403 forbidden_role` |
| 3 | Caller account is the pinned one | `403 forbidden_role` |
| 4 | Body is JSON with a known operation, `owner/name` repo, positive `pull_number`, 40-hex `expected_head_sha` | `400 bad_request` |
| 5 | Write-ahead audit object reaches S3 | `503 audit_unavailable` |
| 6 | Repository is allow-listed for this role | `403 repo_not_allowed` |
| 7 | SSM kill switch reads exactly `"true"` | `503 kill_switch_closed` |
| 8 | Hourly counter is reserved (atomic, before any GitHub call) | `503 quota_unavailable` / `429 rate_limited` |
| 9 | App credentials resolve from Secrets Manager | `503 secret_unavailable` |
| 10 | Live PR base branch is allow-listed for this role | `403 base_branch_not_allowed` |
| 11 | Live PR head still equals `expected_head_sha` | `409 head_sha_mismatch` |
| 12 | Approval only: the PR is not a draft | `409 draft_pull_request` |
| 13 | Approval only: the App is not the PR's author | `403 self_approval` |

`expected_head_sha` is mandatory for all three operations and is used three
times by the one merge-capable verb: as the pre-flight comparison, as the
review's `commit_id`, and as GraphQL's `expectedHeadOid`. A push that lands
between the check and the act is therefore rejected by GitHub itself rather
than merged.

`close_pr` and `ready_pr` are **preflight**-checked rather than atomic: the head
commit is compared once, immediately before the call, and GitHub offers no
commit precondition on those two endpoints. That is sound because neither can
merge — `close_pr` closes and `ready_pr` only lifts the draft flag.

An unreachable Secrets Manager, SSM, DynamoDB or S3 refuses the call; nothing
degrades to "allow".

## What GitHub still enforces

The broker is not the merge gate and does not try to be one. Two properties are
delegated to the repository's Rulesets, and the broker's own checks are early,
recorded refusals rather than a substitute for them:

- **base-branch retargeting** — the broker refuses a pull request whose live
  `base.ref` is outside the role's allow-list, while the Ruleset is what stops a
  branch from being retargeted into a protected base at all;
- **post-approval pushes** — the review pins `commit_id` and auto-merge pins
  `expectedHeadOid`, while the Ruleset's `dismiss_stale_reviews: true` and
  `require_last_push_approval: true`, together with `CODEOWNERS`, are what
  invalidate an approval once a new commit lands.

Neither half replaces the other: the pin makes the broker's own action exact,
and the Ruleset makes the approval itself short-lived.

## The hourly cap is a reservation, not a count

Every call takes one conditional `UpdateItem` against
`pk = <role-arn>#<YYYYMMDDHH>` **before it reads the App secret or speaks to
GitHub**:

```
ADD count :one   IF attribute_not_exists(count) OR count < :cap
```

DynamoDB evaluates the condition and the increment atomically, so two
invocations racing for the last slot cannot both win, and a replayed request
cannot pass the cap twice. The key is the normalised role ARN, so rotating an
instance does not reset the budget, and the broker's IAM policy grants
`dynamodb:UpdateItem` on that one table and nothing else — it can spend its own
quota but never read, reset or replay it. Because the reservation happens
before GitHub is contacted, a refusal *after* it costs one attempt: that is the
fail-closed direction.

Two further guards live inside the approval path. A **draft** PR is refused
(`409`, run `ready_pr` first), and the App is refused when it is the PR's own
author (`403`) — `CODEOWNERS` cannot be satisfied by the same principal being
both author and reviewer, and GitHub blocks the self-approval anyway.

## No token ever leaves

The installation token is minted per call, scoped to
`repositories: [<the one repository>]`, used server-side and discarded. The
scope is the smallest one the operation needs: `pull_requests: write` alone for
`close_pr` and `ready_pr`, and `contents: write, pull_requests: write` only for
`approve_and_automerge`, which needs `contents` to complete the merge. Responses
are a whitelist of fields and every string is scrubbed for token-shaped
content, so a leak would require simultaneously defeating both.

## A partial success is recorded, never hidden

`approve_and_automerge` makes two GitHub calls. If the review is submitted and
auto-merge then fails, the review is *already on the record at GitHub*: the
broker writes `outcome: "partial_approved_automerge_failed"`,
`mutation_applied: true` and the captured `review_id` into the completion
object, and answers with that `review_id` plus `approved: true,
auto_merge: false`. It never claims that nothing was mutated, because something
was.

## Setup

### 1. Create the Lead GitHub App

On the repository's organisation create a **new GitHub App** (the App is the
actor GitHub sees on every review):

- Permissions: **Contents: Read and write**, **Pull requests: Read and write**.
- Install it on **only** the repositories the Leads may merge.
- Generate a private key; the `.pem` is downloaded once.

### 2. Store the key in Secrets Manager

```sh
aws secretsmanager create-secret \
  --name "$LEAD_APP_SECRET_NAME" \
  --secret-string "$(jq -n --arg app_id "$APP_ID" --rawfile key lead-app.pem \
      '{app_id: $app_id, private_key: $key}')"
rm lead-app.pem
```

A bare PEM body also works, with `GitHubLeadAppId` supplied to the stack.

### 3. Make the ruleset the only gate

In **Settings → Rules → Rulesets** create a branch ruleset for the default
branch, targeting the branches or patterns you want, with:

- **Require a pull request before merging**, required approvals `>= 1`;
- **Require review from Code Owners**, with a `CODEOWNERS` file covering the
  paths that matter;
- **Require status checks to pass** (your CI job names);
- **Bypass list empty.** No team, no app, no role. This is what makes the
  broker's approval the only way in and what keeps `--admin` from mattering.

### 4. Deploy the stack

```sh
aws cloudformation package \
  --template-file deploy/aws/github_lead_broker/template.yaml \
  --s3-bucket "$PACKAGING_BUCKET" \
  --output-template-file /tmp/lead-broker.yaml

aws cloudformation deploy \
  --template-file /tmp/lead-broker.yaml \
  --stack-name otto-lead-github-broker \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides \
      GitHubLeadAppSecretId="$LEAD_APP_SECRET_ARN" \
      LeadRoleNames="otto-lead-a,otto-lead-b" \
      LeadRoleMapJson="$(cat lead-role-map.json)"
```

`LeadRoleMapJson` is the whole authorisation model — one entry per Lead, keyed
by role name or full role ARN:

```json
{
  "otto-lead-a": {
    "repositories": ["example-org/example-repo"],
    "base_branches": ["main"],
    "merge_method": "SQUASH"
  },
  "arn:aws:iam::<account-id>:role/otto-lead-b": {
    "repositories": ["example-org/example-repo", "example-org/other-repo"],
    "base_branches": ["main", "release"]
  }
}
```

An entry with no repository or no base branch is ignored, so a half-written
entry refuses rather than allows. The stack output `LeadRoleArn<name>` prints
each role's ARN for pasting back in.

### 5. Attach the instance profiles

The stack creates one role and one instance profile per name in
`LeadRoleNames`, each with `lambda:InvokeFunctionUrl` on **this function's URL
only**. Attach the matching profile to each Lead box:

```sh
aws ec2 associate-iam-instance-profile \
  --instance-id "$INSTANCE_ID" \
  --iam-instance-profile Name=otto-lead-a
```

### 6. Open the kill switch

The parameter is created as `"false"`, so a freshly deployed broker is inert:

```sh
aws ssm put-parameter --name "$KILL_SWITCH_PARAM" --value "true" --overwrite
```

Setting it to `"false"`, deleting it, or breaking the broker's SSM permission
all stop every call at step 7 above.

## Using it from a Lead host

```sh
export OTTO_LEAD_BROKER_URL="$(aws cloudformation describe-stacks \
  --stack-name otto-lead-github-broker \
  --query 'Stacks[0].Outputs[?OutputKey==`BrokerFunctionUrl`].OutputValue' \
  --output text)"

deploy/aws/github_lead_broker/gh_lead_overlay.sh pr merge 123 --sha "$(git rev-parse HEAD)"
deploy/aws/github_lead_broker/gh_lead_overlay.sh pr ready 123 --sha "$SHA"
deploy/aws/github_lead_broker/gh_lead_overlay.sh pr close 123 --sha "$SHA"
```

The script SigV4-signs the request with the host's own instance-profile
credentials, so the broker learns the caller's role from AWS. It resolves the
repository from `--repo`, `$OTTO_LEAD_REPO` or `remote.origin.url`, and the
commit id from `--sha`, `$OTTO_LEAD_HEAD_SHA`, `gh pr view`, or
`git ls-remote <remote> refs/pull/<n>/head` — the last two need no write
access and the last needs no credential at all. `--dry-run` prints the exact
request and stops.

Request and response contract:

```json
{ "operation": "approve_and_automerge" | "close_pr" | "ready_pr",
  "repo": "owner/name",
  "pull_number": 123,
  "expected_head_sha": "<40 lowercase hex>",
  "reason": "optional note recorded in the audit log" }
```

```json
{ "ok": true,
  "operation": "approve_and_automerge",
  "repo": "owner/name", "pull_number": 123,
  "base_branch": "main", "head_sha": "…",
  "lead": { "role_arn": "…", "slug": "otto-lead-a" },
  "github": { "review_id": 456, "auto_merge": true, "merge_method": "SQUASH" },
  "quota": { "key": "<role-arn>#2026010203", "used": 1, "cap": 20 },
  "audit": { "intent_key": "…", "result_key": "…", "result_written": true } }
```

A review that landed but whose auto-merge failed is neither a success nor a
clean refusal:

```json
{ "ok": false, "error": "automerge_failed",
  "message": "the review was submitted but auto-merge could not be enabled: …",
  "repo": "owner/name", "pull_number": 123,
  "approved": true, "auto_merge": false, "review_id": 456,
  "audit": { "intent_key": "…", "result_key": "…", "result_written": true } }
```

The matching completion object carries
`"outcome": "partial_approved_automerge_failed"` and `"mutation_applied": true`.

A refusal carries `{"ok": false, "error": "<code>", "message": "…"}` and the
HTTP status from the table above.

## Audit log

The stack creates a versioned, SSE-encrypted, public-access-blocked bucket
with a policy denying **every delete to every principal**, and a `Retain`
deletion policy, so the record outlives the stack. Every broker call that gets
past identity, role resolution and request validation appends objects with
unique keys:

```
<AUDIT_PREFIX>/<lead-slug>/<YYYY-MM-DDTHH>/<timestamp>-<id>.intent.json
<AUDIT_PREFIX>/<lead-slug>/<YYYY-MM-DDTHH>/<timestamp>-<id>.result.json
```

The `intent` object is written **before** GitHub is touched and its absence
refuses the call. Between them the pair carries the caller's principal ARN, the
normalised role ARN, the action, the repository, the pull number, the base
branch, the exact head SHA, the quota key and the outcome — so a merge can
always be attributed to one Lead and one commit. The broker's IAM policy grants
`s3:PutObject` on this prefix and nothing else: no listing, no rewriting, no
removing. If the bucket is unreachable the call is refused; if only the
completion write fails, the call still reports success and logs
`CRITICAL audit_write_failed`, because the merge has already happened and
telling the caller otherwise would invite a pointless retry.

To remove the log, delete the stack (the bucket is retained), then
`aws s3api delete-bucket-policy` followed by `aws s3 rb --force`.

## Tests

```sh
node --test deploy/aws/github_lead_broker/test_lead_broker.mjs
python3 -m unittest discover -s tests -p 'test_github_lead_broker.py'
```

The Node suite drives the real handler with in-memory Secrets Manager, SSM,
DynamoDB and S3 clients and a routed `fetch`, so it needs no credential, socket
or AWS SDK. It pins the unforgeable-identity, cross-repo, commit-pin,
kill-switch, atomic-quota, self-approval, draft, append-only-audit,
zero-token-response, per-operation-scope, private-repository-read,
partial-success and TTL-attribute invariants. The Python test runs it, walks
the CloudFormation resource graph to prove it has no dependency cycle, checks
that no Lambda permission names a wildcard principal and that every
`lambda:InvokeFunction` is conditioned on the Function URL, validates the
template's structure line by line, exercises the host wrapper, and proves no
deployment file names a private organisation, account, repository or secret.
