#!/usr/bin/env python3
"""Read Astrid dispatch expectations on a separate supervisor pass."""
from __future__ import annotations

import argparse
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
import hashlib
import importlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tomllib
from types import SimpleNamespace


_HELD = re.compile(r'HELD \[(\d+)\] (\S+) by (\S+) chat: \S+ base: \S+ state: (.+?) act-on: (\S+)')
_READ_FAILURE = re.compile(r'\b(?:timed out|GitHub REST|gh (?:api|exited)|HTTP [45]\d\d|unreadable)\b', re.I)
_REPO = re.compile(r'[\w.-]+/[\w.-]+')


def _moment(value):
    if not isinstance(value, str):
        raise ValueError('expected a dated dispatch record')
    result = datetime.fromisoformat(value)
    if result.utcoffset() is None:
        raise ValueError('expected a timezone on the dispatch record')
    return result


def _object(path):
    value = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(value, dict):
        raise ValueError(f'expected a JSON object in {path.name}')
    return value


def _enabled(path, schedule_id):
    schedules = _object(path).get('schedules')
    if not isinstance(schedules, list) or any(not isinstance(row, dict) for row in schedules):
        raise ValueError('expected the controller schedules list')
    matches = [row for row in schedules if row.get('id') == schedule_id]
    if len(matches) != 1 or type(matches[0].get('enabled')) is not bool:
        raise ValueError(f'expected an explicit enabled flag for schedule {schedule_id}')
    return matches[0]['enabled']


def _dirty(path):
    return bool(subprocess.run(
        ['git', '--no-optional-locks', '-C', str(path), 'status', '--porcelain'],
        check=True, capture_output=True, text=True, timeout=30).stdout)


def _astrid(path):
    if _dirty(path):
        raise ValueError('the observer checkout must be clean to read Astrid policy')
    scripts = path / 'scripts'
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(scripts))
    dispatch = importlib.import_module('task_dispatch')
    if Path(dispatch.__file__).resolve().parent != scripts:
        raise ValueError('loaded dispatch policy from a different checkout')
    dispatch.current()  # Astrid's read-only current-main and repository checks.
    return dispatch


def _frontier(dispatch, workspace, brief, state_dir, now):
    ready, attention = {}, []

    def collect(plan, card, route):
        # The canonical reader invokes this after board and dependency checks and
        # before slot allocation. Record the entire frontier, including other transports.
        ready[(str(plan), card)] = route
        return False

    lines = dispatch.dev._dev_task_ready_lines(workspace, SimpleNamespace(
        lane=str(brief), state_dir=state_dir, now=now, dispatch_filter=collect, attention=attention))
    held = {}
    for line in lines:
        if match := _HELD.fullmatch(line):
            plan, card, holder, status, receipt = match.groups()
            if (plan, card) in held:
                raise ValueError('more than one board holder for one dispatch')
            held[plan, card] = (holder, status, receipt)
    reviews = {line.split('] ', 1)[0].removeprefix('REVIEW [') for line in attention
               if line.startswith('REVIEW [') and 'verdict:' not in line}
    complete = not any(line.startswith('CHECK ') and _READ_FAILURE.search(line) for line in attention)
    complete = complete and not any(line.startswith('CHECK ') and 'RESERVATION' in line for line in lines)
    return ready, held, reviews, complete


def _grant_parts(dispatch, grant):
    name = grant['repo']
    primary = (name if '/' in name else f'banodoco/{name}').casefold()
    others = dispatch.other_repositories(grant)
    parts = {primary: grant, **others}
    if primary in others or any(not _REPO.fullmatch(repo) for repo in parts):
        raise ValueError('invalid repository in dispatch grant')
    return parts


def _receipt_rows(dispatch, receipts):
    for receipt in receipts:
        for row in dispatch.attempt_rows(receipt):
            yield row


def _stale(dispatch, row):
    state = row['status']
    if state in ('DIED', 'RECONCILE'):
        return True
    if state == 'RUNNING':
        return dispatch.runner_state(row) == 'gone'
    return state in ('CLAIMING', 'CLAIMED') and dispatch.modal.liveness(row.get('runner')) == dispatch.modal.GONE


