# An organisation from Otto alone

**Status:** proposal, for sense check. Written 5 December 2026. Not yet a project; nothing here changes the running workspace-delivery release.

**Question from the owner:** what would it take for someone to start an organisation that works exactly like astrid-dev, from releases down to running agent sessions, using only Otto plus their own product-specific custom code, without copying a file from astrid-dev? Where does each astrid-dev behaviour fit in Otto, what is the abstraction underneath it, and how would astrid-dev itself then use it?

**Short answer:** the running and queued projects already aim at this. Release-lane delivery's goal says "without an Astrid checkout or a copied policy tree", and astrid-dev adoption's says "no longer carries its own copies of anything generic". But they deliver the *mechanism* and the *prose*, not the *working defaults*. Two layers are missing:
- **organisation templates** a person can choose at `otto new` (Otto itself ships empty): a software development template holding the lifecycle, release commands, evidence gates and forms that astrid-dev hand-built, and a marketing template from Astrid Marketing;
- an owned home for **running agents** (mailbox delivery, host adapters, health, readiness).

Add those two projects and a clean-room proof. Custom code needs no new framework: Otto supports only the kinds of custom code two workspaces already use (section 4), and everything else is the workspace's own code on Otto's public API. With them, astrid-dev becomes Otto plus its content plus a short, named product binding.

**After review:** Codex Astra's [sense check](evidence/sense-check.md) returned HOLD with eight findings, all adopted; see [dispositions](dispositions.md). The projects carry the changes; where this design and a project differ, the project is current.

**Evidence:**
- Three research passes on 5 December 2026:
  - astrid-dev `fc5ff479`;
  - Otto `main` `f1edfb9`;
  - the unreleased project branches, including `project/release-lane-delivery` at `b9ca15f`.
