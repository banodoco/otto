# AWS worker image (AW-2)

Offline definition of the managed worker's isolated runtime for the AWS CPU
trial. It turns the pinned spec in [`image.toml`](image.toml) into a **pinned
CPU image recipe** (including the browser a proof run needs), **role bindings**
and **startup checks** that refuse a mismatched revision or unassigned access.

This is the AW-2 deliverable: *build the isolated runtime*. It performs no AWS
calls, builds, pushes and runs no image and imports no AWS SDK. The runtime it
describes is exercised for real only at the paid M3 exercise; this module is
what an operator reviews and a worker refuses on before then.

## Usage

```sh
python3 deploy/aws/image/image.py render  --profile astrid-dev
python3 deploy/aws/image/image.py install --profile astrid-dev --home /home/worker
python3 deploy/aws/image/image.py check \
  --profile astrid-dev --home /home/worker \
  --workspace astrid-dev --assignment aw-dev-0001 --generation g1 \
  --grant astrid-dev:aw-dev-0001:g1
```

`render` prints the pinned recipe. `install` prepares a clean home: it writes a
`profile.json` receipt and one pinned file per component under
`.astrid/managed/`. `check` reads the home back and exits `0` when the worker is
eligible for work or `2` with every refusal listed.

## Pinned CPU image spec

`image.toml` names an immutable base (`base` + `base_digest`), pins
`arch = "x86_64"` and `accelerator = "cpu"` and pins four runtime components
per profile — `omp`, the **separately pinned** `watcher`, `patch` and `proof` —
plus the `chromium` browser a proof run needs on the worker (chunk C3). A
floating tag (`:latest`), a range or a channel name is refused (`pin.floating`
for the runtime components, `browser.floating` for the browser); a foreign
architecture or accelerator is refused (`arch.unsupported`,
`accelerator.unsupported`); the worker runs as a non-root account
(`worker_user.unsafe`).

Two profiles are defined: `astrid-dev` and `otto-dev` (the M0/M2 pair — the
same path repeated with only workspace configuration changed).

## Browser and host cap (chunk C3)

A proof run needs a real browser on the worker, so the image installs the
pinned `chromium` (`chromium-browser=<pin>`) instead of reaching for the
owner's machine. The browser is installed and checked like every other
component, so a worker with no browser, or the wrong revision, is refused on
the same `component.missing` / `pin.mismatch` path.

The spec also states the **raised fleet host cap** it is reviewed against
(`host.cap`, currently `8`, raised from `3`). A missing or non-positive cap is
refused (`host.cap_invalid`) and one above the planning ceiling is refused
(`host.cap_exceeded`). The rendered recipe carries
`LABEL org.banodoco.astrid.browser` and `LABEL org.banodoco.astrid.host_cap`.

## Base packages (F8/P1)

`packages` pins the apt packages every profile installs on top of the browser.
`git-lfs` is **required**: a worker must hydrate the real LFS objects a task
references (astrid checkpoints, model archives) rather than commit a pointer
file, so a missing table is refused (`packages.missing`) and a missing or
floating `git-lfs` pin is refused (`packages.lfs_missing`,
`package.floating`). The rendered recipe installs each at its exact pin and
carries `LABEL org.banodoco.astrid.git_lfs_pin`. `git-lfs` is also a
preflighted tool, so a worker whose `git-lfs --version` does not identify it is
refused on the same `tool.version_*` path as `omp` and `uv`.

## Role bindings

The checklist asks for four separated identities. `roles` in `image.toml`
binds them and `validate_roles` refuses a shared identity
(`role.not_separated`), any wildcard action (`role.wildcard`) and any
provisioning or cleanup action on the application task role
(`role.escalated`). Developer sign-ins, personal home directories and provider
master credentials never appear in the image.

## Startup checks

`check_startup` reads the installed receipt and each component file and refuses:

- an absent installation (`install.missing`) or the wrong profile
  (`profile.mismatch`);
- a wrong architecture or accelerator (`arch.mismatch`,
  `accelerator.unsupported`);
- a missing component (`component.missing`) or a revision that differs from the
  pin, in the receipt or on disk (`pin.mismatch`);
- a run that names a workspace the profile does not serve
  (`workspace.mismatch`);
- access the task role was not granted (`binding.unassigned`) and a stale
  holder generation (`binding.stale_generation`).

`check_startup` reads files only. The runtime verification a worker runs before
it accepts work is the `startup.model_routing` command (P3): `sync-omp --check`
proves the worker's OMP `modelRoles` mirror the routing document (no drift) and
writes nothing, so a drifted worker refuses work instead of running on a stale
mirror. `validate_startup` requires exactly that command (`startup.missing`,
`startup.invalid`, `startup.sync_omp_missing`) and `preflight_startup` runs it
through an injected runner, refusing a non-zero exit (`startup.failed`). The
rendered recipe carries `LABEL org.banodoco.astrid.startup_model_routing`.

An empty finding list means the worker may become eligible for work.

## Astrid installer dependency (FQ-1)

The Astrid installer fixture that FQ-1 owns (`Astrid env/install.sh`,
`env/dev/omp-issue.sh` and Otto `tests/fleet/test_astrid_start.py`) is **not
yet in this repository** — FQ-1 is unchecked. AW-2 therefore ships its own
offline profile installer and home fixture as the contract FQ-1's installer
must satisfy: an installation is a `profile.json` receipt plus one pinned file
per component, and the startup check above is the seam. No image is faked and
no Astrid source is vendored.

## Offline guarantee

`MODE == "offline"`. The module imports only the standard library and never
calls AWS or a container runtime. The focused proof in
`tests/aws/test_image.py` installs each profile twice in disposable temporary
homes with sockets blocked and asserts the module source imports no
`boto3`, `botocore`, `subprocess` or `docker`.

## Out of scope

Task operations (`RunTask`/`StopTask`, tokens, pagination) belong to AW-3; stack
provisioning and teardown belong to AW-4; the real image build and the paid
trial belong to M3. This module only describes the runtime, binds its roles and
refuses an unsafe start.
