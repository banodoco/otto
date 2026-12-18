# Repository name

**Repository:** github.com/owner/repo

**Otto root:** otto/

**Otto pin:** v0.0.0

**Lead board:** github.com/owner/repo/issues/1

**Lead host:** local

**Active releases:** —

**Lanes:** —

**Projects:** —

Copy this file to `workspaces/<repository>.md` for every repository beneath the hub, and write each field from that repository itself rather than from a report about it. Keep the declared field names exactly as written: `otto check` refuses a record that drops one or misspells its name.

`Repository` is the canonical `owner/name`. `Otto root` is the directory inside that repository holding its Otto workspace, and `Otto pin` the exact commit or release tag that workspace declares. `Lead board` is the issue or board its Lead reads, and `Lead host` names where that Lead runs. `Active releases`, `Lanes` and `Projects` list what is currently in flight, comma-separated, or `—` when there is nothing in flight yet.
