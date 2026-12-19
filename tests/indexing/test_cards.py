import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fixtures import FFMPEG, fixture
from cards import detect, ocr_available
from score import chapters


class Cards(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'fixture.mp4'

    def check_layout(self, layout):
        expected = fixture(self.path, layout)
        found = detect(self.path)
        result = chapters(expected, found)
        self.assertEqual(result['matches'], 2, found)
        self.assertGreaterEqual(result['precision'], .90)
        with self.subTest(stage='ocr'):
            if not ocr_available():
                self.skipTest('Tesseract English OCR unavailable; only boundaries measured')
            self.assertGreaterEqual(result['usableTitleRate'], .90, found)

    def test_full_scan_preserves_boundaries_without_ocr(self):
        fixture(self.path, 'standard')
        with patch('cards.ocr_available', return_value=False):
            self.assertEqual(detect(self.path, seconds=None), [(4000, None), (19000, None)])

    def test_between_strip_samples(self):
        self.check_layout('standard')

    def test_held_out_layout(self):
        self.check_layout('held-out')

    def test_ocr_receives_complete_cropped_frame(self):
        fixture(self.path, 'standard')
        execute = subprocess.check_output

        def capture(cmd, **kwargs):
            if cmd[0] != 'tesseract':
                return execute(cmd, **kwargs)
            magic, dimensions, depth, pixels = kwargs['input'].split(b'\n', 3)
            width, height = map(int, dimensions.split())
            self.assertEqual((magic, depth, width * height), (b'P5', b'255', len(pixels)))
            self.assertEqual(width, 960)
            return b'level\tconf\ttext\n5\t95\tExample\n'

        with patch('cards.ocr_available', return_value=True), patch('cards.subprocess.check_output', side_effect=capture):
            self.assertEqual([text for _, text in detect(self.path)], ['Example', 'Example'])

    def test_moving_low_contrast_and_consecutive_cards(self):
        if not ocr_available():
            self.skipTest('Needs English Tesseract')
        # White text on a light, changing background. No cut between the titles.
        filters = [
            "drawtext=text='LEG CONTROL':fontcolor=white:fontsize=36:x=(w-tw)/2:y=115:enable='lt(t,4)'",
            "drawtext=text=INTRO:fontcolor=white:fontsize=24:x=(w-tw)/2:y=120:enable='gte(t,4)'",
        ]
        subprocess.run([*FFMPEG, '-f', 'lavfi', '-i',
                        "nullsrc=s=480x270:r=12:d=8,geq=lum='180+mod(N,12)':cb=128:cr=128",
                        '-vf', ','.join(filters), self.path], check=True)
        found = detect(self.path)
        self.assertEqual([name for _, name in found], ['LEG CONTROL', 'INTRO'])
        self.assertLessEqual(abs(found[1][0] - 4000), 500)

    def test_disclaimer_and_frozen_footage_are_not_chapters(self):
        if not ocr_available():
            self.skipTest('Needs English Tesseract')
        filters = ["drawbox=color=black:t=fill:enable='lt(t,4)'",
                   "drawtext=text='All rights reserved':fontcolor=white:fontsize=22:x=100:y=90:enable='lt(t,4)'",
                   "drawtext=text='Use at your sole risk':fontcolor=white:fontsize=22:x=100:y=125:enable='lt(t,4)'",
                   "drawtext=text='TRAINING CENTER':fontcolor=white:fontsize=24:x=100:y=45:enable='gte(t,4)'"]
        subprocess.run([*FFMPEG, '-f', 'lavfi', '-i', 'testsrc2=s=480x270:r=1:d=1',
                        '-vf', 'loop=loop=7:size=1:start=0,' + ','.join(filters), self.path], check=True)
        self.assertEqual(detect(self.path), [])

    def test_uncertain_middle_frame_retries_within_same_card(self):
        fixture(self.path, 'standard')
        with patch('cards.ocr_available', return_value=True), patch(
            'cards.read_title', side_effect=['', 'HALF GUARD', '', 'SWEEP', 'SWEEP', 'SWEEP']
        ):
            self.assertEqual(detect(self.path), [(4000, 'HALF GUARD'), (19000, 'SWEEP')])

    def test_word_consensus_corrects_different_errors(self):
        from cards import consensus
        self.assertEqual(consensus(['S1DE CONTROL ESCAPE', 'SIDE C0NTROL ESCAPE',
                                    'SIDE CONTROL E5CAPE']), 'SIDE CONTROL ESCAPE')
        self.assertEqual(consensus(['', '', '']), '')

    def test_animated_duplicate_not_numbered_variation_or_later_repeat(self):
        from cards import deduplicate
        found = [(500, 'MECHANICS OF FINISHING OUTSIDE HEEL HOOK'),
                 (3000, 'MECHANISS OF FINISHING QUTSIDE HEEL HOOK'),
                 (6000, 'BUTTERFLY OPTION 1'), (8500, 'BUTTERFLY OPTION 2'),
                 (18000, 'BUTTERFLY OPTION 2')]
        self.assertEqual(deduplicate(found), [found[0], *found[2:]])

    def test_recurring_backdrop_with_new_text_not_stationary_brand(self):
        from cards import chapter_runs
        # A and B share a backdrop; motion around a wall logo repeatedly stops
        # without the surrounding scene changing. A third card has a unique layout.
        scene = bytes([120] * 20)
        card = bytes([10] * 20)
        other = bytes([240] * 20)
        signatures = [scene]*10 + [card]*8 + [scene]*40 + [card]*8 + [scene]*12 + [other]*8
        runs = [(10, 18), (28, 33), (42, 48), (58, 66), (78, 86)]
        self.assertEqual(chapter_runs(runs, signatures), [runs[0], runs[3], runs[4]])

    def test_recurring_sign_does_not_train_a_template_from_brief_motion(self):
        from cards import chapter_runs
        scene = bytes([120] * 20)
        card = bytes([10] * 20)
        signatures = [scene] * 120
        # One moving object before each pause is not a chapter cut.
        for start in (12, 35, 57):
            signatures[start - 1] = bytes([200] * 20)
        self.assertEqual(chapter_runs([(12, 19), (35, 43), (57, 65)], signatures), [])
        # Two clear cards establish the layout for a third low-contrast transition.
        for start in (12, 35, 88):
            signatures[start:start+7] = [card] * 7
        signatures[75:88] = [bytes([32] * 20)] * 13
        signatures[95:108] = [bytes([32] * 20)] * 13
        runs = [(12, 19), (35, 42), (88, 95)]
        self.assertEqual(chapter_runs(runs, signatures), runs)

    def test_stationary_logo_over_moving_background_near_a_cut(self):
        from cards import chapter_runs
        # Lettering holds steady but the rest of the scene is moving.
        moving = [bytes([160 + i * 6] * 20) for i in range(8)]
        signatures = [bytes([110] * 20)] * 8 + moving + [bytes([5] * 20)] * 8
        self.assertEqual(chapter_runs([(8, 16), (16, 24)], signatures), [(16, 24)])

    def test_consecutive_same_layout_cards_before_live_footage(self):
        from cards import chapter_runs
        # Notice, series heading and chapter share a background until the final cut.
        signatures = [bytes([12] * 20)] * 26 + [bytes([170] * 20)] * 60
        runs = [(0, 11), (12, 18), (21, 26)]
        self.assertEqual(chapter_runs(runs, signatures), runs)

    def test_sign_visible_right_up_to_a_title_is_not_its_own_chapter(self):
        from cards import chapter_runs
        scene = bytes([110] * 20)
        card = bytes([5] * 20)
        signatures = [scene] * 80 + [card] * 8 + [scene] * 80
        self.assertEqual(chapter_runs([(74, 80), (80, 88), (88, 96)], signatures), [(80, 88)])

    def test_duplicate_keeps_first_time_and_cleaner_title(self):
        from cards import deduplicate
        found = [(0, 'SECOND WAY TO ISOLATE Hit LEG'), (2500, 'SECOND WAY TO ISOLATE THE LEG')]
        self.assertEqual(deduplicate(found), [(0, found[1][1])])

    def test_inside_and_outside_are_not_duplicates(self):
        from cards import deduplicate
        found = [(0, 'MECHANICS OF FINISHING INSIDE HEEL HOOK'),
                 (3000, 'MECHANICS OF FINISHING OUTSIDE HEEL HOOK')]
        self.assertEqual(deduplicate(found), found)

    def test_watermark_only(self):
        fixture(self.path, 'watermark')
        self.assertEqual(detect(self.path), [])
