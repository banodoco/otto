import unittest
from otto.pulse_render import _attention_entries, _fit, render_reviews


def row(handle='R1', state='reported-fixed'):
    return {'id': 'review:id', 'handle': handle, 'state': state,
            'spec': {'target': 'concern:1', 'scope': 'project:x', 'assignment': 'lead'},
            'actor': 'reviewer', 'due': '2025-01-02T03:04:00+00:00',
            'action': 'Verify independently', 'proof': 'PR 42', 'verified_at': ''}


class ReviewRenderTests(unittest.TestCase):
    def test_managed_reviews_are_protected_and_replace_matching_concern(self):
        reviews = {'managed': True, 'rows': [row(f'R{i}') for i in range(3)],
                   'folded': 1, 'total': 4}
        doc = {'reviews': reviews, 'concerns': [{'id': 'concern:1', 'scope': 'project:x',
               'state': 'open', 'reason': 'duplicate', 'action': 'check'}]}
        entries = _attention_entries(doc, 'lead', False)
        lines = _fit(entries + [(7, 'filler', 'detail')] * 80, False)
        text = '\n'.join(lines)
        assert all(f'R{i}' in text for i in range(3))
        assert 'duplicate' not in text
        assert text.index('NEEDS YOU') < text.index('REVIEWS') < text.index('OWED BY OTHERS')
        assert '+1 more · rerun --full' in text
        assert 'reported-fixed' in text and 'reviewer' in text and 'PR 42' in text
        assert all(len(line) <= 100 for line in lines)


    def test_history_distinguishes_delivery_response_and_verification(self):
        result = render_reviews({'mode': 'all', 'rows': [row()], 'reports': [{
            'assignment': 'lead', 'last_run': '2025-01-01T00:00:00+00:00',
            'delivered_at': '2025-01-01T01:00:00+00:00', 'posted_at': '',
            'verified_at': '', 'last_action': 'requested proof',
            'counts': {'missed': 2, 'unknown': 1}}]})
        assert 'reported-fixed' in result and any('verified' in line and '–' in line for line in result.splitlines())
        assert 'delivered' in result and 'last run' in result and 'last action' in result
        assert 'missed: 2' in result and 'unknown: 1' in result
        assert 'Verify independently' in result


    def test_empty_history_is_neutral(self):
        assert 'No reviews in this view' in render_reviews({'rows': [], 'mode': 'pending'})