- The [AD-1 inventory](https://github.com/banodoco/otto/tree/a8af9d2edd399693c37a663db7c0c36203630157/dev/projects/astrid-dev-adoption/evidence).
- The [declared workspace shapes](../../projects/declared-workspace-shapes/plan.md) project.

An independent map by Codex Astra is being written at [evidence/independent-map.md](evidence/independent-map.md) before this document was shown to it.

## 1. The test

**Clean-room test.** A person with no access to astrid-dev does the following:
1. Runs `otto new` and chooses the software development template.
2. Follows Otto's shipped stand-up instructions.
3. Adds only their own product binding.

They then run one full cycle:
1. vision → gap → project → tasks;
2. claim → work → pull request → validation → review → merge → close;
3. release scope → lanes → freeze → qualification → owner approval → Final record → carry-over to the next release;
4. throughout: sessions are launched, addressed by board messages, woken, supervised, health-checked and handed over.

No file, script or instruction comes from astrid-dev.

**Converse test.** astrid-dev passes its own checks and runs its own cycle with its repository reduced to:
- Otto (pinned);
- content: vision, gaps, plans, releases, boards;
- the product binding in section 5.

Every remaining local file is listed with a reason.

## 2. The principle: mechanism, templates, binding

Every astrid-dev behaviour belongs to exactly one of three layers.

| Layer | What it is | Where it lives | Example |
|---|---|---|---|
| **Mechanism** | Generic machinery with no opinion about how an organisation works | Otto core | records, declared shapes (DS), the transition engine (DT), checks, views, boards, change impact |
| **Templates** | A whole working operating model expressed *through* the mechanism, chosen at `otto new` (Otto itself ships empty), overridable by declaration | Otto's template catalogue: software development, marketing | "claim a task", "close with evidence", "freeze a release", "a Final record is immutable" |
| **Binding** | The organisation's own values and genuinely local logic, plugged in at named extension points | The workspace | Astrid's repository list, its App/Agent/Runtime tuple, its GPU qualification |

**Today's problem in one line:** astrid-dev's defaults live in astrid-dev (`scripts/otto_dev.py`, `scripts/release_*.py`, `scripts/checks.py`). Otto's own copies live in Otto's *dev workspace* (`dev/delivery.py` on the release-lane-delivery branch, hard-coded to `banodoco/otto` at lines 27–32 and `release:workspace-delivery` at line 385), not in the package. A new organisation gets the prose and must write the Python.

**Rule for templates:** a template's content enters Otto only when two workspaces use it. Otto's own `dev/` workspace is a software organisation, so **Otto dev and astrid-dev are the two witnesses** for the software defaults, and Astrid Marketing is the second witness for shape. This also keeps the defaults from becoming astrid-dev's habits renamed.

## 3. Where everything fits

For each area, the table gives:
- **Abstraction:** what it is, stated product-neutrally;
- **Otto home:** where Otto holds it:
  - "has" = on Otto `main`;
  - "branch" = landed on an unreleased project branch of the running release;
  - a project and task id = planned;
  - **new** = proposed here;
- **astrid-dev's part:** what astrid-dev supplies on top.

### 3.1 Records and hierarchy

| Abstraction | Otto home | astrid-dev's part |
|---|---|---|
| Kinds, header fields, IDs, keyed tables, row and issue references, dates, lists, calendar | DS-2 to DS-7 | Declarations (DS-10, DS-11) |
| Goal hierarchy: direction pages → aspirations → gaps → projects, with primary and supporting roles | has (vision, gaps, project kinds); F-4 vision pages (branch) | Declarations; the enabler exemption as a named local rule |
| **Sub-records addressed by a heading** (an aspiration is a section of a pillar page) | **new: add to DS-3** (a located section, like a located table) | Declaration |
| Process ledger entries (dated decisions) | DS-2, DS-4 | Declaration |

### 3.2 Project and task lifecycle

**Abstraction:**
- A project moves through these stages:
  - scaffold with the next ID;
  - readiness;
  - claim with an owner;
  - task reservation with a holder;
  - evidence-bound close;
  - review rounds with a budget and findings as rows;
  - complete;
  - move.
- Readiness means no pending markers, accepted scope, real completion text, a review budget, a test inventory and an accountable session.
- An evidence-bound close needs:
  - the worker's ready-proof;
  - a merge that is an ancestor of the target branch;
  - a proof run;
  - review acceptance on the same tree;
  - a cleanup attestation.

astrid-dev implements all of this in Plan 117's transitions (`scripts/otto_dev.py`, about 3,500 lines). Otto's guidance already prescribes the same steps (ready-proof, merged, review rounds), but no Otto code implements them.

| Abstraction | Otto home | astrid-dev's part |
|---|---|---|
| Transition engine, declared bodies, role guard, built-in effects | has (engine); DT-1 to DT-7 (declarations) | — |
| **Default lifecycle commands:** `project new / ready / claim / complete / move`, `task claim / close`, `review start / verdict` | **new: software development template** (built on DT). DT explicitly declined to ship these as defaults (DT `inputs.md:33`). This proposal reverses that *for defaults only*, with the two-witness rule | Its Plan 38 and Release 17 continuations, product dependency clause, rule links: named local rules |
| **Evidence readers:** CI run result, merge ancestry, tree match, ready-proof parsing | **new: software development template**, as built-in guards behind a GitHub adapter. DT leaves them local (DT `plan.md:28`) | — |
| Readiness definition | **new: software development template** (DS leaves readiness out: DS `plan.md:35`) | Extra conditions as named rules |

### 3.3 Decision-evidence gates

**Abstraction:** a pull request that changes a sensitive record must carry a reasoned assessment. Examples:
- a plan marked done;
- a gap added, retired or redefined;
- planning evidence missing;
- a review budget exceeded.

Otto's `lifecycle.py` already names the "completion assessment" need, but nothing enforces it.

| Abstraction | Otto home | astrid-dev's part |
|---|---|---|
| A change-gated rule: when record X changes in way Y, the pull request must show evidence Z | **new: software development template** (one built-in check type, declared per rule) | Declarations for its gates (`check_completion.py`, `check_gap_boundaries.py`, `check_project_planning.py` retire) |
| Review-round budget (`rounds used: n of m`) | **new: software development template**; the run contract already prescribes it | — |

### 3.4 Views, reports and commands

| Abstraction | Otto home | astrid-dev's part |
|---|---|---|
| Catalog, status snapshot, backlinks, calendar | DS-5 | Projection declarations |
| Status-definition and check-catalog views; copy blocks from one source | **new: small, in DS-5** | — |
| Workspace commands and reports (`otto/cli.py` is a fixed parser) | **Not added.** Only astrid-dev wraps Otto in its own command line, and its generic reports (project query, release status, readiness) move into the software development template. What remains is a plain script on the public API | Its own scripts |
| Public, non-private API | DS-6 | Stops importing private helpers |

### 3.5 Releases

**Abstraction:** a release is a numbered record with Draft and Final (immutable) states. It holds:
- **scope:** member projects, directly or through lanes; a cut line; freeze and cut dates; and dated rulings that a lower brief may narrow but not widen;
- **branch allocation:** one integration branch per repository, and a branch per member;
- **carry-over:** rows or projects moved between releases, with a generated moved-in and moved-out view;
- **an issue ledger:** refreshable until frozen, then a snapshot;
- **a status snapshot;**
- **freeze:** the candidate is the exact heads, frozen in dependency order;
- **qualification:** a bar, a coverage map receiving each project's open claims, a served baseline, and a known-issue ledger that only the owner accepts;
- **owner approval** on the exact Final head;
- **a publication record** of what shipped;
- **numbering**, including inserted fix releases.

| Abstraction | Otto home | astrid-dev's part |
|---|---|---|
| Release, lane and project records and templates; procedures for preparation, lanes, integration, qualification, closure, carry-forward | RD-2, RD-3, RD-5 (branch) | Templates filled |
| **Direct release → project membership** (Astrid has lane-less members; Otto only links through lanes) | **new: RD** (a relation in the delivery template) | Declaration |
| **Delivery and qualification guards in the package**, parameterised by workspace settings instead of Otto constants | **new: RD**, move `dev/delivery.py` guards into `otto/` (the guidance concedes the gap: `release-lane-delivery.md:55`) | Settings |
| Draft → Final lifecycle; freeze of generated sections; a publication-payload slot validated by a named local function | **new: software development template** (DS-4 gives immutability and state-gated emission) | **Product:** the App/Agent/Runtime/schema tuple validator and manifest renderer |
| Commands: carry or move, ledger refresh and freeze, branch allocation and remote verification, approval on exact head, fix-release renumbering | **new: software development template** (DT engine; DS tables) | Repository list and labels as settings |
| Qualification depth: tiered bar, served-baseline comparison, known ledger, freeze rehearsal, CI hold, single publisher | RD-5 guidance (abstract); **new:** promote the generic parts of astrid-dev's `release.md` and `release-qualification.md` into it | **Product:** install, update and rollback harness; GPU gate; pin graph |

### 3.6 Issues and contribution

| Abstraction | Otto home | astrid-dev's part |
|---|---|---|
| Issue as a referenced record; ideas, critiques and observations linked to work; release ledgers | DS (issue kind, state-gated emission) | Issue types (`observation`, `usertest`, `meta`) |
| Intake, review routing, merge and land, queue sweep | CA-2 to CA-5 (branch) | Review owners, branch policy |
| Auto-merge of record-only changes by a verified author | CA-4 is read-only by a **hard boundary** (RS1-F1, `contribution_auto_merge.py` docstring) | **Decided (O1):** Otto ships auto-merge as a configured effect after proof; local workflow retires |
| Self-claim | CA-3 optional | Opt in or not |
| PR and issue forms and the workflows that call Otto | **new: software development template** (in the software template; the starter ships none) | Product fields |

### 3.7 Validation and proof

| Abstraction | Otto home | astrid-dev's part |
|---|---|---|
| Change-aware selection, full-suite fallback, one aggregate gate | CI-3 (has, shadow), CI-4 to CI-6 (running) | Check groups |
| Baseline-relative test truth: per-test-ID diff, known-failure ceiling, clustering | `green.md` (branch); **new:** the diff sorter as a runner-adapter tool in CI's scope | Runner adapters (pytest, vitest) |
| Agent behaviour tests | has (`otto/agent_tests.py`) | Cases; its duplicate runner retires |
| Golden diagnostics; sweep proof (fail at base, pass at head) | **new: software development template**, optional tools | Runner config |

### 3.8 Running agents

**Abstraction:** a session is launched only from a merged brief plus the owner's go, with a role, repositories, model route and permissions. It is then:
- addressed through an append-only typed board with a cursor and a wake filter;
- woken by a host signal;
- kept alive by a restartable runner with heartbeat and a final status line;
- watched for liveness: quiet, unanswered, overloaded;
- handed over with pushed heads and a continue reference.

Model use is recorded. Readiness is checked before dispatch.

| Abstraction | Otto home | astrid-dev's part |
|---|---|---|
| Launch, authority, check-in, hand-over, run bindings, settings | F-3, F-6 (branch) | Settings values |
| Message vocabulary | has (`otto/boards.py`) | Extra types |
| **Mailbox delivery and wake** (`otto board read/watch`, cursor, wake filter) | **new: agent hosts and boards.** Absorb astrid-dev Plan 119 (queued, unassigned): it is Otto mechanism owned by a consumer | — |
| **Host adapter contract:** runner states, heartbeat, `RUN-STATUS` line, restart cap, environment allow-list | **new: agent hosts and boards.** Codex-in-Claude-cloud ships as an optional adapter, not core | Which adapter it uses |
| Board roster and health signals (quiet, unanswered, merged without acceptance, moved dependency) | **new: agent hosts and boards**; thresholds as settings | Threshold values |
| Model-usage recorder | **new: agent hosts and boards** (the rule is already in `run-contract.md`) | — |
| Run prepare and check-start (read-only readiness against pinned `main`) | **new: agent hosts and boards** (AD-1 names F-3 or RD-4, but no command exists on any branch) | Repository aliases |
| Vendor specifics in core guidance (cloud scheduling, keep-awake) | Foundation branches started moving them to `references/environments/`; **new:** finish, with each host's reference beside its adapter | — |

### 3.9 Guidance

- **Already covered:** all four roles, and on branches: start-session, check-in, hand-over, green, merge and land, queue sweep, release and qualification, vision and gaps.
- **No Otto home on any branch:**
  - sense check (proposal critique, as opposed to candidate review);
  - flags and blockers;
  - follow-up;
  - backlog triage into a sweep;
  - incident and bugfix;
  - measurement;
  - retrospective.
- **New:** these go into the software development template.
- **Check:** AD-1 marks astrid-dev's sense-check, flags and iterate "delete" on the assumption that Foundation covers them. That has to be checked before deletion.

### 3.10 Environment and hardware

| Abstraction | Otto home | astrid-dev's part |
|---|---|---|
| Worker environment conventions: setup script, pinned dependencies, exit 3 means an environment fault, literal allow-listed commands, smoke per repository | **new: software development template** (guidance and a template setup script) | Its setup scripts |
| Paid-hardware discipline: owner go, budget cap, balance before and after, release every resource, dated matrix | **new: software development template** (guidance only; no provider code) | **Product:** GPU qualification through `runpod-lifecycle`, slots, app IDs, media fingerprints, render proof |

### 3.11 Standing up

| Abstraction | Otto home | astrid-dev's part |
|---|---|---|
| `otto new` creates an empty workspace; `otto new --template software` or `--template marketing` adds a whole operating model, declared, plus forms, workflows, setup script and settings | **new: software development template** | — |
| Guided stand-up from real work examples | GO, teaching the template and the binding points | — |

## 4. Custom code: what Otto supports, and what it leaves alone

People can always run whatever code they like. Otto gives first-class support only to a kind of custom code that two workspaces already use. Everything else is the workspace's own code, calling Otto's public API, with nothing new in Otto.

Witnesses checked on 5 December 2026: astrid-dev `01f781b`, Astrid Marketing `d81275f`, Otto `dev/` (main and the release-lane-delivery branch).

| Kind of custom code | astrid-dev | Astrid Marketing | Otto dev | Otto support |
|---|---|---|---|---|
| **Values:** repositories, labels, issue and board types, thresholds, cadences | repository map, `[issues.types]`, `[boards.types]` | channels, issue types (DS-9) | `[boards.types]`, planning origin | **Config settings.** Exists for types; settings table on the Foundation branch; extend for repositories and thresholds |
| **A local rule on records or rows** | enabler grammar, product-tuple validator | exact-version approval, Posts rules | release and readiness guards (`dev/delivery.py`), `check_release_version.py` | **A named local function referenced from a declaration** (DS-6). Registered checks remain the escape hatch |
| **A local guard or effect on a state change** | Plan 117 rules, release carry | sends at launch (DT) | delivery transitions (`[transitions]` on the release-lane-delivery branch) | **Named local guards and effects in declared transitions** (DT) |
| **Local guidance:** roles and workstreams of their own, or a specialised inherited one | planet-lab roles, GPU validation, speed and sweep variants | producer, studio lead, artist, creative sense check, develop voice | start, stand-up, triage | **Workspace agent documents, discovered and packaged as skills.** Exists. To check: whether specialising an inherited workstream needs a declared link |
| **Where sessions run** | Codex in Claude cloud | Claude sessions | Codex in Claude cloud | **A host adapter contract** (agent hosts and boards) |
| **The real product work:** builds, renders, GPU qualification, setup scripts | `scripts/qualification/`, `env/` | render and reproduce scripts inside projects | `otto-setup.sh` | **Nothing.** It is just run. Otto's only part is letting a record cite a run as evidence (software development template) |
| **A generated page beyond the declared projections** | status prompts, vision README wording | none once DS-5 lands | `delivery-qualification` (release-lane delivery branch) | **Registered views** (exist). Nothing new |
| **Exporting records for another system** | public vision feed, release manifest | — | — | **Not supported; one witness.** A script on the public API |
| **Own commands and reports** | `astrid_dev.py` wrapper | — | — | **Not supported; one witness** once the template carries the generic reports. A script |
| **One-off history** | hard-coded Plan 38 and Release 17 continuations | — | — | **Not supported.** Grandfather the records and delete the code |

So a binding needs exactly these hooks:
- settings;
- named local functions in declarations (shapes and transitions);
- registered checks, views and record loaders (existing escape hatches);
- workspace guidance;
- a host adapter;
- Otto's public API for anything else.

A binding never re-implements what a template already does; it overrides it by declaration. **Rule for growth:** when a second workspace needs something that has only one witness so far, that is the signal to add a hook. Not before.

## 5. What stays Astrid's (the product binding)

Each item is a value, a named function or an adapter choice, using only section 4's extension points:
- **Release:** the publication payload (App, Agent and Runtime SHAs, schema digest, VibeComfy, lifecycle, tools), its validator and the manifest renderer.
- **Public feed:** the public vision export to the app (schema v1 and the app's parser check).
- **Product qualification:** the install, update and rollback harness; GPU slots and platform matrix; app test IDs; media fingerprints; render and timeline proof.
- **Repositories:** the product repository map and dependency direction (Runtime, Agent, App, Pinokio); the release pin graph.
- **Product setup:** the product setup scripts in `env/`; the user-test issue form.
- **Lab roles:** the planet-lab and AI Studio role specialisations.
- **Its own enabler grammar** for projects.

**Content, not code, stays as is:** plans, releases, vision, boards and agent-test run sheets.

## 6. The projects, and how they fit together

**The end state they all reach** (owner context, 5 December 2026):
- about ten workspaces, each one standing up from a chosen template and its own product binding:
  - several development workspaces in the astrid-dev way of working, Otto included;
  - marketing;
  - community management;
- other people running their own workspaces from public documentation (Otto is already public);
- one shared skeleton of items, states, dates and holders, so the owner sees every day across all workspaces however differently each does its detail;
- the owner never thinks about the mechanism underneath.

**The rule they share:** inherit at a pinned version, override by declaration, never copy. Foundation already applies it to guidance; the templates apply it to whole ways of working. Ten copies of astrid-dev would drift the way its overlay drifted from Otto ([#27](https://github.com/banodoco/otto/issues/27)).

| Order | Project | What it gives the end state | Builds on |
|---|---|---|---|
| 0 | Workspace-delivery release (running) | Inherited foundation, release and lane templates, contribution intake, change-aware validation, astrid-dev on released Otto | — |
| 1 | [Declared workspace shapes](../../projects/declared-workspace-shapes/plan.md) | Kinds, fields, links, keyed tables, row and issue references, states per kind, dates, lists and calendar; named local functions; the public API | M2 |
| 1 | [Agent hosts and boards](../../projects/agent-hosts-and-boards/plan.md) | Messages reach and wake sessions; host adapters; health, usage, readiness | M2 |
| 2 | [Declared transitions](../../projects/declared-transitions/plan.md) | The engine for declared commands with named local guards and effects | Declared workspace shapes |
| 2 | [Organisation templates](../../projects/organisation-templates/plan.md) | Empty base; templates for every kind; organisation templates chosen at `otto new`; inheritance and upgrade; outside templates; generated guidance links; the marketing template | Declared workspace shapes |
| 3 | [Software development template](../../projects/software-development-template/plan.md) | Lifecycle, evidence, gates, releases, auto-merge, guidance; Otto dev, astrid-dev and the next development workspace on it | Organisation templates, declared transitions |
| 3 | [Workspace management](../../projects/workspace-management/plan.md) | One shared skeleton in every workspace (items, state categories, date roles, holders, activity from history); a management workspace with a day page, calendar and what waits on the owner across all workspaces; references between workspaces; upgrading together; newcomer documentation | Organisation templates, agent hosts and boards |
| 4 | [Guided organisation design](../../projects/guided-organisation-design/plan.md) | Standing up a new workspace (community management, say) by choosing and binding a template | Organisation templates |

**Running it.** The [organisations release](../../releases/organisations.md) runs these projects in two lanes, mechanism and templates, under one Lead; its briefs supersede the sequencing below where they differ.

**Starting without waiting.** The order is about what each project builds on, not about waiting for the running release to finish. The release governs two things:
- Otto package releases: the next one follows M2;
- the paths its lane has reserved.

Everything else can start now:
- **Read-only first cards:** DS-1, HB-1, TM-1, SW-1 and WM-1 read sources and write contracts. They can run now in cloud sessions, away from the shared browser the lane uses.
- **Building on branches:** declared workspace shapes and agent hosts and boards can build on branches once their first card is reviewed, provided they avoid the lane's reserved paths.
- **Releasing:** their releases queue behind M2.
- **astrid-dev adoption steps** (DS-10, SW-9, HB-9) wait for astrid-dev adoption's AD-4, because they change the same files.

**Coherence:**
- **One owner per concern:**
  - shape: declared workspace shapes;
  - commands: declared transitions;
  - the template mechanism: organisation templates;
  - development content: the software development template;
  - running sessions: agent hosts and boards;
  - managing many workspaces: workspace management.
- **Template content reaches users only through templates.**
- **Rehearsals prove each layer from outside:**
  - a fresh marketing workspace and an upgrade (organisation templates);
  - a fresh development workspace through a release to Final (software development template);
  - the owner's real day across three workspaces, and a newcomer from public documentation (workspace management).

**Changes to existing projects:**
- **Release-lane delivery:** hands on direct release → project membership and packaged guards if it cannot take them within M2.
- **astrid-dev adoption:** no change to its running scope. The flipped default ("Otto owns it unless it is Astrid product") applies to the later adoption steps: DS-10, SW-9 and HB-9.
- **Declared transitions:** stays the engine. Its DT-8 ("the remaining astrid-dev commands") overlaps the template's lifecycle commands: if the software template's D1 is settled as recommended, DT-8 keeps only astrid-dev's local command families. Recorded in its plan.
- **Inherited workspace foundation:** its running scope is unchanged. Its "on by default" for roles and workstreams gives way to the empty base in later releases; its vision structure stays in the base. Organisation templates' TM-1 settles both with Foundation's owner, together with the "goal"/"aspiration" wording.
- **Contribution automation:** its running scope is unchanged. The software template's SW-6 carries the auto-merge effect beyond contribution automation's read-only planning, including self-claim and generated refresh.
- **Guided organisation design:** narrowed to discovering the organisation and choosing and binding a template. Recorded in its plan.
- **astrid-dev Plan 119:** superseded on the Otto side by agent hosts and boards, which takes its guarantees as HB-1's starting list.
- **Third template:** a community management template is added when that workspace exists and a second one needs it.

## 7. Owner decisions

Recorded 5 December 2026:

- **O1 — Auto-merge: Otto ships it.**
  - Auto-merge of record-only changes by a verified author becomes an Otto effect.
  - A workspace turns it on in its config, and it runs only after a proof on a disposable venue.
  - This lifts contribution automation's read-only hard boundary (RS1-F1) for the follow-up. It does not reopen the running release: the effect lands after M2, in the [software development template](../../projects/software-development-template/plan.md) (SW-6), behind contribution automation's trusted inspection.
- **O2 — Session hosts.**
  - A host adapter answers one question: *where does an agent session run, and how is it started, woken, kept alive and stopped?* Examples: Codex in a Claude cloud container, a Claude Code cloud session, a local terminal.
  - It has nothing to do with GPUs. `runpod-lifecycle` is Astrid's product code: astrid-dev uses it only to qualify the Astrid product on rented GPUs, and it stays in the product binding.
  - **Decided:** the Codex-in-Claude-cloud adapter ships inside the Otto repository as an optional module, because Otto's own development uses the same host (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues").
- **O3 — Otto ships empty; templates are chosen.**
  - `otto new` creates an empty workspace with no operating model.
  - Otto also ships a small catalogue of organisation templates that a person picks from:
    - **software development**, the astrid-dev way of working;
    - **marketing**, the Astrid Marketing way of working.
  - A template is the whole operating model as declarations, guidance, forms and settings, built only from Otto mechanism. A workspace can override any part by declaration, or start empty and take nothing.
  - So "defaults" in this document means a template's content, never something every workspace gets.
- **O4 — decided** (leave declared transitions' ruling; the lifecycle commands ship in the software template; owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues"): whether declared transitions' ruling against shipping astrid-dev's commands as defaults (DT `inputs.md:33`) is reopened. With O3, recommend leaving DT unchanged as the engine and putting the lifecycle commands in the software development template.

## 8. Why this reaches the end state

1. Every astrid-dev behaviour is in section 3 with an Otto home, or in section 5 as product binding. Section 5 uses only section 4's extension points.
2. Template content is proved in two workspaces (Otto dev and astrid-dev for software; Astrid Marketing plus the clean-room rehearsal for marketing), so it is not astrid-dev's habits under a new name.
5. Otto itself stays empty: everything opinionated is in a template someone chose.
3. The clean-room rehearsal makes "without astrid-dev" a test that fails visibly, not a claim.
4. astrid-dev's converse test is its adoption receipt: everything left is section 5, each item with its reason.
