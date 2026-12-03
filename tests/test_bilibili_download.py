from pathlib import Path
import sys
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import media


class BilibiliDownloadTests(unittest.TestCase):
    def setUp(self):
        self.url = 'https://www.bilibili.com/video/BV1XWW261EYo'
        self.args = media.build_video_command(self.url, 'bilibili', Path('output'),
                                            'ffmpeg', 'yt-dlp', None, Path('cookies.txt'), False)

    def test_media_errors_retry_with_chunking_and_same_cookies(self):
        for line in ('ERROR: unable to download video data: HTTP Error 403: Forbidden',
                     '[download] Got error: HTTP Error 567: Unknown Status. Giving up after 5 retries'):
            with self.subTest(line=line):
                def run(args, report):
                    if '--http-chunk-size' in args:
                        return 0
                    report(line)
                    return 1

                with patch.object(media, 'run_tool', side_effect=run) as call:
                    self.assertEqual(media.download_bilibili(self.args, lambda _: None), 0)
                    self.assertEqual(call.call_count, 2)
                    retry = call.call_args.args[0]
                    self.assertEqual(retry, [*self.args[:-2], '--http-chunk-size', '512K', '--', self.url])

    def test_page_errors_do_not_retry_media(self):
        def run(_args, report):
            report('ERROR: [BiliBili] Unable to download webpage: HTTP Error 403: Forbidden')
            return 1

        with patch.object(media, 'run_tool', side_effect=run) as call:
            self.assertEqual(media.download_bilibili(self.args, lambda _: None), 1)
            call.assert_called_once()


if __name__ == '__main__':
    unittest.main()
