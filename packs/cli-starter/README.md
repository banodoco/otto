# Add a CLI executor

## When to use

Use this when a new executable can accept one prompt, finish a bounded turn and return machine-readable evidence. To change the model served by an existing executable, start with the workspace’s routing and allocation. To add a recurring schedule or watch an issue, use the role controller.

## Outcome

Produce two reviewable files in one directory. `executor.toml.in` maps an authorized request to the CLI. `conformance.json` describes what a correct invocation and a failure look like. The contributor can rehearse both offline. The installation stays disabled until an operator approves the exact executable and manifest.

## Inputs

Read this guide from the installed package with `python3 -m otto.executor_conformance guide`. Use `guide --host` to see the operator steps.

Use Linux with Python 3.11 or newer and an Otto build containing `otto.executor_conformance`. Collect the vendor’s headless invocation, exact version output, provider and effort rules, exit codes, and sanitized success and failure output. Keep account data, transcripts and credentials out of the pack.

## Procedure

### 1. Start with a working example

Run the following in a scratch directory. The destination must be new.

```sh
python3 -m otto.executor_conformance init claude-code --from claude-code
python3 -m otto.executor_conformance check claude-code
```

Expect `PASS claude-code offline` and `disabled`. No Claude installation or account is required. The same commands work with `--from codex` for JSONL item and completion events. For a different CLI, start with the smallest example.

```sh
python3 -m otto.executor_conformance init my-cli --binary mytool
python3 -m otto.executor_conformance check my-cli
```

The folder name becomes the executor ID. The binary name can differ. The default starter uses a synthetic provider and install source. Replace both before preparing an installation.

### 2. Edit the recipe and its example together

| Vendor fact | Recipe | Independent fixture |
| --- | --- | --- |
| Headless command | Use an argv array with one token per element. Set `version_argv`. | Supply the exact expected tokens after substitution, excluding the executable. |
| Model, provider and effort | Bind `{model}` and `{effort}`. Map `{provider}` through `[models]`. For a single-provider CLI with no provider flag, declare `fixed_provider` and exactly one identical provider mapping. | Use a fake model ID with a permitted provider and effort. Confirm an unexpected provider fails. |
| Prompt | Use stdin, or one standalone `{prompt_file}` argument with `prompt = "file"`. | In file mode put the literal `{prompt_file}` in the expected argv. The checker supplies a private path. |
| Success | Declare the exit code and final text pointer. For streams, distinguish the only terminal event from a valid final answer. | Supply a JSON object for json, an event array for jsonl or a string for text. Include the expected `final` and any expected usage counts. |
| Failure | Keep ambiguous endings uncertain. Use quota only for a documented typed signal. | Add at least one invalid output under `reject`. Try a truncated stream, an error carrying answer text and two terminal events. |

Claude Code illustrates why the distinction matters. A final result can have subtype `success` and `is_error=true`. The shipped example requires one terminal result, a successful subtype, Boolean false for the error flag and a completed terminal reason. Missing or older fields require a new compatibility check. Codex uses a separate final-answer item and turn completion. Use a sanitized sample from the installed version before relying on either recipe.

### 3. Rehearse both prompt sources

Rerun `check` after every change. It validates the local host profile, uses a disposable executable, and passes a peer message and a check-in reminder through the same runner. It checks final output, usage, prompt delivery, cleanup, a nonzero exit, empty output and the supplied negative cases. A failure identifies the first broken rule. Fix that rule and repeat. If a valid CLI needs a new feature, describe the missing capability with a failing fixture before changing shared code.

These are two synthetic cold prompts. Live routing still requires an authorized role, current generation, claimed wake and checked result for each source. Do not invent a `[delivery]` hook. Its optional resume recipe alone cannot enable session reuse. Leave resume, subagents and metered execution off on this host path.

### 4. Prepare a separate operator review

Replace the install source with a trusted release location. Use a reviewed native executable and the exact installed version line. The following command hashes the executable without running it and refuses to overwrite an existing destination.

```sh
python3 -m otto.executor_conformance render my-cli \
  --binary "$ABSOLUTE_BINARY" --version-line "$EXACT_VERSION" \
  --out "$PRIVATE_DIR/executor.toml"
```

Verify the release independently. Review the two digests, flags, account, tool permissions and billing before enrolling a host. Never set metered to false to work around an unknown charge. For Claude Code, confirm the dedicated account cannot incur unapproved extra usage. A tool restriction in argv does not establish OS isolation.

Use [local executor profiles](../../docs/local-cli-executors.md) for the private profile. Match the ID in the allocation, select a qualified provider/model and explicit effort. Set the same absolute profile path for routing status and launch.

```sh
OTTO_HOST_PROFILE="$PROFILE" otto routing status \
  --routing "$ROUTING" --allocation "$ALLOCATION" \
  --workspace "$WORKSPACE" --target local --json
```

Check the route’s selected executor. Add `--backend local --profile "$PROFILE" --dry-run` to the intended launch. Expect the pinned executor. Stop on fallback or drift. A live test requires separate authority and an isolated workspace. Verify one bounded turn and its redacted receipt before scheduling real work.

## Completion

Submit the two files, the passing command and a failing control with their results. State which installation and wake paths were actually verified. A worker exit or printed reply alone cannot prove appointment redemption, issue publication or a completed reminder. Keep an untested pack disabled.
