# GitHub brokers

## Version 1 candidate — disabled by default

The [setup and migration guide](../../../docs/github-identity.md) covers the separate Author and Merge capabilities. This candidate runs alongside the legacy source below. Never activate two writers for the same scope.

| File | Purpose |
| --- | --- |
| `identity_stack.py` | Render disabled CloudFormation from reviewed bindings |
| `author_v1.mjs`, `merge_v1.mjs` | Separate function entrypoints |
| `custody_v1.mjs`, `broker_v1.mjs` | Custody checks and effect handling |
| `aws_v1.mjs`, `github_v1.mjs`, `publish_v1.mjs` | AWS, GitHub and Git adapters |
| `test_broker_v1.mjs`, `test_preflight_v1.mjs` | Offline conformance, recovery, check provenance and cleanup tests |

Version 1 keeps the receipt key stable across attempts. Each attempt has a
separate intent and audit prefix. The operator owns the recovery records.
Follow the [interrupted request procedure](../../../docs/github-identity.md#recover-an-interrupted-request)
before releasing any unresolved effect. Record a submitted review even if it
was later dismissed. Alert on grant cleanup warnings in S3 and in each
function's retained CloudWatch log group.

## Legacy Lead-only GitHub broker

A single AWS Lambda that performs the five privileged GitHub operations a
Lead needs — **approve and merge**, **close**, **mark ready for review**,
**comment on a pull request**, and **post one comment on an allow-listed
board** — so a Lead host never holds a Lead GitHub token of any kind.

The repository's Rulesets and `CODEOWNERS` decide what may merge wherever they
exist; this broker only supplies the one approval the ruleset requires. On a
base GitHub does not gate, the role can require the broker to read the checks
itself (`require_green_checks`).

| File | Purpose |
| --- | --- |
| `index.mjs` | The Lambda: identity, allow-list, kill switch, atomic quota, audit log, GitHub calls |
| `test_lead_broker.mjs` | `node:test` proof of every security invariant, fully offline |
| `template.yaml` | CloudFormation: function, `AWS_IAM` Function URL, per-Lead roles, quota table, audit bucket, kill switch |
| `gh_lead_overlay.sh` | The token-free `gh pr merge\|close\|ready\|comment` and `gh issue comment` a Lead host runs (see the PATH shim below) |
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
the one role that maps to its own operations, repositories and base branches.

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
| 4 | Body is JSON with a known operation and an `owner/name` repo. A pull request verb also needs a positive `pull_number`; merge, close and ready need a 40-hex `expected_head_sha`; a comment needs a non-empty `comment` (and a board comment a positive `issue_number`) | `400 bad_request` |
| 5 | The role holds the operation | `403 operation_not_allowed` |
| 6 | The operation's target is allow-listed for this role — the repository for a pull request, or the board `owner/name#issue` for a board comment | `403 repo_not_allowed` / `403 board_not_allowed` |
| 7 | SSM kill switch reads exactly `"true"` | `503 kill_switch_closed` |
| 8 | Hourly counter reserved — atomic, before any GitHub call | `429 rate_limited` / `503 quota_unavailable` |
| 9 | Write-ahead audit object reaches S3 | `503 audit_unavailable` |
| 10 | App credentials resolve from Secrets Manager | `503 secret_unavailable` |
| 11 | Pull request only: the live PR is described (head commit and author present) | `502 github_error` |
| 12 | The live PR — or, for a board comment, the live board issue — is still **open** (`comment_pr` may comment on a closed one) | `409 pull_request_not_open` / `409 issue_not_open` |
| 13 | Pull request only: the live PR base branch is allow-listed for this role and operation | `403 base_branch_not_allowed` |
| 14 | Merge, close and ready: the live PR head still equals `expected_head_sha` | `409 head_sha_mismatch` |
| 15 | Approval only: the PR is not a draft | `409 draft_pull_request` |
| 16 | Approval only: the App is not the PR's author | `403 self_approval` |
| 17 | Approval into a `require_green_checks` base: at least one check, none failing or pending | `409 checks_not_green` |
| 17b | Approval into a base opted in to `trusted_verdict_checks`: the role's own opt-in for this repository is readable, and the trusted App's `landing / no-regressions` verdict is complete, `success`, headed `verdict_reason=ok`, and bound to this exact repo, PR, base, head and tree | `409 waiting_for_evidence` / `stale_base` / `new_failure` / `missing_coverage` / `hard_gate` / `verdict_binding_mismatch`, `403 authority` (including a changed, withdrawn or unreadable protected policy) / `invalid_verdict_config` |

The rows run in exactly the order `index.mjs` enforces them. Every refusal
carries a stable `error` code plus `retryable` and `next_action` (and
`429 rate_limited` a `reset_at_utc`), so a caller — human or agent — knows
whether to retry. `409 head_sha_mismatch` is a terminal
`STOP: PR head moved after verification; re-review new commits before
approving`: the request can never succeed against the commit you looked at.

`expected_head_sha` is mandatory for merge, close and ready. The one
merge-capable verb pins it at GitHub itself — as the pre-flight comparison, as
the review's `commit_id`, and as GraphQL's `expectedHeadOid` (or the REST
`sha` on the clean-status direct merge below). A push that lands between the
check and the act is therefore rejected by GitHub itself rather than merged.

`close_pr` and `ready_pr` are **preflight**-checked rather than atomic: the head
commit is compared once, immediately before the call, and GitHub offers no
commit precondition on those two endpoints. That is sound because neither can
merge — `close_pr` closes and `ready_pr` only lifts the draft flag.

The comment verbs carry no commit pin, because they cannot merge.
`post_board_comment` is pinned to a board the role lists, which must still be
open (`409 issue_not_open`); `comment_pr` to a pull request whose base the role
may close into. Both return before any of the merge machinery runs, so neither
can reach a merge path.

An unreachable Secrets Manager, SSM, DynamoDB or S3 refuses the call; nothing
degrades to "allow".

## What GitHub still enforces

The broker is not the merge gate and does not try to be one. Two properties are
delegated to the repository's Rulesets, and the broker's own checks are early,
recorded refusals rather than a substitute for them:

- **base-branch retargeting** — the broker refuses a pull request whose live
  `base.ref` is outside the role's allow-list, while the Ruleset is what stops a
  branch from being retargeted into a protected base at all;
- **post-approval pushes** — the review pins `commit_id` and both merge paths
  pin the head (`expectedHeadOid` for auto-merge, `sha` for the clean-status
  direct merge), while the Ruleset's `dismiss_stale_reviews: true` and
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
`close_pr` and `comment_pr`, `contents: write, pull_requests: write` for `ready_pr` and
`approve_and_automerge`, and `issues: write` alone for `post_board_comment`.
`ready_pr` needs `contents` because GitHub gates the GraphQL
`markPullRequestReadyForReview` mutation behind Contents write — a
`pull_requests: write`-only token is refused with *Resource not accessible by
integration* (`#175/7952315586`) — while `approve_and_automerge` needs it to
complete the merge. Responses are a whitelist of fields and every string is
scrubbed for token-shaped content, so a leak would require simultaneously
defeating both.

## A partial success is recorded, never hidden

`approve_and_automerge` makes up to three GitHub calls. If the review is
submitted and the merge then fails, the review is *already on the record at
GitHub*: the broker writes `outcome: "partial_approved_automerge_failed"`,
`mutation_applied: true` and the captured `review_id` into the completion
object, and answers with that `review_id` plus `approved: true,
auto_merge: false`. It never claims that nothing was mutated, because something
was.

### An already-clean pull request is merged directly

GitHub refuses `enablePullRequestAutoMerge` with **"Pull request is in clean
status"** when the pull request already satisfies every rule — nothing is left
for auto-merge to wait on. That is not a failure: the broker completes the
merge with `PUT /repos/<repo>/pulls/<n>/merge`, pinned to the same
`expected_head_sha` and using the role's merge method. GitHub still enforces
every Ruleset, required check and `CODEOWNERS` rule on that call, and rejects
it outright if the head moved. The response reports
`state: "merged"` and the resulting `merge_sha`. A pull request that merely
queues reports `state: "queued_waiting_on_required_reviews_or_checks"`.

### A base GitHub does not gate is merged only when green

A base listed in the role's `require_green_checks` (an exact branch or
`prefix/*`) has no required check for auto-merge to wait on. There the broker
is the gate: before approving it reads **every check run, commit status and
check suite** of the pinned commit (all pages) and refuses `409
checks_not_green` unless there is at least one and every one has finished as
`success`, `neutral` or `skipped`. A suite that is still running (a job waiting
on `needs` has no check run yet) or ended red (a workflow that failed to start)
refuses too. It then reads the pull request again — same head, same base — and
merges directly, reporting `green_checks_merge: true`. A listing it cannot read
refuses the merge. The check reads need no extra App permission on a public
repository; a private one needs **Checks** and **Commit statuses: Read**. The
broker asks for those two read scopes on the merge verb's token and falls back
to `contents: write, pull_requests: write` when the installation was never
granted them (GitHub answers the mint `422: The permissions requested are not
granted to this installation`), which still reads a public repository's checks;
a private repository's unreadable checks then fail the merge closed.

