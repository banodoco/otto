#!/usr/bin/env bash
# deploy/aws/controller/tick-prelude.sh — the wake's Step 0 pre-admission gate, in one pinned file.
#
# The gate lives in this file instead of inside the rendered wake prompt, so the
# post-launch contract stays inside the fleet's 3,000-byte prompt cap and the gate
# can change without shipping a new prompt. It ships in the SHA-256-pinned,
# immutable controller release bundle
# (`s3://<bucket>/workspace/otto-controller/releases/<sha>/`) next to
# `gh-overlay.sh`. The wake's Step 0 downloads BOTH files from that one prefix into
# a private directory and runs this script only after verifying both digests:
# `deploy.aws.controller.tick.TICK_PRELUDE_SHA256` pins this file's exact bytes and
# the bare `G=` line below pins `gh-overlay.sh`. A wake can therefore never run a
# prelude or an overlay the controller did not ship, and nothing here fetches a
# floating `main`.
#
# Usage:  out="$(tick-prelude.sh astrid)"; eval "$out"            # an astrid-dev wake
#         out="$(tick-prelude.sh repo [workspace])"; eval "$out"  # every other one
#
# `workspace` is the wake's workspace name (`otto`, ...). Wakes launch in `$HOME`, so
# it is how the gate finds that workspace's own checkout and Otto pin.
#
#   stdout  ONLY the shell lines its caller evals: the astrid checkout's pinned
#           interpreter dir first on `PATH` (in *both* modes — a `repo`-mode wake
#           needs the same pinned `otto`), its silent Modal credential and its
#           cwd (both astrid-only). Nothing else is ever written here — stdout is
#           `eval`d by the wake, so every step's own output goes to stderr instead.
#   stderr  one `tick-prelude: ...` line per step, so the tick's own evidence
#           (`OTTO_ACTIVE_WORKERS=<n>`, the adherence record) shows exactly what
#           the gate did — starting with the wake's own disk headroom
#           (`disk free=<N>MiB (pruned=yes|no)`), read before anything else runs.
#           A step that could not do its job prints `tick-prelude: FAULT ...` and
#           the script exits non-zero; the env lines are emitted either way, so a
#           fault never costs the wake its checkout.
#
# Run as the unprivileged worker user; it never needs sudo and refuses to touch
# a git config that is not owned by that user.
set -uo pipefail
# No git in this gate may ever sit on a credential prompt.
export GIT_TERMINAL_PROMPT=0

MODE="${1:-repo}"
WORKSPACE_NAME="${2:-}"
#: Where the wake launched: the first place its own workspace is looked for.
LAUNCH_DIR="$PWD"
HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
TARGET_REPO="banodoco/otto"

#: `G` is the sha256 of the release bundle's `gh-overlay.sh`
#: (`deploy/aws/controller/gh-overlay.sh.sha256`). This file is itself pinned by the
#: controller (`TICK_PRELUDE_SHA256`), so the overlay is pinned through it. Step 0
#: greps this exact line, so keep it bare.
G=0ff95ceda222575678753ecfa4f292a4d7a12c5448f62db2071c062f40e98929

#: The astrid checkout every astrid wake enters, and its pinned interpreter dir.
#: Named up here with the other paths because the disk guard's `git` maintenance
#: (step 0), the checkout step (step 3) and the skills sync (step 4) all use it.
ASTRID_CHECKOUT="$HOME/astrid/astrid-dev"
ASTRID_PINNED="$ASTRID_CHECKOUT.env/otto-pinned"

#: The Otto checkouts a host may keep, in one order shared by the `repo`-mode
#: `PATH` search (step 3) and the skills sync (step 4): the astrid workspace's
#: sibling clone, the home clones, the shared `/opt` mirror, then the local
#: skill-source clone. These are the *generic* candidates: the wake's own
#: workspace, when it declares a pin, always comes first.
OTTO_ROOTS=("$HOME/astrid/otto" "$HOME/otto" "$HOME/otto-hub" /opt/otto \
            "$HOME/.local/share/skill-sources/otto")

FAULTS=0
say()   { printf 'tick-prelude: %s\n' "$*" >&2; }
fault() { printf 'tick-prelude: FAULT %s\n' "$*" >&2; FAULTS=$((FAULTS + 1)); }

[ -d "$HOME" ] || { fault "no HOME to work in"; exit 1; }
mkdir -p "$HOME/.local/bin"

# --------------------------------------------------------------------------- #
# Git-config ownership. Every `git config --global` below must land in a file this
# user owns. A prelude run as root, or a worker home whose global git config is
# root-owned, would write (or be unable to rewrite) a credential-helper wiring the
# unprivileged worker can never repair, so the config is pinned explicitly and the
# credential wiring is skipped, and reported, unless this user owns it.
# --------------------------------------------------------------------------- #
export GIT_CONFIG_GLOBAL="${GIT_CONFIG_GLOBAL:-$HOME/.gitconfig}"
git_config_owned() {
    [ "$(id -u)" -ne 0 ] || return 1
    if [ ! -e "$GIT_CONFIG_GLOBAL" ] && [ ! -L "$GIT_CONFIG_GLOBAL" ]; then
        [ -w "$(dirname -- "$GIT_CONFIG_GLOBAL")" ]
        return
    fi
    [ -f "$GIT_CONFIG_GLOBAL" ] && [ ! -L "$GIT_CONFIG_GLOBAL" ] && [ -O "$GIT_CONFIG_GLOBAL" ]
}

# --------------------------------------------------------------------------- #
# 0. The disk headroom guard. A worker host's root volume is small and shared by
#    every wake on it, and a full root disk is not a slow wake but a dead one: the
#    `98%` / `1016M`-free instance that killed a live worker — a day after an
#    earlier wake's 100% crash — both died exactly here. So the gate's first act
#    is to read `/`'s free space and, **only** below `MIN_FREE_KIB`, drop what is
#    pure re-downloadable weight: the pip/uv/pre-commit/npm/pytest caches and
#    stale scratch dirs under `$SCRATCH`. It never touches a checkout, a `.venv`,
#    `~/.local/state`, or any scratch younger than `SCRATCH_AGE_MIN` minutes, and
#    it can never raise a fault — a prune that cannot run is never worth costing
#    the wake its run. A healthy host pays one `df` (no `find`, no `rm`, no `git`)
#    and gets its `disk free=...` line, so every wake log records its own headroom.
#
#    Two *percentage* thresholds ride on the same one `df`, and they are the
#    opposite of a prune: at or above `DISK_WARN_PCT` the gate prints a compact,
#    bounded `DISK_HYGIENE_REQUIRED` block — `/`'s `df -h` line, the ten largest
#    immediate children of `$HOME` and `$SCRATCH`, and every git worktree with its
#    branch and clean/dirty, pushed/unpushed state — so the *role* sees what is
#    eating the host and makes clearing it its Step 1. At or above `DISK_STOP_PCT`
#    the same block is `DISK_HYGIENE_CRITICAL` and switches the wake to
#    *emergency-cleanup-first* mode: no new feature work, clean finished/merged
#    worktrees, re-measure `df -h /`, and post one `TOOL-FAULT` only if the disk is
#    still that full. It never refuses the wake — a gate that dead-ends the very
#    cleanup it asks for is how a full host stays full forever.
#
#    The gate **never deletes a rebuildable cache or a live worktree on a timer**.
#    `node_modules`, `.remotion`, `.venv`s and active worktrees are exactly what a
#    running test needs, and reclaiming them silently is how a wake loses the
#    environment it was mid-way through. The only things the absolute-headroom
#    prune below ever drops are pure re-downloadable caches and *stale, clean,
#    unleased* scratch — everything else is the waking role's own call.
# --------------------------------------------------------------------------- #
MIN_FREE_KIB="${TICK_PRELUDE_MIN_FREE_KIB:-8388608}"     # 8 GiB of root disk
SCRATCH="${TICK_PRELUDE_SCRATCH_ROOT:-/tmp}"
SCRATCH_AGE_MIN="${TICK_PRELUDE_SCRATCH_AGE_MIN:-120}"
#: Below this many KiB the disk guard raises a structured TOOL-FAULT *after*
#: pruning, so the fleet hears "the disk is still critically full" rather than a
#: silent death. Named here so the threshold and its prose can never drift.
FAULT_FREE_KIB="${TICK_PRELUDE_FAULT_FREE_KIB:-5242880}"   # 5 GiB
#: Root-disk usage at which the gate prints the `DISK_HYGIENE_REQUIRED` block (the
#: waking role's Step 1 is to clear space before starting new work), and the usage
#: at which it prints `DISK_HYGIENE_CRITICAL` and switches to emergency-cleanup-
#: first: no new feature work, clean finished/merged worktrees, and a `TOOL-FAULT`
#: only if that fails to recover the disk. Percentages of `/`, computed from the
#: same one `df -Pk /`.
DISK_WARN_PCT="${TICK_PRELUDE_DISK_WARN_PCT:-70}"
DISK_STOP_PCT="${TICK_PRELUDE_DISK_STOP_PCT:-90}"
# A non-numeric override would make the `-ge` test below error on stderr every
# tick, so a bad value falls back to the default rather than costing the wake a
# clean log. (The gate is fail-soft: it never blocks a wake on its own bookkeeping.)
case "$DISK_WARN_PCT" in '' | *[!0-9]*) DISK_WARN_PCT=70 ;; esac
case "$DISK_STOP_PCT" in '' | *[!0-9]*) DISK_STOP_PCT=90 ;; esac

#: Directories a lease/PID file may live in, and the roots a worktree may be
#: pruned from. A detached worktree is only ever removed when it is unreferenced
#: by **every** live lease/PID *and* has an empty `git status --porcelain`.
LEASE_DIRS=(
    "${TICK_PRELUDE_LEASE_DIR:-$HOME/.local/state/astrid-dispatch}"
    "${TICK_PRELUDE_LEASE_DIR_ALT:-$HOME/.otto}"
    "${TICK_PRELUDE_LEASE_DIR_RUN:-$HOME/.local/state/omp}"
)
WORKTREE_ROOTS=(
    "${TICK_PRELUDE_WORKTREE_ROOT:-$HOME/.local/share/worktrees}"
    "$HOME/worktrees"
)
#: Per-worker environment-dir root. ``agent-setup.sh`` writes ``<card>.env`` dirs
#: here (never a registered git worktree, so the lease-safe scan above cannot see
#: them); each is ~1 GiB and regenerated on demand, so an unreferenced one older
#: than ``SCRATCH_AGE_MIN`` is pure reclaimable weight.
WT_ENV_ROOT="${TICK_PRELUDE_WT_ENV_ROOT:-$HOME/wt}"
# De-duplicate a list of paths in place, preserving order and dropping empties. An
# override equal to a default — or two defaults resolving to the same path — must
# not make a root be scanned twice, which would double-count a dirty checkout's own
# ``.dirty`` stamp within a single tick. Written without ``mapfile`` so it works on
# bash 3.2 (macOS) as well as the Linux hosts that run it.
dedupe_paths_into() {  # <array-name> <paths...>
    local __name="$1"; shift
    local seen="" p
    eval "$__name=()"
    for p in "$@"; do
        [ -n "$p" ] || continue
        case ":$seen:" in *":$p:"*) continue ;; esac
        seen="$seen:$p"
        eval "$__name+=(\"\$p\")"
    done
}
dedupe_paths_into LEASE_DIRS "${LEASE_DIRS[@]}"
dedupe_paths_into WORKTREE_ROOTS "${WORKTREE_ROOTS[@]}"

disk_usage() {
    # One portable read: `df -Pk /` is POSIX (`-P` = one line per filesystem,
    # 1024-byte blocks), its fourth field is what is *available* to this user and
    # its fifth is the capacity a human `df -h` reads. Both the absolute headroom
    # guard (`MIN_FREE_KIB`) and the percentage hygiene report
    # (`DISK_WARN_PCT` / `DISK_STOP_PCT`) come off this one `df`, so a healthy
    # host still pays exactly one `df` and no `du`, `find` or `git`.
    #
    # Prints ``<available KiB> <used %>``. Parsed with builtins only, so a
    # healthy gate never forks a pipe of its own.
    local out line _fs _blocks used avail cap
    out="$(df -Pk / 2>/dev/null)" || return 1
    line="${out#*$'\n'}"                        # drop the one header line
    read -r _fs _blocks used avail cap <<< "${line%%$'\n'*}"
    case "$avail" in
        '' | *[!0-9]*) return 1 ;;
    esac
    cap="${cap%\%}"                             # a POSIX `df` prints `NN%`
    case "$cap" in
        '' | *[!0-9]*)
            # No usable percentage field (an old busybox `df`, or a shim): derive
            # it from the block counts, rounding up exactly as `df` does.
            case "$used" in '' | *[!0-9]*) used=0 ;; esac
            if [ "$((used + avail))" -gt 0 ]; then
                cap=$(( (used * 100 + used + avail - 1) / (used + avail) ))
            else
                cap=0
            fi ;;
    esac
    printf '%s %s\n' "$avail" "$cap"
}

#: Run ``$@`` under a hard ``timeout`` where the platform has one (every Linux
#: worker host and Homebrew's coreutils both do). The hygiene block is bounded
#: work, never the reason a wake stalls, so nothing in it may run unbounded.
bounded() {  # <seconds> <command...>
    local secs="$1"; shift
    if command -v timeout >/dev/null 2>&1; then
        timeout "$secs" "$@"
    else
        "$@"
    fi
}

#: One short, machine-readable line about the git worktree at ``$1``: its branch,
#: whether it is **clean or dirty**, and whether its commits are **pushed**
#: (``pushed``), still local (``unpushed+N``) or on a branch with no upstream at
#: all (``no-upstream``). Everything but the branch name is read in **one** git
#: call (``--porcelain=v2 --branch``) so every worktree in the report is well
#: inside its <2s budget. It never mutates anything.
worktree_note() {  # <path>
    local wt="$1" out head ahead changed pushed
    if out="$(bounded 2 git -C "$wt" status --porcelain=v2 --branch 2>/dev/null)"; then
        head="$(sed -n 's/^# branch.head //p' <<< "$out" | head -n1)"
        ahead="$(sed -n 's/^# branch.ab +\([0-9][0-9]*\) -.*/\1/p' <<< "$out" | head -n1)"
        if grep -q '^[^#]' <<< "$out"; then changed=dirty; else changed=clean; fi
        case "$ahead" in
            '') if grep -q '^# branch.upstream ' <<< "$out"; then pushed=pushed; else pushed=no-upstream; fi ;;
            0) pushed=pushed ;;
            *[!0-9]*) pushed=no-upstream ;;
            *) pushed="unpushed+$ahead" ;;
        esac
    else
        head=?; changed=unknown; pushed=unknown
    fi
    printf '%s branch=%s %s %s' "$wt" "${head:-detached}" "$changed" "$pushed"
}