def _matching(rows, *, lane, plan, card, repo):
    return [row for row in rows
            if (row['lane'], str(row['plan']), row['card'], row['repo'].casefold()) == (lane, plan, card, repo)]


def _scope(dispatch, workspace, *, lane, state_dir, permit, brief, now):
    cards = dispatch.permit_cards(permit)
    receipts = dispatch.receipts(state_dir)
    rows = tuple(_receipt_rows(dispatch, receipts))
    active = {receipt['holder'] for receipt in receipts if receipt['status'] in dispatch.ACTIVE}
    stale = {row['holder'] for row in rows if row['holder'] in active and _stale(dispatch, row)}
    spent = dispatch.spent_deliveries(receipts)
    with dispatch.dev._dev_reads_once():
        ready, held, reviews, complete = _frontier(dispatch, workspace, brief, state_dir, now)
        for plan, card in held:
            if held[plan, card][1] in ('proof', 'blocked', 'resume waiting'):
                ready.pop((plan, card), None)
                continue
            key = f'{plan}/{card}'
            if key in cards or permit.get('grant_ready') is True:
                ready.setdefault((plan, card), dispatch.card_route(workspace, plan, card))

        observations = []
        for (plan, card), route in sorted(ready.items()):
            key = f'{plan}/{card}'
            explicit = key in cards
            if (route not in ('N', 'X', 'S') or plan in reviews
                    or dispatch.landing_card(workspace, plan, card)
                    or dispatch.pushes_nothing_card(workspace, plan, card)):
                continue
            board = held.get((plan, card))
            try:
                if explicit:
                    grant = cards[key]
                    if 'accept_sha' in grant:
                        continue
                elif permit.get('grant_ready') is True and (
                        key not in spent or board or any(
                            str(row['plan']) == plan and row['card'] == card and row['lane'] == lane
                            and row['status'] == 'RECONCILE' and row['holder'] in active for row in rows)):
                    ctx = dispatch.context(plan)
                    if board and board[0] not in active and not dispatch.dispatcher_claim(
                            ctx, plan, card, board[0], permit['session']):
                        continue
                    grant = dispatch.ready_grant(permit, plan, card, ctx)
                elif not board and key not in spent:
                    # An eligible card can be overlooked precisely because no grant names it.
                    ctx = dispatch.context(plan)
                    repos = dispatch.card_repositories(ctx, dispatch.dev._dev_task_row(ctx, card))
                    if not repos:
                        complete = False
                    for name in repos:
                        repo = name if '/' in name else f'banodoco/{name}'
                        if not _REPO.fullmatch(repo):
                            complete = False
                            continue
                        observations.append((key, repo.casefold(), route, '', None, {}, False,
                                             False, (), False))
                    continue
                else:
                    continue
                parts = _grant_parts(dispatch, grant)
            except (ValueError, KeyError, TypeError, OSError):
                complete = False
                continue
            for repo, part in parts.items():
                local = _matching(rows, lane=lane, plan=plan, card=card, repo=repo)
                live = {row['holder']: row for row in local if row['holder'] in active}
                board_holder, board_state, board_ref = board or ('', '', '')
                if len(live) > 1 or (board_holder and live and board_holder not in live):
                    complete = False
                binding = board_holder or next(iter(live), '')
                holder = live.get(binding)
                take = (dispatch.native_handoff(holder, now=now) if holder
                        and holder.get('transport') == 'native' and holder.get('prompt') else {})
                retained = any(row['holder'] in active and (row['status'] == 'RECONCILE'
                               or row['holder'] == grant.get('retry_after')) for row in local)
                # Account for an old reservation on another card in the same repository.
                forecast = dispatch.grant_paths(part)
                conflict = next((row for row in rows if row['repo'].casefold() == repo
                                 and row['holder'] in stale and row['holder'] != binding
                                 and dispatch.overlaps(forecast, row.get('reservation_paths') or row['paths'])), None)
                stale_reservation = bool(conflict or (binding in stale and not retained)
                                         or (board_state == 'stale' and not holder)
                                         or any(row['holder'] == binding and row['status'] == 'DIED' for row in local))
                refs = tuple(dict.fromkeys(str(ref) for ref in (
                    board_ref, holder.get('board') if holder else None,
                    f'dispatch-receipt:{binding}' if holder else None,
                    f'dispatch-receipt:{conflict["holder"]}' if conflict else None)
                    if ref and not str(ref).startswith(('/', '~'))))
                observations.append((key, repo, route, binding, holder, take, retained, stale_reservation, refs, True))
    return observations, complete, receipts


