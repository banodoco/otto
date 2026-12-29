# Local CLI executor profiles

A local executor is opt-in. The host operator installs an executable and
reviews a data-only `otto-cli-executor/1` manifest, including its argv and
its read-only or workspace-write behavior. The profile's scope is the
operator's attestation about that exact manifest and binary; Otto does not
independently sandbox an arbitrary third-party CLI. Use OS isolation when the
CLI's own controls are insufficient. Keep the executable, manifest and their
parent directories under operator control.

Add a CLI rail to the workspace allocation, naming the same executor id and
an exact `provider/model`, effort and scope. In the operator's **absolute**
host-profile path, add the following (replace every example value with the
reviewed local paths and lowercase SHA-256 hashes):

```toml
[backends.local.executors.my-cli]
manifest = "/home/operator/.otto/packs/my-cli/executor.toml"
binary = "/home/operator/.local/bin/my-cli"
manifest_sha256 = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
artifact_sha256 = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
home = "/home/operator/.otto/cli-home/my-cli"
scope = "read-only"
```

The host-profile file must be owned by the operator and private (e.g. mode
0600), and HOME must be an existing operator-owned private directory (e.g.
0700). The profile and directory contents may contain login state: keep them
private and outside the workspace. Explicitly choosing this HOME grants the CLI
access to its contents. Otto does not inherit ambient HOME or API keys for
this path, and prompts and profiles must not embed credentials.

The manifest's id must match the table id, the executable basename must match
its `binary`, and the approved artifact hash must match both its declared hash
and installed executable bytes. The exact manifest bytes must match the
approved manifest hash. The argv must use `{provider}`, `{model}` and
`{effort}`, with mappings for the chosen provider and effort. The pinned
recipe must enforce the profile's stated scope, which must equal the frozen
allocation. No executable is probed during selection or dry run. A version
probe, if declared, runs only after pin validation and live authorization.
The runner supports cold non-metered, non-delegated execution only; a metered
or capability-enabled manifest requires a different supervisor.

Use `otto launch ... --profile /absolute/path/to/host-profile.toml --dry-run`
to validate the selected route and pins without starting the executable. A
normal launch rechecks the appointment, custody fence and allocation permit
before dispatch and after completion. If execution may have started and its
outcome is uncertain, Otto stops instead of replaying on another backend.
The offline example in `tests/test_executor_host.py` builds and runs a toy
CLI from a temporary directory, without contacting any provider.