#: The compact, **read-only** disk-hygiene block a filling root disk gets:
#: ``/``'s `df -h` line, the ten largest immediate children of `$HOME` and
#: `$SCRATCH`, and every git worktree under the worktree roots with its branch and
#: clean/dirty + pushed/unpushed state. It deletes **nothing** — reclaiming space
#: is the waking role's own Step 1 (:data:`DISK_WARN_PCT`), and a warm
#: rebuildable cache is exactly what a live test needs. Every scan is
#: ``timeout``-bounded, so the whole block costs a couple of seconds on a full
#: host and nothing at all on a healthy one.
disk_hygiene_report() {  # <REQUIRED|CRITICAL>
    local severity="$1" root wt
    say "DISK_HYGIENE_${severity} used=${used_pct}% warn=${DISK_WARN_PCT}% stop=${DISK_STOP_PCT}% free=$((free_kib / 1024))MiB"
    # The rule, stated *where the marker is* — the gate's own output is the wake's
    # Step 0 context, so the instruction costs the (byte-capped) wake prompt
    # nothing and only ever appears when there is a disk to clear.
    case "$severity" in
        CRITICAL) say "  ACTION: emergency cleanup only — no new feature work; clean finished/merged git worktrees first, re-measure df -h /, and if still >= ${DISK_STOP_PCT}% post one TOOL-FAULT for this host and stop." ;;
        *) say "  ACTION: Step 1 before new work — push/resolve dead branches and drop finished/merged git worktrees; keep active live-test worktrees warm." ;;
    esac
    say '  NEVER sweep by age: no `find /tmp -mtime ... -delete`, no blind `rm -rf /tmp/wt-*` — a dirty or unpushed tree under /tmp is live work.'
    say '  Before deleting any directory: `git -C <dir> status --porcelain` and `git -C <dir> worktree list`. Keep it if dirty, unpushed or unsure; remove a finished worktree only with `git worktree remove` (no --force).'
    say "  df -h /: $(df -h / 2>/dev/null | tail -n +2 | tr '\n' ';' | sed 's/;[[:space:]]*$//')"
    say "  largest (KiB, top 10 under \$HOME + \$SCRATCH):"
    {
        for root in "$HOME" "$SCRATCH"; do
            [ -d "$root" ] || continue
            bounded 2 du -x -d1 "$root" 2>/dev/null
        done
    } | sort -rn 2>/dev/null | head -n 10 | while IFS=$'\t' read -r sz path; do
        say "    ${sz}KiB ${path}"
    done
    for root in "${WORKTREE_ROOTS[@]}"; do
        [ -d "$root" ] || continue
        for wt in "$root"/*/; do
            wt="${wt%/}"
            [ -e "$wt/.git" ] || continue
            say "  worktree: $(worktree_note "$wt")"
        done
    done
}

#: True when some live lease/PID file references this path (or a directory that
#: contains it). A lease is JSON under one of ``LEASE_DIRS`` carrying the PID it
#: is held for; a PID that is still alive pins its whole subtree, so a running
#: wake's worktree is never touched.
worktree_is_leased() {  # <path>
    local target="$1" f pid d files
    for d in "${LEASE_DIRS[@]}"; do
        [ -d "$d" ] || continue
        # Leases that cannot be listed cannot prove this tree is free either.
        files="$(find "$d" -maxdepth 3 \( -name '*.json' -o -name '*.pid' \) 2>/dev/null)" || return 0
        while IFS= read -r f; do
            [ -f "$f" ] || continue
            # A lease that cannot be read cannot prove this tree is free.
            [ -r "$f" ] || return 0
            # The lease names a path; if that path is this worktree or an ancestor
            # of it, it is referenced and must not be pruned.
            case "$(sed -n 's/.*"path"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$f" | head -n1)" in
                '' ) ;;
                "$target" | "$target"/* ) return 0 ;;
            esac
            case "$(sed -n 's/.*"worktree"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$f" | head -n1)" in
                '' ) ;;
                "$target" | "$target"/* ) return 0 ;;
            esac
            # A held PID that is still alive also pins its subtree.
            pid="$(sed -n 's/.*"pid"[[:space:]]*:[[:space:]]*\([0-9][0-9]*\).*/\1/p' "$f" | head -n1)"
            if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
                case "$f" in *"$target"*|"$target"/*) return 0 ;; esac
            fi
        done <<< "$files"
    done
    return 1
}

#: True only on positive evidence that ``$1`` may be deleted: no lease names it,
#: and a complete, bounded walk found no ``.git`` (a checkout's directory or a
#: linked worktree's file) at any depth. A walk that errors or times out proves
#: nothing, so the path is kept.
scratch_is_disposable() {  # <path>
    local found
    worktree_is_leased "$1" && return 1
    found="$(bounded 10 find "$1" -name .git -print 2>/dev/null)" || return 1
    [ -z "$found" ]
}

#: True only on positive evidence that the worktree is clean: `git status` itself
#: succeeded *and* listed nothing. A status that failed (a corrupt index, a lock,
#: an unreadable tree) proves nothing, so that worktree is kept.
worktree_is_clean() {  # <path>
    local changes
    [ -d "$1" ] || return 1
    changes="$(git -C "$1" status --porcelain --untracked-files=normal 2>/dev/null)" || return 1
    [ -z "$changes" ]
}

#: Remove only detached worktrees that are **both** unreferenced by any live
#: lease/PID **and** clean. A dirty checkout — a wake's in-progress work — and any
#: worktree under an active ``$SCRATCH`` job dir are always left alone. Sets
#: ``PRUNED_WORKTREES`` to the count removed and ``DIRTY_TRACKED`` to a path that
#: stayed dirty across ticks (its ``.dirty`` stamp already existed), so a stuck
#: dirty checkout is reported rather than silently re-scanned forever.
prune_lease_safe_worktrees() {
    PRUNED_WORKTREES=0
    DIRTY_TRACKED=""
    local root wt head
    for root in "${WORKTREE_ROOTS[@]}"; do
        [ -d "$root" ] || continue
        # Discover worktrees by listing the root's immediate children (a plain
        # glob, no `find` at all — BSD find lacks `-printf`, and a shell `find`
        # builtin can shadow the binary) and asking git whether each is a
        # registered worktree. `git rev-parse --is-inside-work-tree` is the
        # canonical test and never touches a directory that is not one.
        for wt in "$root"/*/; do
            wt="${wt%/}"
            [ -d "$wt" ] || continue
            git -C "$wt" rev-parse --is-inside-work-tree >/dev/null 2>&1 || continue
            [ -f "$wt/.git" ] || continue
            # Never touch a checkout living under the scratch root: a wake's live
            # job dir is minutes old and its worktree is in active use.
            case "$wt" in "$SCRATCH"/* ) continue ;; esac
            # Detached only: a named branch may carry unpushed commits.
            head="$(git -C "$wt" symbolic-ref -q --short HEAD 2>/dev/null || true)"
            [ -z "$head" ] || continue
            if worktree_is_leased "$wt"; then
                continue
            fi
            if ! worktree_is_clean "$wt"; then
                # Remember a persistently-dirty checkout: if it was already marked
                # dirty on a previous tick, it is a TOOL-FAULT-worthy stall.
                if [ -f "$wt.dirty" ]; then
                    DIRTY_TRACKED="$wt"
                else
                    : > "$wt.dirty" 2>/dev/null || true
                fi
                continue
            fi
            rm -f "$wt.dirty" 2>/dev/null || true
            # Git's own refusal is final: no `--force`, no filesystem fallback.
            git -C "$wt" worktree remove "$wt" >/dev/null 2>&1 &&
                PRUNED_WORKTREES=$((PRUNED_WORKTREES + 1))
        done
    done
}

prune_disk() {
    # Caches only: each of these holds nothing but re-downloadable or rebuildable
    # bytes, and none is a checkout, an installed interpreter or controller state.
    rm -rf "$HOME/.cache/pip" "$HOME/.cache/uv" "$HOME/.cache/pre-commit" \
           "$HOME/.npm/_cacache" "$HOME/.pytest_cache" 2>/dev/null
    # Stale scratch only, and only these known disposable names: a generic `tmp*`
    # or a role's own `wt-*` may hold unpushed work. `worker-prompt-*` and
    # `glm-home-*` are a worker's DeepSeek/GLM state (one `deepseek-events.jsonl`
    # grew to 5.7 GiB — an observed 5.7 GiB leak). A live wake's own copy is minutes old;
    # a leased one, or one holding a checkout, is kept whatever its age.
    local path
    case "$SCRATCH" in
        '' | /) ;;
        *)
            while IFS= read -r -d '' path; do
                scratch_is_disposable "$path" || continue
                rm -rf -- "$path" 2>/dev/null || true
            done < <(find "$SCRATCH" -mindepth 1 -maxdepth 1 -mmin "+$SCRATCH_AGE_MIN" \
                         \( -name 'astrid-*' -o -name 'pytest-*' \
                            -o -name 'worker-prompt-*' -o -name 'glm-home-*' \) \
                         -print0 2>/dev/null) ;;
    esac
    # Per-worker environment dirs (``$HOME/wt/<card>.env`` — ``basetemp``/``cache``/
    # ``home``/``lifecycle``/``runtime``/``setup.txt``, ~1 GiB each and the real
    # 9 GiB consumer behind `i-0f5b`'s three-tick disk fault — an observed 9 GiB leak).
    # These are never registered git worktrees, so ``prune_lease_safe_worktrees``
    # cannot see them; ``agent-setup.sh`` rebuilds one on demand. A dir goes only
    # when no lease names it, no process mentions it and nothing inside it was
    # written within ``SCRATCH_AGE_MIN`` — ``pgrep`` alone proves no inactivity.
    if [ -d "$WT_ENV_ROOT" ]; then
        local env_dir recent
        while IFS= read -r env_dir; do
            [ -n "$env_dir" ] || continue
            scratch_is_disposable "$env_dir" || continue
            pgrep -f -- "$env_dir" >/dev/null 2>&1 && continue
            recent="$(find "$env_dir" -mindepth 1 -mmin "-$SCRATCH_AGE_MIN" 2>/dev/null)" || continue
            [ -z "$recent" ] || continue
            rm -rf -- "$env_dir" 2>/dev/null || true
        done < <(find "$WT_ENV_ROOT" -mindepth 1 -maxdepth 1 -mmin "+$SCRATCH_AGE_MIN" \
                     -name '*.env' 2>/dev/null)
    fi
    # Lease-safe worktree compaction: only detached, clean, unleased trees.
    prune_lease_safe_worktrees
    # Loose objects and dead worktrees are pure compaction: `gc --auto` only acts
    # above git's own threshold, and neither command can lose a checked-out commit.
    local repo
    for repo in "$ASTRID_CHECKOUT" "$PWD"; do
        [ -d "$repo/.git" ] || continue
        git -C "$repo" gc --auto >/dev/null 2>&1 || true
        git -C "$repo" worktree prune >/dev/null 2>&1 || true
    done
}

if usage="$(disk_usage)"; then
    read -r free_kib used_pct <<< "$usage"
    if [ "$free_kib" -lt "$MIN_FREE_KIB" ]; then
        prune_disk
        # Re-read after the prune; a second `df` that cannot answer keeps the
        # pre-prune numbers rather than losing the line.
        if usage="$(disk_usage)"; then
            read -r free_kib used_pct <<< "$usage"
        fi
        say "disk free=$((free_kib / 1024))MiB (pruned=yes, worktrees=${PRUNED_WORKTREES:-0})"
        # A prune that could not recover the disk is the one disk state worth
        # *faulting* on: the host is about to run a wake it cannot finish. Emit
        # a structured TOOL-FAULT so the fleet hears "still critically full".
        if [ "$free_kib" -lt "$FAULT_FREE_KIB" ]; then
            fault "TOOL-FAULT disk below $((FAULT_FREE_KIB / 1024))MiB after prune (free=$((free_kib / 1024))MiB)"
        fi
    else
        say "disk free=$((free_kib / 1024))MiB (pruned=no)"
    fi
    # The percentage hygiene gate, read off the same `df` as the headroom line.
    # `DISK_HYGIENE_REQUIRED` is information the wake's role acts on (its Step 1);
    # `DISK_HYGIENE_CRITICAL` switches the wake to emergency-cleanup-first — no new
    # feature work, clear finished/merged worktrees, then post one `TOOL-FAULT` only
    # if the disk is still that full. The gate never faults on its own percentage
    # verdict: a full disk must never block the cleanup that frees it. Either block
    # is emitted *after* the absolute-headroom prune above, so it shows the disk as
    # the wake will actually find it.
    if [ "$used_pct" -ge "$DISK_STOP_PCT" ]; then
        disk_hygiene_report CRITICAL
    elif [ "$used_pct" -ge "$DISK_WARN_PCT" ]; then
        disk_hygiene_report REQUIRED
    fi
else
    say "disk free=unknown (pruned=no)"
fi

# A tracked checkout that stayed dirty across two ticks is stuck — a wake died
# mid-edit, or a checkout is pinned — and is worth a structured TOOL-FAULT so it
# is not silently re-scanned forever. The prune above only ever set this for a
# detached worktree it refused to remove; a named-branch checkout is never scanned.
if [ -n "${DIRTY_TRACKED:-}" ]; then
    fault "TOOL-FAULT tracked checkout stayed dirty across ticks: $DIRTY_TRACKED"
fi

# --------------------------------------------------------------------------- #
# 1. The git credential helper: an HTTPS push or `gh pr create` in the wake must
#    never prompt. Before anything is rewritten, a preflight proves that what is
#    about to be replaced is ours: the three managed executables are regular files
#    (never symlinks) owned by this user and carrying the wrapper, and no foreign
#    credential helper is configured. A host that fails it is left exactly as it
#    is and reported. `--replace-all` is not optional — the bootstrap writes this
#    key twice and git refuses to overwrite multiple values with one — and the
#    value is written exactly as `github-worker.py install` reads it back (an
#    empty reset plus the absolute helper).
# --------------------------------------------------------------------------- #
credential_preflight() {
    local helper="$HOME/.local/bin/omp-git-credential" f values line rc
    for f in "$HOME/.local/bin/github-worker.py" "$HOME/.local/bin/gh" "$helper"; do
        [ -e "$f" ] || [ -L "$f" ] || continue
        if [ -L "$f" ] || [ ! -f "$f" ] || [ ! -O "$f" ] ||
           ! grep -q omp-astrid-github "$f"; then
            say "preflight: $f is not a managed wrapper owned by this user"
            return 1
        fi
    done
    values="$(git config --global --get-all credential.https://github.com.helper 2>/dev/null)"
    rc=$?
    [ "$rc" -le 1 ] || { say "preflight: cannot read the global git config"; return 1; }
    while IFS= read -r line; do
        case "$line" in
            '' | "$helper") ;;
            *) say "preflight: a foreign credential helper is configured: $line"; return 1 ;;
        esac
    done <<< "$values"
}

GITHUB_PREFLIGHT=ok
if ! git_config_owned; then
    GITHUB_PREFLIGHT=failed
    fault "git config $GIT_CONFIG_GLOBAL is not owned by this user (or the gate runs as root); left the git config and the wrappers untouched"
elif ! credential_preflight; then
    GITHUB_PREFLIGHT=failed
    fault "credential helper preflight failed; left the git config and the wrappers untouched"
elif git config --global --replace-all credential.https://github.com.helper "" &&
   git config --global --add credential.https://github.com.helper \
       "$HOME/.local/bin/omp-git-credential" &&
   git config --global --replace-all credential.https://github.com.useHttpPath true; then
    say "git credential helper wired"
else
    fault "could not wire the git credential helper"
fi

# --------------------------------------------------------------------------- #
# 2. The GitHub-App `gh` overlay. The host's `gh` is not upstream CLI but the
#    broker wrapper: `gh issue`, read-only `gh api GET`, `gh pr view|list|checks|
#    status|create`. Its one home is `gh-overlay.sh` from this release bundle, and
#    only a copy whose bytes match `G` is ever run. The wrapper is three
#    files — `github-worker.py`, `gh`, `omp-git-credential` — and all three must
#    carry the release's digest, so a half-finished upgrade is repaired.
# --------------------------------------------------------------------------- #
gh_authenticated() {
    [ -x "$HOME/.local/bin/gh" ] && "$HOME/.local/bin/gh" api "/repos/$TARGET_REPO" >/dev/null 2>&1
}

# One file's sha256 — the Ubuntu hosts' coreutils, and `shasum` on a Mac, where
# these tests run.
sha256_file() {
    if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -d' ' -f1
    elif command -v shasum >/dev/null 2>&1; then shasum -a 256 "$1" | cut -d' ' -f1
    else openssl dgst -sha256 "$1" | awk '{print $NF}'
    fi
}

# The overlay sitting beside this prelude — the same release bundle the wake's
# Step 0 downloaded both files from — only when its bytes match the pin. An overlay
# that does not match is never executed, not even for its `--sha256`.
gh_verified_overlay() {
    local overlay="$HERE/gh-overlay.sh"
    [ -f "$overlay" ] || return 1
    [ "$(sha256_file "$overlay" 2>/dev/null)" = "$G" ] || return 1
    printf '%s' "$overlay"
}

# Are all three managed executables exactly the release's wrapper?
gh_overlay_current() {  # <wrapper-sha256>
    local f
    [ -n "$1" ] || return 1
    for f in github-worker.py gh omp-git-credential; do
        f="$HOME/.local/bin/$f"
        [ -f "$f" ] && [ ! -L "$f" ] && [ "$(sha256_file "$f" 2>/dev/null)" = "$1" ] || return 1
    done
}

if [ "$GITHUB_PREFLIGHT" = ok ]; then
    GH_OVERLAY="$(gh_verified_overlay)" || GH_OVERLAY=""
    GH_WRAPPER_SHA="${TICK_PRELUDE_GH_WRAPPER_SHA256:-}"
    if [ -z "$GH_WRAPPER_SHA" ] && [ -n "$GH_OVERLAY" ]; then
        GH_WRAPPER_SHA="$(bash "$GH_OVERLAY" --sha256 2>/dev/null)" || GH_WRAPPER_SHA=""
    fi
    if gh_overlay_current "$GH_WRAPPER_SHA" && gh_authenticated; then
        say "gh overlay already authenticated for $TARGET_REPO"
    elif [ -n "$GH_OVERLAY" ] && say "installing the gh overlay from $GH_OVERLAY" &&
         bash "$GH_OVERLAY" >&2 && gh_overlay_current "$GH_WRAPPER_SHA" && gh_authenticated; then
        say "gh overlay installed and authenticated for $TARGET_REPO"
    elif gh_authenticated; then
        # A stale-but-working ``gh`` must never cost a wake its run — but it is
        # said to be stale, never current.
        say "gh overlay is stale for $TARGET_REPO (kept the installed wrapper)"
    else
        fault "gh is not authenticated for $TARGET_REPO (helper, broker or App permission)"
    fi
fi

# The host's own readback of what is installed, names and digests only: the
# prelude and overlay it ran, the wrapper digest the overlay ships, each installed
# executable's digest, the `gh` that resolves on PATH and the credential helper's
# configured *name* (never a token or a URL). The controller parses this one line
# into its receipt so a wake's host state is evidence, not assumption.
gh_readback() {
    local file sums="" helpers
    for file in github-worker.py:worker_py gh:gh_wrapper omp-git-credential:credential_wrapper; do
        local key="${file##*:}" path="$HOME/.local/bin/${file%%:*}"
        if [ -f "$path" ]; then
            sums="$sums $key=$(sha256_file "$path" 2>/dev/null || echo unreadable)"
        else
            sums="$sums $key=missing"
        fi
    done
    helpers="$(git config --global --get-all credential.https://github.com.helper 2>/dev/null |
        sed -n 's#.*/##p' | tr '\n' ',' | sed 's/,$//')"
    say "readback prelude=$(sha256_file "$HERE/tick-prelude.sh" 2>/dev/null || echo missing) overlay=$(sha256_file "$HERE/gh-overlay.sh" 2>/dev/null || echo missing) wrapper=${GH_WRAPPER_SHA:-unknown}$sums gh_path=$(command -v gh || echo none) helper=${helpers:-none}"
}
gh_readback

