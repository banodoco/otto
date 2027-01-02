# Read the pulse

`otto pulse` is one read-only command that answers "what is moving, what is gated
and why" at every zoom of a workspace **for one viewer**. It reads output, flow,
causes and effort over one or more windows and prints one verdict per scope. It
writes nothing: no claim, resume, wake, close or publication follows from it.

If a pin has [instructions for your role](pin-instructions.md), Pulse prints them
on stderr before it reads GitHub. The report on stdout keeps its usual format.

```sh
otto pulse                              # the workspace, the viewer's windows (1h, 3h, 24h)
otto pulse --for chairman               # the same read from the Chairman's seat
otto pulse release:organisations --for release-19-lead
otto pulse workspace:my-team            # the same read, named explicitly
otto pulse lane:templates               # one lane
otto pulse project:actor-agenda         # one project
otto pulse task:actor-agenda/AG-1       # one card
otto pulse project:actor-agenda --window 7d --json
otto pulse --window 1h,3h,24h --full   # a wide read, every folded row
otto pulse --at 2026-12-27T09:00Z       # that instant, diffed against the window before it
```

Run it from a workspace root, or point at one with `otto --root <dir> pulse`;
`python3 -m otto pulse …` runs the same command straight from a checkout, with no
console script installed.

- **`--window`** takes one positive duration — `30m`, `24h`, `7d` — or a
  comma-separated list of them, and defaults to **`1h,3h,24h`**, so one read shows
  the last hour's motion beside the day's. Every token is validated before the
  workspace is loaded, so a typo (`--window foo`) is refused with exit 2 and never
  spends a single network read.
- **`--for <role>`** names the reader: `owner` (the default), `chairman`, an
  initiative, release or lane lead, a project manager, or `@login` for a person.
  A lane id (`--for templates`) reads as that lane's orchestrator, and a code
  owner's `@login` as `owner`. A name no role could answer to is refused with
  exit 2 before anything is read from GitHub.
  The read is personal, not generic — a row whose open ask is the viewer's reads
  **`NEEDS YOU`**, and every other row reads **`WAITING ON`** its own owner, so
  each role sees the line that is actually theirs to move first. When a board was
  not read whole, it says `NEEDS YOU  unread (N boards)`, never `nothing`.
- **`--full`** asks for every row the compact layout folds away, so a reader can
  drill the whole way down instead of the first few rows per section.
- **`--json`** emits the machine document (`schema = "otto.pulse/2"`), the same
  structure the human render reads, so one parser serves every consumer —
  including the `cards` table and per-row `card_ids` a reader opens to reach any
  card from one document.
- **`--at`** reads the instant named and, because every source is then asked to
  prove that instant rather than today, a source that cannot reconstruct it
  reports `historical_unavailable` instead of its current state.

## Who reads it

One command serves the whole chain of responsibility; only the scope and the
`--for` viewer change. Each role reads at its own zoom and passes no verbal
roll-up upward:

| Reader | Reads | Sees first |
| --- | --- | --- |
| **Owner** | the workspace, or one release | every ask addressed to the owner, `NEEDS YOU`, over all hands |
| **Chairman** | the portfolio (`otto --root <hub> pulse portfolio --for chairman`), above every Lead | dead roles, machinery faults and `FEED`/`DRAIN`, the systemic pass |
| **Initiative Lead** | `workspace:<name>`, above one or more Release Leads | cross-release conflicts and the releases that are not moving |
| **Release Lead** | `release:<id>` | its lanes' flow, the reviews its open pull requests are waiting on, and the failing or pending checks on the trunk `main` they land on |
| **Lane Orchestrator** | `lane:<id>` | the lane's cross-project flow and any stalled card |
| **Project Manager** | `project:<slug>` (and one card at `task:<project>/<card>`) | the cards it owns and the one unblock that frees the most work |

A role reads the level below it from the already-reduced `children` a read
carries, never by re-reading the boards below — see [Check in](../guidance/workstreams/check-in.md)
for how a role folds the read into its cadence.

**Which logins read as `owner`.** The owner's seat is filled from the
repository's `CODEOWNERS` (`.github/CODEOWNERS`, `CODEOWNERS` or
`docs/CODEOWNERS`) or, in a workspace that has none, from the workspace's own
declaration: every `[bindings.<assignment>]` whose `role` is `"owner"` names its
logins in `trusted`. A binding has to name a declared role, and a role with no
line policy of its own is declared with an empty `lines` list:

```toml
[role.owner]
lines = []

[bindings.owner]
role = "owner"
trusted = ["peteromallet"]     # every login that reads as `owner`
```

Logins are compared through one normalisation — `@x`, `x[bot]` and `app/x` all
read as `x` — so a declared owner needs no post at all to be recognised: the ask
is led by `owner`, and `--for @peteromallet` reads that same seat. With neither
source no login resolves to `owner`: a green pull request waiting on a code owner
then reads `waiting_on_review` instead of an owner ask, and `owner=<login>` in a
`LOOP:` line is not folded into the owner's seat.

A scope the workspace does not declare is refused as `unknown scope …` (exit 1)
before a single network read is spent. Grouping coarser than the scope is refused
and a leaf scope returns itself. A workspace with no declared deliverable
repository reads `UNKNOWN`, never a fabricated verdict.

## Accountability and concerns

**ACCOUNTABILITY** covers every active project in scope. The workspace includes
unplaced projects. If a plan names a lane holder whose brief omits that project,
the lane also sees the discrepancy. Delivery totals and permissions stay unchanged.
Use `--full` to see the project, holder, evidence and next step where known.
A missing source gives `unknown` when the conclusion would require that source.

**MAYBE CONCERNING** can appear even on a moving scope. Check each highlighted
claim against its receipts. Does the owner hold actually prevent the next card?
Can another task proceed? Correct stale requests at their source. A past merge
alone cannot establish deployment or qualification. Check the precise step.

- A missing holder, conflicting placement or finished ledger on an active project
  calls for reconciliation. A direct assignment can be intentional.
- A live gate naming completed work, or a resolved loop carried again, needs a
  check against the latest delivery and the exact obligation.
- Two idle check-ins without a declared gate alongside ready work, an aged
  review without a handoff, or an unticked landing can warrant follow-up.
  An open concern does not create an owner ask.

A **hold review** asks whether the next step still has to wait. It appears on
the first blocked idle report, when a new ruling names the exact held topic,
or after 12 hours of continuous reported waiting. This is a review threshold.
Delivery deadlines and permission to launch remain unchanged. A project
explicitly parked in the plan stays parked.

Use the existing `gate:` and `LOOP:` lines on the waiting lane's board.
An exact local card code can also stand alone as a gate. For a dependency
on another board, name its exact topic in the optional `depends_on` field.

```text
gate: acme/app#10:t-2 — live adapter needed for integration
LOOP: acme/app#10:t-2 | PENDING | owner=supplier;lead | receipt=https://github.com/acme/app/issues/12 | expect=adapter@2027-01-05T18:00Z | depends_on=acme/app#12:adapter
```

When a continuing hold switches from one direct pull request link to another,
the next qualifying review shows both. Check what each PR prevents. The first
may already have supplied the dependency while the second reserves only
specific files. The comparison leaves the deadline and review unchanged.

Changing the estimate or repeating a status keeps the same review. The waiting
role owns it unless the named owners include its configured direct supervisor.
Check the decision and the actual start separately. If a new ruling allows a
parallel step, use `follow` with the responsible actor, expected artifact and
due time. A missing gate cannot verify completion. Pulse can confirm a held
card from its completed record and a matching subsequent landing.

For an intentional wait, put one line in the responsible role's next `STATUS`.
Copy the ID from `--full`. Use a reason specific to the next step.
`otto comms check-in` posts a new or changed explanation even when the counts
stay the same. Repeating the same explanation alone keeps the check-in quiet.

```text
EXPLAINED: handoff:project:checkout | reason=Second host reserved for the two-host test | receipt=https://github.com/acme/app/issues/9#issuecomment-42 | recheck=2027-01-05T18:00Z
```

