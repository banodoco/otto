# Plan a marketing production

## Procedure

Start with the intended audience, the change you want to see and the person
who can approve the work. Check the brief against existing material before
commissioning anything. Use the [shared sense check](../../guidance/workstreams/sense-check.md)
for consequential proposals. The workspace supplies its own creative questions,
rights decisions, roles, voice, tools and production limits.

Choose one home under `projects/<slug>/`.

- For an editorial piece use `README.md`. Record the brief, status, next
  action and accountable person. Keep the script and direction beside it.
  Link the exact sources, versions and feedback in direction. A production
  guide is a reference. It does not create another record.
- For a project with discrete tasks use the [common plan](../project/plan.md),
  inputs and tasks. Select `**Template:** marketing` for this procedure.
  Use the [planning workstream](../../guidance/workstreams/plan.md#procedure)
  to scope the tasks and their proof. Keep the folder free of a piece README.
- For repeated work select `**Template:** loop` and follow
  [Live loops](../../guidance/workstreams/iterate.md#live-loops).
  In `rounds.md` name one real standing task in `tasks.md`, establish
  the baseline, method and stop rule, then record each round. The sample
  task ID alone supplies no task. Keep campaign membership in the local
  plan header.

A piece can name one series, any number of planned channels and one campaign.
All are optional. A project can also name a campaign. Use the workspace's
channel IDs and record the actual destinations on the piece. Series defaults
help with planning. They confer no authority to post.

Keep one Posts row per intended publication. A date or channel can occur
more than once. Keep the exact copy, asset revision, destination and approval
evidence together. A draft, calendar entry or successful check grants no
permission to publish. Return changed material to the responsible owner.
Use the workspace's local rules for approvals, timing, rights and receipts.

Run `otto check` and inspect the piece list, series, channel and campaign
pages and calendar. Correct the source record before regenerating views.
Check that separate deliverables and their decisions remain distinguishable.

## Disposable adoption

The following TOML blocks are the candidate inputs for the source rehearsal.
The headings give their destinations on the disposable copy. The first
block replaces only the kinds and relations. Retain the workspace identity,
Otto pin, local header reader, checks and view registrations. The remaining
blocks describe both pipelines and the two local piece formats at Astrid
Marketing revision `d81275ff9def01aa452aaada0af783d49b2ea294`.

Keep the local authoring files and production procedure. The two formats
are variants of one kind in one workspace. Their headings apply to new
selections. Do not retrofit existing pieces or transfer a named series,
brand, campaign, channel or approval policy to a different workspace.

### `otto.toml`

```toml
[kinds.piece]
name = "piece"
files = ["projects/*/README.md"]
id = { source = "parent" }

[kinds.project]
name = "project"
folder = "projects"

[kinds.series]
name = "series"
files = ["series/*/README.md"]
id = { source = "parent" }

[kinds.channel]
name = "channel"
files = ["channels/[a-z]*.md"]

[kinds.campaign]
name = "campaign"
files = ["campaigns/[a-z]*.md"]

[[relation_kinds]]
name = "in-series"
sources = ["piece"]
targets = ["series"]
roles = ["member"]
per_source = "at-most-one"
per_target = "any"

[[relation_kinds]]
name = "on-channel"
sources = ["piece"]
targets = ["channel"]
roles = ["planned"]
per_source = "any"
per_target = "any"

[[relation_kinds]]
name = "in-campaign"
sources = ["piece", "project"]
targets = ["campaign"]
roles = ["included"]
per_source = "at-most-one"
per_target = "any"

[[relation_kinds]]
name = "defaults-to"
sources = ["series"]
targets = ["channel"]
roles = ["default"]
per_source = "any"
per_target = "any"
```

### `pipelines/production.toml`

```toml
version = 1
id = "production"

[[stages]]
id = "series"
kinds = ["series"]
optional = true

[[stages]]
id = "piece"
kinds = ["piece"]
statuses = ["queued", "active", "blocked", "paused", "done", "cancelled"]

[[stages]]
id = "channel"
kinds = ["channel"]
optional = true

[[links]]
relation = "in-series"
from = "piece"
to = "series"
per_source = "at-most-one"
per_target = "any"

[[links]]
relation = "on-channel"
from = "piece"
to = "channel"
per_source = "any"
per_target = "any"
```

### `pipelines/campaigns.toml`

```toml
version = 1
id = "campaigns"

[[stages]]
id = "campaign"
kinds = ["campaign"]
optional = true
statuses = ["proposed", "active", "done", "cancelled"]

[[stages]]
id = "work"
kinds = ["piece", "project"]

[[links]]
relation = "in-campaign"
from = "work"
to = "campaign"
per_source = "at-most-one"
per_target = "any"
```

## Local piece bindings

For a single output, record the channel, planned date, status, approver and
public link in Posts. Keep draft approval empty. The local adapter checks
each row and the required fields and folder layout.

### `templates/piece/template.toml`

```toml
version = 1
name = "piece"
kind = "piece"
workstream = "agent/roles/producer/run-production.md#procedure"
commands = []
checks = ["marketing-posts", "marketing-fields", "marketing-project-folders"]

[[documents]]
path = "README.md"
source = "README.md"
headings = ["Brief", "Where it stands", "Next action", "Posts", "Making it"]

[[documents]]
path = "script.md"
source = "script.md"
headings = ["Current script", "Notes"]

[[documents]]
path = "direction.md"
source = "direction.md"
headings = ["Production", "Ideas", "Visual direction", "References", "Feedback rounds", "Open decisions", "Approvals"]
```

For Creative Journey, keep the finished work and its making-of together.
The local series selects the extra Deliverable column. Use `creative-work`,
`making-of` or `combined` for the intended post. Separate rows retain
independent dates and approvals even on the same channel.

### `templates/creative-journey/template.toml`

```toml
version = 1
name = "creative-journey"
kind = "piece"
workstream = "agent/roles/producer/run-production.md#procedure"
commands = []
checks = ["marketing-posts", "marketing-fields", "marketing-project-folders"]

[[documents]]
path = "README.md"
source = "README.md"
headings = ["Brief", "Where it stands", "Next action", "Posts", "Making it"]

[[documents]]
path = "script.md"
source = "script.md"
headings = ["Creative work", "Making-of", "Combined edit (if planned)", "Notes"]

[[documents]]
path = "direction.md"
source = "direction.md"
headings = ["Production", "Creative intent and references", "Deliverables", "Feedback rounds", "Open decisions", "Approvals"]
```

## Verification and restoration

From the Otto source root, set `TM7_MARKETING_REPO` to a trusted local
Marketing repository containing the pinned commit. Run
`python3 -B -m unittest discover -s tests -p test_tm7_marketing.py -v`.
The rehearsal exports that commit to a temporary directory and runs its
adapter. Without the repository the test reports a skip. The standalone
manifest check alone cannot establish parity.

On the disposable copy compare the effective declarations, located records
and links, check results and rendered views against the untouched revision.
The pinned tree omits generated skills. Compare the exact missing-package
diagnostic before building skills. The only expected skill change is a
generated **Used by** section on the local production procedure, with one
link to each piece manifest. A missing approval must still fail.
Restore the original configuration and pipelines and remove only the two
manifests added by the rehearsal. Reopen the workspace and verify the
original files and results again.

This candidate leaves catalogue selection and installed proof pending.
Confirm the adopted DS-9 shapes and repeat installed proof after D1.
Only the Marketing owner may switch the live pin after T1 and supply the
adoption receipt.