# --------------------------------------------------------------------------- #
# 3. The astrid checkout: cwd, pinned interpreter, Modal credential and the
#    expired-permit self-heal. A wake launches in the `home` workspace, so it must
#    enter its own checkout before running `task_dispatch.py`, with the checkout's
#    `otto-pinned` interpreter dir first on `PATH` — the host's system `python3`
#    does not have `otto` importable, which is exactly the `No module named 'otto'`
#    failure this prevents — and the pin check that installs it is idempotent:
#    `otto.toml` names the Otto commit, the installed dist-info records the commit
#    actually built, and only a missing or mismatched pin runs `env/otto-setup.sh`
#    once. The setup runs on that same pinned interpreter, never the host's system
#    one: it installs with a bare `python3 -m pip`, and a Debian/Ubuntu system
#    `python3` is PEP 668 *externally managed*, so an unprefixed run fails the gate
#    with `error: externally-managed-environment` exactly when the pin moves.
#
#    A **non**-astrid workspace skips the checkout step — it has no astrid checkout
#    to enter, and must not be moved into one — but it still needs a pinned `otto`
#    on `PATH`, so the interpreter-dir line is emitted in **both** modes. A *pure*
#    `repo` host (the Chairman, `otto-fleet-ops`) has **no** astrid checkout at all,
#    so `$ASTRID_PINNED` is empty there and the search in the branch below is the
#    only thing that can put its `otto` on `PATH`; `$ASTRID_PINNED` is its *last*
#    resort, not its first.
# --------------------------------------------------------------------------- #

# The pin machinery, shared by **both** modes — the astrid checkout below and the
# `repo`-mode search further down. One workspace's `otto.toml` names the Otto commit
# it runs (`[otto].commit`, read with Python 3.11's `tomllib`), and pip records the
# commit it actually built in the `banodoco_otto` dist-info's `direct_url.json`;
# only a mismatch installs anything, and only a re-read that matches counts.
#
# Two facts the old code got wrong, both verified against the repositories:
#
#   * `banodoco/otto` declares its pin in **`dev/otto.toml`** and has no root
#     `otto.toml` at all; `banodoco/astrid-dev` declares it in a root `otto.toml`.
#     Reading only the root file silently compared nothing on every Otto checkout.
#   * Neither `banodoco/otto` nor `banodoco/otto-hub` has an `env/otto-setup.sh` —
#     unlike `banodoco/astrid-dev`, whose `env/` holds the whole installer family.
#     Installing a pin through that script therefore worked on exactly one of the
#     two workspaces, so the pin is installed directly instead (see
#     `otto_install_pin`), with `env/otto-setup.sh` still preferred when present
#     because it also converges whatever else astrid-dev's workspace needs.
#
#: The repository whose commits a workspace pin names.
OTTO_GIT_URL="${OTTO_GIT_URL:-https://github.com/banodoco/otto.git}"

#: The two places a workspace declares its Otto pin, in precedence order. `dev/` is
#: `banodoco/otto`'s own layout — its `dev/` workspace — and the root
#: file is `banodoco/astrid-dev`'s.
OTTO_PIN_FILES=("dev/otto.toml" "otto.toml")

# A Python with stdlib `tomllib` (3.11+), proven by running it rather than by name.
toml_python() {
    local py
    for py in python3 python3.13 python3.12 python3.11 "$ASTRID_PINNED/bin/python3"; do
        [ "$("$py" -c 'import tomllib; print("tomllib")' 2>/dev/null)" = tomllib ] &&
            { printf '%s' "$py"; return 0; }
    done
    command -v uv >/dev/null 2>&1 || return 1
    py="$(uv python find '>=3.11' 2>/dev/null)" && [ -n "$py" ] && printf '%s' "$py"
}

TOML_PY=""
ensure_toml_python() {
    [ -n "$TOML_PY" ] || TOML_PY="$(toml_python)" || TOML_PY=""
    [ -n "$TOML_PY" ]
}

# `[otto].commit` of the TOML on stdin. Exit 0 prints the 40-hex commit, 1 means
# none is declared, 2 that the file or the declaration is malformed.
otto_pin_grep() {
    "$TOML_PY" -c '
import re, sys, tomllib
try:
    document = tomllib.loads(sys.stdin.buffer.read().decode("utf-8"))
except (UnicodeDecodeError, tomllib.TOMLDecodeError):
    sys.exit(2)
otto = document.get("otto")
if otto is None:
    sys.exit(1)
if not isinstance(otto, dict):
    sys.exit(2)
commit = otto.get("commit")
if commit is None:
    sys.exit(1)
if not (isinstance(commit, str) and re.fullmatch("[0-9a-f]{40}", commit)):
    sys.exit(2)
print(commit)
' 2>/dev/null
}

# Settle `PIN`/`PIN_STATE` from the TOML on stdin; false when it declares nothing.
otto_read_pin() {
    local commit rc
    commit="$(otto_pin_grep)"
    rc=$?
    case "$rc" in
        0) PIN="$commit" PIN_STATE=ok ;;
        1) return 1 ;;
        2) PIN_STATE=malformed ;;
        *) PIN_STATE=unreadable ;;
    esac
}

# One bounded `git fetch origin main` per checkout per run, remembered either way.
OTTO_FETCHED=":" OTTO_UNFETCHED=":"
otto_fetch_main() {  # <checkout>
    case "$OTTO_FETCHED" in *":$1:"*) return 0 ;; esac
    case "$OTTO_UNFETCHED" in *":$1:"*) return 1 ;; esac
    # `.git` first: `git -C` in a plain directory would fetch a parent repository.
    if [ -e "$1/.git" ]; then
        if bounded 30 git -C "$1" fetch --quiet origin main >&2; then
            OTTO_FETCHED="$OTTO_FETCHED$1:"
            return 0
        fi
        say "could not fetch origin main for $1: its local pin is all there is to read"
    fi
    OTTO_UNFETCHED="$OTTO_UNFETCHED$1:"
    return 1
}

# Sets `PIN` (40-hex or empty) and `PIN_STATE` (ok|absent|malformed|unreadable)
# for a checkout. What a *successful* fetch brought back wins — readable however
# far behind or dirty the checkout is; otherwise only the local files are read,
# never an `origin/main` of unknown age. A directory with no pin file is never
# fetched.
otto_resolve_pin() {  # <checkout>
    local checkout="$1" file text declares=0
    PIN="" PIN_STATE=absent
    for file in "${OTTO_PIN_FILES[@]}"; do
        [ -f "$checkout/$file" ] && declares=1
    done
    [ "$declares" = 1 ] || return 0
    ensure_toml_python || { PIN_STATE=unreadable; return 0; }
    if otto_fetch_main "$checkout"; then
        for file in "${OTTO_PIN_FILES[@]}"; do
            text="$(git -C "$checkout" show "FETCH_HEAD:$file" 2>/dev/null)" || continue
            otto_read_pin <<< "$text" && return 0
        done
    fi
    for file in "${OTTO_PIN_FILES[@]}"; do
        [ -f "$checkout/$file" ] || continue
        otto_read_pin < "$checkout/$file" && return 0
    done
    return 0
}

# Move `<checkout>`'s `main` onto the `origin/main` its pin was just read from.
#
# ``repo`` mode resolves the pin from ``FETCH_HEAD``, installs **that** commit, and
# then probes the workspace **as it stands on disk**. `banodoco/otto` moves
# ``[otto].commit`` and the ``dev/`` workspace files in the *same* push, so a
# checkout left one commit behind is judged by the new otto against the old
# workspace: the probe fails ``WORKSPACE_REJECTED`` while the declared pin is
# already installed — the fleet-wide ``PIN_DRIFT,WORKSPACE_REJECTED`` a wake then
# reports for a host that is only behind. So fast-forward the checkout onto the pin
# *before* it is converged and probed, exactly as ``astrid_checkout`` does for the
# astrid checkout.
#
# Only a checkout that is really safe to move is moved: a ``.git`` directory, the
# ``main`` branch, and a clean tracked tree and index. A dirty, diverged or
# other-branch checkout — a wake's own worktree, a host mid-edit — is left exactly
# as it is and said so, never forced. The fetch is the one ``otto_resolve_pin``
# already made for this checkout — ``otto_fetch_main`` remembers it — so a
# pin-declaring directory pays nothing here beyond the move itself.
otto_fast_forward_main() {  # <checkout>
    local checkout="$1" branch before after
    # `.git` first, and `-e` rather than `-d`: `git -C` in a plain directory would
    # move a parent repository, while a linked worktree's `.git` is a file that
    # `git -C` handles — the same test `otto_fetch_main` uses, so exactly the
    # checkouts whose pin was read from `origin/main` are the ones moved.
    [ -e "$checkout/.git" ] || return 0
    branch="$(git -C "$checkout" symbolic-ref -q --short HEAD 2>/dev/null || true)"
    if [ "$branch" != main ]; then
        say "left $checkout as it is (it is on ${branch:-a detached HEAD}, not main)"
        return 0
    fi
    if ! git -C "$checkout" diff --quiet 2>/dev/null ||
       ! git -C "$checkout" diff --cached --quiet 2>/dev/null; then
        say "left $checkout as it is (its tracked tree or index has uncommitted changes)"
        return 0
    fi
    otto_fetch_main "$checkout" || return 0
    before="$(git -C "$checkout" rev-parse HEAD 2>/dev/null || true)"
    if bounded 60 git -C "$checkout" pull --ff-only origin main >&2; then
        after="$(git -C "$checkout" rev-parse HEAD 2>/dev/null || true)"
        if [ "$before" = "$after" ]; then
            say "$checkout is already at origin/main (${after:0:12})"
        else
            say "fast-forwarded $checkout to origin/main (${after:0:12})"
        fi
    else
        say "left $checkout as it is (it cannot fast-forward to origin/main)"
    fi
}

# A declaration that cannot be used is a fault of its own, never "no pin".
otto_pin_unusable() {  # <checkout>
    case "$PIN_STATE" in
        malformed) fault "PIN_MALFORMED: $1 declares an [otto] pin that is not a 40-hex commit" ;;
        unreadable) fault "PIN_UNREADABLE: no Python 3.11+ (tomllib) to read the pin of $1" ;;
        *) return 1 ;;
    esac
}

# Is `<pin>` the commit the `otto-pinned` interpreter really built? Every
# installed `banodoco_otto` record must name it as its VCS `commit_id`.
otto_pin_installed() {  # <pinned> <pin>
    local record found=1
    [ -n "$2" ] || return 1
    for record in "$1"/lib/*/*/banodoco_otto-*.dist-info/direct_url.json; do
        [ -f "$record" ] || continue
        grep -qE "\"commit_id\"[[:space:]]*:[[:space:]]*\"$2\"" "$record" || return 1
        found=0
    done
    return "$found"
}

# The `uv` this host can really use, or nothing. `command -v uv` alone proves
# nothing: a 0-byte (or otherwise silent) `uv` on `PATH` is executable, exits 0 on
# every invocation and installs nothing, so a convergence built on it reads as
# "installed" while the pin never lands — the host sits in `PIN_DRIFT` forever.
# A candidate must be a non-empty executable *and* answer `--version` with `uv`'s
# own banner. Prints the resolved path on stdout; a rejected candidate is one line
# on stderr, so a wake's evidence says which installer it used and why.
otto_usable_uv() {
    local cand
    cand="$(command -v uv || true)"
    [ -n "$cand" ] || return 1
    if [ ! -s "$cand" ] || [ ! -x "$cand" ] || ! "$cand" --version 2>/dev/null | grep -q '^uv '; then
        say "uv at $cand is unusable; falling back to python3/pip"
        return 1
    fi
    printf '%s\n' "$cand"
}

# Build `<pinned>` (once) and install `<pin>` of Otto into it — directly, never
# through an `env/otto-setup.sh` that `banodoco/otto` does not have. Always from a
# git URL, so PEP 610 records the real `commit_id` (a directory install records
# only a path); a checkout standing on `<pin>` serves as that URL, offline. `uv`
# first; `pip` behind it, seeded because a uv venv has none.
#
# Neither installer is trusted on its exit code alone: both branches prove the pin
# landed with `otto_pin_installed` — or the fallback, then `python3`. An installer
# that "succeeds" without installing anything (`uv` at a stale path, an empty stub)
# must never be the reason a host stops converging, so it is stepped over instead.
otto_install_pin() {  # <checkout> <pinned> <pin>
    local checkout="$1" pinned="$2" pin="$3" py="$2/bin/python3" uv spec source="$OTTO_GIT_URL"
    [ -n "$pin" ] || return 1
    uv="$(otto_usable_uv || true)"
    if [ ! -x "$py" ]; then
        say "building the otto interpreter at $pinned"
        if [ -n "$uv" ]; then
            "$uv" venv --quiet --seed --python '>=3.11' "$pinned" >&2 || true
        fi
        if [ ! -x "$py" ]; then
            say "uv did not build $pinned; falling back to python3 -m venv"
            python3 -m venv "$pinned" >&2 || return 1
        fi
    fi
    if [ "$(git -C "$checkout" rev-parse HEAD 2>/dev/null || true)" = "$pin" ]; then
        source="file://$checkout"
    fi
    spec="banodoco-otto @ git+$source@$pin"
    if [ -n "$uv" ]; then
        bounded 600 "$uv" pip install --quiet --reinstall-package banodoco-otto \
            --python "$py" "$spec" >&2 && otto_pin_installed "$pinned" "$pin" && return 0
        say "uv did not install $pin into $pinned; falling back to $py -m pip"
    fi
    "$py" -m pip --version >/dev/null 2>&1 || "$py" -m ensurepip >&2 || return 1
    bounded 600 "$py" -m pip install --quiet --upgrade --force-reinstall "$spec" >&2
}