### A base that opts into a trusted landing verdict

A role may opt a repository and base **in** to one trusted CI verdict instead of
the all-checks-green rule above. Nothing else changes: a repository or base that
is not opted in keeps `require_green_checks` / auto-merge exactly as before, and
a role never gains a base through this key (the base must still be one the role
holds). The broker does not parse tests and holds no waiver list; it verifies the
identity and freshness of the single check the gate owner's publisher issues.

```json
"trusted_verdict_checks": {
  "example-org/example-repo": [
    {
      "base": "release/*/main",
      "check_name": "landing / no-regressions",
      "app_id": 6338541,
      "merge_method": "MERGE",
      "policy_repo": "example-org/example-repo",
      "policy_ref": "main",
      "policy_path": "landing-policy.json"
    }
  ]
}
```

- `base` is an exact branch, `prefix/*`, or a pattern with **one `*` strictly
  between two literal segments** (`release/*/main`). That `*` stands for exactly
  one segment that is not `main`, so `release/19/main` and a future
  `release/20/main` match with no redeploy, while `main`, `release/19/plan-80`,
  `release/19/a/main` and `release/main/main` never do. In the release line
  (`release/*` + `/main`) it stands for a **numeric release id alone**
  (`/^[0-9]+$/`) -- the branch the landing policy this verdict wire comes from
  evaluates (`^release/[0-9]+/main$`), so `release/foo/main`, `release/19.1/main`
  and `release/r_2-x/main` never match either; every other middle-`*` rule keeps
  the wider `[A-Za-z0-9._-]+` alphabet. The same middle-`*` form is accepted in
  `allowed_repo_bases` and `base_branches` (the trailing form is still not
  accepted in `base_branches`).
