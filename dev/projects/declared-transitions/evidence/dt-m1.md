# DT-M1 — Live astrid-dev record inventory

**Task:** DT-M1 in [tasks.md](../tasks.md). **Outcome:** every live astrid-dev card's record shape, with its count, reproducible by command at one exact SHA. **Scope respected:** read-only on astrid-dev; no astrid-dev record, branch or command was touched or run. The only files this task adds are this document and [dt-m1-inventory.py](dt-m1-inventory.py) beside it.

## 1. Exact source and reproduction

| Item | Value |
| --- | --- |
| astrid-dev repository | `banodoco/astrid-dev` |
| Full SHA inventoried | `00336dae998bdb3c7f97746c0fa9057ffaf08b07` (`main` HEAD, "Task accept: read proof attempt qualifiers (#3894)") |
| How obtained | `git clone https://github.com/banodoco/astrid-dev.git /tmp/astrid-dev-dtm1`, read as text only; no astrid-dev script or command was run from that checkout |
| SHA corroboration | `git ls-remote https://github.com/banodoco/astrid-dev.git HEAD` returned the same full SHA |

Reproduce every count in this document with:

```sh
python3 dev/projects/declared-transitions/evidence/dt-m1-inventory.py /tmp/astrid-dev-dtm1
```

The checkout path is the only argument, because it is wherever the reader cloned astrid-dev. Add `--residuals` to also print one template per residual-bucket cell (URLs, SHAs and numbers replaced by placeholders). The script imports nothing from astrid-dev; it reads `plans/*/tasks.md`, `plans/**/*.md`, `releases/**/*.md` and `plans/*/inputs.md` as text. It prints `sum=… rows=… match=True` per universe, so a profile change that breaks the classification fails visibly instead of silently dropping rows.

Shape patterns in the script mirror the writers and readers in astrid-dev `scripts/otto_dev.py` at the SHA above. Line citations below are that file at that SHA, read as text. Task-id extraction mirrors Otto's `_task_cell`/`TASK_ID` (`otto/templates.py:61,469` in this repository), because that is the reader `_dev_rows` uses.

**Universes.** The *card* universe is every row of a table whose first header cell is `Task / outcome`, `Historical task / outcome` or `Historical card / outcome` and whose last header cell is `Progress`, in `plans/*/tasks.md`: 127 files, 143 such tables (135 exact `_DEV_TASK_HEADER` tables plus 8 variant headers), 2,287 well-formed non-scaffold rows, of which 92 rows sit under variant headers. The *other* universe is every other Progress-bearing table in the same files (findings and historical tables with other headers): 23 tables, 161 rows. All-empty scaffold rows: 0 in both universes. Every row falls in exactly one primary bucket; buckets are listed in reader-precedence order (continuation, carried-closed, proof-only, landed, tool merge, legacy review/record/verdict, declined, routed, hand-closed, then open forms).

## 2. Card universe: every Progress shape and its count