# --------------------------------------------------------------------------- #
# Tool readiness. A wake that cannot run the Otto its workspace pins must say so,
# in one bounded, non-secret, machine-readable line, never fall through to
# whichever `otto` the host happens to hold (the stale `0.5.0` whose `pulse` verb
# does not exist, the wrong checkout's interpreter) and read as healthy.
#
#   probe    the *actual* executable, as the worker user: it resolves first on
#            `PATH`, it names the declared pin as its installed VCS commit, it has
#            the `settings` and `pulse` verbs, and it loads the workspace root.
#   converge an isolated per-pin environment, built under a per-pin lock and
#            swapped in atomically (`otto-active`) only once the probe passes; the
#            previous link (`otto-prev`) and its environment are kept, so a failed
#            install leaves the last working environment exactly as it was.
#   report   `tick-prelude: TOOL_READINESS_JSON {...}`, which
#            `deploy.aws.controller.tick` binds to the host and slot. It is the
#            one machine marker written on *stdout* (as a `printf` the wake's own
#            `eval` runs): the fleet returns a job's stdout and assistant/status
#            messages, never its stderr, so only stdout can reach the controller.
#            The same JSON is also written to `$OMP_OUT/tool-readiness.json`, which
#            the fleet's `outputs` returns whole, because the fleet keeps only the
#            last 6,000 bytes of stdout and a long job clips the marker off it.
#            It is written once, last, by the EXIT trap `tool_marker`, so a
#            `ready` proof is withdrawn when any other step of the gate faulted
#            after it. Reachability of the host or a clean exit never stands in
#            for any of the above.
# --------------------------------------------------------------------------- #
PIN_LOCK_WAIT="${TICK_PRELUDE_PIN_LOCK_WAIT:-300}"
#: A retired environment is only deleted once it is this old (minutes), so a build
#: another wake is still running is never pruned from under it.
PIN_PRUNE_AGE_MIN="${TICK_PRELUDE_PIN_PRUNE_AGE_MIN:-60}"
#: Why the last convergence did not land (`INSTALL_FAILED` or the validation faults
#: of the build it refused), so the marker names the cause, not just the drift.
CONVERGE_FAULT=""
#: The last `tool_report` verdict, held for the EXIT trap that writes the marker:
#: status, fault code, declared and observed pin, executable, workspace root,
#: sender (`true|false|null`) and the instant it was proven. Empty = nothing proven.
TOOL_MARK_STATUS="" TOOL_MARK_CODE="" TOOL_MARK_DECLARED="" TOOL_MARK_OBSERVED=""
TOOL_MARK_EXEC="" TOOL_MARK_ROOT="" TOOL_MARK_SENDER="null" TOOL_MARK_AT=""

# The workspace root `otto --root` takes: the directory holding the declared pin
# file (`dev/` in `banodoco/otto`, the checkout root elsewhere).
otto_workspace_dir() {  # <checkout>
    local file
    for file in "${OTTO_PIN_FILES[@]}"; do
        [ -f "$1/$file" ] && { dirname -- "$1/$file"; return 0; }
    done
    printf '%s' "$1"
}

# `<value>` cut to 200 characters of a conservative alphabet: nothing in a marker
# can carry a quote, a control character or an unbounded stream.
tool_clean() {
    printf '%s' "$1" | head -c 200 | tr -c 'A-Za-z0-9._/@:+=~, -' '?'
}

tool_json_str() {
    if [ -n "$1" ]; then printf '"%s"' "$(tool_clean "$1")"; else printf 'null'; fi
}

# The commit `<env>`'s installed `banodoco_otto` was built from (PEP 610), or empty.
otto_observed_pin() {  # <env-dir>
    local record commit
    for record in "$1"/lib/*/*/banodoco_otto-*.dist-info/direct_url.json; do
        [ -f "$record" ] || continue
        commit="$(sed -n 's/.*"commit_id"[[:space:]]*:[[:space:]]*"\([0-9a-f]\{40\}\)".*/\1/p' \
            "$record" | head -n 1)"
        [ -n "$commit" ] && { printf '%s' "$commit"; return 0; }
    done
    return 1
}

# Probe `<bin>/otto` against workspace `<root>` (may be empty). Sets `TR_EXEC`,
# `TR_OBSERVED` and `TR_FUNC`: a comma list of what stops it from being used at all
# (empty when it is usable). The pin comparison is the caller's, so a *working but
# drifted* environment can be told apart from a broken one.
tool_probe() {  # <bin-dir> <root>
    local bin="$1" root="$2"
    TR_EXEC="" TR_OBSERVED="" TR_FUNC=""
    if [ -z "$bin" ] || [ ! -x "$bin/otto" ]; then
        TR_FUNC="OTTO_MISSING"
        return 0
    fi
    TR_EXEC="$bin/otto"
    TR_OBSERVED="$(otto_observed_pin "$(dirname -- "$bin")" || true)"
    if [ "$(PATH="$bin:$PATH" command -v otto)" != "$bin/otto" ]; then
        TR_FUNC="${TR_FUNC:+$TR_FUNC,}EXEC_SHADOWED"
    fi
    if ! bounded 60 env PATH="$bin:$PATH" otto settings --help >/dev/null 2>&1; then
        TR_FUNC="${TR_FUNC:+$TR_FUNC,}SETTINGS_UNAVAILABLE"
    elif [ -n "$root" ] &&
         ! bounded 60 env PATH="$bin:$PATH" otto --root "$root" settings >/dev/null 2>&1; then
        TR_FUNC="${TR_FUNC:+$TR_FUNC,}WORKSPACE_REJECTED"
    fi
    if [ -n "$root" ] &&
       ! bounded 60 env PATH="$bin:$PATH" otto --root "$root" pulse --help >/dev/null 2>&1; then
        TR_FUNC="${TR_FUNC:+$TR_FUNC,}PULSE_UNAVAILABLE"
    fi
    return 0
}

# The exact assignment-specific sender profile, judged read-only at second zero.
# Mirrors `otto.engine.board_sender._profile` + `verify_store` (private regular
# owned file under safe directories, the version-1 key set, this host's session,
# an existing readable/writable journal with a `sends` table) using only the
# stdlib, because the wake's `otto` may be the very environment under repair. Exit
# 0 prints nothing; otherwise the one typed reason code, with exit 3 for "no such
# profile" (another source may still be configured) and 4 for any real defect.
sender_profile_check() {  # <assignment> <session|""> <expected-store|""> [workspace-root]
    "$TOML_PY" - "$HOME" "$1" "$2" "$3" "${TICK_PRELUDE_INSTANCE_ID_FILE:-/var/lib/cloud/data/instance-id}" "${4:-}" <<'PY'
import os, re, sqlite3, stat, sys, tomllib
from pathlib import Path
home, name, session, expected, instance_file, ws_root = sys.argv[1:7]
def refuse(code, status=4):
    print(code)
    sys.exit(status)
if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", name):
    refuse("SENDER_ASSIGNMENT_INVALID")
senders_dir = Path(home) / ".config" / "otto" / "board-senders"
file = senders_dir / (name + ".toml")
try:
    info = file.lstat()
except FileNotFoundError:
    resolved = None
    if ws_root:
        pr = Path(ws_root) / "pulse-reviews.toml"
        try:
            if pr.is_file():
                with pr.open("rb") as stream:
                    bindings = tomllib.load(stream).get("bindings") or {}
                if isinstance(bindings, dict) and name not in bindings:
                    try:
                        host_id = Path(instance_file).read_text().strip()
                    except OSError:
                        host_id = ""
                    lane_scope = f"lane:{name[:-len('-orchestrator')]}" if name.endswith("-orchestrator") else ""
                    matches = [
                        bname for bname, bdata in bindings.items()
                        if isinstance(bname, str) and isinstance(bdata, dict)
                        and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", bname)
                        and host_id and bdata.get("session") == host_id
                        and (bdata.get("role") == name or (lane_scope and bdata.get("scope") == lane_scope))
                    ]
                    if len(matches) == 1:
                        resolved = senders_dir / (matches[0] + ".toml")
        except (OSError, UnicodeError, tomllib.TOMLDecodeError):
            resolved = None
    if resolved is None:
        refuse("SENDER_PROFILE_MISSING", 3)
    file = resolved
    try:
        info = file.lstat()
    except FileNotFoundError:
        refuse("SENDER_PROFILE_MISSING", 3)
    except OSError:
        refuse("SENDER_PROFILE_UNREADABLE")
except OSError:
    refuse("SENDER_PROFILE_UNREADABLE")
def safe(meta):
    return meta.st_uid in (0, os.geteuid()) and not meta.st_mode & 0o022
if not stat.S_ISREG(info.st_mode) or not safe(info) or info.st_mode & 0o077:
    refuse("SENDER_PROFILE_UNSAFE")
try:
    for parent in (file.parent, file.parent.parent, file.parent.parent.parent):
        if parent.is_symlink() or not safe(parent.lstat()):
            refuse("SENDER_PROFILE_UNSAFE")
    with file.open("rb") as stream:
        row = tomllib.load(stream)
except (OSError, UnicodeError, tomllib.TOMLDecodeError):
    refuse("SENDER_PROFILE_MALFORMED")
keys = {"version", "session", "repo", "poster", "store"}
if (set(row) != keys or type(row["version"]) is not int or row["version"] != 1
        or not all(isinstance(row[k], str) and row[k] for k in keys - {"version"})):
    refuse("SENDER_PROFILE_MALFORMED")
if row["session"].startswith("i-"):
    try:
        actual = Path(instance_file).read_text().strip()
    except OSError:
        actual = ""
    if actual != row["session"]:
        refuse("SENDER_PROFILE_WRONG_HOST")
elif session and session != row["session"]:
    refuse("SENDER_PROFILE_SESSION_MISMATCH")
store = Path(row["store"])
if expected and expected != row["store"]:
    refuse("SENDER_PROFILE_STORE_CONFLICT")
if not store.is_absolute() or not store.is_file() \
        or not os.access(store, os.R_OK | os.W_OK) \
        or not os.access(store.parent, os.W_OK | os.X_OK):
    refuse("SENDER_STORE_UNAVAILABLE")
try:
    db = sqlite3.connect(store.as_uri() + "?mode=ro", uri=True, timeout=1)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("SELECT operation_id,binding,state,attempt_id,confirmation,evidence FROM sends LIMIT 0")
    finally:
        db.close()
except sqlite3.Error:
    refuse("SENDER_STORE_UNAVAILABLE")
PY
}

# A typed pre-launch refusal on stderr (the evidence channel the controller reads
# back): which assignment, on which host, and why. Emitted *before* the wake does
# any work, so a wrong or absent sender costs seconds rather than a worker budget.
sender_refusal() {  # <assignment> <reason>
    local host
    host="$(cat "${TICK_PRELUDE_INSTANCE_ID_FILE:-/var/lib/cloud/data/instance-id}" 2>/dev/null || hostname 2>/dev/null || true)"
    printf 'tick-prelude: PRELAUNCH_REFUSAL {"kind":"board_sender","binding":%s,"host":%s,"reason":%s}\n' \
        "$(tool_json_str "$1")" "$(tool_json_str "$host")" "$(tool_json_str "$2")" >&2
}

# Can this worker write the board? Sets `TR_SENDER` (true|false|null) and
# `TR_SENDER_FAULT`. `null` only for a host that opted out of board writes
# (`TICK_PRELUDE_BOARD_WRITES=0`).
#
# When the wake names its assignment (`OTTO_LANE_ROLE`, which the controller puts
# on the Step 0 line), ONLY that assignment's own profile counts: a stray profile
# for another assignment proves nothing about this one. Its profile, when present,
# must verify completely; when absent, an absolute writable `OTTO_BOARD_SEND_STORE`
# is the one other supported source, and with neither the wake is refused here, at
# second zero. With no assignment named the gate can only check that *some*
# sender is configured, as before.
tool_sender() {  # [workspace-root]
    local ws_root="${1:-}" store="${OTTO_BOARD_SEND_STORE:-}" profile found=0 assignment="${OTTO_LANE_ROLE:-}" verdict rc=0
    TR_SENDER=true TR_SENDER_FAULT=""
    if [ "${TICK_PRELUDE_BOARD_WRITES:-1}" = 0 ]; then
        TR_SENDER=null
        return 0
    fi
    if [ -n "$assignment" ]; then
        if ! ensure_toml_python; then
            TR_SENDER=false TR_SENDER_FAULT="SENDER_PROFILE_UNVERIFIABLE"
        else
            verdict="$(sender_profile_check "$assignment" "${OTTO_BOARD_SESSION:-}" "$store" "$ws_root")" || rc=$?
            if [ "$rc" = 0 ]; then
                return 0
            elif [ "$rc" = 3 ] && [ -n "$store" ]; then
                :  # no profile for this assignment: the environment store is judged below
            else
                TR_SENDER=false TR_SENDER_FAULT="${verdict:-SENDER_PROFILE_UNVERIFIABLE}"
            fi
        fi
        if [ "$TR_SENDER" = false ]; then
            sender_refusal "$assignment" "$TR_SENDER_FAULT"
            return 0
        fi
    fi
    if [ -n "$store" ]; then
        case "$store" in
            /*) if [ -d "$(dirname -- "$store")" ] && [ -w "$(dirname -- "$store")" ] &&
                   [ ! -d "$store" ] && { [ ! -e "$store" ] || [ -w "$store" ]; }; then
                    return 0
                fi
                TR_SENDER=false TR_SENDER_FAULT="SEND_STORE_UNWRITABLE" ;;
            *) TR_SENDER=false TR_SENDER_FAULT="SEND_STORE_NOT_ABSOLUTE" ;;
        esac
        [ -z "$assignment" ] || sender_refusal "$assignment" "$TR_SENDER_FAULT"
        return 0
    fi
    for profile in "$HOME/.config/otto/board-senders"/*.toml; do
        [ -f "$profile" ] && [ ! -L "$profile" ] && [ -O "$profile" ] && found=1
    done
    if [ "$found" = 0 ]; then
        TR_SENDER=false TR_SENDER_FAULT="OTTO_BOARD_SEND_STORE_MISSING"
    fi
    return 0
}

# Judge the last probe and hold its verdict for `tool_marker`. `failed` raises a structured
# TOOL-FAULT (the script exits non-zero; the wake still has its checkout and env
# lines), `unknown` is only said: nothing was proven either way.
tool_report() {  # <declared-pin> <pin-state> <root>
    local declared="$1" state="$2" root="$3" faults="" status code
    if [ -n "$root" ]; then
        case "$state" in
            malformed) faults="PIN_MALFORMED" ;;
            unreadable) faults="PIN_UNREADABLE" ;;
        esac
        if [ -n "$declared" ] && [ "$TR_OBSERVED" != "$declared" ]; then
            faults="${faults:+$faults,}PIN_DRIFT"
            [ -n "$CONVERGE_FAULT" ] && faults="$faults,$CONVERGE_FAULT"
        fi
        [ -n "$TR_FUNC" ] && faults="${faults:+$faults,}$TR_FUNC"
    fi
    [ -n "${TR_SENDER_FAULT:-}" ] && faults="${faults:+$faults,}$TR_SENDER_FAULT"
    if [ -n "$faults" ]; then
        status=failed code="$faults"
    elif [ -z "$root" ]; then
        status=unknown code="NO_WORKSPACE_ROOT"
    elif [ -z "$declared" ]; then
        status=unknown code="PIN_UNDECLARED"
    else
        status=ready code=""
    fi
    TOOL_MARK_STATUS="$status" TOOL_MARK_CODE="$code" TOOL_MARK_DECLARED="$declared"
    TOOL_MARK_OBSERVED="$TR_OBSERVED" TOOL_MARK_EXEC="$TR_EXEC" TOOL_MARK_ROOT="$root"
    TOOL_MARK_SENDER="${TR_SENDER:-null}" TOOL_MARK_AT="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    case "$status" in
        failed) fault "TOOL-FAULT $(tool_clean "$code") (executable ${TR_EXEC:-none}, declared ${declared:-none}, observed ${TR_OBSERVED:-none})" ;;
        unknown) say "tool readiness unknown: $(tool_clean "$code")" ;;
        *) say "tool readiness ready: $TR_EXEC is $declared" ;;
    esac
}

# The one machine-readable readiness marker, written to STDOUT as a `printf` the
# wake's `eval` runs (stdout is the only stream the fleet hands back). It runs as
# the EXIT trap, after every step: a `ready` verdict is only believed while the
# whole gate stayed clean, so any FAULT raised after `tool_report` withdraws it
# (`PRELUDE_FAULT`) rather than leaving a healthy-looking marker on a faulted
# wake. No verdict at all (the gate died first) writes nothing: absent is unknown.
tool_marker() {
    local status="$TOOL_MARK_STATUS" code="$TOOL_MARK_CODE" json omp_job_sha="" skills_otto="" skills_astrid=""
    [ -n "$status" ] || return 0
    if [ "$status" = ready ] && [ "$FAULTS" -gt 0 ]; then
        status=failed code="PRELUDE_FAULT"
    fi
    # What the wake actually runs on: the worker-side `omp-job` this host holds and
    # the checkout revision each skills sync last installed (its stamp), which is
    # not the checkout's HEAD when a sync was skipped. Empty = not present.
    if [ -f "$HOME/.local/bin/omp-job" ]; then
        omp_job_sha="$(sha256sum "$HOME/.local/bin/omp-job" 2>/dev/null | cut -c1-64)"
    fi
    [ -r "${SKILLS_STATE:-/nonexistent}/otto-skills.sha" ] && skills_otto="$(cat "$SKILLS_STATE/otto-skills.sha" 2>/dev/null)"
    [ -r "${SKILLS_STATE:-/nonexistent}/astrid-skills.sha" ] && skills_astrid="$(cat "$SKILLS_STATE/astrid-skills.sha" 2>/dev/null)"
    json="$(printf '{"status":"%s","declared_pin":%s,"observed_pin":%s,"executable":%s,"workspace_root":%s,"sender_ready":%s,"fault":%s,"checked_at":"%s","otto_skills_revision":%s,"astrid_skills_revision":%s,"omp_job_sha256":%s}' \
        "$status" "$(tool_json_str "$TOOL_MARK_DECLARED")" "$(tool_json_str "$TOOL_MARK_OBSERVED")" \
        "$(tool_json_str "$TOOL_MARK_EXEC")" "$(tool_json_str "$TOOL_MARK_ROOT")" "$TOOL_MARK_SENDER" \
        "$(tool_json_str "$code")" "$TOOL_MARK_AT" "$(tool_json_str "$skills_otto")" \
        "$(tool_json_str "$skills_astrid")" "$(tool_json_str "$omp_job_sha")")"
    printf '%s\n' "printf '%s\\n' 'tick-prelude: TOOL_READINESS_JSON $json'"
    # The fleet returns only the final 6,000 bytes of a job's stdout, so on a long
    # job the line above is clipped off. The same JSON, written to the job's own
    # artifact directory, is what the controller reads back from the fleet's
    # `outputs` instead: it does not move however much the agent prints after this.
    if [ -n "${OMP_OUT:-}" ] && [ -d "$OMP_OUT" ] && [ -w "$OMP_OUT" ] &&
       [ ! -L "$OMP_OUT/tool-readiness.json" ] &&
       printf '%s\n' "$json" > "$OMP_OUT/tool-readiness.json.tmp" 2>/dev/null; then
        mv -f "$OMP_OUT/tool-readiness.json.tmp" "$OMP_OUT/tool-readiness.json" 2>/dev/null || true
    fi
}
trap tool_marker EXIT

# Run `<command...>` under the exclusive lock `<lockfile>`; 75 when it could not be
# had within `PIN_LOCK_WAIT` seconds. `flock` where the host has it, else a bounded
# `mkdir` lock (a stale one — its owner gone — is reclaimed).
with_pin_lock() {  # <lockfile> <command...>
    local lock="$1" waited=0 owner rc
    shift
    if command -v flock >/dev/null 2>&1; then
        ( flock -w "$PIN_LOCK_WAIT" 9 || exit 75; "$@" ) 9>"$lock"
        return
    fi
    until mkdir "$lock.d" 2>/dev/null; do
        owner="$(cat "$lock.d/pid" 2>/dev/null || true)"
        if [ -n "$owner" ] && ! kill -0 "$owner" 2>/dev/null; then
            rm -rf "$lock.d"
            continue
        fi
        [ "$waited" -ge "$PIN_LOCK_WAIT" ] && return 75
        sleep 1
        waited=$((waited + 1))
    done
    printf '%s' "$$" > "$lock.d/pid"
    "$@"
    rc=$?
    rm -rf "$lock.d"
    return "$rc"
}

# Point `<link>` at `<target>` in one rename: a reader sees the old environment or
# the new one, never neither.
atomic_link() {  # <target> <link>
    local tmp="$2.tmp.$$"
    rm -f "$tmp"
    ln -s "$1" "$tmp" || return 1
    mv -Tf "$tmp" "$2" 2>/dev/null && return 0
    rm -f "$2" && mv -f "$tmp" "$2"
}

# Remove retired environments: anything under `<pins>` that neither `otto-active`
# nor `otto-prev` names and that no running build can still be using.
otto_prune_envs() {  # <env-base>
    local base="$1" keep entry
    keep=" $(basename -- "$(readlink "$base/otto-active" 2>/dev/null)") $(basename -- "$(readlink "$base/otto-prev" 2>/dev/null)") "
    while IFS= read -r entry; do
        case "$keep" in *" ${entry##*/} "*) continue ;; esac
        rm -rf "$entry"
    done < <(find "$base/otto-pins" -mindepth 1 -maxdepth 1 -type d -mmin "+$PIN_PRUNE_AGE_MIN" 2>/dev/null)
}

