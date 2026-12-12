# Preview work in a development workspace

Use the Python environment that has this workspace's version of Otto installed.
Run `python3 -m otto.dispatch_preview --guide` from anywhere to see this guide.
No worker, model account or provider configuration is needed for a preview.

## From a fresh clone

1. Change into the directory containing `otto.toml`. In a nested workspace this can be below the repository root.
2. Run `otto pipeline list`. For a delivery workspace, follow the release and lane links in `releases/README.md` and the release records. Replace the sample IDs below with yours.
3. Preview a project first. Then preview its lane to see which other projects share it.

```sh
otto pipeline show delivery release:current
python3 -m otto.dispatch_preview --project project:first
python3 -m otto.dispatch_preview --lane lane:continuing --release release:current
```

A project can also be previewed on its own. Omit the release to select a unique lane across releases. Use its full lane reference or the workspace-relative path to the brief if names collide. A mismatched release stops the preview.

## Read and change the queue

Each JSON entry points back to a line in the original project pack. Edit that project's
`tasks.md` in place, keeping its existing header. For example, a standard table might contain

```md
| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
|---|---|---|---|---|---|
| A-1 Check import | X | — | parser | Run the import fixture | [ ] |
| A-2 Document import | S | A-1 | docs | Verify the example | [ ] |
```

The first row in project `first` has identity `task:first/A-1`. Its route is a local policy label.
The host resolves local dependencies like `A-1` and any prose conditions before work starts.
Compare the original dependency text with the explicit references in the preview.
An empty list of references can still have outstanding conditions. A checked row can still need review.
Preview never claims, launches, approves or closes work.

## For the person running dispatch

Use the project's approved host adapter. If none is installed, stop at preview.
Keep credentials, allowed models, budgets, scheduling, proof commands and start authority local.
Never copy another workspace's reservations, attempts or provider settings into a clone.

- Read the same tables with `otto.dispatch_project.project_cards`. Bind each row to its real scope, dependencies, proof and route. Block unresolved decisions. Compare the selected work with the existing process before enabling starts.
- Use one shared coordinator for all parents in the same authority domain. Start with one authorized project. Expand to independent tasks across the lane only when shared capacity and isolated workspaces have been verified.
- A live parent handles native handoffs. CLI workers use the same reservation and proof rules. Reconcile interrupted attempts and lost replies against the original receipt before retrying.
- Prove the exact head on the current base. A moved base requires explicit authorization for a clean refresh and new proof. Check the same draft against that head. Keep independent findings and the original review limit in the existing queue.
- Drain existing assignments before switching hosts. Keep the old runner disabled for any task claimed by the new one. Pause new starts if custody, proof or review allowance is uncertain.