| Count | Shape (primary bucket) | Writer or reader at the SHA |
| --- | --- | --- |
| 234 | `merged-tool-base` — `[x] merged <40-hex>; READY-PROOF <ref>; proof <ref>; claims left: <text>` with no `also` segment | `task close` progress (`otto_dev.py:4074`); `task accept` writes the same cell form (`:4938`). The cell alone does not say which command wrote it |
| 10 | `merged-tool-with-also` — same form carrying `also <repo>@<40-hex> READY-PROOF #<id> run <ref>; ` segments before `claims left:` | `task accept` other repositories (`:4793-4797`, cell at `:4938`); reader `_DEV_ACCEPT_ALSO` (`:1390`) |
| 9 | `carried-closed-merged` — `[x] Release <n> (<ruling>) — merged …` (carried marker kept in front of the tool tick) | Close carried prefix (`:4084`); accept carried prefix in its `cell()` (`:4938` block); reader `_DEV_CARRIED_CLOSED` (`:749`) |
| 2 | `continuation-38-closed-segment` — Plan 38 `38-02`/`38-03` only: pinned original text, then `; holder: <id>; [x] merged …` as a trailing segment; the cell does not start with `[x]` | Pinned texts (`:1033-1047`); close continuation prefix (`:4080`); state reader (`:1052`) |
| 2 | `proof-only` — `[x] proof-only, nothing pushed; accepted receipt <ref>; READY-PROOF <ref>; claims left: <text>` | `task close` with no merge (`:4160`); reader `_DEV_PROOF_ONLY` (`:1130`) |
| 2 | `landed-only` — `[x] landed <repo>@<40-hex> on release/<n>/main; accepted receipt …; READY-PROOF …; claims left: …` | `task close --landed` (`:4128`); reader `_DEV_LANDED_ONLY` (`:1133`) |
| 1 | `legacy-review-overlimit` — `[x] rounds used: <n> of <n>, over limit, closed before the 1 Dec 2026 rule; closed on rows …` | Reader `_DEV_REVIEW_LEGACY` (`:1592`, used at `:1645`) |
| 2 | `record-correction` — `[x] record correction landed in astrid-dev#<n>: …` | Reader `_DEV_RECORD_CORRECTION` (`:1598`, used at `:1601`) |
| 8 | `review-verdict-closed` — `[x] …; verdict: ACCEPT\|HOLD <receipt>` on a review row | `review verdict` record (`:5510`); reader at `:1676` |
| 4 | `review-verdict-open` — verdict recorded but cell open (a HOLD round not yet at its limit) | Same writer (`:5510`): the `[x]` prefix is added only when the verdict closes the review |
| 5 | `routed-[~]` — cell starts `[~]` (routed elsewhere; never claimable, never a close target) | Read at `:2565`, `:4035` |
| 622 | `legacy-hand-closed-commit` — `[x] …` naming a 7–40 hex candidate commit, in no tool form above | Hand closes before `task close`; reader `_dev_legacy_candidates`/`_dev_legacy_merge` (`:1708`, `:1719`, `:1723`) |
| 336 | `other-closed-[x]` — `[x] …` in no form above (hand-written closure prose) | No writer; residual bucket, sub-families in §3 |
| 26 | `recorded-hold` — `[ ] blocked: …` or `[ ] waiting on …`, optionally behind a carried marker | Reader `_DEV_RECORDED_HOLD` (`:760`) |
| 11 | `held-by-holder` — open cell naming `holder: <id>` | `task claim` writes (`:3381-3390`); reader `_DEV_HOLDER` (`:740`) |
| 14 | `carried-open` — `Release <n> (<ruling>) — [ ] …` with no holder | Reader `_DEV_CARRIED_OPEN` (`:748`); unclaimed form at `:2387` |
| 22 | `carried-note` — `Release <n> (<ruling>) — <note>` (no bracket, no holder) | Reader `_DEV_CARRIED_NOTE` (`:752`) |
| 28 | `review-rounds-open` — `rounds used: <n> of <n>` recorded, no verdict yet | `review start` progress (`:5297`) |
| 197 | `open-note` — `[ ] — <note>` / `[ ] <note>` open prose with no holder, merge or READY-PROOF | Reader `_DEV_OPEN_NOTE` (`:761`); claim keeps it and appends the holder (`:3381`) |
| 645 | `unclaimed-bare` — `[ ]`, empty, `[ ] blocking`, or bare `Release <n>` | Unclaimed forms (`:2387-2394`) |
| 107 | `other-open` — open prose in no form above | No writer; residual bucket, sub-families in §3 |

Shapes the readers define but no live card uses at this SHA (the script prints them as 0): `continuation-38-held-open` 0, `continuation-38-open-unheld` 0, `continuation-38-invalid` 0, `carried-closed-landed` 0 (`[x] Release <n> (…) — landed …`; the two landed-only cells carry no carried prefix), `review-by-hand-open` 0 (the by-hand round form of `:801`/`:5363` exists only as a reader; no open cell is in it), `declined` 0 (no `declined: <reason>` cell in either universe, although `_dev_closed` at `:1142` treats one as closed for dotted ids).

Totals: 2,287 card rows. Tool-shaped closed cells (base, also, carried-closed, continuation segment, proof-only, landed-only) are 259 of them; every other closed cell is hand-written in some degree.

### Independent corroboration

Plain `grep` counts over `plans/*/tasks.md` agree where the scopes match: `proof-only, nothing pushed; accepted receipt` 2, `landed <repo>@<40-hex> on release/` 2, carried-closed pattern 9, `routed-[~]` prefix 5, `declined:` 0. A whole-line grep for `merged <40-hex>; READY-PROOF` finds 262 lines against 255 tool-shaped cells, because it also matches the 7 near-miss cells of §3, cells in the other universe, and text outside the Progress cell; the classifier counts Progress cells only.

## 3. Hand-written families inside the large buckets