def _native_attempts(dispatch, args, receipts, now, until):
    """Observe each guarded native producer even if its card left READY.

    Keep this coverage distinct from eligibility. A missing or ambiguous
    attempt must not erase a no-worker obligation from the frontier.
    """
    result = dict(schema=1, complete=False, rows=[])
    inspect = getattr(dispatch, 'observe_attempt', None)
    if inspect is None:
        return result
    seen = set()
    complete = True
    for row in receipts:
        if (row.get('lane') != args.lane or row.get('transport') != 'native'
                or row.get('status') not in ('RUNNING', 'RECONCILE')):
            continue
        try:
            key = (str(row['plan']), row['card'])
            if key in seen:
                complete = False
                continue
            seen.add(key)
            export = inspect(args.state_dir, row, lane=args.lane, run=args.run,
                             observed_at=now, valid_until=until)
            result['rows'].append(export)
        except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
            # Do not publish private diagnostics, paths or partly read receipts.
            complete = False
    result['complete'] = complete
    return result


def _busy_pass(args, now):
    """Only a schedule-bound latest result can explain a missed pass."""
    source = getattr(args, 'latest_pass', None)
    if source is None:
        return None
    directory = (args.state_dir / 'passes').resolve()
    match = re.fullmatch(r'lane-' + re.escape(args.lane) + r'-(\d{8}T\d{12}Z)\.log', source.name)
    if not match or source.resolve().parent != directory or source.is_symlink():
        raise ValueError('pass log is outside the configured lane')
    stamp = datetime.strptime(match[1], '%Y%m%dT%H%M%S%fZ').replace(tzinfo=timezone.utc)
    if not 0 <= (now - stamp).total_seconds() <= args.valid_for:
        return None
    with source.open('rb') as stream:
        raw = stream.read(16385)
    if len(raw) > 16384:
        return None
    try:
        result = json.loads(raw)
    except ValueError:
        return None
    if isinstance(result, dict) and result.get('deferred') == 'admission busy, retry next pass':
        return f"dispatch-pass:{source.name}"
    return None