- `app_id` is the numeric GitHub App id of the trusted publisher (for example the
  dedicated landing-verdict App, id `6338541`, once granted *Checks: Read & write*). It
  is configuration, never hardcoded. A same-named check from any other App,
  GitHub Actions or a user is never evidence (`403 authority`).
- `policy_repo` (`owner/name`), `policy_ref` and `policy_path` are all required and
  have no default: they name the protected landing policy the publisher
  evaluates, and the broker assumes none. A rule missing one, or holding a value
  that is not a plain repository, ref or relative file path (`..`, a leading
  `/`, a query), is an unreadable rule and fails closed.
- `merge_method` overrides the role's method for this rule only, so product
  `release/*/main` can use `MERGE` (two parents) while `main` stays `SQUASH`.
- A rule the broker cannot read -- an unreadable `base`, a non-numeric or
  non-positive `app_id`, an empty or padded `check_name`, an unknown
  `merge_method`, or anything that is not a rule object at all -- **fails
  closed**: the repository is recorded as holding an unreadable opt-in and every
  merge there refuses `403 invalid_verdict_config`. Dropping such a rule would
  put the base it was written to guard back on an auto-merge queue with no gate
  at all. A `trusted_verdict_checks` key that is not a map refuses *every*
  repository the role holds, exactly as an unreadable `require_green_checks`
  does. A rule for a repository the role does not list is ignored: the role can
  merge nothing there anyway.