The script sub-divides the three hand-written buckets mechanically (first-match prefix rules in its `sublabel`), so DT-M2 can price each family separately. Counts are card universe; the other universe is in §8.

| Count | Family |
| --- | --- |
| 586 | `legacy-hand-closed-commit / bare-candidate-commit` — a hex candidate with no repository label |
| 32 | `legacy-hand-closed-commit / labelled-repo-commit` — `Agent`/`Runtime`/`App`/`Dev`/`VibeComfy` label pins the repository (`:1708`) |
| 4 | `legacy-hand-closed-commit / merged-tool-near-miss` — starts `[x] merged <40-hex>; READY-PROOF …;` but fails the tool pattern (extra `original proof`, `closed <ref>;` or `review …;` segments, or prose before `claims left:`). Three more near-misses sit in the other universe, so 7 live cells in all; the dependency reader's exact fullmatch (`:1456`) rejects every one |
| 53 | `other-closed-[x] / bare-[x]` — the cell is exactly `[x]` |
| 43 | `other-closed-[x] / merged-into-prose` — `[x] merged into …` with no SHA/READY-PROOF structure |
| 21 | `other-closed-[x] / closed-by-prose` — `[x] Closed by …` |
| 17 | `other-closed-[x] / dated-hand-close` — `[x] <day> <month>: …` |
| 202 | `other-closed-[x] / other` — remaining hand-written closure prose; `--residuals` prints a template per cell |
| 88 | `other-open / freeform-no-bracket` — no bracket at all (`DONE …`, `OPEN …`, `IN PROGRESS`, `Complete`, `moved to …`, `Release <n>: …` notes) |
| 15 | `other-open / bracket-open-prose` — `[ ] …` prose that no open reader accepts as unclaimed |
| 4 | `other-open / dash-closedlike` — `[-] …` cells (`Closed with a recorded limit …`, `Dropped …`, `Not delivered …`); no reader defines `[-]`, so these read as open |

Two structural findings sit under these families. First, 54 card rows have no leading task id under Otto's `_task_cell` rule (prose-led first cells, mostly in historical tables); the current `_dev_rows` refuses a file containing such a row in an exact-header table (`otto_dev.py:465-473`), so those files are outside what `task claim`/`close`/`accept` can address today. Second, 86 duplicate leading ids occur across the exact-header tables of single files, by file: `29-update-and-release` 76 (that file alone has 6 exact-header tables), `48-one-record-model` 6, `51-astrid-dev-clean-up` 1, `71-gap-definition-reconciliation` 1 (`R`), `72-composable-project-delivery` 1 (`R`), `73-markdown-first-agent-skills` 1 (`R`). The script prints each occurrence. Six rows are malformed (cell count differs from the header) and so are invisible to any table reader: `plans/40-machine-lifetime-controls/tasks.md:78`, `plans/59-into-the-minkhole-proof-point/tasks.md:53-56`, `plans/73-markdown-first-agent-skills/tasks.md:26`.

## 4. Cross-cutting flags (card universe)

A row can carry several flags; these overlap the buckets above.

| Count | Flag | Meaning for DT-M2 |
| --- | --- | --- |
| 53 | `carried_marker` | Carried marker present in any form (open, note or closed); 38 of the 53 carry `; continue fresh)` |
| 38 | `continue_fresh` | Marker text `Release <n> (<ruling>; continue fresh)` |
| 13 | `holder` | `holder: <id>` anywhere in the cell: the 11 `held-by-holder` rows plus both closed continuation segments |
| 9 cells / 11 segments | `also_segments` | Valid `also <repo>@<sha> READY-PROOF #<id> run <ref>; ` segments (see §5) |
| 21 | `also_on_malformed` | Cells containing `also ` that the strict segment pattern does not fully match (ordinary prose uses of "also" included); includes the one malformed tool segment in §5 |
| 83 | `approved_by` | `(approved by <comment URL>)` suffix — written by `task accept` (`:4935`), tolerated as a claims postscript by the dependency reader |
| 10 | `continue_postscript` | `; continue <not fresh>` after the claims (a branch-and-head continuation note on a closed cell) |
| 25 | `ready_proof_none` | `READY-PROOF none` — close's default when no READY-PROOF was supplied (`:4074` block); the strict DT-1 contract would refuse this |
| 240 | `ready_proof_present` | `READY-PROOF http…` in the cell |
| 18 | `claims_pointer` | `claims left: as listed in the READY-PROOF` — accept's overflow form when the full claims would pass 600 characters (`:4947`) |
| 114 | `over_600_chars` | Cell longer than the 600-character limit every tool writer enforces at write time; 8 of the 114 are in tool-shaped buckets (6 base, 1 with-also, 1 carried-closed), so length alone does not identify a hand edit |
| 977 | `legacy_candidate` | Cell contains a `_dev_legacy_candidates` commit token somewhere, in any bucket |