# The locked half of convergence. Re-checks first (a concurrent wake that held the
# lock may already have installed the pin), then builds a fresh directory, proves
# it, and only then swaps `otto-active`. A failed build is deleted and nothing else
# is touched.
otto_converge_locked() {  # <checkout> <pin>
    local checkout="$1" pin="$2" base="$1.env" new ws
    if [ -x "$base/otto-active/bin/otto" ] && otto_pin_installed "$base/otto-active" "$pin"; then
        return 0
    fi
    ws="$(otto_workspace_dir "$checkout")"
    new="$base/otto-pins/$pin-$(date +%s)-$$"
    say "building the otto environment for pin $pin at $new"
    if otto_install_pin "$checkout" "$new" "$pin" && otto_pin_installed "$new" "$pin"; then
        tool_probe "$new/bin" "$ws"
        if [ -z "$TR_FUNC" ]; then
            [ -L "$base/otto-active" ] &&
                atomic_link "$(readlink "$base/otto-active")" "$base/otto-prev"
            atomic_link "otto-pins/${new##*/}" "$base/otto-active" || return 1
            rm -f "$base/otto-pins/.$pin.fault"
            otto_prune_envs "$base"
            return 0
        fi
        say "the new otto environment failed validation ($TR_FUNC); keeping the previous one"
        printf '%s' "$TR_FUNC" > "$base/otto-pins/.$pin.fault"
    else
        say "could not install otto pin $pin; keeping the previous environment"
        printf '%s' "INSTALL_FAILED" > "$base/otto-pins/.$pin.fault"
    fi
    rm -rf "$new"
    return 1
}

# Converge `<checkout>`'s `otto-active` environment onto `<pin>`. Settled hosts pay
# one validation read and no lock; a host that is not settled serializes on a
# per-pin lock. Returns 0 only when `otto-active` is the pin and was proven.
otto_converge() {  # <checkout> <pin>
    local checkout="$1" pin="$2" base="$1.env" rc
    CONVERGE_FAULT=""
    mkdir -p "$base/otto-pins" 2>/dev/null || { say "cannot create $base/otto-pins"; return 1; }
    if [ -x "$base/otto-active/bin/otto" ] && otto_pin_installed "$base/otto-active" "$pin"; then
        say "otto pin $pin is installed ($base/otto-active)"
        return 0
    fi
    with_pin_lock "$base/otto-pins/.$pin.lock" otto_converge_locked "$checkout" "$pin"
    rc=$?
    [ "$rc" = 75 ] && say "timed out waiting for the otto pin lock for $pin"
    if [ "$rc" != 0 ]; then
        CONVERGE_FAULT="$(head -c 100 "$base/otto-pins/.$pin.fault" 2>/dev/null | tr -c 'A-Z_,' '?')"
        [ "$rc" = 75 ] && CONVERGE_FAULT="PIN_LOCK_TIMEOUT"
    fi
    return "$rc"
}

# The residue of a merged records PR — ``records/<...>``, often merged by the very
# PR the last tick opened — is not a dirty checkout. The fleet makes those PRs from
# the astrid checkout itself, so the next wake finds it clean and checked out on
# ``records/<...>``, and ``astrid_checkout``'s ``pull --ff-only origin main`` acts
# on *that* branch: the fast-forward aborts as "Diverging branches can't be
# fast-forwarded" once the branch has moved on, ``astrid_check_behind_origin`` then
# compares the stale worktree ``otto.toml`` against ``FETCH_HEAD:otto.toml``, and
# the host reports ``CHECKOUT_STALE`` / ``WORKSPACE_REJECTED`` for a checkout whose
# pin is already correct — a whole tick of lane work lost
# (`peteromallet/2nd-Renaissance-Man#22`).
#
# Fail closed, and prove it before moving anything: the checkout's tracked tree and
# index must be clean (the same test ``otto_fast_forward_main`` makes), the local
# ``main`` it moves onto must exist, and its ``HEAD`` must **already be an ancestor
# of ``origin/main``** — so every commit it carries is in ``origin/main`` and no
# commit can be abandoned, and the branch itself is left exactly where it was. A
# dirty tree, a detached ``HEAD`` or a branch with a commit ``origin/main`` does not
# have is left exactly as it is, and the caller's own drift check still reports it.
# ``otto_fetch_main`` must have run first: the ancestor proof is about the
# ``origin/main`` just fetched. Returns 0 iff the checkout is on ``main``.
otto_switch_merged_branch_to_main() {  # <checkout>
    local checkout="$1" branch
    branch="$(git -C "$checkout" symbolic-ref -q --short HEAD 2>/dev/null || true)"
    [ "$branch" = main ] && return 0
    # A detached HEAD is not a branch residue, and without a local `main` there is
    # nothing to move onto: say nothing, move nothing, let the caller report what it
    # finds.
    [ -n "$branch" ] || return 1
    git -C "$checkout" show-ref --verify --quiet refs/heads/main || return 1
    if ! git -C "$checkout" diff --quiet 2>/dev/null ||
       ! git -C "$checkout" diff --cached --quiet 2>/dev/null; then
        return 1
    fi
    if ! git -C "$checkout" merge-base --is-ancestor HEAD origin/main 2>/dev/null; then
        return 1
    fi
    if ! git -C "$checkout" checkout --quiet main >&2; then
        say "left $checkout as it is (it cannot check out main from $branch)"
        return 1
    fi
    say "moved $checkout from ${branch} (already in origin/main) back to main"
    return 0
}

astrid_checkout() {
    if [ -d "$ASTRID_CHECKOUT/.git" ]; then
        # Fetch ``origin main`` FIRST, so a fast-forward that cannot apply (a dirty
        # or diverged checkout) still leaves ``origin/main`` — the pin the *remote*
        # actually carries — readable by the drift check below. The old code pulled,
        # said nothing about the failure, then grepped the *stale local*
        # ``otto.toml`` and printed a fake-green ``otto pin <x> is installed`` for a
        # host that could be any number of commits behind.
        otto_fetch_main "$ASTRID_CHECKOUT" || true
        # ...and only then off the residue of a merged records PR: the pull below
        # acts on the branch this checkout is parked on, never on `main` alone.
        otto_switch_merged_branch_to_main "$ASTRID_CHECKOUT" || true
        if bounded 60 git -C "$ASTRID_CHECKOUT" pull --ff-only origin main >&2; then
            :
        else
            say "left $ASTRID_CHECKOUT as it is (dirty or diverged)"
            astrid_check_behind_origin
        fi
    elif bounded 300 git clone https://github.com/banodoco/astrid-dev "$ASTRID_CHECKOUT" >&2; then
        say "cloned $ASTRID_CHECKOUT"
    else
        fault "could not clone $ASTRID_CHECKOUT"
        return
    fi
    otto_resolve_pin "$ASTRID_CHECKOUT"
    if [ "$PIN_STATE" = absent ]; then
        say "no otto pin declared in $ASTRID_CHECKOUT"
    elif otto_pin_unusable "$ASTRID_CHECKOUT"; then
        :
    elif otto_pin_installed "$ASTRID_PINNED" "$PIN"; then
        say "otto pin $PIN is installed"
    elif astrid_repin "$PIN" && otto_pin_installed "$ASTRID_PINNED" "$PIN"; then
        say "re-pinned the otto interpreter"
    elif otto_install_pin "$ASTRID_CHECKOUT" "$ASTRID_PINNED" "$PIN" &&
         otto_pin_installed "$ASTRID_PINNED" "$PIN"; then
        # astrid-dev ships ``env/otto-setup.sh``, but a checkout trimmed by hand or
        # by a partial sync may not — and the pin still has to land. The direct
        # install is the same one every Otto workspace uses.
        say "re-pinned the otto interpreter directly"
    else
        fault "the astrid checkout could not install the otto pin $PIN"
    fi
    # ...and the interpreter is judged **here**, never before the install above.
    astrid_pin_drift
}

# The commit the checkout's own ``otto.toml`` declares — astrid-dev's pin file, at the
# checkout root — or nothing when it declares none or cannot be read. One home for
# "what this checkout itself says", so the setup script below and the drift check can
# never disagree about it.
astrid_local_pin() {  # <checkout>
    local pin
    [ -f "$1/otto.toml" ] || return 0
    ensure_toml_python || return 0
    pin="$(otto_pin_grep < "$1/otto.toml")" || return 0
    printf '%s' "$pin"
}

# astrid-dev's own installer, run on its own pinned interpreter.
#
# ``env/otto-setup.sh`` installs with a bare ``python3 -m pip``, so it has to run on
# the checkout's ``otto-pinned`` interpreter. On Debian/Ubuntu the system ``python3``
# is PEP 668 *externally managed* and refuses the install
# (`error: externally-managed-environment`), so an unprefixed run failed the gate on
# every pin move — the fault two live hosts raised once astrid-dev#5566 pinned
# `156893cab11f`. The ``PATH`` prefix is the activation the setup's own header asks
# for, and the very directory the wake exports to its shell below.
#
# It installs **the pin the checkout's own ``otto.toml`` names** — it takes no pin of
# its own — so it is run for ``<pin>`` only while that file declares ``<pin>``. On a
# checkout a wake left parked on a diverged ``records/*`` branch the local file is
# stale (the ``CHECKOUT_STALE`` fault below), so the setup would spend a whole pip
# install on the old commit and the caller would then repeat it for the real pin: the
# two live hosts that burned exactly that (``banodoco/astrid-dev#5141``, ``#5678``).
# When the file declares anything else, say so and decline; the direct
# ``otto_install_pin`` installs the pin ``origin/main`` names.
astrid_repin() {  # <pin>
    local local_pin
    [ -x "$ASTRID_CHECKOUT/env/otto-setup.sh" ] || return 1
    local_pin="$(astrid_local_pin "$ASTRID_CHECKOUT")"
    if [ "$local_pin" != "$1" ]; then
        say "not running $ASTRID_CHECKOUT/env/otto-setup.sh: its otto.toml pins ${local_pin:-nothing}, not ${1:-nothing}"
        return 1
    fi
    (cd "$ASTRID_CHECKOUT" &&
     PATH="$ASTRID_PINNED/bin:$PATH" bash env/otto-setup.sh) >&2
}

#: ``origin/main``'s own pin, as read by ``astrid_check_behind_origin`` — the commit
#: ``$ASTRID_PINNED`` is then judged against, once ``astrid_checkout`` has tried to
#: install it. Empty when ``origin/main`` could not be read, and on a checkout that
#: fast-forwarded (there the pin in ``$PIN`` *is* ``origin/main``'s).
ASTRID_ORIGIN_PIN=""

# When ``pull --ff-only`` could not fast-forward, the checkout is behind (or
# diverged from) ``origin/main`` and its **local** ``otto.toml`` is then stale, so
# the green path above would be a lie. Compare what ``origin/main`` actually pins
# against the checkout's own pin and raise ``CHECKOUT_STALE`` — the fault about the
# *checkout* — for a host whose local file names another commit; never a fake match,
# so a host left behind by a dirty tree cannot silently run an old Otto. It also keeps
# ``origin/main``'s pin in ``ASTRID_ORIGIN_PIN`` for ``astrid_pin_drift``.
#
# ``PIN_DRIFT`` is deliberately **not** raised here. It is a verdict about
# ``$ASTRID_PINNED``, and this runs *before* ``astrid_checkout`` has installed
# ``origin/main``'s pin — so it accused a host of drift the very next lines converged,
# and the ``PRELUDE_FAULT`` it left behind then withdrew the ``ready`` proof that host
# had really earned (``banodoco/astrid-dev#5141``, ``#5678``, ``RM#22``).
astrid_check_behind_origin() {
    local head_pin="" origin_pin=""
    if otto_fetch_main "$ASTRID_CHECKOUT" && ensure_toml_python; then
        head_pin="$(astrid_local_pin "$ASTRID_CHECKOUT")"
        origin_pin="$(git -C "$ASTRID_CHECKOUT" show FETCH_HEAD:otto.toml 2>/dev/null \
            | otto_pin_grep)"
    fi
    if [ -z "$origin_pin" ]; then
        # ``origin/main`` could not be fetched or names no pin. We cannot prove the
        # host is behind, and a gate that faults on its own bookkeeping would
        # dead-end a wake — so say it, never fault it.
        say "could not verify origin/main in $ASTRID_CHECKOUT to check the pin"
        return
    fi
    ASTRID_ORIGIN_PIN="$origin_pin"
    if [ "$origin_pin" != "$head_pin" ]; then
        fault "CHECKOUT_STALE: $ASTRID_CHECKOUT is behind origin/main (pin ${head_pin:-none} -> $origin_pin)"
    fi
}

