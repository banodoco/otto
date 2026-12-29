# GitHub App setup and retirement

**Current state — offline candidate.** You can inventory a repository and preview the setup. The template creates disabled functions. Keep the existing writer in place until the independent security review, isolated trial and repository-specific approval are complete. No registration has been cleared for deletion.

## 1. Check what exists

Run from the root of a reviewed Otto checkout with Python 3.11+ and GitHub CLI. Use an organization owner's GitHub session for the inventory.

```sh
gh auth status --hostname github.com
python3 scripts/github_app_inventory.py --owner banodoco --repository otto
python3 -m otto.packs.delivery.identity_setup examples/github-identity/preview.json
```

The first command checks the signed-in account. The inventory reads GitHub and prints the rules and available installation links. A 403 means the list is incomplete. Compare it with [organization installations](https://github.com/organizations/banodoco/settings/installations), [organization registrations](https://github.com/organizations/banodoco/settings/apps), [personal installations](https://github.com/settings/installations) and [personal registrations](https://github.com/settings/apps). The preview uses **fictional data**, including the check results.

For another organization, change both inventory arguments. Work in a private directory outside the checkout for actual values. Keep all keys, account records, deployment outputs and evidence out of source control and chat.

## 2. Choose the registrations

For the existing fleet, verify ownership, installation scope and bot IDs before changing anything. Keep the two existing registrations where they meet the private-account requirements. Replacing a registration changes the bot identity and breaks trust lists, even if its display name is reused.

| Existing registration | Treatment |
| --- | --- |
| `astrid-worker-c954b8f9` | Keep the current worker path. Qualifies for Author only if the private registration, installation and repository share the approved owner. Verify personal and organization ownership separately. |
| `banodoco-otto-lead` | Keep as Merge. Confirm that it is private to the approved account. |
| `astrid-dev-automation` | Keep isolated for the existing generated refresh. Never add its bypass to the shared pair. |
| Planning and dedicated Chairman Apps | Retain until every former responsibility has a proven replacement. Keep planning inspection read-only. |

For a **separately approved scratch organization**, create an independent pair with no production key, repository, role or deployment access. In **Organization settings → Developer settings → GitHub Apps → New GitHub App**, set a unique name and the project homepage, disable webhooks if unused, and select **Only on this account**. Create each App with the following repository permissions. Leave all other permissions unset.

| Permission | Author | Merge |
| --- | --- | --- |
| Metadata | Read | Read |
| Contents | Read and write | Read and write |
| Pull requests | Read and write | Read and write |
| Checks and commit statuses | None | Read |
| Actions | Write only if separately approved for an explicit pin workflow dispatch | None |
| Issues | None | Read and write only for an explicitly authorized board |

1. Select **Install App → Install → Only select repositories** and choose only the approved scratch repository. Repeat for the second App. Do not select all repositories. Compare both selections against the intended ID set.
2. Record App and installation IDs, the account and repository IDs, and each bot's numeric ID. Use the App slug without `[bot]` in the preview's `bot_login` field. The workflow input includes `[bot]`.
3. Generate one GitHub-issued private key for each App in its own approved custody process. Import the PEM into separate Secrets Manager secrets. Pin exact secret versions. Never paste the PEM into a terminal command, pull request or chat. Restrict signing, deployment, audit and role-passing access independently. An App key can reach every installation of that App.
4. During rotation, keep the former known-good version available only while safe. Prove the new version with a read-only identity check followed by a scratch canary. Stop, drain and fence before switching writers or rolling back. Revoke a compromised key and use human recovery instead of restoring it.

Use these read-only commands to confirm identifiers, replacing the scratch names first.

```sh
OWNER=your-scratch-org
REPO=your-scratch-repo
AUTHOR=your-author-slug
MERGE=your-merge-slug
gh api "repos/$OWNER/$REPO" --jq '{repository: .full_name, repository_id: .id, owner_id: .owner.id}'
gh api "orgs/$OWNER/installations" --paginate --jq '.installations[] | {app_slug,app_id,installation_id:.id,repository_selection,suspended_at}'
for slug in "$AUTHOR" "$MERGE"; do
  gh api "users/${slug}%5Bbot%5D" --jq '{login,id,type}'
done
```

Copy [the preview manifest](../examples/github-identity/preview.json) privately. Replace every ID, selection, name, URL and account detail. Set every scenario to false until observed. Record draft support separately. A personal private repository without enforceable protections can show attribution but needs human approval and merge. The preview never enables writes.

## 3. Prepare the isolated infrastructure

Review [the example configuration](../examples/github-identity/stack.json). Render both documents without deploying them.

```sh
python3 deploy/aws/github_lead_broker/identity_stack.py examples/github-identity/stack.json
python3 deploy/aws/github_lead_broker/identity_stack.py --guard examples/github-identity/stack.json
```

* Use a dedicated AWS member account. Attach the reviewed invocation guard or an independently verified equivalent before allowing access. The SCP does not cover management accounts or outside principals. Audit resource policies, function URLs, aliases, service integrations, code updates, layer ownership, secret versions, profile association, role passing and external grants. A direct invocation can supply arbitrary event fields. Permit same-account IAM Function URL invocation only. Reject any additional path.
* Package the production `*_v1.mjs` modules and `index.mjs` from [the broker directory](../deploy/aws/github_lead_broker/) at the ZIP root, excluding tests. Pin an immutable code object version and a reviewed Git layer with `/opt/bin/git` and HTTPS support. The runtime needs Node 22 and AWS SDK v3. Author and Merge have separate policies, entrypoints, signing secrets and audit prefixes. Use an append-only, versioned S3 bucket and a DynamoDB table with string partition key `pk`. Restrict deletion, retention, overwrites and alternate write paths at resource level. Never apply TTL to receipts, effect reservations or recovery records.
* Supply fresh, independent controller evidence using [the control keys](../deploy/aws/github_lead_broker/broker_v1.mjs). Each row needs a unique `revision` and a JSON `record` with integer millisecond `checked_at` and `expires_at`. Refresh within 60 seconds. Coordinate writer ownership per repository, branch leases per repository/base, and current session and generation per role/lane/job with the existing controller. The job row binds protections, target and review evidence. Board operations also require the exact permitted issue, body digest and commit. Refuse when the producer cannot establish any required fact. Do not seed affirmative values from request bodies or copy fixtures into a live table.
* For each Merge repository, pin a nonempty `required_checks` list. Each entry supplies `kind`, exact `name` and numeric `source_id`. Use the GitHub App ID for a `check_run` and creator user ID for a `status`. Bind the independent job evidence to `review_pull_number`, `review_base_sha`, `review.commit` and `stacked_pr=false`. A pin merge additionally requires `pin_changes_proven=true`, `pin_changes_base_sha` and `pin_changes_commit` for that same diff. Refresh the review and diff proof whenever either commit changes. Stacked PRs and required merge queues remain on the human path.
* Configure only the assigned URL on each host. The [host client](../otto/runtime/github_custody.py) requires botocore, role credentials and trusted environment values for the repository, base, head, commit, lane, job and generation. Push also requires the base commit and a Git v2 bundle up to 2 MiB. A pending intent grants no approval. A later `merge` call must pass all checks again. See [receipt admission](trusted-receipts.md) for board readers. Keep the Chairman on its dedicated identity until the entire reader and relay migration is proved.
* Alert on `grant-revocation-unconfirmed` in the versioned audit bucket and both retained `/aws/lambda/<function>` log groups. Test delivery during a simulated audit outage. If alerted, contain the grant, inspect usage through expiry and verify revocation independently. Treat unknown expiration as an open incident. Never repeat a completed operation to clear a cleanup warning.
* The controller evidence producer, live host bindings and effective account policy must be independently established before enabling either function. This repository does not provision them automatically.

## 4. Pin callers and test the boundary

**Update callers before changing their workflow pin.** A direct caller of [otto-pin-bump.yml](../.github/workflows/otto-pin-bump.yml) must now choose `identity_mode`. Keep the existing `prove` and `checks` inputs. Use only a reviewed full workflow SHA.

* **Built-in** callers set `identity_mode: built-in`, keep the default `github-actions[bot]` login, supply the file name of a workflow enabled for manual dispatch in `dispatch`, and omit App inputs and keys.
* **App** callers set `identity_mode: app`, `app_id` and `bot_login` (including `[bot]`). Pass only an approved Author key in `secrets.app_private_key`. App publication leaves the PR for independent review. Keep the Merge key out of Actions. If either credential is missing, the workflow stops. The separate merge workflow sets App mode internally.
* In **Settings → Secrets and variables → Actions → Variables**, set the numeric `OTTO_PIN_AUTHOR_APP_ID`, `OTTO_PIN_AUTHOR_BOT_ID`, `OTTO_PIN_AUTHOR_OWNER_ID` and `OTTO_PIN_AUTHOR_INSTALLATION_ID`. Set `OTTO_PIN_AUTHOR_REPOSITORY_IDS` to the complete JSON array of selected numeric repository IDs. These values apply to App callers only. Confirm in isolation that `GET /app` returns the explicit boolean `public=false` and that the installation and issued permissions match the approved selection. Missing visibility or grant evidence blocks both App workflows and broker writes.
* By default only the workspace pin declaration and its `.otto/pin-hold` may change. If proof regenerates files, set `generated_paths` to a JSON array of exact repository-relative file paths. Review each entry, restrict workflow changes to trusted owners and require the base to be current under repository protections. The GitHub merge API atomically checks the head. Repository protections must cover base movement after the final read.

For independent pin merges, pin [the separate reusable workflow](../.github/workflows/otto-pin-merge.yml) to the reviewed full SHA. Grant the caller OIDC permission in addition to the documented publication permissions. Configure the protected `otto-pin-merge` environment with `OTTO_PIN_MERGE_ROLE`, `OTTO_PIN_REGION` and `OTTO_PIN_MERGE_URL`. Pin its AWS trust to the exact caller repository and owner IDs, protected ref, environment subject, audience and reusable workflow SHA. Require evidence for the precise pin diff. Only scheduled or manual default-branch runs qualify. Leave the local direct-push consumer on its existing approved path or disable it until it is migrated. The planning inspection workflow has no authority to enable or cancel auto-merge.

**Before cutover**, run [the complete isolated matrix](../dev/projects/github-identity-consolidation/tasks.md) and obtain independent review. Verify draft behavior, self-approval refusal, last-push and stale-review handling, multiple approvals, human paths, required check sources and denial of a worker merge even after approval. Test revoked and replaced sessions, extra repository and installation drift, forks, same-repository untrusted refs, retargeting, workflows, non-branch refs, replay, quota exhaustion, partial failures and rollback. Use separate writer and review/check rulesets. Merge must have no review/check bypass. Missing evidence means keep automation off.

## 5. Cut over and retire obsolete Apps

1. After per-repository approval, stop new requests, reconcile pending PRs and drain in-flight requests. Preserve quota, kill, epoch and immutable audit history. Fence the old endpoint, grants, credentials and cached tokens. Prove refusal with unexpired old credentials. Enable one writer for one repository and capability, verify the ordinary flow, and migrate the Chairman last. Reverse the sequence for rollback. Never restore an unsafe grant.
2. Resolve interrupted requests using the [recovery procedure](#recover-an-interrupted-request) before changing writers. Keep any unexplained effect blocked.
3. Observe through the agreed rollback period and beyond the last outstanding token expiry. Require independent retirement review (RS3) listing each obsolete installation, key, role and registration by owner and ID. Verify zero callers across all organizations, personal accounts, CI, hosts, scheduled jobs, allowlists, webhooks and ruleset exceptions. Preserve the audit record. Never infer that an inaccessible installation is unused.
4. **Only for each approved obsolete App**, first remove its installations under **Settings → GitHub Apps → Configure → Uninstall**. Verify ordinary publish, draft, review, merge, refresh and planning flows again. Revoke obsolete keys and any remaining tokens. Then open the owning account’s **Developer settings → GitHub Apps → Edit → Advanced → Delete GitHub App**, verify the exact registration and confirm its name. Deleting the registration affects every installation and cannot restore the old bot identity. Verify the retired endpoints and identities fail afterward.

### Recover an interrupted request

* A `held` attempt stopped before submitting a write. After correcting the precondition, let the broker reauthorize the request and charge a new attempt against quota. A completed request returns its recorded result. Preserve both the ledger and the audit history.
* For `reserved`, `applying` or `unknown`, disable and drain the writer first. Read the exact attempt at `v1/<capability>/attempts/<effect-id>/<attempt>` in DynamoDB, including its input digest, target and audit prefix. Compare independent GitHub history with versioned audit evidence. Check reviews, including dismissed reviews, separately from merge status. Any submitted review counts as a write even when the merge failed.
* Use [the recovery fixture](../tests/test_github_effect_recovery.py) to prepare private input with the numeric `attempt`, exact disabled writer record and revision, and separate immutable evidence versions. Run `python3 scripts/github_effect_recovery.py INPUT.json` to preview a conditional transaction. Have a separate authorized operator verify the evidence and transaction. A confirmed write is terminal (`applied`). Only proven absence of **every** write qualifies for `not-applied`, which allows a fresh attempt. Leave uncertain or conflicting evidence unresolved.
* Preserve the independent operator record under `v1/<capability>/recovery/<effect-id>/<attempt>`. A missing attempt number on a legacy record requires manual reconciliation. Never clear a lock or edit the broker's prior evidence to force a retry.
