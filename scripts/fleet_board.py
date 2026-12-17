"""Re-read owner-selected board evidence. A matching pin is never a verdict."""
from datetime import datetime, timezone

from otto.dispatch_capacity import _hash
from scripts.fleet_inbox import BOARDS, LANE, dev, require


def event_pin(event, board):
    """Stable REST fields only. Do not retain comment text in the local journal."""
    number = event['id']
    prefix = f'/{dev.REPO}/issues/{board}'
    stamp = event['created_at']
    require(type(board) is int and board in {174, LANE, *BOARDS.values()}
            and type(number) is int and number > 0
            and event['html_url'] == f'https://github.com{prefix}#issuecomment-{number}'
            and event['issue_url'] == f'https://api.github.com/repos{prefix}'
            and event['user']['login'] == 'peteromallet'
            and isinstance(event['body'], str) and event['body'].strip()
            and stamp == event['updated_at'] and stamp.endswith('Z')
            and datetime.fromisoformat(stamp) < datetime.now(timezone.utc),
            'wrong, edited or unconfirmed board receipt')
    return dict(board=board, id=number, sha256=_hash([board, number, stamp, event['body']]))


def verify_pin(pin, boards, *, number=None):
    board, ident = pin['board'], pin['id']
    require(type(board) is int and board in boards and type(ident) is int and ident>0
            and (number is None or number == ident), 'wrong receipt location')
    event = dev.read_comment(ident)
    require(event_pin(event, board)==pin,'board receipt drift')
    return event


def verify_action(action, board):
    """Only operator-supplied read cursors. No manufacture of cursors from current tips."""
    seen, pins = action['seen'], action['readbacks']
    require(set(pins)==set(seen)=={'174',str(LANE),str(board)}, 'incomplete readback')
    for key, ident in seen.items():
        require(type(ident) is int and ident>0, 'bad read cursor')
        verify_pin(pins[key],{int(key)},number=ident)


def verify_approval(pin, card, plan):
    board = BOARDS[card['project']]
    verify_pin(pin['go_receipt'],{board},number=pin['go'])
    verify_pin(pin['reviewer']['appointment'],{174,LANE,board})
    accepted = pin['accepted']
    require(set(accepted)==set(card['dependencies']), 'missing acceptance pins')
    for dep, anchor in accepted.items():
        require(plan[dep]['done'] is True, 'open prerequisite')
        verify_pin(anchor,{174,LANE,BOARDS[plan[dep]['project']]})
