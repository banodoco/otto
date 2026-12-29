# Local CLI executor profiles

## Try a new CLI offline

Run this from a scratch directory with the current Otto package on Linux.

```sh
python3 -m otto.executor_conformance init claude-code --from claude-code
python3 -m otto.executor_conformance check claude-code
```

This copies the [Claude Code recipe](../packs/claude-code/executor.toml.in) and its [test cases](../packs/claude-code/conformance.json). No real CLI runs. Use `--from codex` to see separate final and completion events, or omit `--from` and pass `--binary mytool` to start a new pack. Follow [Add a CLI executor](../packs/cli-starter/README.md) for the fixture format, negative controls and offline rendering. To read the same instructions from the installed package, run `python3 -m otto.executor_conformance guide`.

## Enroll a reviewed local installation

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
approved manifest hash. The argv must bind `{model}` and `{effort}`. Bind `{provider}` as well, or explicitly
declare one `fixed_provider` and its identical single entry in `[models]`.
The chosen provider and effort must appear in the mappings. The pinned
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

## A read-only route for Claude Code

In a disposable workspace, use these entries in `model-routing.yaml`. Choose a
model ID and effort the actual account supports. The example uses a placeholder
model. Set the host table name to `[backends.local.executors.claude-code]`,
the binary basename to `claude`, and the scope to `read-only`.

```yaml
default_route: review
defaults_by_role:
  worker: review
routes:
  review:
    model: anthropic/REPLACE-ME
    effort: high
    read_only: true
```

Use the same qualified model in `model-allocation.yaml`. The billing label
identifies the operator's reviewed account. It cannot enforce a spend limit.

```yaml
rails:
  external:
    model: anthropic/REPLACE-ME
    transport: cli
    executor: claude-code
    billing: claude-subscription
preferences:
  review: external
```

Use a disposable workspace and a fresh private directory for this preview.
Set `WORKSPACE`, `PROFILE` and `PRIVATE_DIR` to absolute paths. The dry run
can write appointment state. Keep the output private. It contains the brief.
Run both commands in the same subshell so launch uses the exact files and
state that status inspected, even if your usual shell sets other defaults.

```sh
(
  set -eu
  export OTTO_HOST_PROFILE="$PROFILE"
  export OTTO_MODEL_ROUTING="$WORKSPACE/model-routing.yaml"
  export OTTO_MODEL_ALLOCATION="$WORKSPACE/model-allocation.yaml"
  export OTTO_ROUTING_STATE="$PRIVATE_DIR/state.json"
  otto routing status --routing "$OTTO_MODEL_ROUTING" \
    --allocation "$OTTO_MODEL_ALLOCATION" --workspace "$WORKSPACE" \
    --target local --json
  otto launch --workspace "$WORKSPACE" --role worker --target cli-preview \
    --release 1 --route review --backend local --fallback deny \
    --profile "$PROFILE" --state-dir "$PRIVATE_DIR/appointments" --dry-run --json
)
```

In the first result require `routes.review.selection.executor` to be
`claude-code`. In the second require `ok` to be true, `delivery.status` to be
`dry-run`, `allocation.executor` to be `claude-code`, and `model` to be the exact
qualified model you selected. Stop on any mismatch. A read-only reply alone
cannot claim a role that requires a write.

## Claude Code compatibility

The disabled example targets the [print-mode CLI](https://code.claude.com/docs/en/cli-reference)
and [structured result fields](https://github.com/anthropics/claude-agent-sdk-python/blob/6194733/src/claude_agent_sdk/types.py#L1966-L1995).
Use a version that emits the required terminal reason. The recipe requests no built-in
tools, restricts MCP configuration and disables session persistence. Test the actual
account and effective configuration on a disposable host, including any managed settings.
The example is scoped to a verified non-metered installation. API keys, overage billing,
live watchers and writable role claims require separate arrangements. No machine is
enrolled by copying a pack.
