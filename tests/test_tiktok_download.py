from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import media


class TikTokDownloadTests(unittest.TestCase):
    def test_video_and_share_links_are_recognized(self):
        for url in (
            'https://www.tiktok.com/@example/video/7716517167176633621?_r=1',
            'https://vm.tiktok.com/example/',
            'https://vt.tiktok.com/example/',
            'https://www.tiktok.com/t/example/',
        ):
            with self.subTest(url=url):
                self.assertEqual(media.site_url(url, media.VIDEO_SITES), (url, 'tiktok'))
        with self.assertRaises(ValueError):
            media.site_url('https://tiktok.com.example.org/video/123', media.VIDEO_SITES)

    def test_tiktok_video_uses_its_own_cookie_and_standard_downloader(self):
        url = 'https://www.tiktok.com/@example/video/7716517167176633621'
        with TemporaryDirectory() as work:
            folder = Path(work)
            cookie = folder / 'tiktok.txt'
            cookie.write_text('# Netscape HTTP Cookie File\n', encoding='utf-8')

            def check_command(args, _log):
                self.assertEqual(args[0], 'yt-dlp')
                self.assertEqual(args[-1], url)
                cookie_copy = Path(args[args.index('--cookies') + 1])
                self.assertNotEqual(cookie_copy, cookie)
                self.assertEqual(cookie_copy.read_bytes(), cookie.read_bytes())
                return 0

            with (patch.object(media, 'require_tool', side_effect=lambda name: name),
                  patch.object(media, 'run_tool', side_effect=check_command) as run):
                result = media.download_video(url, folder, {'tiktok': str(cookie), 'douyin': 'unused.txt'},
                                              False, self.fail, lambda _: None)
            run.assert_called_once()
            self.assertIn('1 个视频链接处理完成', result)


if __name__ == '__main__':
    unittest.main()