def observe(dispatch, args, *, now):
    snapshot = dict(observed_at=now.isoformat(),
                    valid_until=(now + timedelta(seconds=args.valid_for)).isoformat(),
                    complete=False, expectations=[])
    scope = SimpleNamespace(lane=args.lane, plan=None, state_dir=args.state_dir)
    brief, text, rules = dispatch.scope(scope)
    dispatcher = dispatch.lane_dispatcher(text)
    if (rules.get('release_hold') or rules['state'] != 'running'
            or not rules['go'] or rules['go'].startswith('Pending')
            or dispatch.dispatch_mode(text, dispatcher) != 'programmatic'):
        return dict(snapshot, complete=True)
    permit = _object(args.permit)
    if (permit.get('session') != dispatcher['session'] or not permit.get('activation')
            or permit.get('brief_sha256') != hashlib.sha256(text.encode()).hexdigest()):
        raise ValueError('permit does not match the lane dispatcher, brief and activation')
    dispatch.check_routes(permit)
    dispatch.check_grant_ready(permit)
    expires = _moment(permit.get('expires'))
    native_id = args.native_schedule_id or args.schedule_id
    schedule = _enabled(args.schedules, args.schedule_id)
    native_schedule = schedule if native_id == args.schedule_id else _enabled(args.schedules, native_id)
    if dispatch.repository_identity(args.dispatch_checkout) != dispatch.runner.RECORDS_PROOF_REPO:
        raise ValueError('the dispatcher checkout has a different repository identity')
    dirty = _dirty(args.dispatch_checkout)
    # An uncreated state directory is expected before an assigned host's first pass.
    # An unreadable directory is a source failure, never an empty inventory.
    try:
        tuple(args.state_dir.iterdir())
    except FileNotFoundError:
        if not args.state_dir.parent.is_dir():
            raise ValueError('dispatch state parent is unavailable') from None
    workspace = dispatch.load_workspace(dispatch.ROOT, validate_registrations=False)
    with dispatch.dev._dev_reads_once():
        rows, complete, receipts = _scope(dispatch, workspace, lane=args.lane, state_dir=args.state_dir,
                                          permit=permit, brief=brief, now=now)
        if getattr(args, 'include_attempts', False):
            snapshot['native_attempts'] = _native_attempts(
                dispatch, args, receipts, now, _moment(snapshot['valid_until']))
    current_permit = _object(args.permit)
    if dispatch.permit_identity(current_permit) != dispatch.permit_identity(permit):
        complete = False
    else:
        expires = _moment(current_permit.get('expires'))
    if schedule != _enabled(args.schedules, args.schedule_id) or native_schedule != _enabled(args.schedules, native_id):
        complete = False
    deferred = _busy_pass(args, now)
    for key, repo, route, binding, holder, take, retained, stale, refs, granted in rows:
        issued = now
        due = issued + timedelta(seconds=args.start_within)
        if holder and holder.get('waiting_since') and take.get('take_deadline'):
            waiting_since = _moment(holder['waiting_since'])
            take_deadline = _moment(take['take_deadline'])
            if waiting_since <= now and waiting_since <= take_deadline:
                issued, due = waiting_since, take_deadline
        recovery = holder.get('recovery', 0) if holder else 0
        if type(recovery) is not int or recovery < 0:
            raise ValueError('invalid same-holder recovery number')
        if recovery:
            binding = f'{binding}:recovery:{recovery}'
        native = route in ('X', 'S') and dispatch.transport(permit, route) == 'native'
        selected = native_id if native else args.schedule_id
        busy = bool(deferred and not binding and key == permit.get('first')
                    and selected == args.pass_schedule_id)
        if busy:
            refs = (*refs, deferred)
        snapshot['expectations'].append(dict(
            expectation_id=f'{args.lane}/{key}', scope=f'task:{key}', run=args.run, repo=repo,
            dispatcher=args.dispatcher,
            dispatcher_actor=dispatcher['session'], issued_at=issued.isoformat(), due_at=due.isoformat(),
            binding=binding, grant_present=granted, admission_busy=busy,
            observed_binding_only=bool(holder and holder['status'] == 'RUNNING'
                                       and not take.get('take_deadline') and not stale and not retained),
            schedule_enabled=native_schedule if native else schedule,
            permit_expires_at=expires.isoformat(), dirty_checkout=dirty,
            handoff_missed=take.get('state') == 'timed-out' and not retained, stale_reservation=stale,
            retained_receipt=retained,
            refs=[f'lane:{args.lane}', f'permit:{permit["brief_sha256"]}',
                  f'schedule:{selected}', *refs]))
    snapshot['complete'] = complete
    if 'native_attempts' in snapshot and not complete:
        snapshot['native_attempts']['complete'] = False
    return snapshot


#: A controller status older than this is a heartbeat that stopped, not an observation.
STATUS_MAX_AGE = 900
HOST_STATES = {'running': (True, True), 'unreachable': (False, True), 'stopped': (False, False),
               'unknown': (None, None)}


