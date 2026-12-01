---
description: Run Otto's stand-up interview with the person setting up this workspace.
skill: true
---

# Stand up this workspace

Use the canonical interview shipped with the installed Otto version, not a local copy. With Python from the same environment in which the `otto` command is installed, locate the guide:

~~~sh
python3 -c 'from otto.templates import PACKAGE_ROOT; print(PACKAGE_ROOT / "guidance" / "stand-up.md")'
~~~

If that environment uses a different Python executable, substitute it for `python3`. Open the file at the returned path, read the full interview, and follow its linked guidance relative to that file. Work on the person's workspace, not the installed guidance directory. If the file cannot be located or read, report the blocker rather than improvising a replacement interview.

Reading this skill grants no permission to act.
