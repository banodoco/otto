# Organising your workspace

Start with something a person actually asks for. “Just file this voice note” needs a place to put the evidence and a clear point to stop. “Should we turn this into a project?” needs a different decision. Give each a home so someone who knows the question can find the answer.

*Draft for the [workspace guide project](plan.md). The examples use the proposed [typed format](documents.md#reading-existing-and-new-documents). Keep using your current format until your workspace adopts it.*

## Choose the main sections

A **section** answers one recurring question about the workspace. Its **anchor** is the page or view you open to explore it. Put the most useful sections on Start. They can come from different parts of the repository.

| Section | What brings a reader here? | What opens? |
| --- | --- | --- |
| Vision | What are we trying to achieve? | The existing vision page or generated index of goals. |
| Philosophy | How do we think about decisions like this? | An introduction to ideas, principles and examples. |
| Digest | Where should I file what just came in? | A parent workstream with filing procedures. |
| Action | How do I carry out accepted work? | A parent workstream with delivery procedures. |
| Roles | Who is responsible? | An orientation page linking to the actual roles. |

A section can lead to more sections. Vision can lead to a goal, Philosophy to an essay, and Digest to File and then Evidence. Each level can explain its immediate choices. Only a workstream can pass procedural rules down a branch. Putting Vision above an activity in navigation does not turn it into executable instructions.

Choose the structure that matches the work. Software uses five activities. A studio might have a single Make section. A collection of essays can have sections and no workstreams at all. For each featured section write one sentence that answers “When would I go here?”

### Define the sections once

For the proposed format, put the ordered top-level choices in the workspace's `otto.toml`. A template can fill this in when you create the workspace. It is also where you change the order later.

```toml
[guidance]
sections = [
  { path = "vision.md", description = "See which user outcomes the team is trying to achieve." },
  { guide = "philosophy" },
  { guide = "digest" },
  { guide = "action" },
]
```

Here Vision is an existing direction page. The other three have their own title and description. Otto resolves each choice into a title, link and sentence. Start displays those same values. To change the Digest wording, edit the description in `digest.md`. To change the Vision wording in this example, edit the line above. Keep the one sentence in one place. Nested pages still follow their folders and existing views.

## Give someone a way in

Write a short `start.md` at the top of your guide. Say what this workspace does, where its direction lives and which few choices matter first. Give a returning agent a shortcut to its assignment. Link to the roles and shared rules. Keep the actual procedures on their own pages. Try the page with someone who has never seen the workspace.

### What earns a place on Start

Write the introduction and the return route yourself. Link to the authoritative direction and constraints where they matter. Keep live assignments and schedules in their own systems. To show the section list automatically, leave the [Start block](documents.md#generated-start-block) in place. Remove the entire block to curate the page by hand.

1. **Would someone come here with this request?** Give each distinct first decision one route. Include direction or philosophy when readers consult it to make that decision. Include a way to choose a role or find shared resources when people actually need it. A flat workspace might offer two standalone actions.
2. **Would someone first have to choose another activity?** Put that link on the activity page instead. Digest can lead to File, and File to Evidence. Start need not list all three.
3. **Can the reader choose between neighbours?** Give every featured section a title and one sentence. Use the anchor's `description` when it has one. Lead with a verb, say what comes out and add a stopping point if the next decision is easy to confuse. “File observations and stop before prioritising” helps more than “Intake workflows”. Read neighbouring lines together.
4. **Who maintains the words?** Edit the sentence once at its source. Its parent and Start reuse it. For a record view, curated collection or bare folder without a description, supply the sentence in the workspace's section selection. Keep the original file and its writer intact. A group that never appears in a list needs no metadata.
5. **What can stay out?** Leave out repeated links, every individual role, lists of skills, package details, counters, hidden instructions and rollout status. A new pack should never promote itself onto a curated Start.

### Example of a software Start

The opening and closing lines belong to the author. Each bold title in the list would link to the real destination. This example includes Vision and Philosophy because the team has both.

> **Start here**
> We develop and ship the product. Read the direction and operating agreement before taking responsibility.
>
> **Already assigned?** Open the brief and check current constraints before resuming.
>
> **Choose where to begin**
>
> - **Vision** — See which user outcomes the team is trying to achieve.
> - **Philosophy** — Understand how the team weighs simplicity against flexibility.
> - **Digest** — File each observation, return a receipt and stop before prioritising.
> - **Ingest** — Compare filed ideas with commitments and propose what should happen next.
> - **Action** — Carry out accepted work within the assignment and hand over the result.
> - **Review** — Check a proposed change and return evidence for a verdict.
> - **Improve** — Test a change to how the team works and check its next use.
> - **Roles** — Find the person or role responsible and where their authority ends.
> - **Shared** — Find common tools, handover procedures and working agreements.
>
> If the request is unclear, resolve the ambiguity before making a commitment.

Omit missing sections. A personal guide might offer “Bring something in” and “Return to a question”. A studio might lead with “Develop a pitch”. Use the words your team uses. Start is the workspace entry page. Choosing a role, starting a session and accepting an assignment remain separate decisions.

## Decide what belongs where

| Ask this about the material | Where it belongs |
| --- | --- |
| Is it evidence, a decision, a project, a piece of media or a record of what happened? | Keep the original in its existing system. Link to the record or its view. Preserve authorship, access and history. |
| Is it a note people can simply read? | Ordinary Markdown is enough. An Otto page can link to it. |
| Does it explain a standard, a subject, an example or where to go next? | A `reference`. Use prose. An orientation page like Start or Roles fits here. |
| Does someone perform it in response to a request or condition, with a result they can check? | A `workstream`. Describe when to use it, outcome, inputs, procedure and completion. Say when to stop. |
| Does it say who holds a continuing responsibility and what they can decide? | A `role`. State responsibility, authority, duties and handoff. Link to the procedures once. |
| Does the rule bind everyone, set a default or govern a whole branch? | Use the operating contract, the authoritative setting or an explicitly scoped rule on the relevant parent procedure. A label alone imposes no rule. |

A release checklist you **follow** is a workstream. A checklist you **look at** to compare examples is a reference. The **completed** checklist for release 12 is evidence. The word “checklist” alone cannot classify all three.

## Choose a folder, a type or a link

- **Folder** — group pages by the question the reader has. Keep a procedure, the principles it uses and examples side by side. Give `review/` an introduction with `review.md` if useful. Summarise the immediate choices, one line each. Repeat as deeply as the decisions require. Keep a single step on its parent page unless it is useful independently.
- **Type** — name a distinction people would search for or use across folders. Ask “Which pages would I want to find together, and what would I do with them?” If the title already tells the story, use a built-in type. If the team has a recurring answer, define it once and include a good example and a near miss.
- **Link** — give a page one authoritative home. Link from every other relevant place. An activity, role and project can all point to the same procedure. Use ordinary Markdown links, including section links. A link does not give permission, start a task or add another parent.

For a personal guide, `philosophy` might mean “why I take this approach across subjects”. Register it once in the workspace declaration.

```toml
[guidance.types]
philosophy = "reference"
```

Then opt in the pages you want to find that way.

```markdown
---
otto_type: philosophy
description: Explain how we decide which questions deserve more time.
---

# Choosing a question
```

A reading log stays a record. In software, `principle` can describe a decision standard. A pack can call a repeatable procedure a `runbook`. It must still pass the workstream checks. Digest is a section whose anchor is a workstream. Philosophy can name a whole section and also describe individual essays. Choose these independently.

## Decide what to publish

Set `skill: true` only when someone should be able to ask an agent to start directly at this page. Leave it out for supporting material. Keep useful roles and procedures findable either way. An introduction and a skill are independent choices.

```markdown
---
otto_type: reference
description: Find the right activity or resume an assignment in this workspace.
skill: true
---

# Start here
```

Keep one workspace Start. See the [entry and naming rules](documents.md#start-and-skill-names) for the proposed Start block. Its published skill is another way to open the same guidance. The workspace supplies the prefix. For instance, `agent/start.md` becomes `astrid-dev-start` with `skill_namespace = "astrid-dev-"`. Keep prefixes out of filenames. Two folders can contain `start.md`. To publish a second entry in that same namespace, give it a distinctive name such as `start-review.md`. Prefer the direct link when a second skill adds little.

## Choose who maintains it

Write local preferences in the workspace first. Put a default that belongs in every new workspace of this kind in its template. Offer a reusable, independently selectable capability through a pack. Keep shared fixes at their source. A local rule or example can stay local through an upgrade. Only the owner of the source edits the shared definition.

## Choose a project structure

Start with the outcome. A note can stay a note. If work requires a plan, decisions and several tasks, use the workspace's project creator. Inspect the selected provider and preview the files first when available. Start with Standard for a bounded change. Choose Loop when you have a baseline, repeated trials and a stop rule. A project that must land across several repositories together may need Release Train. A studio can keep its own choices.

Use `plan.md` for the project record. If the team usually starts in a direction brief or production README, feature it and make the way back clear. Give the plan a short map to decisions, tasks, the method and the template's extra documents. Include one useful example or evidence index when needed. Leave additional links in your own prose outside any generated block. Link the original source. Completed evidence stays a record even when the procedure that produced it changes.

A one-off experiment belongs in this project. A repeated experiment format might deserve a named project template. A change to how the whole team plans belongs in its common starter. A method, project template and tool that travel together can live in one selectable pack. For example, two teams can share an interview study while keeping their own project roots and approval rules. Share the blank structure. Keep answers, permissions and actual findings in the receiving workspace.

Give the pack a tool when a repeatable operation benefits from code. Declare its operations in `pack.toml`, keep the executable and supporting files together under `tools/` and document inputs, outputs, effects and a fallback in the workstream. A review page generator can ship with its Python CLI. The generated page and draft stay with their owner. Installing a pack does not grant permission to execute its tools.

**Keep one source.** Put a pack's workstream where readers would expect it in the guide, by reference. Change the placement or add a local rule in your workspace. Edit the pack to change the method for every adopter. When a blank form becomes this project's draft, edit that draft. Supporting notes and sketches need no registration. Keep links to useful evidence near the decision that relies on it.

## Give direction a home

If one letter explains why your team exists, link it from Start. If you have outcomes worth assessing separately, give each a name and a stable reference. A simple first choice is one goal per file. A workspace that already reads goals under headings can keep that layout.

For example, a studio wants viewers to finish a short film without help. A trial shows viewers lose the story halfway through. Record the observation and the repeat screening that would show improvement in a gap. Link a recut project to that gap. Finishing the edit prompts a new screening. Only its evidence can settle the gap. A review procedure can guide the screening, while the result stays with the work.

## Let a collection grow

Leave a thought as a note until someone needs to find it by type. Give a group an introduction when someone needs a way in. For example, `philosophy/making.md` can introduce `philosophy/making/`. A further essay can do the same for its own children. Inside the selected guide, opt participating essays into type search. Outside the guide, link the original contents page from Start using `path`. A link does not enrol those essays in the guide or require moving them. Keep an existing handmade contents page if its ordering matters. Link a raw interview without turning it into instructions.

If the team repeats a procedure, make it a workstream. Put a subprocedure below it or name its procedural parent when it lives elsewhere. Reach it from other places by linking. If losing that step would break the process, require it in the selected template. A sketch beside it needs no header or approval simply because of where it lives.

For a stricter collection, name it once in the workspace or selected template. Decide separately whether a particular page must exist and whether every page of a chosen type in that branch needs a particular section. For example, require one opening essay and require a Question section in each participating philosophy essay. Unfinished thoughts can stay ordinary notes. Check a good example and an intentionally incomplete one before applying the rule to an existing collection.

## Choose what to enforce

Ask what would break if a page, value or step disappeared. Keep suggestions in prose. Put a rule shared by every record on its kind. Put a requirement that applies only to a particular method on its template. A study can require a named owner and link to a standing task even though a sketch beside it needs neither. Leave examples and extra notes free to change. Decide when a value matters. A draft can be incomplete while a task awaiting dispatch needs proof.

For a folder, require the smallest set of pages people depend on. A Philosophy introduction can require one opening essay. Separately, every participating philosophy essay underneath it might need a Question heading. Without the named essay requirement, an empty collection is fine. A scratch note beside an essay can stay plain Markdown. Inspect [the effective rules](checks.md#declare-the-requirement-once) for the folder to see where each came from, what it covers and when it runs. Edit that declaration once.

Use the built-in checks for structure. When behaviour needs a test, test your pack's own examples first. Offer a consumer operation only where someone using the workspace needs that proof. Explain inputs, required permissions, when it runs and how to reproduce a failure. The workspace chooses whether to accept the requirement and separately grants execution. Try a good example, break exactly one promise and read the repair. Check the effect of an update and removal on a copy before sharing it.

## Check the result

1. Ask a new reader to find the right action from Start and say where to stop.
2. Open the same procedure directly, from a role and from any published skill. Confirm that the applicable rules agree and the reader sees one authoritative procedure.
3. Search by the specific type and the underlying kind. Check that unregistered notes stay out of both results. Confirm that a role shortcut grants no authority.
4. Explain what happens to local edits after an upgrade. For an existing workspace, follow [Migrate a workspace guide](migrate-guide.md) before moving anything.
5. Run the normal workspace check. Review navigation advice for lost routes or crowded choices. Fix broken destinations at their source. Test a new project and a real existing one where projects are used. A reader should be able to find both the method and the evidence without guessing which files to open.