Before approving, the broker re-reads the live pull request (head, base ref and
commit, head repository, draft flag, `mergeable_state`), reads the head commit's
tree, and finds the check run named exactly `check_name` on the pinned head whose
`app.id` is `app_id`. The newest such run decides. It must be
`status: completed`, `conclusion: success` **and** carry the publisher's machine
header as the first line of its summary, `verdict_reason=ok`: the publisher
writes `success` for no other reason, so a success whose header is missing,
unreadable or names another reason is refused, never read as a pass. Its
summary header must also carry `policy_sha=<sha256>`, the digest of the landing
rules and this repository's inventory that the publisher judged the candidate
under. The broker reads the protected policy file (`policy_repo` at `policy_ref`,
`policy_path`, with a token limited to that repository and `contents: read`) and
recomputes the same digest -- the SHA-256 of the canonical JSON (sorted keys,
compact separators, ASCII escapes) of `{"landing": ..., "repository": ...}`, as
`landing_verdict.policy_sha` does -- at the first read and again right before the
pinned merge. A verdict without a readable `policy_sha` is `409
verdict_binding_mismatch`; a policy that cannot be read or parsed, or whose
digest differs from the verdict's, is `403 authority`, so a green published under
a policy that has since changed or been withdrawn never authorizes a merge. A
verdict republished under the current policy is evidence again. Its
`external_id` must equal exactly

```
landing-verdict/v1|repo=<owner/repo>|pr=<n>|base_ref=<ref>|base=<B>|head=<H>|tree=<T>
```

for the live pull request, base commit `B`, head `H` and head tree `T`. Anything
else is a structured refusal, with `verdict.reason`, the run's `evidence_url` and
an `owner` hint:

| Refusal `error` | When |
| --- | --- |
| `waiting_for_evidence` (`retryable`) | no run from the trusted App, or it is queued / in progress, or concluded `neutral` / `skipped` |
| `stale_base` | the verdict was issued for another base commit (a base race), or the pull request is `behind` / `dirty`, or the check says so |
| `new_failure`, `missing_coverage`, `hard_gate` | the check failed; the reason is the first line of its summary, `verdict_reason=<code>` (default `new_failure`) |
| `authority` | only a same-named check from another publisher exists, or the verdict says so |
| `verdict_binding_mismatch` | the verdict is bound to another head, tree, pull request, repository or base ref, or carries no readable binding, or published `success` without a first-line `verdict_reason=ok` header |
| `invalid_verdict_config` | the role's own `trusted_verdict_checks` entry for this repository cannot be read, so nothing is merged there until the role map is repaired |

Then it approves and merges with a **synchronous REST merge pinned to the head
SHA** (`PUT /pulls/{n}/merge`, `sha: <H>`); `enablePullRequestAutoMerge` is never
used on this path, so it also works on a repository with `allow_auto_merge`
disabled. Immediately before that merge the pull request and the verdict are read
again; a moved base, a draft, a different head repository or a withdrawn verdict
stops it (`502 automerge_failed`, review kept). After it, the merge commit is read
back: its tree must be `T` and, for `MERGE`, its parents exactly `[B, H]`; if not,
the response is `502 merge_verification_failed` with `merge_sha`. A success
reports `landing_verdict_merge: true` and a `landing_verdict` block (check, App,
run id, evidence URL, tree, base, merge parents), which is also written to the
completion audit object. The broker issues this verdict check no authority beyond
what the role already holds; it is not a waiver for a failing required check.

### An unacknowledged approval is "unknown", never "nothing happened"