## 5. Accept with other repositories

Ten card cells carry `also` segments in the tool position (before `claims left:`), holding 11 valid segments in total: `116-h3-optional-steering-extras` CS-12, CS-14, CS-16 (1 each); `126-timeline-statuses` TS-7 (2), TS-15 (1), RS1.6 (2); `128-pack-renderers-assembled` CR-3d, CR-6 (1 each); `67-h3-community-steering` CS-4 (1). One further cell, Plan 126 RS1.7, has tool-position `also` text that does not match `_DEV_ACCEPT_ALSO` (`:1390`): its segment would fail the dependency reader's count check at `:1467-1468` as found. The writer emits one segment per other repository as `also <repo>@<sha> READY-PROOF #<comment> run <run URL>; ` (`:4793-4797`) and one fast-forward effect per repository (`:4896` block). No carried-closed or continuation cell carries an `also` segment.

## 6. MERGED posts, legacy bridges, release continue points, held cards

**MERGED posts.** No MERGED post body is stored in this checkout: the script finds 0 lines starting `MERGED ` and 0 lines starting `closed:` across `plans/**/*.md` and `releases/**/*.md`. Boards hold them; the checkout holds only the Progress tick each post was written with. The shapes the writers emit, for DT-M2's reader, are four closed lines plus a marker line `<!-- otto:plan:<plan>:task:<card>:merge:<identity> -->` (`:1395`, `:4204`, `:4976`), where `<identity>` is the merge SHA, `proof-only`, or `landed:<repo>@<sha>` (`:4203`):

| Closed-line shape | Writer | Reader |
| --- | --- | --- |
| `closed: proof <ref> (READY-PROOF <ref>), review <text>[, tree matches], claims left: <text>[, plan tip <sha> merged into release/<n>/main], <branch state>[, worktree removed]` | `task close` (`:4072`) | `_DEV_CLOSED_LINE` (`:2771`); release-landing clause `_DEV_RELEASE_LANDING` (`:1387`) |
| `closed: accepted by fast-forward, proof <ref> (READY-PROOF <ref>), <also segments>claims left: <text>, branch retained at <sha>` | `task accept` (`:4971`) | `_DEV_ACCEPTED_LINE` (`:2769`) |
| `closed: proof <receipt> (READY-PROOF <ref>), review <text>, claims left: <text>, prior landing <branch>` | `task close --landed` (`:4125`) | `_DEV_LANDED_CLOSED_LINE` (`:2775`) |
| `closed: proof <receipt> (READY-PROOF <ref>), review <text>, claims left: <text>, no branch (nothing pushed)` | `task close` proof-only (`:4158`) | Shape built in `_dev_proof_only_dependency` (`:1404`) |

The board tick is rebuilt from the closed line alone for cards whose tick has not landed yet (`_dev_closure_progress`, `:2780`; `_dev_board_closed_row`, `:2806`), so the four cell forms in §2 and these four lines are two projections of one record. How many MERGED posts exist on boards cannot be counted from this checkout and is not claimed here.

**Legacy bridges.** Three reader-side bridges exist, at three different strengths. (1) The one authorized board bridge: Plan 38 `38-01` under `_dev_legacy_38_01` (`:1525`), which pins one exact board comment and its Lead authorization; the card's own cell at this SHA is a hand-written legacy form naming short commits (`[x] Runtime #129 repaired at \`4f0ed353\`, … landed on plan-38 at \`191964bd\` …`), counted in `labelled-repo-commit`. (2) `_dev_legacy_merge` (`:1723`): any hand-closed cell naming a candidate commit counts as merged if that commit is an ancestor of a recorded plan branch — the reader behind the 622 `legacy-hand-closed-commit` cells (plus 23 in the other universe). (3) Date-bounded hand forms: the over-limit review close (1 cell, §2) and the by-hand review round reader (`_DEV_REVIEW_BY_HAND` `:801`, `_dev_review_by_hand` `:5363`), for which no open live cell uses the by-hand form. The two `record-correction` cells are a fourth, narrower bridge (verified record-only PR, `:1601`).