def host_observation(args, now):
    """The dispatcher host as the controller's published ``status.json`` row reports it.

    ``reachable`` and ``running`` are this supervisor's own reading (``--host-state``), and
    a host it did not read is ``null`` (unobserved), never assumed ``running``;
    ``tool_readiness`` is carried exactly as the controller published it for the
    schedule, never inferred from reachability. A status that is unreadable, from the
    future, older than :data:`STATUS_MAX_AGE` or without that schedule's host yields
    no host at all: an unread host is omitted, never reported healthy.
    """
    if args.controller_status is None:
        return None
    try:
        status = _object(args.controller_status)
        age = (now - _moment(status['published_at'])).total_seconds()
        rows = [row for row in status['schedules'] if isinstance(row, dict)
                and row.get('name') == (args.controller_schedule or args.schedule_id)]
        host = rows[0].get('host') if len(rows) == 1 else None
        if not 0 <= age <= STATUS_MAX_AGE or not isinstance(host, str) or not host.strip():
            return None
    except (OSError, ValueError, KeyError, TypeError):
        return None
    reachable, running = HOST_STATES[args.host_state or 'unknown']
    return dict(host=host, observed_at=now.isoformat(), reachable=reachable, running=running,
                tool_readiness=rows[0].get('tool_readiness'))


def _positive(value):
    seconds = int(value)
    if seconds <= 0:
        raise argparse.ArgumentTypeError('expected positive seconds')
    return seconds


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--astrid-checkout', type=Path, required=True, help='clean observer checkout at current main')
    parser.add_argument('--dispatch-checkout', type=Path, required=True, help='actual scheduled worker checkout')
    parser.add_argument('--state-dir', type=Path, required=True)
    parser.add_argument('--permit', type=Path, required=True)
    parser.add_argument('--schedules', type=Path, required=True)
    parser.add_argument('--schedule-id', required=True)
    parser.add_argument('--native-schedule-id', help='separate schedule for native routes')
    parser.add_argument('--include-attempts', action='store_true',
                        help='also export guarded native receipts for a separately authorized reader')
    parser.add_argument('--latest-pass', type=Path, help='latest matching detached controller log')
    parser.add_argument('--pass-schedule-id', help='schedule that generated the supplied log')
    parser.add_argument('--controller-status', type=Path,
                        help="the controller's published status.json, to carry its host and tool readiness")
    parser.add_argument('--controller-schedule',
                        help='schedule name in that status (default: --schedule-id)')
    parser.add_argument('--host-state', choices=sorted(HOST_STATES),
                        help="this supervisor's reading of the host the status names; omit when unread")
    parser.add_argument('--lane', required=True)
    parser.add_argument('--dispatcher', required=True, help='managed assignment accountable for recovering dispatch')
    parser.add_argument('--run', required=True, help='stable run identifier across retries and permit renewal')
    parser.add_argument('--start-within', type=_positive, required=True, help='seconds until initial expected start')
    parser.add_argument('--valid-for', type=_positive, required=True, help='snapshot lifetime in seconds')
    args = parser.parse_args(argv)
    if bool(args.latest_pass) != bool(args.pass_schedule_id):
        parser.error('supply the latest pass and schedule ID together')
    os.environ['GIT_OPTIONAL_LOCKS'] = '0'
    try:
        with redirect_stdout(sys.stderr):
            bindings = tomllib.loads((args.astrid_checkout / 'pulse-reviews.toml').read_text())['bindings']
            assignment = bindings[args.dispatcher]
            if (assignment['run'] != args.run or assignment['scope'] != f'lane:{args.lane}'
                    or assignment['role'] != 'orchestrator'):
                raise ValueError('review assignment does not match the lane and managed run')
            dispatch = _astrid(args.astrid_checkout.resolve())
            snapshot = observe(dispatch, args, now=datetime.now(timezone.utc))
    except (Exception, SystemExit) as exc:
        # Keep machine output available on source failure. Refusal details can contain host data.
        print(f'Astrid dispatch observation incomplete ({type(exc).__name__})', file=sys.stderr)
        now = datetime.now(timezone.utc).isoformat()
        snapshot = dict(observed_at=now, valid_until=now, complete=False, expectations=[])
    # Read apart from the dispatch policy (a policy failure still reports the host), and
    # at the snapshot's own instant, since a host cannot be observed after its snapshot.
    host = host_observation(args, _moment(snapshot['observed_at']))
    if host is not None:
        snapshot['host'] = host
    print(json.dumps(snapshot))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