If the approval request itself fails with a `5xx` or a transport error, GitHub
may have recorded the review without ever returning a response. The write is
unacknowledged, so the completion object records
`outcome: "unknown_after_approve_request"` with `mutation_applied: "unknown"`,
and the response is a `502 approval_outcome_unknown` whose `next_action` is
`inspect PR reviews on GitHub before retrying`. A `4xx`, by contrast, is GitHub
saying it rejected the review and nothing was written, so that is a plain
`denied` with `mutation_applied: false`.

## Setup

### 1. Create the Lead GitHub App

On the repository's organisation create a **new GitHub App** (the App is the
actor GitHub sees on every review):

- Permissions: **Contents: Read and write**, **Pull requests: Read and write**,
  and **Issues: Read and write** (the last is what `post_board_comment` needs).
  Add **Checks: Read** and **Commit statuses: Read** only when a role gates a
  **private** repository's base with `require_green_checks`.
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

Then, in **Settings → General → Pull Requests**, tick **Allow auto-merge**.
Without this checkbox `enablePullRequestAutoMerge` either errors or silently
does nothing, and the broker falls back to the clean-status direct merge below
only when GitHub reports the PR as already clean — so tick it before deploying.

### 4. Deploy the stack

```sh
aws cloudformation package \
  --template-file deploy/aws/github_lead_broker/template.yaml \
  --s3-bucket "$PACKAGING_BUCKET" \
  --output-template-file /tmp/lead-broker.yaml

aws cloudformation deploy \
  --template-file /tmp/lead-broker.yaml \
  --stack-name otto-lead-github-broker \
  --capabilities CAPABILITY_NAMED_IAM CAPABILITY_AUTO_EXPAND \
  --parameter-overrides \
      GitHubLeadAppSecretId="$LEAD_APP_SECRET_ARN" \
      LeadRoleNames="ProjectLeadRole" \
      HostLeadRoleNames="ReleaseLeadRole" \
      HostManagedPolicyArns="arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore,$HOST_BASELINE_ARN" \
      LeadRoleMapJson="$(cat lead-role-map.json)"
```

`LeadRoleNames` and `HostLeadRoleNames` are comma-delimited lists, and **every
name must be strictly alphanumeric** (`^[A-Za-z0-9]+$`): each name is pasted
into a CloudFormation logical id (`LeadRole<name>`) by the template's
`Fn::ForEach` loops. A name goes in exactly one list; moving it between them
updates its role in place.

`LeadRoleMapJson` is the whole authorisation model — one entry per Lead, keyed
by role name or full role ARN:

```json
{
  "ProjectLeadRole": {
    "repositories": ["example-org/example-repo"],
    "base_branches": ["main"],
    "merge_method": "SQUASH"
  },
  "ReleaseLeadRole": {
    "repositories": ["example-org/example-repo", "example-org/other-repo"],
    "allowed_actions": ["approve_and_automerge", "ready_pr", "close_pr", "comment_pr"],
    "allowed_repo_bases": {
      "example-org/example-repo": ["main"],
      "example-org/other-repo": ["release/19/*"]
    },
    "require_green_checks": ["release/19/*"]
  }
}
```

`require_green_checks` reads the commit's checks with the merge verb's token.
The write scopes suffice on a public repository; a private one needs the App
installation to hold **Checks: Read** and **Commit statuses: Read**, since a
mint for those scopes otherwise answers `422` and the broker falls back to the
write scopes, leaving a private repository's checks unreadable and the merge
refused.