# The interpreter verdict, asked **once**, after ``astrid_checkout`` has tried to
# install ``origin/main``'s pin: is ``$ASTRID_PINNED`` really holding the commit
# ``origin/main`` names? A host that converged — the ordinary ``records/*`` residue —
# answers yes and reports nothing beyond whatever the checkout itself was faulted for;
# only one that still does not have it fails closed.
astrid_pin_drift() {
    [ -n "$ASTRID_ORIGIN_PIN" ] || return 0
    otto_pin_installed "$ASTRID_PINNED" "$ASTRID_ORIGIN_PIN" && return 0
    fault "PIN_DRIFT: origin/main pins $ASTRID_ORIGIN_PIN but $ASTRID_PINNED has not installed it"
}

# An expired dispatch permit an earlier turn left behind (`permit-*-turn1.json`)
# silently blocks queue admission for as long as it lies in a scanned directory, so
# quarantine every expired permit **in place** — renamed `<path>.expired.<epoch>`
# with a log line — and leave a live one exactly where it is. Expiry is the
# permit's own JSON expiry instant compared to the real current UTC time — never a
# file mtime, and never the first number that happens to appear in the file: a
# leading `"version": 1` sorts *after* an ISO `expires`, and a compact
# `"issued": "20261220T160000Z"` sorts after a dashed one, so a bare digit-run grep
# both misses genuinely expired permits and moves live ones. The JSON is parsed and
# `expires`/`expires_at`/`expires_utc` is read by name; a permit whose expiry cannot
# be read (not JSON, or no such key) is left alone, so a malformed file can never
# crash the gate.
permit_expired() {
    if command -v python3 >/dev/null 2>&1; then
        python3 -c '
import datetime, json, sys
try:
    data = json.load(open(sys.argv[1], encoding="utf-8"))
except Exception:
    sys.exit(1)
if not isinstance(data, dict):
    sys.exit(1)
now = datetime.datetime.now(datetime.timezone.utc)
for key in ("expires", "expires_at", "expires_utc"):
    raw = data.get(key)
    if not isinstance(raw, str) or not raw.strip():
        continue
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        when = datetime.datetime.fromisoformat(text)
    except ValueError:
        continue
    if when.tzinfo is None:
        when = when.replace(tzinfo=datetime.timezone.utc)
    sys.exit(0 if when <= now else 3)
sys.exit(1)
' "$1" 2>/dev/null
    elif command -v jq >/dev/null 2>&1; then
        jq -e '(.expires // .expires_at // .expires_utc) as $e
               | (($e | type) == "string") and ($e | test("Z$"))
                 and (($e | fromdateiso8601) <= now)' "$1" >/dev/null 2>&1
    else
        return 1
    fi
}

quarantine_expired_permits() {
    local f moved=0
    while IFS= read -r f; do
        [ -f "$f" ] || continue
        if permit_expired "$f"; then
            mv "$f" "$f.expired.$(date +%s)" && moved=$((moved + 1)) && say "expired $f"
        fi
    done < <(find "$HOME/.local/state/astrid-dispatch" "$HOME/astrid" /tmp "$HOME" \
        -maxdepth 3 -name 'permit-*.json' 2>/dev/null)
    say "quarantined $moved expired permit(s)"
}

#: The interpreter dir and checkout this run selected, for the skills sync.
SELECTED_OTTO_BIN="" SELECTED_OTTO_ROOT=""

if [ "$MODE" = "astrid" ]; then
    SELECTED_OTTO_BIN="$ASTRID_PINNED/bin"
    astrid_checkout
    # The astrid interpreter is installed by `astrid_checkout` (or its own setup
    # script) in place, so it is only *proven* here, never replaced: its readiness
    # is judged against the pin the checkout declares, whatever that step reported.
    astrid_root=""
    if [ -d "$ASTRID_CHECKOUT" ]; then
        otto_resolve_pin "$ASTRID_CHECKOUT"
        astrid_root="$(otto_workspace_dir "$ASTRID_CHECKOUT")"
    else
        PIN="" PIN_STATE=absent
    fi
    tool_probe "$ASTRID_PINNED/bin" "$astrid_root"
    tool_sender "$astrid_root"
    tool_report "$PIN" "$PIN_STATE" "$astrid_root"
    quarantine_expired_permits
    if [ -d "$ASTRID_CHECKOUT" ]; then
        printf 'export PATH=%q\n' "$ASTRID_PINNED/bin:$PATH"
        # Read only when unset and the reader is really installed, and never echoed:
        # the caller's own shell performs the read, so no token ever transits this
        # script's stdout.
        printf '%s\n' 'export MODAL_PROXY_TOKEN="${MODAL_PROXY_TOKEN:-$([ -x ~/.omp/agent/omp-secret ]&&~/.omp/agent/omp-secret modal 2>/dev/null)}"'
        printf 'cd %q\n' "$ASTRID_CHECKOUT"
    fi
else
    say "workspace mode '$MODE': no astrid checkout to enter"
    # Every *other* workspace — the Otto Lead, an orchestrator, the Chairman,
    # Astrid Marketing, an RM — enters no astrid checkout, but it still runs the
    # `otto` verbs: `otto pulse` is the wake's own read of its boards, `otto check`
    # its own conformance read and `otto board …` the same install. The host's Otto
    # is the workspace's **own** pinned venv — ``env/install.sh`` builds
    # ``<checkout>.env/otto-pinned`` and ``env/otto-setup.sh`` installs the
    # ``otto.toml`` pin into it, the same ``<checkout>.env/otto-pinned`` name astrid
    # mode exports above — with a plain ``.venv`` beside it as the name a bare ``uv
    # venv`` gives the identical install. So the search below tries that pair for
    # the cwd and for every Otto checkout root, and only then falls back to
    # ``$ASTRID_PINNED``: a *pure* ``repo`` host has no astrid checkout, so the pin
    # alone would find nothing and leave its ``otto`` verbs missing — the gap this
    # branch closes. Only a directory that really holds an executable ``otto`` is
    # printed (a ``PATH`` entry resolving to nothing would hide the gap again), the
    # choice is logged to stderr where a wake's own evidence is read, and a host the
    # pin has not reached emits no ``PATH`` line at all rather than a broken one.
    otto_bin_dir="" otto_root_dir="" otto_tried="" otto_own=0
    # The wake's **own** workspace first — its launch dir, then the checkout its
    # workspace name points at. One that declares a pin is the answer, whatever
    # interpreters other checkouts already hold.
    own_roots=("$LAUNCH_DIR")
    case "$WORKSPACE_NAME" in
        '' | .* | *[!A-Za-z0-9._-]*) ;;
        *) own_roots+=("$HOME/astrid/$WORKSPACE_NAME" "$HOME/$WORKSPACE_NAME") ;;
    esac
    for otto_root in "${own_roots[@]}"; do
        otto_resolve_pin "$otto_root"
        if [ "$PIN_STATE" != absent ]; then
            otto_root_dir="$otto_root"; otto_own=1; break
        fi
    done
    # Otherwise the generic candidates: every ``otto-pinned`` interpreter, across
    # **every** root before any generic ``.venv``; failing that, the first checkout
    # that declares a pin file and can be built (the Otto workspace itself has only
    # ``dev/otto.toml``).
    if [ -z "$otto_root_dir" ]; then
        for otto_root in "$LAUNCH_DIR" "${OTTO_ROOTS[@]}"; do
            otto_tried="${otto_tried:+$otto_tried, }$otto_root.env/otto-pinned/bin/otto"
            if [ -x "$otto_root.env/otto-pinned/bin/otto" ]; then
                otto_root_dir="$otto_root"; break
            fi
        done
    fi
    if [ -z "$otto_root_dir" ]; then
        for otto_root in "$LAUNCH_DIR" "${OTTO_ROOTS[@]}"; do
            if [ -f "$otto_root/dev/otto.toml" ] || [ -f "$otto_root/otto.toml" ]; then
                otto_root_dir="$otto_root"; break
            fi
        done
    fi
    otto_converged=1 otto_pin="" otto_pin_state=absent otto_ws=""
    if [ -n "$otto_root_dir" ]; then
        SELECTED_OTTO_ROOT="$otto_root_dir"
        otto_ws="$(otto_workspace_dir "$otto_root_dir")"
        otto_resolve_pin "$otto_root_dir"
        otto_pin="$PIN" otto_pin_state="$PIN_STATE"
        if [ "$otto_pin_state" = ok ]; then
            # Onto the pin `origin/main` just declared, before it is converged and
            # the workspace on disk is probed against it: a checkout left behind by
            # the push that moved both the pin and the workspace files would
            # otherwise be rejected as a stale workspace.
            otto_fast_forward_main "$otto_root_dir"
            if otto_converge "$otto_root_dir" "$otto_pin"; then
                otto_bin_dir="$otto_root_dir.env/otto-active/bin"
            else
                otto_converged=0
            fi
        elif [ "$otto_pin_state" != absent ]; then
            otto_converged=0
        fi
        # What a host already holds comes next, but only ever as a *flagged*
        # fallback: the probe below judges it against the declared pin.
        if [ -z "$otto_bin_dir" ]; then
            for otto_prior in "$otto_root_dir.env/otto-active" "$otto_root_dir.env/otto-pinned"; do
                [ -x "$otto_prior/bin/otto" ] && { otto_bin_dir="$otto_prior/bin"; break; }
            done
        fi
    fi
    # Only then a generic ``.venv/bin/otto`` (a bare ``uv venv`` install).
    if [ -z "$otto_bin_dir" ]; then
        for otto_root in "$LAUNCH_DIR" "${OTTO_ROOTS[@]}"; do
            otto_venv="$otto_root/.venv"
            otto_tried="${otto_tried:+$otto_tried, }$otto_venv/bin/otto"
            if [ -x "$otto_venv/bin/otto" ]; then
                otto_bin_dir="$otto_venv/bin"; break
            fi
        done
    fi
    # Last resort — the astrid pin alone, for a *pure* ``repo`` host with no
    # workspace otto of its own.
    if [ -z "$otto_bin_dir" ] && [ -x "$ASTRID_PINNED/bin/otto" ]; then
        otto_bin_dir="$ASTRID_PINNED/bin"
    fi
    # Prove whatever was found against the declared pin and workspace before it is
    # trusted. A pin-declaring workspace never runs on an executable that fails the
    # probe: that is how a stale `0.5.0` (no `pulse`, wrong pin) read as healthy.
    # An executable that works but is not the pin (the previous environment after
    # a failed install) is kept and flagged; one that does not work is refused.
    tool_probe "$otto_bin_dir" "$otto_ws"
    tool_sender "$otto_ws"
    otto_usable=1
    [ -n "$TR_FUNC" ] && otto_usable=0
    if [ -n "$otto_bin_dir" ] && [ "$otto_pin_state" != absent ] && [ "$otto_usable" = 0 ]; then
        say "refusing $otto_bin_dir/otto for $otto_root_dir: $TR_FUNC"
        otto_bin_dir=""
    fi
    if [ -n "$otto_bin_dir" ]; then
        SELECTED_OTTO_BIN="$otto_bin_dir"
        printf 'export PATH=%q\n' "$otto_bin_dir:$PATH"
        if [ "$otto_converged" = 1 ]; then
            say "otto on PATH from $otto_bin_dir"
        else
            say "otto on PATH from $otto_bin_dir, which is NOT the pin $otto_root_dir declares"
        fi
    else
        say "no pinned otto at any of $otto_tried, $ASTRID_PINNED/bin/otto: otto verbs may be missing on PATH"
    fi
    tool_report "$otto_pin" "$otto_pin_state" "$otto_ws"
fi

# --------------------------------------------------------------------------- #
# 4. Default skills sync. Every host keeps the Astrid and Otto agent skills in
#    ``~/.omp/agent/skills`` so a wake's own OMP discovers them without the wake
#    building anything. Two workspaces publish into that one directory:
#    ``$ASTRID_CHECKOUT`` (``banodoco/astrid-dev``) for ``astrid-dev-*`` plus the
#    Otto built-ins it inherits, and the Otto checkout's ``dev`` workspace
#    (``banodoco/otto``, its ``dev/`` workspace) for ``otto-*`` —
#    ``otto-dev-*``, ``otto-chairman``, ``otto-sense-check`` and the rest. Each is
#    rebuilt only when its ``git HEAD`` moves, recorded in a stamp under
#    ``$SKILLS_STATE``, so a settled host pays two file reads and a
#    symlink probe and rebuilds nothing. The whole step is fail-soft: a missing or
#    read-only checkout is a warning, never a fault, so skills can never cost a
#    wake its run.
# --------------------------------------------------------------------------- #
SKILLS_DEST="${TICK_PRELUDE_SKILLS_DEST:-$HOME/.omp/agent/skills}"
SKILLS_STATE="${TICK_PRELUDE_SKILLS_STATE:-$HOME/.local/state/omp}"

#: The Otto checkout whose ``dev`` workspace publishes the ``otto-*`` skills: the
#: one this run selected, else the first generic candidate with a
#: ``dev/otto.toml``. None present is simply a skip.
OTTO_CHECKOUT="${TICK_PRELUDE_OTTO_ROOT:-}"
if [ -z "$OTTO_CHECKOUT" ]; then
    for otto_candidate in ${SELECTED_OTTO_ROOT:+"$SELECTED_OTTO_ROOT"} "${OTTO_ROOTS[@]}"; do
        if [ -f "$otto_candidate/dev/otto.toml" ]; then
            OTTO_CHECKOUT="$otto_candidate"
            break
        fi
    done
fi

# The builders run on a pinned interpreter when there is one, so the host's system
# ``python3`` — which may not import Otto at all — is never used. Astrid's skills
# take astrid's own interpreter; Otto's take the one this run put on ``PATH``.
skills_python() {
    local bin
    for bin in "$ASTRID_PINNED/bin" ${SELECTED_OTTO_BIN:+"$SELECTED_OTTO_BIN"}; do
        [ -x "$bin/python3" ] && { printf '%s' "$bin/python3"; return; }
    done
    command -v python3
}

skills_otto() {
    local bin
    for bin in ${SELECTED_OTTO_BIN:+"$SELECTED_OTTO_BIN"} "$ASTRID_PINNED/bin"; do
        [ -x "$bin/otto" ] && { printf '%s' "$bin/otto"; return; }
    done
    command -v otto
}

# A checkout's HEAD, read without forking ``git`` in the common case so the cached
# path costs two file reads rather than two processes: ``.git/HEAD`` names a ref
# (whose loose file holds the sha) or a raw sha (detached), and ``.git`` itself is
# a ``gitdir:`` pointer in a worktree or submodule. A packed ref — the disk guard's
# ``git gc --auto`` can pack one — has no loose file, so ``git rev-parse`` is the
# fallback. Prints nothing when the checkout is not a repository.
checkout_head() {  # <checkout>
    local git_dir="$1/.git" head ref sha
    if [ -f "$git_dir" ]; then
        read -r _ _ git_dir < "$git_dir" || true
    fi
    if [ -r "$git_dir/HEAD" ]; then
        read -r head < "$git_dir/HEAD" || true
        case "$head" in
            ref:*)
                ref="${head#ref: }"
                if [ -r "$git_dir/$ref" ]; then
                    read -r sha < "$git_dir/$ref" || true
                    printf '%s' "$sha"
                    return
                fi ;;
            '') ;;
            *)  printf '%s' "$head"; return ;;
        esac
    fi
    git -C "$1" rev-parse HEAD 2>/dev/null || true
}

# A destination is only "installed" once it holds at least one symlink; an empty
# or wiped directory never satisfies the cache test, so a rebuild follows.
dest_has_links() {
    local entry
    for entry in "$SKILLS_DEST"/*; do
        [ -L "$entry" ] && return 0
    done
    return 1
}

# Cached iff the stamp still names this checkout's HEAD and the destination is
# populated: the two conditions together mean nothing was rebuilt and nothing
# needs to be.
skills_settled() {  # <stamp> <head>
    [ -n "$2" ] && [ -r "$1" ] &&
        [ "$(cat "$1" 2>/dev/null)" = "$2" ] && dest_has_links
}

# Drop ``$SKILLS_DEST/<name>`` for every generated package ``name``. Astrid and
# Otto both publish the inherited Otto built-ins (``otto-chairman`` ...), and the
# installer refuses to re-point a link another workspace owns, so the incoming
# workspace clears its own names first — and only ever a symlink.
skills_clear_names() {  # <generated-skills-dir>
    local entry name
    [ -d "$1" ] || return 0
    for entry in "$1"/*; do
        name="${entry##*/}"
        [ -L "$SKILLS_DEST/$name" ] && rm -f "$SKILLS_DEST/$name"
    done
    return 0
}

