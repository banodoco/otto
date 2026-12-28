"""The human render of one pulse report. Pure text: no clock, storage or network."""
from __future__ import annotations

from .surfaces import STEPS


def render_pulse(report, *, full: bool = False):
    """Render ``report`` as text.

    ``full`` asks for every row a compact layout folds away. The ``otto.pulse/1`` layout
    below folds nothing on request, so it reads the same either way.
    """
    output = report['output']
    effort = report['effort']
    coverage = report['coverage']
    state = report['verdict']
    if state == 'MOVING' and not output['accepted'] and not output['live'] and coverage['complete']:
        state += ', NOTHING LANDED'
    lines = [f"{state} · {report['scope']} · {report['window']['start']} → {report['window']['end']}"]
    if not coverage['complete']:
        lines.append('Partial coverage: ' + _coverage_line(coverage['reasons']))
    totals = ' · '.join(f"{len(output[step.replace('-', '_')])} {step}" for step in STEPS)
    if output['unattributed']:
        totals += f" ({len(output['unattributed'])} unattributed)"
    lines.append('Output: ' + totals)
    counts = report['review_counts']
    lines.append(f"Entered review this window: {counts['entered_in_window']} · Open reviews: {counts['open']}")
    if report['scope'].startswith(('project:', 'task:')):
        for step in ('in_progress', 'accepted', 'live'):
            for key in output[step]:
                lines.append(f'{key} · {step.replace("_", "-")}')
    for row in report['roots'][:3]:
        lines.append(f"{row['id']} · {row['owner']}: {row['action']} · holds {len(row['holds'])}"
                     f" · frees {len(row['frees_now'])} now")
    if len(report['roots']) > 3:
        lines.append(f"+{len(report['roots']) - 3} more roots")
    for row in report['checks'][:3]:
        held = ', '.join(row['tasks'][:4]) + (f" +{len(row['tasks']) - 4} more" if len(row['tasks']) > 4 else '')
        lines.append(f"CHECK {row['code']} · {row['owner']}: {row['action']} · {held or row['board']}")
    if len(report['checks']) > 3:
        lines.append(f"+{len(report['checks']) - 3} more checks")
    for row in report['authored_waits'][:3]:
        text = row['text'] if len(row['text']) <= 160 else row['text'][:157] + '...'
        lines.append(f"Waiting on (authored) · {row['scope']}: {text}")
    if len(report['authored_waits']) > 3:
        lines.append(f"+{len(report['authored_waits']) - 3} more authored waits")
    lines.append('Flow: ' + (' · '.join(f'{key.upper()} {value}' for key, value in report['flow'].items())
                             if coverage['flow'] else 'unknown'))
    if report['unexplained_waits']:
        lines.append('Waiting, no recorded cause: ' + ', '.join(report['unexplained_waits']))
    for child in report['children']:
        lines.append(f"{child['scope']} · {child['verdict']}")
    for review in report['reviews'][:5]:
        lines.append(f"{review['id']} · in review since {review['since']} · accept or return")
    if len(report['reviews']) > 5:
        lines.append(f"+{len(report['reviews']) - 5} more in review")
    for alert in report['alerts']:
        lines.append(alert['name'] + ': ' + ' '.join(
            f'{key}={_short(value)}' for key, value in alert.items() if key != 'name'))
    cost = 'unknown cost' if effort['cost_usd'] is None else f"${effort['cost_usd']:.2f}"
    wakes = effort['wakes'] if effort['wakes'] is not None else 'unknown'
    lines.append(f"Effort: {wakes} wakes · {cost} · {effort['control_accepted']} control accepted")
    if effort['dark']:
        lines.append('Missed schedule: ' + ', '.join(effort['dark']))
    return '\n'.join(lines)


def _coverage_line(reasons, limit=3):
    """The partial-coverage detail, bounded so a wide window cannot flood the render."""
    # Cost and unattributable effort are disclosed on the effort line, not as missing sources.
    details = [str(reason['detail']) for reason in reasons if reason['axis'] != 'cost'
               and not (reason['axis'] == 'effort' and reason['code'] in ('unattributed', 'unscheduled'))]
    if not details:
        return 'flow, attribution or schedule unavailable'
    detail = '; '.join(details[:limit])
    return detail + (f' (+{len(details) - limit} more)' if len(details) > limit else '')


def _short(value, limit=4):
    """Bound an alert field so one wide diff cannot flood the human render."""
    if isinstance(value, (list, tuple)) and len(value) > limit:
        return f'{len(value)} [' + ', '.join(str(item) for item in value[:limit]) + \
               f', +{len(value) - limit} more]'
    return value