| Key | Meaning |
| --- | --- |
| `repositories` | Required. Pull request verbs may name only these. |
| `base_branches` | Exact merge/ready/close bases for every repository. |
| `allowed_repo_bases` | Per-repository rules (exact, `prefix/*` for one more segment, or one middle `*` as in `release/*/main`; in the release line that middle `*` is a numeric release id alone). When present it alone decides and `base_branches` is ignored; a repository it does not name can merge nothing. |
| `allowed_close_repo_bases` | Per-repository rules for `close_pr` and `comment_pr`; defaults to the merge bases. |
| `allowed_actions` | The operations held. Absent means `approve_and_automerge`, `close_pr`, `ready_pr`, `post_board_comment`; `comment_pr` is never held unless listed. |
| `require_green_checks` | Bases where the broker reads the checks and merges directly. |
| `trusted_verdict_checks` | `{"owner/name": [{"base", "check_name", "app_id", "merge_method", "policy_repo", "policy_ref", "policy_path"}]}`: explicit per-repository, per-base opt-in to one trusted landing verdict; replaces the all-checks-green read on that base only. An entry that cannot be read refuses merges on that repository closed (`403 invalid_verdict_config`) instead of falling back to any weaker read. |
| `boards` | `owner/name#issue` boards `post_board_comment` may write to. |
| `merge_method`, `slug` | Optional. |

An entry with no repository or no base is ignored, as is one whose
`require_green_checks` cannot be read, so a half-written entry refuses rather
than allows. The stack output `LeadRoleArn<name>` prints each role's ARN.

### 5. Attach the instance profiles

The stack creates one role and one instance profile per name. A role from
`LeadRoleNames` holds `lambda:InvokeFunctionUrl` on **this function's URL only**;
it suits a host that needs nothing else.

An instance profile is a host's whole identity, so **never swap a working
host's profile for a role that grants less**. Put that Lead in
`HostLeadRoleNames` and give `HostManagedPolicyArns` everything its current role
grants and denies — its AWS managed policies plus its inline statements
published as one managed policy — and set `HostRoleTagKey`/`HostRoleTagValue` if
a trust policy admits only tagged principals:

```sh
for name in $(aws iam list-role-policies --role-name "$HOST_ROLE" --query PolicyNames --output text); do
  aws iam get-role-policy --role-name "$HOST_ROLE" --policy-name "$name" --query PolicyDocument.Statement
done | jq -s '{Version: "2012-10-17", Statement: (add)}' > host-baseline.json
aws iam create-policy --policy-name LeadHostBaseline --policy-document file://host-baseline.json
```

Compare the two roles' policies, confirm the host runs only that Lead, then:

```sh
aws ec2 replace-iam-instance-profile-association \
  --association-id "$ASSOCIATION_ID" \
  --iam-instance-profile Name=ReleaseLeadRole
```

### 6. Open the kill switch

The parameter is created as `"false"`, so a freshly deployed broker is inert:

```sh
aws ssm put-parameter --name "$KILL_SWITCH_PARAM" --value "true" --overwrite
```

Setting it to `"false"`, deleting it, or breaking the broker's SSM permission
all stop every call at step 6 above.

## Using it from a Lead host

```sh
export OTTO_LEAD_BROKER_URL="$(aws cloudformation describe-stacks \
  --stack-name otto-lead-github-broker \
  --query 'Stacks[0].Outputs[?OutputKey==`BrokerFunctionUrl`].OutputValue' \
  --output text)"

deploy/aws/github_lead_broker/gh_lead_overlay.sh pr merge 123 --sha <verified-pr-head-sha>
deploy/aws/github_lead_broker/gh_lead_overlay.sh pr ready 123 --sha "$SHA"
deploy/aws/github_lead_broker/gh_lead_overlay.sh pr close 123 --sha "$SHA"
deploy/aws/github_lead_broker/gh_lead_overlay.sh pr comment 123 --body "Superseded by #130"

deploy/aws/github_lead_broker/gh_lead_overlay.sh issue comment 174 --body "RS1 passed"
deploy/aws/github_lead_broker/gh_lead_overlay.sh issue comment 174 --body-file /tmp/status.md

`--sha` must be the head commit you actually reviewed, taken from
`gh pr view 123 --json headRefOid`. It is a pin, not a convenience: if the PR
head has moved since you looked, the broker refuses with
`409 head_sha_mismatch` and never approves the new commits for you. Do not
`git rev-parse HEAD` your local checkout — that says nothing about the PR. The
`issue comment` form takes no `--sha`: the board is the pin, and the board must
be one the role lists.

The script SigV4-signs the request with the host's own instance-profile
credentials, so the broker learns the caller's role from AWS. It resolves the
repository from `--repo`/`-R`, `$OTTO_LEAD_REPO` or `remote.origin.url`, and
the commit id from `--sha`, `$OTTO_LEAD_HEAD_SHA`, `gh pr view`, or
`git ls-remote https://github.com/<repo>.git refs/pull/<n>/head` — the last two
need no write access, and the `ls-remote` form asks GitHub itself, never the
local `origin` remote, which may point at a fork or a mirror. `--dry-run`
prints the exact request and stops.