The check must fall within 24 hours of the post. Cite an independent, earlier
decision, ruling, block or request naming the project on a relevant board, or
an open product review for that project. Pulse checks the link against evidence
already read. The Lead checks its meaning. Unverified evidence, an elapsed check,
a newer task event or extending a deadline on the same receipt calls for review.
Contradictions require a correction. For actions, keep using the [loop ledger and
interventions](#stalls-and-what-is-being-done-about-them).

The optional `accountability`, `accountability_evidence` and `concerns` fields
share the same `otto.pulse/2` read. Use `--full --json` for every receipt.

For an ordinary hold review, cite an independent, unedited decision, ruling
or block on the waiting board naming the exact topic and the continued hold.
A later ruling or an expired check calls for another look. An ordinary
`EXPLAINED` line never substitutes for a managed response or proves delivery.

### Obligations on a supplier

A consumer that holds a wait on another scope's pull request is one **obligation**,
however many reports repeat it, listed once in the optional `obligations` field of
`otto.pulse/2` and named by every row that holds it in `obligation_ids`: the row
that owns it and each row in its `affected_scopes`. It carries the board-scoped
`id`, the owning `scope`, the `accountable` role, the original `due` (an ETA slide
never moves it) and whether it is `overdue`, the newest direct `attempt`, the
`evidence` report still carrying it, the `owning_pr` holding it up, its
`dependencies` (each pull request's `state`, `merge_state`, `checks` and owning
scope) and its `impact`, the number of distinct scopes it holds up. It is `loud`
when the report says nothing is ready while work is blocked (`review_basis:
blocked`), when it is overdue, or when a dependency cannot land as it stands
(conflicting, red, drafted, superseded or closed). It is resolved only when every
pull request it awaits merged. It never changes a row's `state`: a lane that
merged an hour ago stays `MOVING` and still names what it waits on. A
dependency's `merge_state` is `unknown` until the read asks GitHub for it, never
`mergeable`, and asks on a pull request others wait on sort before routine asks of
the same standing, the widest loud wait first.

Every zoom that holds a wait prints an **OBLIGATIONS** list under its asks:

```text
OBLIGATIONS       6 loud · awaiting app#1222 conflicts
  lane:a adapter · app#1222 conflicts · due 29 Dec 18:00Z · 2 scopes (lane:b) · lead
```

Each line is one wait: the scope holding it and its topic, the pull request and
the word for why it cannot land as it stands, the due time it was first given,
who else waits under it, and the role that answers. `--full` adds each
dependency's `state`, `merge_state`, `checks` and owning scope, the reason last
reported and the evidence link. A due time already passed reads `LATE`. A quiet
wait is counted in the heading and listed only under `--full`. At most six loud
waits are named; the rest are counted, and a loud wait is never folded before a
routine one. The section is absent altogether when no wait was read.

Where a jammed row's pull request was read, its `jammed by` line carries the same
word: `jammed by otto#1075 → main · conflicts`, `· draft`, `· superseded`,
`· changes requested`. A jam nobody classified says nothing beyond the pull
request it names.

The workspace `Host` line answers two separate questions about the dispatcher
host: reachability, and the worker tooling on it. A host that is reachable and
running with failed tooling reads `reachable and running · TOOL FAULT: worker
tooling not ready`; one whose readiness was never proved reads `tooling
unverified`; one with a fresh ready record reads `tooling ready`. A read whose
source carried no readiness record prints the line exactly as it always did, so
`tooling ready` is never inferred from silence.

### What a Hub reads across its workspaces

`otto pulse portfolio` folds each member's waits into one list, keeping one row
per workspace and wait: the same topic held in two workspaces is two waits, each
under the workspace it was read in, and never merged into one. The heading counts
the loud waits (`12 loud · awaiting app#1222 conflicts`) and names them six at a
time, with `+N more (--full)` for the rest. When a workspace could not be read,
the count is a floor (`≥6 loud`). The workspaces whose host reported failed
tooling are named above the table:

```text
Tooling   FAULT astro · unverified hub
```

`FAULT` is a host whose worker tooling was proved unusable, `unverified` one
whose readiness was never proved. Both may be perfectly reachable and running: no
line here means no workspace's read carried a readiness answer at all. The same
tables are in the portfolio's JSON as `obligations`, `tool_faults` and
`tooling_unverified`, and are absent when empty.

### One unreadable pull request is not an unread repository

A gap that names one pull request (`owner/repo#N: changed paths unavailable …`)
or one branch (`owner/repo@branch: …`) makes the counts of the rows that change
could belong to a lower bound, and keeps it counted as deliverable; a branch it
could not compare also forbids a *negative* verdict (nothing moved) for those
rows. It never hides another scope's proven `JAMMED`, `GATED`, `SILENT`, `IDLE` or
`QUIET`, nor strips a proven `jammed_by`; a jam proven only by a review whose
changed paths were not read is not proven. Only a whole repository left unread
(its pull-request listing, its activity log) forbids every positive and negative
conclusion. A merged pull request that a shallow checkout cannot compare with a
parent reads as unavailable locally, never as one that changed no paths, and is
read from GitHub instead.

## Managed review in the normal check-in

A normal Pulse read never records delivery. For a managed pass, use the
current assignment, actor session and existing check-in slot. These examples
assume the host supplies those three variables. Run in the workspace or use
`--root dev` from the Otto repository root.

```sh
otto pulse --for "$assignment" --managed "$slot" --actor-session "$session" --full
otto pulse respond A fixed --for "$assignment" --managed "$slot" --actor-session "$session" \
  --did "Restored the project to its assigned lane" --proof "banodoco/otto#1144"
otto comms check-in --role "$assignment" --actor "$assignment" --actor-session "$session" \
  --slot "$slot" --run "$run" --repo "$repo" --issue "$issue" --to "$recipient" \
  --to-session "$recipient_session" --state ok --did 1 --next "$next_utc" --body-file "$body"
```

Keep the normal recipients, counts, acknowledgements, evidence, open loops
and gates. The body file contains everything below the check-in line.
Use minute precision for `--next`, for example `2026-12-29T04:00Z`. The usual
checked sender needs its existing poster and send store. It publishes one
STATUS with changed answers. An unchanged pass may finish silently. A staged
answer or a failed post cannot prove publication.

The check-in line may carry one optional header, `activity:`, valid only on a
`type: STATUS` post and exactly `active`, `waiting` or `idle` (`ACTIVITY_VALUES`
in `otto/core/board_codec.py`). Any other value, or that field on another post
type, is a parse failure: `otto pulse --reviews` keeps every other post and
reports the rejected one as a gap — a `GAP` line naming its comment URL, id and
parse error — instead of dropping it in silence.

If the STATUS was already frozen or the slot closed silently, `pulse respond`
labels a late answer as staged for a later STATUS (`"deferred": true` in JSON).
Do not repost the closed slot. Check the receipt at the next managed check-in
from the same assignment and checkout.

The compact pass presents at most three findings. Use `--full` before closing
a folded pass. Handles belong to the delivered revision in that slot. For each
actionable item, use one of these responses, always with `--proof`.

| Decision | Required fields | What it establishes |
| --- | --- | --- |
| `fixed` | `--did` | State the exact change. Fresh source evidence verifies the result. |
| `explained` | `--because`, `--recheck 6h` | Cite independent evidence for the specific wait. An unverified explanation stays visible. |
| `follow` | `--did`, `--expect`, `--by 13:00Z` | Name what happened and when its result should be visible. |

Answer the rows with handles. A published follow-up for the same assignment,
occurrence and evidence stays on file until its check is due. An unverified
follow-up stays open. A reported repair awaiting evidence also stays pending.
Read `--reviews pending` to see the action, proof and next check. Recheck
the original condition when prompted. A changed finding or a fresh failure
needs attention again. A supervisor's response covers only their own review.

Set a check within 24 hours. An earlier source deadline wins. Once it passes,
record the next honest check. The original deadline remains in the history.
An earlier answered pass cannot count as a missed check when that time arrives.
Check the actual authority and leases before dispatch. A repaired record or a
reservation alone cannot prove an implementation start. Immediate requests,
faults and interventions still use their usual routes.

Read `otto pulse --for "$assignment" --reviews all` for direct reports and
the holder's history. Use `pending` for outstanding work, `fixed` for reported
or verified fixes and `systemic` to inspect optional `--possible-systemic`
notes. Collect blind facts in Deep Dive Pass 1 before comparing those notes
in Pass 2. Compare independent lanes before grouping a mechanism. One
hypothesis sends no message. Route confirmed faults through the existing
fault path. Use a separate issue only for a distinct deliverable.

The actor comes from a complete workspace comms binding. Where none exist,
or the only binding identifies the owner by login without any route,
the optional `pulse-reviews.toml` pilot uses a current host, a trusted existing
claim and a pinned assignment. It never schedules a wake. Rotate the binding
when the holder changes. Missing credentials or an unavailable binding mean
use ordinary Pulse and check-in. Set `OTTO_PULSE_REVIEWS=off` to disable new
managed writes without deleting receipts. No automatic notices are sent.

For a lane carried into a new release, use the same `run` as its current lead
for review routing. If the lane's own issue retains its original run, set
`board_run` on that pilot binding to the exact run declared on the issue.
Use that value for `comms check-in --run`. Both values are bound to the review
receipt. The board, host, trusted claim and recipient checks still apply.

A host-bound pilot may also list `schedule_ids = ["c3adf0709206"]` to declare
the schedule IDs whose `<id>@<UTC>` slots it accepts alongside the legacy
`slot:<assignment>@<UTC>` form, for example `c3adf0709206@2026-12-31T19:44:00Z`.
Leave it unset to accept only the legacy form. An undeclared ID is refused.
The two accepted owner forms are exactly `slot:<assignment>`, where the
assignment is the pilot binding's own name, and one of the listed schedule IDs.

The route shape that resolves a controller schedule ID is the pilot binding
keyed by the assignment the pass is for, carrying that ID in `schedule_ids`:

```toml
workspace = "sample"

[bindings.steerable-motion-orchestrator]
role = "orchestrator"
scope = "lane:steerable-motion"
run = "r1"
generation = 2
session = "i-0a04cbb936d0732fe"    # the current instance ID this host reports
trusted = ["holder-bot[bot]"]
board = "org/workspace#11"
schedule_ids = ["8f25e387ea6d"]    # bare IDs, never the `<id>@<UTC>` slot itself
```

Then `otto pulse --for steerable-motion-orchestrator --managed
"8f25e387ea6d@<UTC>"` resolves. `schedule_ids` takes bare IDs of letters,
digits, `.`, `_` and `-`; a malformed declaration is refused when the file is
loaded. A slot whose owner is neither `slot:<assignment>` nor a listed ID is
refused, and the refusal names the owner it saw and the declared `schedule_ids`.

To include worker handoffs, a lane pilot can list up to 32 same-repository
`worker_boards` such as `["org/workspace#25"]` and set `worker_since` to the
UTC start of its responsibility, for example `"2026-12-29T08:00:00Z"`.
Managed passes and their supervisor's reviews share the normal Pulse board
reader. An unread board makes coverage incomplete. A trusted worker's
`BLOCKED` addressed to this assignment calls for a documented answer.
On the original board, reply to that comment or message ID, address the
worker session and link the evidence. The review verifies that the reply
exists. Confirm the underlying result separately. No spend, retry or new
worker is authorized by a finding or a reply.

### Review a workspace Lead from the Hub

During the Chairman's history comparison, use the trusted member checkout
and its current workspace root. For Otto, run
`otto --root dev pulse --for chairman --reviews pending --full`.
Use `--reviews all` for context. The view shows the Lead's findings,
last reported action and evidence. A lane appears only when the Lead
missed its escalated review. Use the usual handoff for a confirmed exception.
The read sends no notice and cannot act as the Chairman.

The Lead can check the same relationship and outgoing exceptions with
`otto --root dev pulse --for otto-lead --reviews pending --full`.
A managed pass shows the declaration without contacting the private Hub.
A failed Hub read leaves the relationship unverified and keeps the Lead's
local work available. The Lead remains responsible for its own decisions.

To opt in, the workspace Lead names `reports_to = "chairman"` and the
member's `pulse-reviews.toml` names the Hub repository and workspace record
under `[hub]` using `repository` and `member`. The [Otto pilot](../dev/pulse-reviews.toml)
is an example. The Hub declares a `reports-to` relationship from workspace
to role with role `review` and at most one target per source. Only an explicit
`| reports-to | role:chairman | review |` relationship on that member opts it in.
Removing it revokes the projection at the next read.

Pulse checks the Hub declaration, workspace record and Chairman role at
one default-branch revision, matches the member repository, root and Lead
board and checks that the Hub portfolio board is open. The Hub owns the
destination. No host session, sender permissions or schedules are inherited.
A locally bound supervisor takes precedence. An explicit root stays a root.

### Sender readiness and recovery

Managed Pulse checks the sender before presenting the findings. In JSON, see
`reviews.sender`. A blocked sender leaves the questions available and answers
staged. A ready sender means that Otto resolved the assigned account and
journal and could authenticate a read of the target repository. Only the
ordinary STATUS write and exact readback prove publication.

At deployment and after a replacement, run the same read-only probe in a
fresh role shell. A blocked probe exits 1. It never creates a journal or
posts a test comment.

```sh
otto board sender --for "$assignment" --actor-session "$session" --json
```

The deployment operator enrolls a role once. Prefer the existing authoritative
journal. Supply its absolute path with `--install "$journal"` on the same
command. The operator must verify custody across all writers and clones.
Only for a new deployment with confirmed sole custody and no prior journal,
use `--initialize` instead. It exclusively creates
`~/.local/state/otto/board-send.sqlite3`. Never initialize to repair a missing
mount, a moved host, an unknown attempt or an unavailable existing store.
Machines sharing operations must all use the same durable journal with
SQLite locking. Matching filenames on different disks do not share state.

The private `~/.config/otto/board-senders/<assignment>.toml` profile binds
the repository, session, poster and journal. The poster defaults to the
single explicitly trusted App login including `[bot]`. Multiple choices or
human accounts need an explicit permitted login. No credentials enter the
profile. Checked posts and check-ins load it for their actor. The existing
`OTTO_BOARD_POSTER` and `OTTO_BOARD_SEND_STORE` environment remains supported.
A conflicting profile and environment block sending. Never copy a journal
or overwrite a binding to change holders.

If the checked sender cannot publish, keep the pending answers. Include
`pulse-sender: blocked` on its own line in the existing authorized fallback
STATUS when available. Use a valid board header with the bound session.
A header field the board format does not declare makes the message invalid. Put diagnostics below the
standalone marker. A supervisor sees one publication exception per
affected direct report until a verified check-in returns. This reports a
transport problem without claiming that the agent missed a finding.
If a later valid review appears from a shared sender, the same exception
becomes `publication-unverified` with both links. Verify the holder's receipt
before closing it. A fresh fallback reports a current block again.
Without any posting channel, use the existing independent host fault route.
After a definite pre-send refusal, use the next claimed slot from the same
assignment and checkout. Answers carry their original receipts. If a send
might have reached GitHub, reconcile the original operation before retrying.
Verify the published message and read back `--reviews all` before closing
the incident. A shared bot alone cannot prove which holder acted.

### Evidence and pilot limits

A host integrating the review reader can supply `read_publication` in code.
The host looks up the native repository, issue and comment through its trusted
controller, verifies the broker receipt and current access, then returns the
original assignment and exact published bytes' digest. Pulse compares that
evidence with the unedited post, author ID, URL, slot and full binding. A
withdrawn grant, mismatched object or unavailable lookup leaves the report
unverified, even on a host with a local send receipt. Re-reading the same
comment does not spend the receipt. The conformance tests simulate this
lookup on two readers. The stock CLI has no enrolled broker lookup yet.

A host integrating the review reader can also supply a dispatch review
provider in code, as `read_dispatch` on `otto.bootstrap.pulse.run` (the CLI
binds it to `otto.cli._read_dispatch`). The workspace cannot select one.
`--reviews` and `--managed` call it with the workspace, run, assignment and
cutoff. It returns registered duties with independent custody, `None` when its
coverage is unavailable, or nothing for a verified empty inventory. Without a
provider a duty read from the document carries no authority. The stock CLI
installs none.
The plain read shows the eligible frontier before any capacity or transport
shortlist and, beside it, the tasks whose card has landed with a merged pull
request (accepted), the independently witnessed starts (even while a blocker is
still active) and the bound attempts, which a handoff nobody took also has. It
names the oldest open duty, leaving out intentional holds, with the first
evidence reference worth checking rather than a `lane:`, `permit:` or
`schedule:` label.

A board post from a shared bot alone cannot establish who reviewed a finding.
Pulse labels the response count as reported until the exact checked send can
be matched to independent custody. Silent check-ins leave only a local receipt.
A remote supervisor sees unknown coverage when that receipt is unavailable.
The pilot permits no automatic escalation outside the declared reporting graph.

For a supported wait, cite the permalink of an independent holder's check-in or
a configured owner ruling. The body must contain a single `pulse-review-hold-v1:`
line with a JSON object naming `instruction` (the authority URL or finding ID),
`scope`, `target`, `outcome`, `status` (`held` or `lifted`), `reason`, `next_actor`
and an absolute UTC `recheck`. The current holder cannot attest their own hold.
Unsupported proof stays unverified.

The included implementation-start check compares a named Python source file
(up to 1 MB) against its base using a pinned GitHub pull request. The instruction
sets allowed paths, identifiers and authors. For the Lead pilot, the operator
also pins the Git blob of a reviewed change in `implementation_blobs`. Inspect
the source against the instruction before adding a pin. A changed file needs
fresh inspection. A later commit to a different file leaves the pin valid.
This verifies that code work began.
It does not establish correctness, merge, CI success or release. Other source
types need a suitable verifier. See the [pilot bindings](../dev/pulse-reviews.toml).

## Stalls and what is being done about them

A stalled row, an open block and a stale wait each show what is recorded about
them directly underneath, or `NO RECORDED ACTION`. When a board was not read
whole, or an older intervention could not be followed, they read
`acting: unknown` instead.

To record an action, post an `INTERVENTION` to a board. It is informational, so
it asks nobody for anything, and it never counts as hearing from a stalled scope.

```text
run: <run>
message_id: <id>
from: <role>
from_session: <session>
to: all
to_session: all
type: INTERVENTION
reply_to: none

on: lane:templates
stall: silent
do: restart the lane orchestrator
expect: pr:my-org/my-app#41
deadline: 2027-01-05T18:00Z
```

Post it with the checked command, which refuses a malformed record and prints the comment URL:

```sh
otto board post --repo <owner/repo> --issue <N> --run <run> --actor <role> \
    --actor-session <session> --message-file intervention.md
```

`--actor` and `--actor-session` must match `from:` and `from_session:`. A plain GitHub comment is not checked, and a malformed one appears only under `GAPS`. For when to post, see [Act on what the pulse shows](../guidance/workstreams/check-in.md#act-on-what-the-pulse-shows).

- `on` names the stalled scopes. `stall` starts with `silent`, `dark`, `jammed`,
  `blocked` or `bottleneck` when it is one of those; for the first four any other
  word holds until the scope reads `MOVING`. A `blocked` stall that names pull
  requests — in `ref:`, `stall:` or `expect:` — is judged about **those** pull
  requests alone: it clears once they have merged, closed or been replaced, and a
  block naming none of them no longer holds it.
- A `bottleneck` stall is judged against the **entry it names**, and is the one
  case that holds while its scope reads `MOVING`. Write the exact id after the
  word — `stall: bottleneck card:task:interoperable-packs/PK-15` — with `on:`
  naming the scope that entry belongs to: it is present while the read lists that
  id, cleared once the read stops listing it, and unread when the bottleneck could
  not be computed, whatever the scope's own verdict. It prints beneath the entry
  it names rather than under the row, and, like every `INTERVENTION`, it is never
  counted as hearing from the scope: posting one is how a role records what it is
  doing about the thing the movement hides; see
  [Act on a bottleneck](../guidance/workstreams/check-in.md#act-on-a-bottleneck).
- `expect` is what must come true: `pr:<owner/repo#N>` (merged after the post),
  `closed:<owner/repo#N>` (closed without merging after the post, and still
  closed — a merged or reopened pull request does not prove it) or
  `card:<project>/<card>` (started or landed after it, as a task event or a
  repository change shows; a board post does not count). Several are comma
  separated, and all must happen. Those three are the only proof kinds: `ci:`,
  `placed:` and `tag:` are refused as unverified, and a record naming one is
  refused at post time — one that reached the board unchecked appears under
  `GAPS`.
- `deadline` is at most 12 hours ahead. Two minutes after it the action reads
  `LATE`.
- Optional: `owner:`; `ref:` (the block's comment URL, or the pull request the
  stall is about); `receipt:` (a pull request, commit, workflow run or task that
  proves the action was launched); `request:` (the `REQUEST` that delegated it);
  `origin:` (the first attempt's comment URL, on a repeat).

The line reads `acted` with a verified launch receipt, `asked` with an open
routed `REQUEST`, and otherwise `reported`. It reads `asked` too when `owner:`
names another role — not the record's own author — and the author posted a
`RULING` to that owner about the same subject (the record's `ref:`, its
`request:`, or a pull request or card its `expect:` names) in the same run,
between the post and its `deadline`. It reads `WORKED` only when the proof
has come true **and** the stall is gone — for a bottleneck, only when that kind's
population and evidence (reviews, takers, gates) were read; if the stall remains, it reads
`fix landed … ago, still silent · NO RECORDED ACTION`. An edited post reads as
unknown. After a missed deadline, a repeat must change `do:` or `owner:`, and the
third attempt is warned about. A check-in line `intervention: <comment URL>`
keeps a loop older than the read in view.

A record past its `deadline`, a repeat reached through `origin:` links, or one
whose lineage could not be followed prints its **attempt count** — `try 2`, or
`try 2+ (lineage unknown)` — so a reader knows whether to replace the record or
escalate it without counting the board itself. Attempts are counted from the
records already on the board, never from anything the author declares.

**Retire an invalid intervention.** If the premise for a recorded intervention was wrong, the original human author in the same role or a human explicitly trusted as the workspace owner can post a separate `DECISION` on the same board and run. Use `to: all` and `reply_to: none`. Give the exact comment URL and the original set of scopes. The body has three lines.

```text
void-intervention: <full URL of the current intervention comment>
on: <original scopes>
reason: <why the premise was wrong>
```

Leave both posts unedited. A shared bot identity cannot authorize retirement. When carrying a record older than the read window, carry the retirement URL on its own `intervention:` line alongside the original. Check the next read. Retiring the exact record leaves any newer attempt, open loop, missed start or independent request in force. Only evidence from the work can establish recovery.

**Resolving a reference.** Keep topic spaces in the ref. For `LOOP: my-org/app#41:ship today | …` write
`resolved: my-org/app#41:ship today | verified`. The first `|` ends the ref.
Pulse also drops a trailing receipt URL separated by whitespace. Any other
prose before the first `|` changes the ref and can leave the loop open.

**The loop ledger.** A role carries its open loops as `LOOP:` lines in the
check-in `LAST` label, and the read follows those lines, never the prose beside
them. `resolved: <repo#N>` clears the loop it names, and is the line to write when a
`LOOP:` line is dropped because its work is done. Until custody has moved it clears the
loop for any sender, checking no proof; once the board shows a confirmed transfer — the
former holder's handover naming the loop, and the successor's later-generation
acknowledgement from the session addressed, carrying the loop — only a `resolved:` whose
sender's role, session and generation are the holder of record clears it, so a former
holder's line, or a stale session of the holder's own role, is a request to verify and
nothing more. A loop keeps the due time it first stated (`original_due=`, else its first
`expect=` time) through every re-post, so an ask is late against that time and a later
attempt's `expect=` is shown beside it as `attempt_deadline`; the same holds for an
`INTERVENTION` replacement, whose own `deadline:` never replaces the first attempt's. A
ledger's `claimant=` and an `INTERVENTION`'s `claimant:` name who holds the claim, and
read `UNKNOWN` when absent. Clearing is not closure: the
[closure rule](../guidance/workstreams/check-in.md#own-the-outcome-delegate-the-engineering)
gives that to the current accountable holder. A `STATUS`
that carries a new ledger and leaves an open loop out of it is reported as a
**`dropped`** finding against that author — the open loops its newer ledger left
out, newest first, with the ledger that dropped the newest — carried in the
`otto.pulse/2` document as `dropped` (emitted only when there is one) rather than
counted as a coverage gap, unless the pull request the loop named has since
merged and its `expect` asked for nothing past the merge; a `STATUS` carrying no
`LOOP:` line at all is not read as a ledger and closes nothing. Only `PENDING`
and `RE_STALLED` count as open, so a loop written `VERIFIED_MOVING` stops being
an ask — until what it expected falls due, when it is an ask again. Copies of one
obligation across ledgers merge into one ask, keeping every action and watcher
and the earliest deadline. Ledgers older than 24 hours are outside the read. The
form and the four rules:
[closed-loop carry-over](../guidance/workstreams/check-in.md#closed-loop-carry-over).

A lane whose own work is moving still shows each project under it whose
intervention is late or not working. The compact workspace, release and lane
layouts stay within 45 lines: late and unknown actions are kept longest, and a
last line counts what was folded.

**The worst overdue supplier is never folded.** However many asks a viewer has, a compact
workspace, release, lane or project page keeps one line for the supplier held up longest —
a pull request a scope is proven jammed by, or one an ask names whose deadline has passed —
and gives up routine rows instead of a line of the 45:

```text
OVERDUE  otto#1222 · JAMMED LATE 1d20h · holder owner · checks red · github-identity-consolidation
```

It names the pull request, how late it is (the ask's own lateness, else the jam's age), the
holder (the ask's lead, else the pull request's owner, else `UNKNOWN`) and its exact head's CI
as the read recorded it (`checks red`, `pending`, `green`, or `checks UNKNOWN`: pulse reads no
check it was not already given). `+N other overdue (--full)` counts the rest. A scope whose
asks outrank `JAMMED` in its verdict (`NEEDS YOU`) still carries its proven jam, so it is shown
too. Nothing is written and no request is added.

**Every intervention at once.** Each view's summary block counts them by state on
its `Interventions` line — `ACTING`, `MISSED`, `WORKED`, `UNKNOWN` — and the
portfolio prints the same line without the empty states. A state is never merged
into another: a fix that landed while the stall holds is `MISSED` even before its
deadline. When a board or an older attempt was not read, each count is a floor
(`≥1 MISSED · unread (1 board)`) and no zero is printed.
`otto pulse [scope] --interventions`, or `pulse portfolio --interventions`, lists
them all, including the `WORKED` ones a compact layout leaves out: `MISSED` first,
then `ACTING`, `UNKNOWN` and `WORKED`, each with its scope, launcher and owner,
`do`, proof, deadline or age, and the comment's URL. `--full` leaves long lines
whole. With `--json` the document is the usual one, which already carries them.

**From one stall to a graded fix.** An `INTERVENTION` acts on one stall. When the
stall shows that the system missed or mishandled it, Mr. Backstop carries it as a
`SYSTEM-FINDING` and an independent `24h` verdict later grades the adopted fix;
[the self-improving loop](self-improving-loop.md) maps the whole chain, and Pulse
still only reads.

## Five zoom levels

One command, one parser, five zooms. `release:`, `lane:` and `project:` ids are
the record stems the workspace declares; a `task:` scope is
`task:<project-slug>/<card-id>`.

| Zoom | Scope | Reads | Children |
| --- | --- | --- | --- |
| Initiative | no scope at all (the default), or `workspace:<name>` | every release, lane and project | each release, plus any lane or project no release names |
| Release | `release:<id>` | its lanes, every project it names directly and their cards | its lanes, plus any named project no lane carries |
| Orchestrator / lane | `lane:<id>` | the lane's projects and cards | its projects |
| Project / manager | `project:<slug>` | the project's cards | its cards |
| Card | `task:<project>/<card>` | one card | none |

Every scope reduces evidence for itself; a parent never sums its children's
totals, and `children` carries one already-reduced report per child so a reader
can descend without re-reading anything.

## The Hub portfolio

On a Hub workspace, one whose `[kinds.workspace]` records name each member's
`Repository` and `Otto root`, one command reads every workspace at once:

```sh
otto --root <hub> pulse portfolio [--for <role>] [--window <w>] [--full] [--json]
```

- Each repository is read once, by one workspace, so no merge is counted twice.
  The Hub's own row counts only the Hub repository, and each ask appears once.
- A member that cannot be synced, loaded or read is an `UNREAD` row with the
  reason, and the totals read as `≥N`.
- Editorial pieces still active or queued are counted as pieces, not as projects.
- Member code runs only from checkouts Otto manages under
  `~/.cache/otto/portfolio`, reset to each repository's default branch. A record
  in `workspaces/` that differs from the Hub's default branch is not read.
- Host-local adherence records are not in those checkouts, so unless
  `OTTO_CONTROL_DIR` names one the read reports `no adherence record`.

The default render fits 45 lines. `--json` emits `otto.pulse.portfolio/1` under
100 KB with a count of anything left out; `--json --full` leaves nothing out.
Its `interventions` rows name their `workspace`, and `interventions_unread` names
the workspaces whose interventions were not read whole.

### A stale organisation pin

`otto pulse` and `otto pulse portfolio` still read a workspace whose
`[organisation]` version or digest differs from the installed catalogue. Every
other command, including `otto check` and the `--reviews`, `--managed` and
`respond` forms of pulse, refuses it until it is repinned. The read names the
difference in a `catalogue_skew` gap, also shown by `--interventions`:

- **Record schema unchanged.** `otto/catalogue_ledger.toml` lists the pinned
  digest beside the installed record schema, so only prose moved. The workspace
  adapter runs and the read is whole.
- **`PROVISIONAL`.** The pin is not listed, or the adapter re-reads `otto.toml`
  through a strict loader while being imported. No adapter code is used:
  adapter-backed records, and the boards and asks only they name, are unread. The
  portfolio marks the row `PROVISIONAL`.

## On a host that refuses GraphQL

A broker `gh` serves REST reads only, one round trip each. There pulse reads pushed
branches, commit dates, comparisons and changed files from a blobless git mirror of
each repository under `~/.cache/otto/git-mirror`, fetched once per read, and spends
the API on pull request listings and boards. Where git cannot fetch a repository,
its reads go over REST as before. `OTTO_GIT_MIRROR=0` turns the mirror off.

## The four axes

Each scope reports four orthogonal axes, so throughput is never confused with
flow, cause or effort.

**Output — the deliverable's own lifecycle.** `in_progress → in_review →
accepted → live`. Only *deliverable* changes advance it: the workspace declares
which repositories and paths are product and which are control, so records, docs
and planning churn never read as output.

```toml
[[repos]]
ref = "my-org/my-app"          # role defaults to "deliverable"
control = ["docs/**"]          # these paths are control, not product

[[repos]]
ref = "my-org/board-ops"
role = "control"
```

An optional `[[surfaces]]` table binds a record status or a registered read-only
reader to the same steps:

```toml
[[surfaces]]
kind = "releases"              # a declared record kind …
steps = { active = "in-review", published = "live" }

[[surfaces]]
reader = "myorg.surface"       # … or a registered reader name
```

The report also separates two review populations: `in_review` counts the changes
that entered review *inside the window*, while `reviews` lists every review still
open at the window end, oldest first, with `review_counts` giving both sizes.

**Flow — task readiness.** Each card reads `READY`, `HELD`, `WAITING` or
`CHECK`, counted per scope. `CHECK` is what the records cannot prove: an unknown
dependency, an unread task table or an unresolved state. A scope whose only
unresolved work is `CHECK` reads `UNKNOWN`, never `DRY`.

**Cause — the wait graph.** Roots are resolved through the declared `waits-on`
relations and the cards' dependencies, never by counting. Each root carries the
`owner` who moves it, the `action` that clears it, the set of `holds` it blocks
and the tasks it `frees_now`, ranked so the one unblock that frees the most work
is named first. A cycle is reported as one root at the lowest scope that
contains it.

**Effort — a denominator only.** Wakes, dollars and control pull requests:
`wakes`, `cost_usd`, `control_accepted`, `served`, `missed`, `unscheduled` and
`dark`. Effort is attributable per lane, so a project or card borrows nothing but
silence, and an unattributable number is `null`, never `0`.

## Verdicts

Each scope reads as exactly one verdict, decided first-match-wins in this order:

| Verdict | Read |
| --- | --- |
| `UNKNOWN` | A required source is missing or incomplete; the positive evidence that was read stays listed |
| `JAMMED` | A review has waited past twice the cadence and nothing has been accepted |
| `MOVING` | Something advanced in this window (rendered `MOVING, NOTHING LANDED` when nothing reached `accepted` or `live`). In `otto.pulse/2` a lane or release needs a merge within 3h, or within the narrowest window when that is wider |
| `DRY` | Nothing is waiting on anything and nothing is actionable |
| `GATED` | Work is waiting, and every wait names an owner and an action |
| `QUIET` | Actionable work exists but is not moving, or fewer than three wakes served it |
| `DARK` | A lane with actionable work has missed two or more scheduled wakes |
| `SPINNING` | Three or more wakes served a lane without advancing accepted output |

`UNKNOWN` is never a failure of nerve: it means the read cannot support a
verdict, and `coverage.reasons` names the source, the owner and the repair action.

## Moving but bottlenecked

A verdict says how a scope stands; it never says what its movement hides. A lane
can merge all day and still queue everything behind one card, one login or one red
base, so the read carries a second and independent axis: `BOTTLENECKS`. It
changes no row's `state` — `MOVING` stays `MOVING` — and none of it is a stall, so
nothing reads `NO RECORDED ACTION` for one. Each entry has one id,
`<kind>:<subject>`, the same at every zoom, is stored once, and is listed on a row
as `bottleneck_ids` in `otto.pulse/2`, so a workspace, the lane it names and the
project under it agree about the same fact.

```text
BOTTLENECKS  3 · still moving, but work queues behind one thing
  BASE    astrid-agent release/19/main red ≥6h · 6 live PRs behind it → repair the base first
  CARD    81/PB-7b · 8 cards wait, 3 start at once · not seen started → staff or split it
  READY   lane:agent-green · 14 ready, 0 seen taken in 24h → add takers or find the gate
```

### Card counts — movement, custody and acceptance

`Cards started`, `claimed` and `ticked` answer three different questions, are read from
different evidence, and are never added together:

| Count | What it is | Read from |
| --- | --- | --- |
| `cards_started` | **Linked execution, a lower bound**: distinct cards whose *first* task branch or opened pull request falls in the window. A claim, a board `GO`, an `ADMIT START` line or a `did-ref` is custody or permission, never a start, so the count is always `≥N` (`cards_started_floor`) and is `–` only for a scope that holds no project. | repositories |
| `cards_claimed` | **Custody**: distinct cards with an explicit `claim` task event in the window, counted per card, whenever its branch or pull request started. A claim is a declaration of custody, never proof that work ran. | task event logs only |
| `cards_ticked` | **Acceptance**: distinct cards ticked in the window, from the record or its task events. | task tables, task events |

`cards_landed` is a merge. A merge implies neither a start nor an acceptance: a card that
landed and was never ticked is `to_tick`, not accepted, and the report's `Completed/accepted`
cell reads `cards_ticked` and nothing else. A pull request opened and merged inside one window
shows one start and one landing and **no** acceptance.

**Coverage is per metric, per window and per scope.** `starts_unread` and `ticks_unread`
name the projects *inside the scope read* (qualified `project:<slug>`, sorted, each once) whose
card starts or ticks are not wholly covered; both are absent when the scope is covered. The
two gaps that name projects (`card custody is unread for …`, `card ticks unread for …`) are
written from those sets, so a lane or project zoom never lists a project it does not hold.
They are diagnostics: they add no `output` gap and never turn a `MOVING` or `JAMMED` row
`UNKNOWN`.

`cards_started` is read from repositories, not from the event logs, so it is judged by the
rule above and not by the coverage list below, which applies to `cards_ticked` and `cards_claimed`.

**`progress`** is `done` of `total` cards of a row's projects, each counted once, from the
task tables (Astrid's `Progress` cells and Otto's checkbox or event-ref status alike): a card
is done only when its own status is a ticked box, so a review stop whose `HOLD` is cleared by
ticked fix rows releases its dependents without counting as done. Removed cards are in neither
number. The JSON row carries `{done, total, pct, partial}` (`pct` is one decimal, rounded half up,
`null` with no cards; `partial` says a project had no readable table); the page prints
`2/4 (50.0%) · completed 1h/3h 0/1`, the windowed part being `cards_ticked`. A portfolio row
carries `tasks_done` and `tasks_total`.

Each window is judged on its own evidence:

- every project of the scope covered → an exact count, and `0` means none;
- some covered, some not → a floor (`≥N`, the count's `…_floor` flag), also at zero;
- none covered → `–` (`null`), unless that window itself holds a hit from another source,
  which is then a floor. A hit in a wider window proves nothing about a narrower one, so
  `1h` can read `–` while `3h` reads `≥1`.

`cards_claimed` is exact where every project's event log was read, a floor (`cards_claimed_floor`)
where only some were, and `null` (omitted from the JSON, and from the page) where none was.
The page prints it as `claimed 0/1/1`, one figure per window beside `landed` and `ticked`,
never inside `Cards started`. An owner cell nobody read stays `UNKNOWN`: it is never filled
from a claim, a merge or a comment.

### Card flow — where every open card stands

`Cards now` counts a row's open cards, each in exactly one bucket, first match
wins, and a card that is completed or removed is in none:

| Bucket | A card is counted here when |
| --- | --- |
| `to_tick` | it has landed, the record is not ticked, and nothing newer is outstanding — a live deliverable pull request, a later claim, `task:` field or `did-ref: … started`, or a later task-event hold keeps it out of this bucket |
| `review` | its work is a live, non-draft deliverable pull request |
| `running` (printed `in progress`) | it is claimed (readiness `HELD`), or otherwise seen in progress |
| `parked` | a project or card hold names it |
| `check` | an unresolved dependency or an unknown task state is all the records prove |
| `waiting` | another open card is ahead of it |
| `ready` | nothing open is ahead of it |
| `idle` | its project is queued, paused or finished — counted once, and not work to take |

A check-in reports a card's start as `did-ref: <project>/<card>
started|implemented|tested <GitHub URL>`; a bare card id, an unknown project or
a post that is no check-in names none, and only `started` reopens a landed card.

`READY` means startable **by the task table**, and nothing more: a card whose plan
says in prose that it waits on another project's review still counts as ready, so
read the prose too. Prose waits are reported separately, by the wait reader — a
`STALE WAIT` names one — and are never folded into this count.

`running` carries a `≥`, and `running_floor` says why, when card starts were not
observed for every project the read covers — at zero too, so `≥0 in progress` reads as
a floor and never as a proven empty bucket; when any project's task table could
not be read the line reads `Cards now (≥ all)`, and `flow.unread_projects` names
it, so while that list is nonempty every bucket is a lower bound rather than a
zero.

### The seven kinds

| Kind | Fires when | The move it names |
| --- | --- | --- |
| `CARD` | one head holds **7 or more** open cards, spread **1.5 or more abreast** per step behind it | staff or split it |
| `SERIAL` | a chain **7 or more** steps long, thinner than 1.5 abreast | reorder or overlap |
| `READY` | **10 or more** ready cards, and ready is at least **10×** what was taken in the last 24h | add takers or find the gate |
| `REVIEW` | **5 or more** reviewable pull requests wait on one login, their only requested reviewer, and they are at least half the scope's live pull requests | review or delegate |
| `BASE` | a base is red with **5 or more** live pull requests targeting it | repair the base first |
| `GATE` | the latest check-ins of **two or more** lanes of one release name the same `gate:` key | same gate reported by N lanes |
| `DRAG` | one of two handoffs ran past its screening budget ([below](#drag--two-handoffs-measured)) | inspect the handoff |

### DRAG — two handoffs, measured

A sibling merge can keep a lane `MOVING` while one card waits, and a lone draft sits under
every queue threshold. `DRAG` measures the two **handoffs** where that waiting hides — never how
long the coding should take. There is no merge clock, no runtime target by route or size, no
moving median and no wall-to-active ratio.

| Stage | Opens at | Closes at | Screening budget |
| --- | --- | --- | --- |
| `dispatch` | the explicit, task-specific launch (`GO` with a typed `task:`), once its stated prerequisites cleared (`after`) | the first matching reservation: a `RESERVE` post or a `claim` task event | `120 min` |
| `decision` | a submitted, exact-head `READY-PROOF` (a `[ ] [PR]` evidence event, or a `READY-PROOF <card>` post); a draft qualifies only with an explicit inspection handoff, a bare draft never | the first bound `ACCEPT` or `HOLD` (`meta.verdict`) | `60 min` |

A later, explicitly authorized deadline replaces the default budget. A budget picks what to
inspect; it is not an SLA and says nothing of what failed. Approval, backlog `READY`, a `GO` read
as a start, a started worker or a branch is not a reservation, and CI, a clean merge state, a
commit time or a pull request's age says nothing of submission.

**Receipts, not prose.** The reducer reads typed `HandoffReceipt`s (`otto.pulse_events`) that
the read already holds, before cards collapse to checkpoints: task events (`claim`,
`hold`/`unhold` with a typed `reason`, `evidence` or `tick` with `meta.verdict`, a `[ ] [PR]`
submission) and the typed `task:` field or `READY-PROOF <card>` line of a `GO`, `RESERVE` or
`READY-PROOF` post. Nothing is fetched for it, and an ordinary read makes exactly the requests
it made before. Boards the read does not hold are not reconstructed; a source that does hold them
supplies the same receipts, and without one the handoff is unknown, never `0`. A lane's own `STATUS`
supplies them as typed lines, one per receipt, for the projects of its own scope:

```text
handoff: task:<project>/<card> <dispatch|decision> <open|close|end|pause|resume> <UTC> [ref=<original comment URL>] [by=<actor>] [run=..] [chain=..] [head=<sha>] [after=<UTC>] [deadline=<UTC>] [pause=<kind>] [draft] [edited]
```

These are the fields of `HandoffReceipt`, one for one: the time, `ref` and actor are the original's (the
`STATUS` stands in for a field the line leaves out), `after` is the instant a conditional order's stated
prerequisites cleared, `draft` an inspection-less draft and `edited` an unverified receipt. A malformed
line, a repeated field or a project outside the lane is skipped, and the same receipt repeated by later
hourly `STATUS` posts counts once. A mirror is a reported projection of a board nobody here read, not a
verification of it. Times are the provider's own.

A handoff is joined by workspace, task, run, receipt chain and proof head, stops at a withdrawal
or a replacement, and is never stitched across a retry. `gross_s` runs to the exit, or to the
read while open. `eligible_s` takes off the **union** of evidenced pauses, clipped to the
handoff: `dependency`, `authorization` (owner or spend), `custody` (a real overlapping writer),
`deferral`, `gpu` and `review` in service. An ACK, a sibling merge, a heartbeat or a stale wait
neither resets nor pauses a clock.

| State | Row |
| --- | --- |
| Open, `eligible_s` proven and over budget | `loud` |
| Over budget gross, eligibility not proven (an unclassified or edited pause, an exit that would not join, history before the floor, a project's logs or a board not read whole) | `provisional`, measured, `eligible_s: null`, not an alarm |
| Ended within the last `12h`, over budget | quiet (`quiet_reason: closed`), whatever the display windows; never an open intervention |
| Explained by evidenced pauses, or inside the budget, or a half pair | no row |

A `dispatch` an expected-dispatch finding already owns keeps that finding and is not counted
twice. A row is `kind: drag`, `id: drag:<task>|<stage>|<opening ref>`, scoped to the task's project,
with an optional `drag: {task, stage, opened_at, closed_at, gross_s, eligible_s, budget_s}`; `held`
and `head_age_s` say nothing of it. Open ones read first, the most over budget first. The
page adds one line to the `BOTTLENECKS` section, `DRAG 1 open / 2 recent · worst open: … · +N more open`;
a project, a task or `--full` lists every handoff. It is no verdict and no section, and it never
changes a row's state. The wire stays `otto.pulse/2`.

*Reviewable* is positively established: head checks green, mergeable, not sent
back, and a request list read whole that names one login and no team. Pending or
unread checks, unknown mergeability (as over REST) or a cut list never count
against a reviewer — and never read as the queue having cleared either.

*Taken* means the cards running, in review, or positively started or landed in the
last 24 hours, counted once each however they were seen, and an unread taker
population makes a `READY` entry provisional rather than a proven shortage. A
head several cards all wait on, where none of them starts on it alone, is a
**joint gate**: the line says `clear the shared prerequisite first`, because
staffing a card that frees nothing by landing is not a move. A head that landed
and was never ticked always names `tick it`, the cheapest unblock there is. A
review round consumed by a `HOLD` is never a head: nobody can take it again. A
claim released and taken again, or work started after a landing or a review
verdict, is aged from that new start; a release and a claim stamped the same
instant keep the task log's order.

Each zoom computes its own and inherits what is below it:

| Zoom | Computes | Names |
| --- | --- | --- |
| Card | nothing | one fact: `Holds 12 cards · 3 start when it lands` |
| Project | `CARD`, `SERIAL` | every one it computed, the quiet ones included |
| Lane | `READY`, `REVIEW`, and its projects' | its own, with one evidence line under each |
| Release | `BASE`, `GATE`, and its lanes' | three loud ones at most, and a count of the rest |
| Workspace | nothing new | its three loudest, and a count |
| Portfolio | nothing | a count per workspace, and the worst one |

An entry the read holds back is not an ask, and says why: `not being worked`,
`in hand a day or less`, `just unblocked`, `Serial: planned order`, or
`already explained by a louder wait`. A project nobody is working never alarms,
however long the chain behind its head.

A wait explains only what it names or holds up: a project's own `Waiting on:` or ask quiets the heads someone holds, but never a head anyone may start now (prerequisites met, not held, not taken), so a mixed ready and held project keeps its ready head loud.

### Planned order: a plan's `**Serial:**` field

A single-writer phase is a decision, not a stall, so declare it in the plan's own
header rather than in an intervention, which expires within 12 hours:

```text
**Serial:** PK-4b-core — one writer owns the pack resolver until it lands
```

The field names **one head** and requires a **nonempty reason**, and it retires by
itself when that head closes, so it is scoped to the head and never a blanket mute
for the project. At project zoom the entry then reads `quiet Serial: planned
order`, so the decision is visible rather than silent, and it never suppresses an
unrelated fan-out or another kind. It is a `plan.md` header field beside
`**Waiting on:**`, read from the record's own bold field.

### `gate:` keys — one shared prerequisite, read across lanes

A `GATE` is built from what roles already publish. Core takes each role's latest
check-in (a `check-in:` line in the declared grammar, from the last 24 hours, and
only for a role serving one active lane) and reads the key of each `gate:` line —
the text before the first ` | ` or ` — `, normalised as an identity. Two or more
lanes naming one key is a `GATE`:

```text
gate: native-consumer | owner=astrid-lead | receipt=<url> | expect=<url>
```

A lane counts in the first release that lists it (a lane in no release, in the
workspace), so another release naming the same key never changes an entry's id.

The key is a **correlation, never a proven cause**: Core does not interpret it, so
a shared key says two lanes report the same thing — a shared gate across N lanes —
and never proves that one fix clears them all; the fix is owed by whoever owns the
shared prerequisite. Lanes are
counted once each and dropped from the count once inactive, and a newer check-in
that names no gate clears the observation rather than adding to it. Only published
facts are visible: permits and files on a dispatcher's disk are not read.

## Red CI, churn and landings without a pull request

**Head CI is not merge eligibility.** An enriched open pull request line reports
the head commit's checks — `checks red`, `checks pending`, `checks green` — and
adds `(also red on base)` only when the complete set of its failing checks was
proved to fail on its base as well. That remark says where a failure was seen,
never whose it is: `own`-basis and unproven reds print plainly, a comparison is
drawn only when both check lists are complete, a check the base never ran leaves
the basis empty rather than assumed, and a truncated list can prove red but never
green. A GitHub Actions job is compared only by its workflow's id, never its
display name, which REST cannot give, and only a `success` conclusion on the base
proves a failure `own`. So a red
head is named as its own problem, and a green one never stands in for a review or
an approval.

**`head committed`, not `pushed`.** GitHub's `committedDate` is the commit's own
time, `pushedDate` is deprecated and `updated_at` moves with comments, so the line
names the head commit's own time as `head committed` and calls it `pushed` only
where a matched push event proves it. An old commit pushed today therefore reads
its true commit age.

**`opened`, not `waiting`.** A review age counts from the pull request being
opened, so the line says `opened` and means only that nothing moved there. A
commit's own time is not a push and proves no activity after opening; only a
**matched push event** does, and then the clock counts from the later of the two
and the line says `untouched`. The time a reviewer has actually been asked needs a
timeline read per pull request, which no read here makes.

**Churn** is a count, not a state: red, not `also red on base`, open over a day,
and its head pushed within that day. The standard read carries no matched push
event, so no churn count is emitted; a read that never proved a push never
advertises one. Reds whose basis could not be proved are counted apart from it.

**Base CI.** One line per base read — the trunk of each deliverable repository,
the bases the policy's `[default]` names, and any base with five or more live pull
requests — reading `N red`, `all green (N)`, `unread (N)` or `mixed: …`, so a base
is never silent and never a false green. A red base names its branches, the
repository that reads it, and `seen ≥` how long ago the failure was first
observed, from the earliest failing check seen on the current head: it is when the
failure was seen, never a claim the branch stood red the whole time, and a floor
besides, because an earlier head may have been red too. Silence means the document
carried no base read.

**Direct landings.** Product that reached an integration branch without a pull
request counts in `merged_product` and prints beside it as `· N direct`. It is
credited to a card only when the activity log shows the task branch held that hash
before the push, so a branch freshly cut from the integration tip is not mistaken
for one that landed, and one push is one landing however many commits it carries.
**The number is not comparable with earlier reads**: a release that fast-forwards
its cards directly steps up on the day the read starts counting them, so compare
like with like.

**On a broker or a mirror.** A broker `gh` serves REST only and has no repository
activity log, so direct landings are unread there and a mirror tip is never
counted as one: the read says what it can prove and no more. Base CI is a bounded
side read — a dozen requests at most, two at a time, `/check-runs` first and
`/status` only when no run failed — and it never holds up the document: when the
board reads finish, queued calls are cancelled, at most the two in flight are
waited for, and the rest read `unread`. Reading either surface needs the worker
App's **Checks: read** and **Commit statuses: read**; where they are not granted a
base reads `unread` rather than green, and the App is never widened without the
owner's decision.

## Coverage, honesty and alerts

Coverage is tracked per axis, and a scope with incomplete coverage says so
rather than rounding up. `coverage.complete` is false when any reason is
outstanding; `coverage.output`, `attribution`, `flow`, `cause`, `effort`,
`effort_counts` and `effort_cost` report each axis separately, and
`coverage.errors` repeats the unread output sources. `coverage.reasons` lists one
`{axis, code, detail, owner, action}` row per reason.

Four alerts fire off the same read:

- **Bureaucracy** — six or more control pull requests at more than three times
  the accepted deliverable count.
- **Tool fault** — three consecutive identical failures on one lane, collapsed to
  one root cause.
- **Wasted wakes** — at least a quarter of the window's wakes landed on a `GATED`
  or `DRY` scope.
- **Changed** — only for `--at`: the verdict and root-set difference from the
  window before the instant, marked `partial` when either read was incomplete. A
  plain read has no prior instant to diff against and never invents one.

## Attribution

Output is attributed by reading the change's own branches and its declared base,
**never its title**. Each change records the strongest evidence that placed it in
its `attribution_basis`, and the bases are tried **strongest-first**, first match
wins:

| `attribution_basis` | The change is placed by |
| --- | --- |
| `proof` | a proof or receipt that names the scope outright |
| `declared-base` | the base branch `.otto/branch-policy.toml` declares for a project |
| `scope-branch` | its head branch naming the scope: `<slug>`, `lane/<slug>`, `project/<slug>`, `task/<slug>`, `records/<slug>` or `review/<slug>` |
| `release-plan-branch` | a `release/<N>/plan-<NN>` branch, which names its release and plan |
| `card-id` | a card id in the branch, unique across the workspace (a split like `p3-3a` counts for its parent card's project) |
| `alias` | a branch glob in the `[aliases]` table, mapped to a project slug |
| `single-project-files` | changed files touching exactly one project folder — control paths only |
| `unplaced` | nothing above claims it; it is disclosed, never guessed into a scope |

A branch that names a scope *exactly* outranks one merely nested under it: a
`task/<project-slug>/<card>` branch is that card's work, not only its project's,
so the card zoom has something real to read. A change several scopes claim is
attributed to none of them and reports its candidates; a change that names no
scope stays `unplaced` and is disclosed as such instead of being guessed into the
scope you asked about. A change that is still a draft carries `draft: true`, so a
reader can tell work in flight from work landed.

A project may also declare the base branch its pull requests target, in
`.otto/branch-policy.toml`, read only from the trusted ref (`origin/main`) and
never from a pull-request head:

```toml
schema = 1
trunk = "main"

[default]
kind = "direct-to-main"          # every project lands on main

[projects.my-app]
kind = "project-branch"          # base: project/my-app

[projects.release-9]
kind = "release-train"
pattern = "release/9/plan-*"     # base: any matching branch
```

The `[aliases]` table maps a branch glob to a project slug, so a branch that
names no scope in its own name still places by its pattern:

```toml
[aliases]
"pb-*" = "platform-baseline"     # a `pb-*` branch is platform-baseline work
```

A declared base claims a pull request by its base or head, and a merge into a
declared integration base reads `accepted` rather than an undeclared-base error.
The declaration is checked on its own, without the command surface, against the
trusted ref:

```sh
python3 -m otto.policies check-pr --repo . --project my-app --base project/my-app
```

## `otto task-events`

Execution state — a claim, a tick, a hold, evidence, a review verdict — is
appended to one Git ref per plan, `refs/otto/tasks/<plan>`, under
compare-and-swap. It is never a pull request and never a committed cell in
`tasks.md`, so routine progress opens no review and cancels no `main` CI.

```sh
otto task-events emit --plan my-project --task AG-1 --kind claim --actor manager/01
otto task-events emit --plan my-project --task AG-1 --kind tick --actor manager/01 \
    --commit <sha> --meta '{"status": "[x] [MERGED](https://…)"}'
otto task-events sync --plan my-project --remote origin
otto task-events show --plan my-project --json
```

- `emit` appends one typed event: `claim`, `tick`, `untick`, `hold`, `unhold`,
  `route_override`, `board_ref` or `evidence`. `--task`, `--kind` and `--actor`
  are required; `--commit`, `--route`, `--reason`, `--board` and `--meta` carry
  the kind's payload. `--remote origin` pushes through a force-with-lease;
  without it only the local ref is written.
- `sync` brings the remote ref into the local one and pushes nothing: events held
  only by one checkout block its shared writes until they are published, and a
  card the remote has moved since is kept under `refs/otto/superseded/` rather
  than overwritten.
- `show` prints the projected per-task state the readers see — `done`, `held`,
  `claimer`, `route`, `board_ref`, `commit` and the last event time — as lines or
  as JSON with the raw events beside it.

`otto pulse` folds exactly these events, so `show` is the same state a pulse or a
review reads. Every card command checks the repository, the remote and its push
access before its first effect, so a command that cannot record posts nothing.

## Try it from this checkout

```sh
python3 -B -m otto --root dev pulse --window 1h,3h,24h
python3 -B -m otto --root dev pulse project:lead-work-supply --for project-manager --json
python3 -B -m otto --root dev pulse --for chairman --full
```

`python3 -m otto.cli …` runs the same command; both doors share one exit helper.

Read [Check in](../guidance/workstreams/check-in.md) for how a role folds a pulse
into its cadence, and the [contract](contract.md) for the workspace declaration
`otto pulse` reads. The prompt for a new workspace is
[Start a workspace](../README.md#start-a-workspace).

**Limits of the read.** `otto pulse` proves what the declared repositories and
records expose over a bounded window. It is not a portfolio-wide census, it
publishes nothing, and a source it cannot reach makes the scope `UNKNOWN` rather
than a claim it cannot support. Retirement of the older heartbeat readers is a
separate, owner-ruled decision.
