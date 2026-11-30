# Find workstreams

Use `otto workstreams` in a workspace to discover its authored procedures without building or installing skills. The command reads the configured agent source through the canonical document reader. It does not import the workspace adapter, traverse records, execute a procedure, or grant permission.

```sh
otto workstreams
otto workstreams --role manager
otto workstreams --role manager --search review
otto workstreams --role manager --all --search review --format xml
otto workstreams --shared --json
```

Role is the filename stem of an actual role document. With a role, the default includes its workstreams and shared workstreams; `--all` adds other roles without losing role context. `--no-shared` excludes shared entries and `--shared` selects only them. An unknown role is an error; no matches is a successful empty result. An invalid document inventory is an error, not an empty result.

Search is case-insensitive, matches word prefixes, requires all distinct terms across filename stem, title, description, When to use and Outcome, and never searches Procedure or Completion. With role context, own, shared and other roles are ordered in that order; within each group exact name/title matches come first, then the number of terms in each field in the order above. Paths break ties. Without role context, only relevance and path order apply.

All formats report the same ordered entries with authoritative checkout-relative paths, descriptions, owners and scope; XML groups the entries by scope when a role is specified. Without a role the XML is flat. No procedure text is emitted. JSON uses a null owner for shared entries. XML uses the role attribute "shared" for shared entries (the scope distinguishes it from any role of that name).

The existing document classifications apply: role siblings under `roles/<role>/`, shared procedures under `shared/workstreams/`, and Otto's own `guidance/workstreams/` layout. References and role definitions are not results. The `skill: true` packaging flag is independent.

For agent selection guidance see [Find a workstream](../guidance/workstreams/find-workstream.md). Other-role results are reference or routing information only. Read the selected document in full and retain the authority of the assigned role and current run.