### Environment variables

| Variable | Meaning |
| --- | --- |
| `OTTO_LEAD_BROKER_URL` | The broker Function URL to POST to (or `--url`). Must match the Lambda Function URL shape; anything else is refused before signing. |
| `OTTO_LEAD_REPO` | `owner/name` to act on (or `--repo`/`-R`); falls back to `remote.origin.url`. |
| `OTTO_LEAD_HEAD_SHA` | The commit to pin (or `--sha`); otherwise resolved from `gh pr view` / `git ls-remote`. |
| `OTTO_LEAD_BODY` | Comment text for `issue comment` (or `--body`). |
| `OTTO_LEAD_BODY_FILE` | Read the comment from a file for `issue comment` (or `--body-file`; `-` reads stdin). |
| `OTTO_LEAD_DRY_RUN` | `1` prints the request and stops without signing or connecting. |
| `AWS_REGION` / `AWS_DEFAULT_REGION` | Signing region; defaults to the region in the broker URL. |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN` | Optional; when unset the host's instance profile is used via IMDSv2. |

### Exit codes

`0` success, `2` the script was used incorrectly, `3` the broker refused
terminally (do not retry), `4` the broker refused transiently (safe to retry
later). On success the script prints a one-line summary to stderr —
`approved + merged <sha>`, `approved + auto-merge queued (waiting on required
checks/CODEOWNERS)`, `closed pull request <n>`, `marked ready for review`, or
`commented on <repo>#<number> (comment <id>)` — and the full JSON response to
stdout.

### Installing the `gh` PATH shim

On a Lead box, `gh` should never be able to merge, approve or close a pull
request: those are the broker's job. Install a shim named `gh` earlier on
`PATH` than the real binary, so a Lead's `gh pr merge|close|ready` and
`gh issue comment` are served by the broker and everything else still works.
Create it in a directory near the front of `PATH` (for example
`/usr/local/bin/gh`):

```sh
#!/usr/bin/env bash
# /usr/local/bin/gh -- route the privileged verbs to the broker.
set -euo pipefail
OVERLAY=/opt/otto/deploy/aws/github_lead_broker/gh_lead_overlay.sh
case "${1:-}" in
  pr)
    case "${2:-}" in
      merge|close|ready)
        shift
        exec "$OVERLAY" pr "$@"
        ;;
    esac
    ;;
  issue)
    case "${2:-}" in
      comment)
        shift
        exec "$OVERLAY" issue "$@"
        ;;
    esac
    ;;
esac
exec /usr/bin/gh "$@"
```

```sh
sudo install -m 0755 gh-shim /usr/local/bin/gh
```

The shim forwards every standard `gh pr merge` flag (`--auto`,
`--delete-branch`/`-d`, `--squash`/`-s`, `--merge`/`-m`, `--rebase`/`-r`,
`--repo`/`-R`) to `gh_lead_overlay.sh`, which accepts and ignores the ones the
broker fixes itself; anything else falls through to the real `gh`.

Request and response contract:

```json
{ "operation": "approve_and_automerge" | "close_pr" | "ready_pr",
  "repo": "owner/name",
  "pull_number": 123,
  "expected_head_sha": "<40 lowercase hex>",
  "reason": "optional note recorded in the audit log" }
```

`comment_pr` takes `repo`, `pull_number`, `comment` and `reason`, with no
commit pin. A board comment names an issue instead of a pull request and
carries no commit pin either:

```json
{ "operation": "post_board_comment",
  "repo": "owner/name",
  "issue_number": 174,
  "comment": "the comment body to post",
  "reason": "optional note recorded in the audit log" }
```

