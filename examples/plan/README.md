# Tomorrow at the night market

It’s Sunday morning. You own a fictional [print studio](studio/projects/launch/plan.md)
and [venue](venue/documents/access.md). One decision on Monday lets two agents
start drafting in parallel.

Run these examples in the same shell from the repository root with Python 3.11
or later. The clock is fixed. Nothing here changes the records or dispatches work.

## What do I owe tomorrow?

~~~sh
clock=2027-01-10T09:00:00Z
OTTO_ACTOR=person:owner OTTO_ZONE=UTC python3 -B -m otto.cli plan tomorrow \
  --me --at "$clock" --workspace examples/plan/studio --workspace examples/plan/venue
~~~

Monday 11 January has **three deadlines, one check-in and one proposal**.

| UTC | Your next step | Why it appears |
| --- | --- | --- |
| 09:00 | [Choose Crane or Koi](studio/projects/launch/inputs.md#owner-decisions) | P1 deadline. Recording the decision and its evidence unlocks the poster and invitation. |
| 11:30 | [Check the step-free entrance](venue/documents/access.md#entrance) | A check-in with the steward. |
| 15:30 | [Choose the workshop room](venue/documents/access.md#room) | The venue’s deadline is 00:30 Tuesday in Tokyo. |
| 16:00 | [Review both drafts](studio/projects/launch/tasks.md) | The deadline stays visible while you wait for both versions. |
| Any time | [Consider a badge colour](venue/documents/access.md#volunteer-badges) | Monday is a suggestion. No deadline was set. |

The [quiet hour](venue/documents/access.md#quiet-hour) stays undated. Compare
the same moment in Tokyo with only confirmed deadlines showing.

~~~sh
python3 -B -m otto.cli plan tomorrow --actor person:owner --at "$clock" \
  --workspace examples/plan/studio --workspace examples/plan/venue --zone Asia/Tokyo --due-only
~~~

Only the print choice falls on Monday there, at 18:00. Both the room decision
and the joint review fall on Tuesday.

## What can the agents do?

~~~sh
python3 -B -m otto.cli --root examples/plan/studio plan tomorrow \
  --actor agent:design --dependencies --at "$clock" --zone UTC
python3 -B -m otto.cli --root examples/plan/studio plan tomorrow \
  --actor role:producer --view lead --sort priority --at "$clock" --zone UTC
~~~

The designer sees poster V due at noon, waiting on decision A. The producer
can also see the [draft pair and project](studio/projects/launch/commitments.toml)
as separate milestones at 14:30 and 17:00.

For an agent reading your own list, use the same query in JSON.

~~~sh
python3 -B -m otto.cli plan tomorrow --actor person:owner --at "$clock" \
  --workspace examples/plan/studio --workspace examples/plan/venue --zone UTC --json
~~~

Expect `summary.due` to be 3 and `summary.listed` to be 5. Use each `key`
as its stable identity. Check `actor` for the next person or agent, `blocking`
for missing results and `releases` for what one answer could unlock.

## Preview a priority change

~~~sh
python3 -B -m otto.cli --root examples/plan/studio plan reprioritise V \
  --priority 1 --actor role:producer --at "$clock" --zone UTC
~~~

The proposed patch moves the poster from its inherited P3 to P1. Its noon
deadline and dependency on A stay intact. Stop at the preview.
