import unittest

from score import chapters, smart_gate


class Rollout(unittest.TestCase):
    def test_rollout_requires_all_three_goals(self):
        facts = dict(time_saved=True, usage_saved=True, more_useful=True,
                     critical_misses=0, unsupported_delta=0)
        self.assertEqual(smart_gate(**facts), 'eligible')
        for key in ('time_saved', 'usage_saved', 'more_useful'):
            self.assertEqual(smart_gate(**{**facts, key: None}), 'unknown')
            self.assertEqual(smart_gate(**{**facts, key: False}), 'hold')
        for key in ('critical_misses', 'unsupported_delta'):
            self.assertEqual(smart_gate(**{**facts, key: 1}), 'hold')
        self.assertEqual(smart_gate(**{**facts, 'usage_saved': None, 'critical_misses': 1}), 'hold')


class ChapterScores(unittest.TestCase):
    def test_one_match_per_card(self):
        result = chapters([(5000, 'Half Guard'), (15000, 'Sweep')],
                          [(5000, ' HALF  guard '), (5100, 'Half Guard'), (17000, 'Sweep')])
        self.assertEqual((result['matches'], result['precision'], result['recall']), (2, 2/3, 1))
        self.assertEqual((result['medianErrorMs'], result['usableTitleRate']), (1000, 1))
        # Matching the closest pair first would lose the second match.
        self.assertEqual(chapters([(3000, 'a'), (5000, 'b')], [(3100, 'b'), (1000, 'a')])['matches'], 2)

    def test_unavailable_ocr_is_not_failed_recognition(self):
        expected = [(1000, 'Intro')]
        self.assertIsNone(chapters(expected, [(1000, None)])['usableTitleRate'])
        self.assertEqual(chapters(expected, [(1000, '')])['usableTitleRate'], 0)

    def test_no_cards(self):
        self.assertIsNone(chapters([], [(1000, 'Logo')])['recall'])
        self.assertEqual(chapters([(0, 'Intro')], [(2001, 'Intro')])['matches'], 0)
        self.assertIsNone(chapters([], [])['precision'])
        self.assertIsNone(chapters([], [])['medianErrorMs'])