SKILLS_ASTRID=skip
SKILLS_OTTO=skip

sync_astrid_skills() {
    if [ ! -d "$ASTRID_CHECKOUT" ]; then
        say "skills astrid=skip (no checkout at $ASTRID_CHECKOUT)"
        return
    fi
    local head python
    head="$(checkout_head "$ASTRID_CHECKOUT")"
    if skills_settled "$SKILLS_STATE/astrid-skills.sha" "$head"; then
        SKILLS_ASTRID=cached
        return
    fi
    python="$(skills_python)"
    if [ -z "$python" ] || [ ! -x "$python" ]; then
        say "skills astrid=skip (no python3 to build the skills)"
        return
    fi
    if ! ( cd "$ASTRID_CHECKOUT" && "$python" scripts/astrid_dev.py skills build ) >&2; then
        say "skills astrid=skip (build failed; read-only or missing otto)"
        return
    fi
    mkdir -p "$SKILLS_DEST"
    skills_clear_names "$ASTRID_CHECKOUT/.generated/skills"
    if ( cd "$ASTRID_CHECKOUT" &&
         "$python" scripts/astrid_dev.py skills install --destination "$SKILLS_DEST" ) >&2; then
        if [ -n "$head" ]; then
            mkdir -p "$SKILLS_STATE"
            printf '%s\n' "$head" > "$SKILLS_STATE/astrid-skills.sha"
        fi
        SKILLS_ASTRID=ok
    else
        say "skills astrid=skip (install failed; left the destination as it was)"
    fi
}

sync_otto_skills() {
    if [ -z "$OTTO_CHECKOUT" ] || [ ! -f "$OTTO_CHECKOUT/dev/otto.toml" ]; then
        say "skills otto=skip (no otto checkout)"
        return
    fi
    local head otto
    head="$(checkout_head "$OTTO_CHECKOUT")"
    if skills_settled "$SKILLS_STATE/otto-skills.sha" "$head"; then
        SKILLS_OTTO=cached
        return
    fi
    otto="$(skills_otto)"
    if [ -z "$otto" ] || [ ! -x "$otto" ]; then
        say "skills otto=skip (no otto command to build the skills)"
        return
    fi
    if ! ( cd "$OTTO_CHECKOUT" && "$otto" --root dev skills build ) >&2; then
        say "skills otto=skip (build failed; read-only or missing otto)"
        return
    fi
    mkdir -p "$SKILLS_DEST"
    skills_clear_names "$OTTO_CHECKOUT/dev/.generated/skills"
    if ( cd "$OTTO_CHECKOUT" &&
         "$otto" --root dev skills install --destination "$SKILLS_DEST" ) >&2; then
        if [ -n "$head" ]; then
            mkdir -p "$SKILLS_STATE"
            printf '%s\n' "$head" > "$SKILLS_STATE/otto-skills.sha"
        fi
        SKILLS_OTTO=ok
    else
        say "skills otto=skip (install failed; left the destination as it was)"
    fi
}

sync_astrid_skills
# The otto-* skills are built from this checkout, and an Astrid wake only ever
# pulled the Astrid one: move it first (clean `main` only, as for the pin), or the
# skills stay frozen at whatever it last held and read back as `cached`.
[ -n "$OTTO_CHECKOUT" ] && [ -f "$OTTO_CHECKOUT/dev/otto.toml" ] && otto_fast_forward_main "$OTTO_CHECKOUT"
sync_otto_skills
say "skills astrid=$SKILLS_ASTRID otto=$SKILLS_OTTO"

# --------------------------------------------------------------------------- #
# 5. The fleet model catalog's newer Bedrock entries. A worker host renders
#    `~/.omp/agent/models.yml` from somewhere else — the instance bootstrap merges
#    its own `cloud-models.json` into it, `omp-models-apply` converges it on the
#    published catalog bundle — and every rendering made before a given model
#    entered the catalog leaves a file that lists its predecessor and not it.
#    Routing that runs on the newer id then has no model at all on such a host: the
#    `astrid-initiative-lead` TOOL-FAULT on `i-0f2ef7ee60661fde4` was Opus 5.6
#    missing while only Opus 5.5 was catalogued. The gate therefore converges each
#    missing entry itself, by cloning its predecessor's block — the block's own
#    lines verbatim, at its own indentation, in either the converged YAML or the
#    bootstrap's JSON — under the new id and display name.
#
#    `ensure_model NEW BASE NEW_NAME BASE_NAME` is the one reusable helper: it adds
#    exactly one cloned entry, idempotently. A settled host — the overwhelming case
#    — pays one `grep -q`: no write, no temp file, no second fork, and its
#    `models <NEW>=present` line. The clone runs the one time it is needed, into a
#    `mktemp` beside the catalog, and is swapped in with `mv` only once a reader
#    that can parse the file agrees the entry is really listed — so the catalog is
#    never half-written and never loses its `0600`. A missing catalog, no base block
#    to clone, or a patch no reader accepts is a `say` line, never a fault: a wake
#    must never lose its run to a model catalog.
#
#    Today the gate ensures the one Opus 5.6 entry the fleet's `model-routing.yaml`
#    route `opus` names, cloned from its 5-5 predecessor. Adding another is one
#    `ensure_model` call, never a new fork of this step.
# --------------------------------------------------------------------------- #
MODELS_YML="${TICK_PRELUDE_MODELS_YML:-$HOME/.omp/agent/models.yml}"

# The clone: the BASE entry's own lines — its id line through the line before its
# next sibling, so the block keeps its exact indentation in either spelling — with
# only the id and the display name rewritten. Exit 0 patched, 3 no BASE id line,
# 4 no sibling to place the clone before; an unpatched stream is emitted for 3 and
# 4 and the caller throws it away.
models_clone() {  # <catalog> <base> <new> <base-name> <new-name>
    awk -v old="$2" -v new="$3" -v oldname="$4" -v newname="$5" '
        # Literal substitutions: the ids are full of dots, so no regex is in play.
        function swap(line,   out, at) {
            out = ""
            while ((at = index(line, old)) > 0) {
                out = out substr(line, 1, at - 1) new
                line = substr(line, at + length(old))
            }
            return out line
        }
        function rename(line,   out, at) {
            out = ""
            while ((at = index(line, oldname)) > 0) {
                out = out substr(line, 1, at - 1) newname
                line = substr(line, at + length(oldname))
            }
            return out line
        }
        # A model id line in either spelling: `    - id: <id>` or `"id": "<id>"`.
        function is_id(line,   rest) {
            match(line, /^[[:blank:]]*/)
            rest = substr(line, RLENGTH + 1)
            return rest ~ /^(-[[:blank:]]+)?("?id"?)[[:blank:]]*:/
        }
        function indent(line) { match(line, /^[[:blank:]]*/); return RLENGTH }
        {
            if (copying == 0) {
                if (found == 0 && is_id($0) && index($0, old)) {
                    found = 1; copying = 1; at = indent($0); n = 1; block[1] = $0
                }
                print
                next
            }
            if (is_id($0) && indent($0) == at) {
                for (i = 1; i <= n; i++) {
                    line = block[i]
                    if (line ~ /^[[:blank:]]*(-[[:blank:]]+)?("?name"?)[[:blank:]]*:/) line = rename(line)
                    print swap(line)
                }
                copying = 0
                print
                next
            }
            block[++n] = $0
            print
        }
        END { if (copying == 1) exit 4; if (found == 0) exit 3 }
    ' "$1"
}

# The one reader this gate has for the catalog — PyYAML, which parses the converged
# YAML and the bootstrap's JSON alike. It proves the patched file parses *and* lists
# the wanted model, prints nothing, writes nothing, and stands down (success) on a
# host with no `yaml` module: the clone above is already structural, and a readerless
# host must never be told its catalog is broken.
models_lists() {  # <catalog> <model-id>
    command -v python3 >/dev/null 2>&1 || return 0
    python3 -c '
import sys
try:
    import yaml
except ImportError:
    sys.exit(0)
try:
    catalog = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
except Exception:
    sys.exit(1)
providers = catalog.get("providers") if isinstance(catalog, dict) else None
if not isinstance(providers, dict):
    sys.exit(1)
listed = []
for block in providers.values():
    models = block.get("models") if isinstance(block, dict) else None
    if isinstance(models, list):
        listed += [m.get("id") for m in models if isinstance(m, dict)]
sys.exit(0 if sys.argv[2] in listed else 1)
' "$1" "$2" >/dev/null 2>&1
}

# Ensure exactly one catalog entry: NEW cloned from BASE, idempotently. A settled
# host pays one `grep -q`; a missing BASE or an unreadable patch is a `say` line.
ensure_model() {  # <new> <base> <new-name> <base-name> <label>
    local new="$1" base="$2" new_name="$3" base_name="$4" label="${5:-$1}"
    if [ ! -f "$MODELS_YML" ]; then
        say "models $label=skip (no $MODELS_YML)"
    elif grep -qF -- "$new" "$MODELS_YML"; then
        say "models $label=present"
    elif ! grep -qF -- "$base" "$MODELS_YML"; then
        say "models $label=skip (no $base entry to clone)"
    else
        local models_tmp
        models_tmp="$(mktemp "$MODELS_YML.new.XXXXXX" 2>/dev/null)" || models_tmp=""
        if [ -z "$models_tmp" ]; then
            say "models $label=skip (cannot write beside $MODELS_YML)"
            return 0
        fi
        models_clone "$MODELS_YML" "$base" "$new" "$base_name" "$new_name" >"$models_tmp"
        case "$?" in
            0)
                if models_lists "$models_tmp" "$new"; then
                    chmod 600 "$models_tmp"
                    if mv -f "$models_tmp" "$MODELS_YML"; then
                        models_tmp=""
                        say "models $label=added (cloned $base)"
                    else
                        say "models $label=skip (could not replace $MODELS_YML)"
                    fi
                else
                    say "models $label=skip (the clone does not read back)"
                fi ;;
            3) say "models $label=skip (no $base id line in $MODELS_YML)" ;;
            4) say "models $label=skip (no entry after $base to clone before)" ;;
            *) say "models $label=skip (could not clone $base)" ;;
        esac
        [ -z "$models_tmp" ] || rm -f "$models_tmp"
    fi
}

# The one entry the fleet's routing names beyond the 5-5 baseline: route `opus`
# clones its own 5-5 predecessor, so a catalog that lists only the 5-5 baseline
# gains Opus 5.6, and a settled catalog pays one `grep`.
ensure_model "us.anthropic.claude-opus-5-6" "us.anthropic.claude-opus-5-5" \
    "Claude Opus 5.6" "Claude Opus 5.5" "opus-5-6"

# --------------------------------------------------------------------------- #
# 6. The Vertex federation token script: the `gcp` provider's token command
#    (`~/.omp/agent/vertex-env/bin/python ~/.omp/agent/vertex-token.py`). The
#    instance bootstrap writes it with a direct IMDSv2 `credential_source` that
#    signs the GCP STS `GetCallerIdentity` handshake as the host's own instance
#    role. The cutover routes that handshake through the dedicated,
#    zero-permission `OttoVertexFederationRole` instead: the script first
#    *assumes* that role — resolving this host's own account id and calling role
#    name at run time, so no account id is ever baked into this release — exports
#    the session as environment credentials (which `google.auth.aws` prefers over
#    the metadata source) and strips the IMDSv2 url from the in-memory config, so
#    the assumed role is the only identity on that path. A host where the role
#    does not exist yet — every host until the AWS admin creates it — falls back
#    to the direct IMDSv2 handshake, so the cutover never disrupts a live
#    `HostRole` worker.
#
#    A settled host — the overwhelming case — pays one `grep` for the upgraded
#    script's own sentinel and stops there; the script is rewritten (0700, written
#    beside its target and swapped in with `mv`, so it is never part-written) only
#    when that sentinel is absent. The step is fail-soft: a non-Linux host, a host
#    with no federation config, an unwritable directory or unreadable bytes is a
#    `say` line, never a fault, so a wake never loses its run to it. Nothing is
#    ever written to stdout, so the eval contract holds exactly.
# --------------------------------------------------------------------------- #
VERTEX_TOKEN_PY="${TICK_PRELUDE_VERTEX_TOKEN_PY:-$HOME/.omp/agent/vertex-token.py}"
VERTEX_FEDERATION_JSON="${TICK_PRELUDE_VERTEX_FEDERATION_JSON:-$HOME/.omp/agent/vertex-federation.json}"
#: The sentinel line the upgraded script carries; its presence is the fast path.
VERTEX_TOKEN_MARKER="otto-vertex-federation-role-v1"

# The upgraded script's bytes, in one heredoc so this gate is their single home
# (pinned, with the rest of this file, by `deploy.aws.controller.tick.TICK_PRELUDE_SHA256`).
write_vertex_token() {  # <dest>
    cat >"$1" <<'OTTO_VERTEX_TOKEN'
#!/usr/bin/env python3
"""Short-lived Vertex access for the Mycelial OMP identity. Invoke only from OMP.

Sentinel (OttoVertexFederationRole chaining): otto-vertex-federation-role-v1

On EC2 the host's own instance role only signs the GCP STS `GetCallerIdentity`
handshake. This script first tries to chain into the zero-permission
`OttoVertexFederationRole` (whose trust is conditioned on the AWS principal tag
`otto-gcp-vertex=true`) and, only if that role cannot be assumed, falls back to
the direct IMDSv2 credential source -- so the cutover is zero-downtime.
"""
import configparser,json,os,pathlib,subprocess,sys,tempfile,time
if sys.stdout.isatty():
    raise SystemExit('Pass the token only to Oh My Pi.')
base=pathlib.Path(__file__).resolve().parent
FEDERATION_ROLE=os.environ.get('OTTO_VERTEX_FEDERATION_ROLE_NAME') or 'OttoVertexFederationRole'
def _aws(*args):
    """Run the AWS CLI with nothing on stdout/stderr; ``None`` when it is absent."""
    try:
        return subprocess.run(('aws',)+args,capture_output=True,text=True)
    except OSError:
        return None
def assumed_role_env():
    """The OttoVertexFederationRole session as env credentials, or ``None``.

    The account id and calling role name are resolved at run time, so no account
    id is baked into this script. Any failure -- the role not created yet, this
    host's principal untagged, or no CLI -- returns ``None`` and the caller keeps
    the direct IMDSv2 identity.
    """
    who=_aws('sts','get-caller-identity','--output','json')
    if who is None or who.returncode:
        return None
    try:
        ident=json.loads(who.stdout)
    except ValueError:
        return None
    account=ident.get('Account')
    parts=(ident.get('Arn') or '').split('/')
    caller=parts[1] if len(parts)>=3 else (parts[-1] if parts else 'host')
    if not account:
        return None
    got=_aws('sts','assume-role',
             '--role-arn','arn:aws:iam::%s:role/%s'%(account,FEDERATION_ROLE),
             '--role-session-name','otto-vertex-%s'%caller,
             '--duration-seconds','3600','--output','json')
    if got is None or got.returncode:
        return None
    try:
        creds=json.loads(got.stdout)['Credentials']
        return {'AWS_ACCESS_KEY_ID':creds['AccessKeyId'],
                'AWS_SECRET_ACCESS_KEY':creds['SecretAccessKey'],
                'AWS_SESSION_TOKEN':creds['SessionToken'],
                'AWS_REGION':'us-east-1'}
    except (ValueError,KeyError):
        return None
def issue():
    from google.auth import aws
    from google.auth.transport.requests import Request
    for name in ('AWS_ACCESS_KEY_ID','AWS_SECRET_ACCESS_KEY','AWS_SESSION_TOKEN','AWS_DEFAULT_REGION'):
        os.environ.pop(name,None)
    os.environ['AWS_REGION']='us-east-1'
    assumed=None
    if sys.platform=='darwin':
        parser=configparser.RawConfigParser()
        parser.read(pathlib.Path.home()/'.aws/credentials')
        for k in ('aws_access_key_id','aws_secret_access_key'):
            os.environ[k.upper()]=parser['omp-fleet'][k]
    elif sys.platform=='linux' and pathlib.Path.home()==pathlib.Path('/home/ec2-user'):
        assumed=assumed_role_env()
        if assumed:
            os.environ.update(assumed)
    else:
        raise ValueError('This identity is not configured.')
    config=json.loads((base/'vertex-federation.json').read_text())
    if assumed:
        # Drop the metadata source from the config we hand google-auth: env
        # credentials already win, and removing the url makes the assumed role
        # the only identity this path can possibly present.
        source=config.get('credential_source')
        if isinstance(source,dict):
            source.pop('url',None)
            source.pop('imdsv2_session_token_url',None)
    creds=aws.Credentials.from_info(config,scopes=['https://www.googleapis.com/auth/cloud-platform'])
    creds.refresh(Request())
    if not creds.token:raise RuntimeError('No grant')
    return creds.token
def local_grant():
    # OMP resolves the command even when an unrelated model is selected.
    # Cache only on the Mac. The EC2 role gets its own fresh grant per job.
    if sys.platform!='darwin':return issue()
    path=base/'.vertex-access'
    if path.exists() and not path.is_symlink() and path.stat().st_mode & 0o077==0:
        if 0<=time.time()-path.stat().st_mtime<2400:
            return path.read_text().strip()
    token=issue()
    with tempfile.NamedTemporaryFile(mode='w',dir=base,delete=False) as f:f.write(token)
    os.replace(f.name,path)
    return token
if __name__=='__main__':
    try:print(local_grant())
    except Exception as e:sys.exit('Vertex federation failed ('+type(e).__name__+'). Check the AWS identity and Google trust policy.')
OTTO_VERTEX_TOKEN
}

