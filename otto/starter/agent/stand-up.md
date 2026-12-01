---
description: Run Otto's stand-up interview with the person setting up this workspace.
skill: true
---

# Stand up this workspace

Use the interview that comes with the installed Otto version rather than a local copy. To find the guide, use Python from the same environment as the `otto` command:

~~~sh
python3 -c 'from otto.templates import PACKAGE_ROOT; print(PACKAGE_ROOT / "guidance" / "stand-up.md")'
~~~

If that environment uses a different Python executable, substitute it for `python3`. Open the file at the returned path, read the full interview, and follow its guidance links from that file's location. Work on the person's workspace, not the installed guidance directory. If the file cannot be located or read, report the blocker and do not invent a replacement interview.

Reading this skill grants no permission to act.
