# HB-9 shadow plan — lane notes

**Lane:** boards-and-hosts. **Card:** HB-9, astrid-dev adopts. **Status:** lane notes, filed on main by otto-lead's ruling of 15:53 UTC on 16 December (#176/7776903234). They launch nothing. The plan launches on HB-9's own row when the SW-9 handoff receipt exists.

**When it starts:** on HB-9's own row, once the SW-9 handoff receipt exists (owner approval, #174/7736181118).

## Method

astrid-dev moves onto this release's commands one command family at a time (owner, 8 December 2026, #168). For each family, in this order:

1. **Shadow.** The Otto version runs beside astrid-dev's on the live boards for at least one full day of slots, and records every difference.
2. **Disposal.** Each difference is ruled on, until the remaining differences are zero or each is ruled.
3. **Revert.** The revert is tested before any switch.
4. **Switch.** astrid-dev takes Otto's version for that family, and deletes its own copy in the same pull request.

Fixes to astrid-dev's tools go into that family's fixtures while it is in shadow, so the two never drift. The switches are astrid-dev's changes and land in its own releases, from Release 18, through its own pull requests.

## The families

One family is one command and its reader. The release page names four.

| Order | Family | Command and reader | Shadow | Switch |
| --- | --- | --- | --- |
| 1 | Task readiness | `task ready --held/--free` | one full day of slots | after zero differences or a ruling on each, with the revert tested |
| 2 | Task custody | `task claim`, `task accept`, `task release` | one full day of slots | the same |
| 3 | Task flow | `task pulse`, `task flow` | one full day of slots | the same |
| 4 | Board post and health | board post, board health | one full day of slots | the same |

The order above follows the release page's listing. It is the Lead's to reorder if cross-lane ordering needs it.

## What each shadow records

- Every difference between the two versions on the live boards, with its slot, its board and both readings.
- The disposition of each difference: fixed in the family's fixtures, ruled as accepted, or still open.
- The revert's test result, taken before the switch and named in the switch's pull request.

## Proof the row requires

A real handoff verified before the listed scripts retire, parity on its boards, and a tested revert.

## What this plan does not do

It launches nothing and changes nothing in astrid-dev. It authorises no `GO`, and a changed row alone cannot authorise a launch.