if [ "$(uname -s)" != "Linux" ]; then
    say "vertex-token=skip (not Linux)"
elif [ ! -f "$VERTEX_FEDERATION_JSON" ]; then
    say "vertex-token=skip (no $VERTEX_FEDERATION_JSON)"
elif grep -qF -- "$VERTEX_TOKEN_MARKER" "$VERTEX_TOKEN_PY" 2>/dev/null; then
    say "vertex-token=up-to-date"
else
    vertex_tmp="$(mktemp "${VERTEX_TOKEN_PY}.new.XXXXXX" 2>/dev/null)" || vertex_tmp=""
    if [ -z "$vertex_tmp" ]; then
        say "vertex-token=skip (cannot write beside $VERTEX_TOKEN_PY)"
    else
        if write_vertex_token "$vertex_tmp" && chmod 700 "$vertex_tmp" &&
           mv -f "$vertex_tmp" "$VERTEX_TOKEN_PY"; then
            vertex_tmp=""
            say "vertex-token=upgraded (OttoVertexFederationRole chaining)"
        else
            say "vertex-token=skip (could not replace $VERTEX_TOKEN_PY)"
        fi
        [ -z "$vertex_tmp" ] || rm -f "$vertex_tmp"
    fi
fi

# --------------------------------------------------------------------------- #
# 7. The instance bootstrap's own setup state, read (never written) so the fleet
#    can tell a *broken host* from a broken wake. `~/.astrid/.astrid-linux-setup`
#    is the bootstrap's own record; when it half-finished, every wake on that box
#    runs against a machine missing packages, a checkout or a credential, and the
#    failure is invisible — a setup fault is not a job failure, so the wake just
#    stops working with nothing on the board to say why.
#
#    This step only *reads* it and prints one structured line to stderr:
#
#      tick-prelude: astrid-setup-state status=<ok|failed|absent> stage=<...> \
#                    exit=<...> rev=<...>
#
#    `ok` is a record that says the setup succeeded, `failed` is a record whose own
#    exit/status says it did not, and `absent` is no record at all — three
#    different things, kept apart so a host that never bootstrapped is never
#    reported as one that failed. A record whose fields cannot be read prints
#    `failed` with whatever stage and exit it does name: silence about a file that
#    exists is worse than an imprecise reading, and no setup state can be mistaken
#    for "fine". The parsing is the gate's one Python reader, on the pinned
#    interpreter when there is one — never a second, drifting copy elsewhere.
#
#    The step can never fault the tick and never writes anything: it is one file
#    read, and the controller's tick adapter is the one home for what the
#    line means (a new failure alerts once, the same one reminds only after 24h,
#    a return to `ok` notices once, and an unreachable host alerts not at all).
# --------------------------------------------------------------------------- #
ASTRID_SETUP_FILE="${TICK_PRELUDE_SETUP_FILE:-$HOME/astrid/.astrid-linux-setup}"
ASTRID_SETUP_MARKER="tick-prelude: astrid-setup-state"

astrid_setup_state() {  # <file>
    # One reader, tolerant on purpose: a key named `stage`/`status`/`exit`/`rev`
    # (space-separated `key=value`, `key: value`, `KEY=value` or tab-separated —
    # `grep -E` spells tab as a literal tab, so a `\t` in a pattern never silently
    # matches `t`), a shell `export KEY=value`, or a JSON object's own keys. The
    # *last* assignment for a key wins, because a log appends.
    python3 - "$1" <<'OTTO_SETUP_STATE' 2>/dev/null
import json, re, sys

KEY = {
    "stage": ("stage", "phase", "step"),
    "status": ("status", "state", "result"),
    "exit": ("exit", "exit_code", "code", "rc"),
    "rev": ("rev", "revision", "commit", "sha"),
}
OK = {"ok", "success", "succeeded", "complete", "completed", "done", "true", "0"}
BAD = {"failed", "failure", "error", "errored", "incomplete", "false"}


def assignments(text):
    """`(key, value)` pairs, last one per key, from `key=value` / `key: value`."""
    found = {}
    pattern = re.compile(r"^[ \t]*(?:export[ \t]+)?([A-Za-z_][A-Za-z0-9_-]*)[ \t]*[:=][ \t]*(.+?)[ \t]*$")
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = pattern.match(line)
        if match:
            found[match.group(1).lower()] = match.group(2).strip().strip('"').strip("'")
    return found


def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except OSError:
        return None
    fields = assignments(text)
    try:
        loaded = json.loads(text)
    except ValueError:
        loaded = None
    if isinstance(loaded, dict):
        for key, value in loaded.items():
            if not isinstance(value, (str, int, float)):
                continue
            fields.setdefault(str(key).lower(), str(value))
    return fields


def pick(fields, names):
    for name in names:
        value = fields.get(name)
        if value:
            return value
    return ""


path = sys.argv[1]
fields = read(path)
if fields is None:
    print("status=absent stage=- exit=- rev=-")
    sys.exit(0)

raw = pick(fields, KEY["status"]).lower()
if raw in OK:
    status = "ok"
elif raw in BAD:
    status = "failed"
elif raw:
    status = "failed"
else:
    # No status key at all: a record that names no outcome has not told us its
    # setup succeeded, so it reads as failed rather than as an absent file.
    status = "failed"
stage = pick(fields, KEY["stage"]) or "-"
code = pick(fields, KEY["exit"]) or "-"
rev = pick(fields, KEY["rev"]) or "-"
print("status=%s stage=%s exit=%s rev=%s" % (status, stage, code, rev))
OTTO_SETUP_STATE
}

if [ "${TICK_PRELUDE_SKIP_SETUP_STATE:-}" = "1" ]; then
    :   # an explicit opt-out for a caller that has its own reader
elif command -v python3 >/dev/null 2>&1; then
    setup_fields="$(astrid_setup_state "$ASTRID_SETUP_FILE")"
    case " $setup_fields " in
        *" status="*) say "astrid-setup-state $setup_fields" ;;
        *) say "astrid-setup-state status=absent stage=- exit=- rev=-" ;;
    esac
    # A record that says `failed` but whose own `stage=skills` this very tick
    # reports as healthy is stale: the bootstrap writes the record once and no
    # later successful run replaces it, so a host
    # that recovered keeps re-reporting the 20 Dec failure every 24h. Clear it
    # once the skills step it names has actually succeeded this tick; a record
    # still describing a genuinely failed stage is left exactly as it is.
    if [ "$SKILLS_ASTRID" = "ok" ] || [ "$SKILLS_ASTRID" = "cached" ]; then
        case "$setup_fields" in
            *"stage=skills"*|*"stage=-"*)
                if [ -f "$ASTRID_SETUP_FILE" ]; then
                    rm -f "$ASTRID_SETUP_FILE" 2>/dev/null || true
                fi ;;
        esac
    fi
else
    # No interpreter to read the record with: say so, and never guess a verdict
    # from a file this gate could not parse.
    say "astrid-setup-state status=absent stage=- exit=- rev=- (no python3 to read $ASTRID_SETUP_FILE)"
fi

# --------------------------------------------------------------------------- #
# 8. The OMP `modelRoles` bindings the fleet's subagents run on. A worker host's
#    `~/.omp/agent/config.yml` is rendered by the instance bootstrap and then
#    converged by `omp-models-apply`; a host whose `modelRoles:` block predates a
#    role the fleet now delegates to leaves that role unset, and OMP silently
#    serves it from its own heavy default instead — the expensive, invisible
#    version of a routing miss the catalog step (5) already guards against for a
#    *missing model*. The Chairman's read-only `scout` fan-out is exactly such a
#    delegation: `task`/`smol`/`slow`/`designer` are the roles OMP resolves a
#    subagent's model from, and a fleet that intends them to run on the cheap
#    DeepSeek rail must say so on the host.
#
#    The step is **strictly additive** and idempotent: it adds only the keys that
#    are missing, never rewrites one the host already configured (an operator's
#    own binding wins outright), and it leaves every other key — `retry:`,
#    `default`, `vision`, the `S`/`T`/`web`/`X` route keys — exactly as written.
#    A host whose config carries **no** `modelRoles:` block at all — which is what
#    the instance bootstrap renders (`retry:\n  enabled: false\n  modelFallback:
#    false\n`) and therefore what every fresh EC2 box has — is not skipped: the
#    block is **appended**, never invented at the top, so the very host the fix is
#    for is the one that gains the bindings.
#    It is guarded on the catalog the binding names: a host whose `models.yml`
#    does not define the `modal-deepseek-nf` / `DeepSeek-V4.1-1216` pair gets a
#    `say` line and no write, because binding a role to a model the host cannot
#    serve is worse than leaving OMP's own default in place.
#
#    Parsing is stdlib-only, so it works on a host with no PyYAML — the same
#    assumption step 5's `models_lists` deliberately avoids making a hard one.
#    The reader is line-based because the file it edits is a rendered document
#    whose other keys (a large one-line `retry.fallbackChains` map) a naive
#    round-trip would reformat; a line edit touches only the lines it owns. The
#    write goes to a `mktemp` beside the config and is swapped in with `mv` once
#    the result still names `modelRoles:` and `retry:` — so the file is never
#    half-written, and its mode is preserved.
# --------------------------------------------------------------------------- #
OMP_CONFIG_YML="${TICK_PRELUDE_CONFIG_YML:-$HOME/.omp/agent/config.yml}"

# The model every missing role is bound to, and the catalog pair that must exist
# before the binding is offered. Named here so the prose above and the binding
# can never drift apart.
ROLE_MODEL="modal-deepseek-nf/deepseek-ai/DeepSeek-V4.1-1216:high"
ROLE_PROVIDER="modal-deepseek-nf"
ROLE_MODEL_ID="DeepSeek-V4.1-1216"

if [ ! -f "$OMP_CONFIG_YML" ]; then
    say "modelRoles=skip (no $OMP_CONFIG_YML)"
elif ! grep -qF -- "$ROLE_PROVIDER" "$MODELS_YML" 2>/dev/null \
        || ! grep -qF -- "$ROLE_MODEL_ID" "$MODELS_YML" 2>/dev/null; then
    say "modelRoles=skip (no $ROLE_PROVIDER/$ROLE_MODEL_ID in $MODELS_YML)"
elif command -v python3 >/dev/null 2>&1; then
    # The writer is a *function*, never a here-document nested inside
    # `$( ... )`. macOS `/bin/bash` is 3.2, whose parser mis-lexes a
    # here-document inside a command substitution: the program below carries
    # apostrophes (this file's own prose), which 3.2 reads as an unbalanced
    # shell quote and refuses the whole script with `syntax error near
    # unexpected token`. A function body is parsed once, at top level, so 3.2
    # and 5.x read it identically — the same shape as `astrid_setup_state`.
    otto_model_roles() {
        python3 - "$OMP_CONFIG_YML" "$ROLE_MODEL" 2>&1 <<'OTTO_MODEL_ROLES'
import re, sys

path, model = sys.argv[1], sys.argv[2]
#: The one block whose missing keys this step fills. Every role the fleet
#: delegates to resolves through it; `default`/`vision` belong to the operator.
MANAGED = ("task", "smol", "slow", "designer")

try:
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
except OSError as exc:
    print("skip (cannot read %s: %s)" % (path, exc))
    sys.exit(3)

lines = text.splitlines()
starts = [index for index, line in enumerate(lines)
          if re.match(r"^['\"]?modelRoles['\"]?[ \t]*:", line)]
if len(starts) > 1:
    print("skip (modelRoles named %d times in %s)" % (len(starts), path))
    sys.exit(3)
if not starts:
    # No block at all — the instance bootstrap's own render. Append it whole,
    # after the file's existing last line, never in the middle of a section. The
    # existing bytes are preserved verbatim; only a missing trailing newline is
    # added, so `retry:` and everything around it reads back exactly as it was.
    if "retry:" not in text:
        print("skip (no modelRoles: block in %s)" % path)
        sys.exit(3)
    # OMP's own render indents `modelRoles` children by two spaces; match it, so
    # the appended block is the same document the merge path writes.
    body = "".join("  %s: %s\n" % (role, model) for role in MANAGED)
    appended = text if text.endswith("\n") or not text else text + "\n"
    updated = appended + "modelRoles:\n" + body
    try:
        with open(path + ".new", "w", encoding="utf-8") as handle:
            handle.write(updated)
    except OSError as exc:
        print("skip (cannot write beside %s: %s)" % (path, exc))
        sys.exit(3)
    print("added %s" % ", ".join(MANAGED))
    sys.exit(0)

start = starts[0]
# The block's own child indentation, taken from its first content line; a block
# with no children falls back to OMP's own two-space form.
indent, end = 2, len(lines)
for cursor in range(start + 1, len(lines)):
    line = lines[cursor]
    if not line.strip():
        continue
    if len(line) - len(line.lstrip(" ")) <= 0:
        end = cursor
        break
for cursor in range(start + 1, end):
    line = lines[cursor]
    if line.strip() and not line.lstrip().startswith("#"):
        indent = len(line) - len(line.lstrip(" "))
        break

present = set()
for line in lines[start + 1:end]:
    key, colon, _rest = line.strip().partition(":")
    if colon:
        present.add(key.strip().strip("'\""))

missing = [role for role in MANAGED if role not in present]
if not missing:
    print("present (nothing to add)")
    sys.exit(0)

pad = " " * indent
added = ["%s%s: %s" % (pad, role, model) for role in missing]
# Insert after the last non-blank child line, so a documented block whose own
# children carry trailing comments keeps them where they are.
insert_at = start + 1
for cursor in range(start + 1, end):
    if lines[cursor].strip():
        insert_at = cursor + 1
lines[insert_at:insert_at] = added
updated = "\n".join(lines) + "\n"

# Two invariants the swap is gated on: the block this step edits is still there,
# and the section it must never disturb is still there. Neither can be lost by an
# insertion, but the check is what makes the write provable rather than assumed.
if "modelRoles:" not in updated or "retry:" not in updated:
    print("skip (the edit would not read back)")
    sys.exit(3)

try:
    with open(path + ".new", "w", encoding="utf-8") as handle:
        handle.write(updated)
except OSError as exc:
    print("skip (cannot write beside %s: %s)" % (path, exc))
    sys.exit(3)
print("added %s" % ", ".join(missing))
sys.exit(0)
OTTO_MODEL_ROLES
    }
    roles_out="$(otto_model_roles)"
    case "$roles_out" in
        present*) say "modelRoles=present (nothing to add)" ;;
        added*)
            roles_tmp="$OMP_CONFIG_YML.new"
            if [ -f "$roles_tmp" ] && cmp -s "$roles_tmp" <(printf '%s' "") 2>/dev/null; then
                rm -f "$roles_tmp"
                say "modelRoles=skip (empty patch)"
            else
                mode="$(stat -c '%a' "$OMP_CONFIG_YML" 2>/dev/null || echo 600)"
                if [ -f "$roles_tmp" ] && mv -f "$roles_tmp" "$OMP_CONFIG_YML"; then
                    chmod "$mode" "$OMP_CONFIG_YML" 2>/dev/null || true
                    say "modelRoles=$roles_out"
                else
                    rm -f "$roles_tmp"
                    say "modelRoles=skip (could not replace $OMP_CONFIG_YML)"
                fi
            fi ;;
        skip*) rm -f "$OMP_CONFIG_YML.new"; say "modelRoles=$roles_out" ;;
        *) rm -f "$OMP_CONFIG_YML.new"; say "modelRoles=skip ($roles_out)" ;;
    esac
else
    say "modelRoles=skip (no python3 to write $OMP_CONFIG_YML)"
fi

exit "$((FAULTS > 0))"