```json
{ "ok": true,
  "operation": "approve_and_automerge",
  "repo": "owner/name", "pull_number": 123,
  "base_branch": "main", "head_sha": "…",
  "lead": { "role_arn": "…", "slug": "OttoLeadRole" },
  "github": { "review_id": 456, "auto_merge": true,
              "state": "queued_waiting_on_required_reviews_or_checks",
              "merge_method": "SQUASH" },
  "quota": { "key": "<role-arn>#2026010203", "used": 1, "cap": 20 },
  "audit": { "intent_key": "…", "result_key": "…", "result_written": true } }
```

A board comment answers with the comment GitHub created:

```json
{ "ok": true,
  "operation": "post_board_comment",
  "repo": "owner/name", "issue_number": 174,
  "comment_id": 456, "comment_url": "https://github.com/owner/name/issues/174#issuecomment-456",
  "lead": { "role_arn": "…", "slug": "OttoLeadRole" },
  "github": { "state": "commented", "comment_id": 456 },
  "quota": { "key": "<role-arn>#2026010203", "used": 1, "cap": 20 },
  "audit": { "intent_key": "…", "result_key": "…", "result_written": true } }
```

The comment text is never echoed back and never stored raw: the audit objects
carry its SHA-256 in `comment_sha256`, not the body.

When GitHub reports the pull request as already clean, the broker merges it
directly and `github` instead carries `{ "state": "merged", "merge_sha": "…",
"merged": true, "auto_merge": false, "clean_status_merge": true }`.

A review that landed but whose merge then failed is neither a success nor a
clean refusal:

```json
{ "ok": false, "error": "automerge_failed",
  "message": "the review was submitted but the merge could not be completed: …",
  "retryable": false,
  "next_action": "inspect the review and auto-merge state on GitHub before retrying",
  "repo": "owner/name", "pull_number": 123,
  "approved": true, "auto_merge": false, "review_id": 456,
  "audit": { "intent_key": "…", "result_key": "…", "result_written": true } }
```

The matching completion object carries
`"outcome": "partial_approved_automerge_failed"` and `"mutation_applied": true`.

An approval whose response never arrived is reported as an unacknowledged write,
not as a failure that changed nothing:

```json
{ "ok": false, "error": "approval_outcome_unknown",
  "message": "the approval request did not complete and GitHub may have recorded it; …",
  "retryable": false,
  "next_action": "inspect PR reviews on GitHub before retrying",
  "approved": "unknown", "auto_merge": false, "review_id": null }
```

A board comment whose response never arrived is the same shape, with
`error: "comment_outcome_unknown"` and `"comment_id": null`, and its completion
object records `outcome: "unknown_after_comment_request"`.

Every refusal carries `{"ok": false, "error": "<code>", "message": "…",
"retryable": <bool>, "next_action": "…"}` and the HTTP status from the table
above; `429 rate_limited` additionally carries `reset_at_utc`. The matching
completion object carries `"mutation_applied"` as `true`, `false`, or the
string `"unknown"` for an unacknowledged write.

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
open-PR, kill-switch, atomic-quota, self-approval, draft, append-only-audit,
zero-token-response, per-operation-scope, private-repository-read,
clean-status-direct-merge, queued-auto-merge, per-role verb and base scoping,
green-checks guard, unacknowledged-approval,
board-allow-list, issue-open, comment-scope, comment-digest-not-body,
unacknowledged-comment, machine-actionable-refusal and TTL-attribute
invariants. The Python test runs
it, walks the CloudFormation resource graph to prove it has no dependency
cycle, checks that no Lambda permission names a wildcard principal, that every
`lambda:InvokeFunction` *allow* is conditioned on the Function URL and that a
direct invoke is *explicitly denied*, validates the template's structure line
by line (including the `Fn::ForEach` `${Identifier}` substitution), exercises
the host wrapper and its `gh`-flag handling, and proves no deployment file
names a private organisation, account, repository or secret.
