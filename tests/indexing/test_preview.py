import tempfile
import unittest
from pathlib import Path

from fixtures import fixture
from preview import aligned, measure


class Preview(unittest.TestCase):
    def test_preview_alignment(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            path = out / 'source.mp4'
            fixture(path, 'standard')
            result = measure(path, out)
            self.assertLessEqual(result['height'], 480)
            self.assertGreater(result['proxyBytes'], 0)
            self.assertLessEqual(result['maxSeekErrorMs'], 500)
            self.assertEqual(len(list(out.glob('strip-*.jpg'))), 2)

    def test_shifted_proxy(self):
        self.assertTrue(aligned([-500, 500]))
        self.assertFalse(aligned([0, -501]))
        self.assertFalse(aligned([]))
