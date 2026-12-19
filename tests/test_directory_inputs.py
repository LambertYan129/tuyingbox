from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import conversion
import media


class DirectoryInputsTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.album = self.root / '一级 目录' / '二级'
        self.album.mkdir(parents=True)
        self.control = media.ToolControl()

    def scan(self, mode, existing=()):
        return list(conversion.scan_inputs([self.root, self.album], mode, existing, self.control, self.fail))

    def test_nested_filter_and_deduplication(self):
        video = self.root / '01.MkV'
        nested = self.album / video.name
        audio = self.album / '02.FLAC'
        for path in (video, nested, audio, self.album / '01.ass', self.root / '02.mp4.part'):
            path.touch()
        for mode in ('video', 'subtitle', 'speed', 'extract'):
            with self.subTest(mode=mode):
                self.assertEqual(self.scan(mode), [video, nested])
                self.assertEqual(self.scan(mode, [video]), [nested])
        self.assertEqual(self.scan('audio'), [audio])
        self.assertEqual(self.scan('image'), [])

    def test_same_name_images_in_different_directories(self):
        for parent in (self.root, self.album):
            Image.new('RGB', (24, 16), 'red').save(parent / '封面.JPG')
        images = self.scan('image')
        self.assertEqual(len(images), 2)
        result = conversion.convert_batch(images, None, conversion.Options('image', 'PNG'),
                                          lambda *_: None, lambda _: None, lambda _: None)
        self.assertIn('成功 2 个', result)
        for path in images:
            self.assertTrue(path.is_file())
            with Image.open(path.with_suffix('.png')) as converted:
                self.assertEqual(converted.size, (24, 16))

    def test_missing_directory_and_cancellation(self):
        with self.assertRaisesRegex(ValueError, '输入目录'):
            list(conversion.scan_inputs([self.root / '不存在'], 'video', [], self.control, self.fail))
        self.control.cancel()
        with self.assertRaises(media.TaskCancelled):
            self.scan('image')