**Release continue points.** Four distinct forms carry a card past a release cut, and a new reader must not merge them. (1) The carried marker `Release <n> (<ruling>; continue fresh)` at the front of the cell: 53 cells carry a carried marker in some form, 38 of them with `continue fresh` (§4); the marker survives claim, close and accept (`:4084` and the accept `cell()`), in open, note, held and closed positions. (2) The authorized existing-lane continuation: exactly one plan `inputs.md` (Plan 125) carries the pinned `Release 18 continuation in the existing lane (owner directive, …)` directive the reader at `:2874-2910` requires (`_DEV_CONTINUATIONS` at `:2881`); its cards sit inside the carried-open/note counts and are admitted in Release 17 by that directive rather than by their marker release. (3) Closed-cell postscripts `; continue <branch> <sha> …`: 10 cells (§4), which the dependency reader treats as a note after the claims, never as part of them. (4) The two pinned Plan 38 continuations `continue astrid-runtime#131`/`#132` (§2), whose whole historical cell is the record. Release pages hold the plan-level version of the same points: 32 lines containing a continue reference across `releases/*.md` (`17.md` 12, `18.md` 20, `12.md`–`16.md` 0), counted by the script's auxiliary scan; those lines name branches and heads a reader must preserve but do not themselves close or open any card.

**Held cards.** Repo-side, a card is held in exactly two spellings: `holder: <id>` (`task claim` writes it bare, appended to blocking/carried/open-note cells, or as the >600-character notes pointer `[ ] — notes before claim are on the RESERVATION post; holder: <id>` at `:3390`; `task release` removes exactly that clause at `:3519` block) — 11 open cells, plus the 2 closed continuation segments that retain their holder — and the recorded hold `[ ] blocked: …` / `[ ] waiting on …` with no holder — 26 cells. The board is authoritative for holds the cell does not name (an unanswered RESERVATION holds a card whose Progress is still unclaimed, and a RELEASE can free a holder the cell still names); those board-only states leave no trace in this checkout and are not counted here. DT-M2's shadow comparison must therefore join board state separately; cell text alone undercounts held cards by an amount this inventory cannot observe.

## 7. Carried and continuation summary (for DT-M2)

Carried cells total 53 with a marker: 14 carried-open, 22 carried-note, 9 carried-closed-merged, 4 held-by-holder and 2 recorded-hold cells behind a marker, and the 2 Plan 38 continuation cells, whose `Release 17 (owner, 28 Nov 2026; continue astrid-runtime#131/132) — [ ] …` prefix matches the carried-open pattern at its head even though the pinned continuation grammar, not the carried grammar, owns the rest of those cells. Closed carried cells keep the marker in front of the tick (`[x] Release <n> (…) — merged …`), so a reader that strips or reorders the prefix changes the record. No live cell is `carried-closed-landed`. The only continuation cells whose closed segment differs from cell-initial `[x]` are Plan 38's two, both already closed at this SHA; the held-open and open-unheld continuation states the reader supports (`:1052`) have no live instance.

## 8. Other Progress tables (findings and historical)

23 tables with Progress columns under non-card headers (`Finding / outcome`, `ID / outcome`, `Work area`, `Historical card/task` variants already in the card universe excluded, and others the script lists), 161 well-formed rows. No writer writes these tables, and no tool bucket occurs in them: `legacy-hand-closed-commit` 23 (20 bare-candidate, 3 merged-tool-near-miss — the Plan 66 RS1.8/RS1.9/RS1.10 cells), `other-closed-[x]` 5 (all bare `[x]`), `unclaimed-bare` 67 (including empty Progress cells), `other-open` 66 (all freeform-no-bracket). Finding rows that `review verdict` inserts today go into the canonical card table (`:5510` new-row form), so current finding records are already inside the §2 counts; these 161 rows are the older, pre-canonical record.

## 9. Limits of this inventory

Board state (MERGED, RESERVATION and RELEASE posts, branch tips, proof runs) is not in the checkout and was not read, per the read-only-at-one-SHA brief; every board-side shape above is labelled with its writer/reader lines instead of a count. Legacy candidate commits were matched as text tokens only; whether each resolves on a recorded plan branch is `_dev_legacy_merge`'s live check (`:1723`), not run here. Counts describe the recorded SHA only: astrid-dev `main` moves under this inventory, and re-running the command at a new SHA is the only way the numbers stay reproducible. Nothing here edits, normalises or reclassifies a live record; whether each legacy shape stays readable or is normalised by one idempotent effect is DT-M2's decision.
