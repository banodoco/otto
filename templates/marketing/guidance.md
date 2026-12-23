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

The rehearsal is additive. It exports Astrid Marketing at revision
`908f579920be7ebb7713527dcb038bd50b2e0c15` to a disposable copy, adds the two
piece manifests below and nothing else, and restores the copy afterwards. That
copy already declares its own record kinds, relations, adapters, local checks,
view registrations and pipelines; the rehearsal retains every one of them
byte-for-byte, so the two added manifests are the whole diff. It then runs the
copy's own repointed front-door tests (`otto check` and `otto views generate`).

Keep the local authoring files and production procedure. The two formats are
variants of one kind in one workspace (`piece`): an ordinary editorial piece and
a Made with Astrid package, whose series selects the extra Deliverable column.
Do not retrofit existing pieces or transfer a named series, brand, campaign,
channel or approval policy to a different workspace.

## Local piece bindings

For a single output, record the channel, planned date, status, approver and
public link in Posts. Keep draft approval empty. The copy's local adapter checks
each row and the required fields and folder layout.

### `templates/piece/template.toml`

```toml
version = 1
name = "piece"
kind = "piece"
workstream = "agent/roles/producer/run-production.md#procedure"
commands = []
checks = ["marketing-exact-approval", "marketing-project-folders"]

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

For a Made with Astrid package, keep the finished work and its making-of
together. The package series selects the extra Deliverable column. Use
`creative-work`, `making-of` or `combined` for the intended post. Separate rows
retain independent dates and approvals even on the same channel.

### `templates/made-with-astrid/template.toml`

```toml
version = 1
name = "made-with-astrid"
kind = "piece"
workstream = "agent/roles/producer/run-production.md#procedure"
commands = []
checks = ["marketing-exact-approval", "marketing-project-folders"]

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
Marketing repository containing the pinned commit. Run:
`python3 -B -m unittest discover -s tests -p test_tm7_marketing.py -v`.
The rehearsal exports that commit to a temporary directory, adds the two piece
manifests above, runs the copy's repointed `tests/test_made_with_astrid_posts.py`
front-door tests, and removes only those two added files. Without the repository
the test reports a skip. The standalone manifest check alone cannot establish
parity.

On the disposable copy compare the effective declarations, located records
and links, check results and rendered views against the untouched revision.
The pinned tree omits generated skills. Compare the exact missing-package
diagnostic before building skills. The only expected skill change is a
generated **Used by** section on the local production procedure, with one
link to each piece manifest. A missing approval must still fail.
Restore the original configuration and pipelines (retained unchanged) and
remove only the two manifests added by the rehearsal. Reopen the workspace and
verify the original files and results again.

This candidate leaves catalogue selection and installed proof pending.
Confirm the adopted DS-9 shapes and repeat installed proof after D1.
Only the Marketing owner may switch the live pin after T1 and supply the
adoption receipt.
