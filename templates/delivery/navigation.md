# Releases and lanes

A release names a shared outcome and qualification; a lane coordinates canonical project packs. A release may be prepared without lanes; an enrolled lane needs a release and at least one project. Backlog and historical membership are allowed. Tasks stay in the original project packs.

Use `otto pipeline list` and `otto pipeline show delivery release:release-id` from this workspace to navigate the declared release → lane → project graph. Use `lane:lane-id` or `project:project-id` to navigate from another level. A complete structural path is not a grant of start authority, an active assignment or a qualification receipt.

Release records use `releases/release-id.md`; a new lane uses `releases/release-id/briefs/lane-id.md`. Keep a continuing lane at its original path and reference it by typed identity from later releases. Use the existing project pack locators and task queues; never create replacement packs for adoption.

## Preview tasks after cloning

Run `python3 -m otto.dispatch_preview --guide` with the workspace's Otto installation. From the directory containing `otto.toml`, use `python3 -m otto.dispatch_preview --lane lane:lane-id` with your lane ID to inspect the original project tasks without starting workers.
