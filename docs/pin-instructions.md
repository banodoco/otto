# Attach instructions to a pin update

Use this for a change that requires someone to work differently. Name the affected
roles, what to do on the next turn, and how to verify it. For example,

> Orchestrators, check the latest worker receipt before reporting a card as running.
> If a charge is uncertain, keep the hold and give the lead the receipt link.
> Include the lead's response in the next normal report.

## Authoring

- **Otto maintainers** can include `pin-instructions.md` at the root of the Otto
  source tree. Scheduled and manual bumps read it from the exact selected commit.
  Keep the file while the guidance matters to workspaces skipping versions.
  Remove it when the change is part of ordinary practice.
- **Workspace operators** can add a note for a single bump in the optional
  `instructions` input of the pin workflow. Consumer workflows pass this string
  to the reusable workflow. This adds to any shared instructions.
- Use plain text, up to 1,200 UTF-8 bytes combined. Omit credentials and private
  data. The pin PR displays the text and carries `.otto/pin-instructions.json`
  alongside `otto.toml`. A later pin without instructions retires the file.
  Changing only a hold cannot publish a note.

## Reading and acknowledging

Pulse, a role wake, the comms inbox and check-in print pending guidance on stderr
before network reads. The GitHub workflow that prepares the pin sends no messages.
A consumer can deliver a board announcement after merge, including to roles that
have yet to update their checkout. The note grants no new authority.

```sh
otto pin-instructions
otto pin-instructions --for release-19-lead --json
otto pin-instructions --for release-19-lead --actor-session SESSION --ack ID
```

Read from the workspace root. Use the role, optional session and ID from the reminder.
Omit the session for a role-only reminder. Reading never acknowledges. The command
without a role always shows the current note, including after acknowledgement.
Receipts live in the user's local state directory per checkout, role and optional
session. Identical guidance stays acknowledged when the commit advances. Changed
text gets a new ID. A local acknowledgement says nothing about other hosts or
whether the required behavior changed. Verify the effect in normal work evidence.
