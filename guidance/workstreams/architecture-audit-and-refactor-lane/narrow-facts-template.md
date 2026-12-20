---
description: Define the narrow-facts contract, where an N scout answers the mid-loop factual questions a judgment role raises, each as a numbered claim grounded in a path:line.
skill: false
---

# Narrow-facts template

The judgment roles read the four dossiers and the Technical Philosophy, never raw source. When Astra or Opus needs a fact the dossiers do not carry, it does not browse the tree: it states the need as a question and stops. The Main/Lead dispatches an `N` (DeepSeek) scout to read the exact file and return a cited answer. This page is the artifact contract for that answer, the `narrow-facts.md` file, so the exchange is the same every loop rather than improvised each time.

## When a narrow-facts scout runs

A scout runs mid-loop, between rounds, whenever a critique raises a fact that the [dossiers](dossier-templates.md) leave open or that the [convergence loop](convergence-loop.md) needs settled before it can dispose of a finding. It is the mechanism that keeps the expensive roles from crawling source while still letting them test a specific claim. It is not a second critique and not a recompile of a dossier; it answers the narrow questions asked, and nothing wider.

## The contract of the file

Write one `narrow-facts.md` per loop, under the refactor lane's working folder, and keep it to the facts asked for. Its shape:

- **Scope line.** One sentence stating how many facts the scout verified, that each is a `path:line` or a named inventory field, and the pin (`as-of` date and framework SHA) the facts were read at. A reviewer must be able to cite a fact without opening the tree.
- **One numbered section per fact.** The heading states the fact as a claim a reviewer can accept or reject, in the user's own words, with the concrete numbers in the heading where the claim is a count.
- **A grounded body.** The body gives the exact `path:line` sites, the exact field names, or the exact command output the claim rests on. Where the fact overturns or corrects a number in a dossier or a brief, say so and give the grounded replacement. Where the fact decides a fork, name the fork.
- **No verdict.** The scout reports facts; it does not rule on the refactor. A recommendation belongs to the critique or the owner, not here.

## Template

```markdown
# Narrow facts (`N` scout) — converged inputs for the `S`+`T` review

Scope: the <n> facts the narrow-facts scout (`N`, DeepSeek) verified against the
pinned source when the dossiers left them open. Each is a `path:line` or a named
inventory field, so a `plan_judgment` (`S`) or `architecture_taste` (`T`)
reviewer can cite it without opening the tree. Pin as-of <date>, framework pin
`<sha>`.

## 1. <the fact as a claim, with its numbers>

<The grounded evidence: exact `path:line` sites, exact inventory fields, or exact
command output. State any correction to a dossier or brief here, naming the field
that grounds it.>

## 2. <next fact>
...
```

## How the facts are consumed

Each fact feeds straight back into the loop: a fact that unblocks a stop is linked from that stop's card and cited in the disposition, and a fact that resolves a load-bearing fork is carried into the owner-fork table on the release master rather than restated. The scout reads raw source and may write only `narrow-facts.md`; it never edits the dossiers, the philosophy or the lane records. A fact that turns out to widen the scope is a question for the Lead, not a licence to add scope.

## Completion

The file names every fact asked for, each as a numbered claim with a `path:line` or a named field and the pin it was read at, and it stops there. No judgment role opens the source to reach a fact an `N` scout can return, and no fact is recorded without the path or field that grounds it.
