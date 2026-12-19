import sys
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import downloads
import media


class DownloadOptionsTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.logs = []
        self.progress = []
        self.control = downloads.DownloadControl()
        self.url = 'https://www.youtube.com/watch?v=demo'
        tools = patch.object(media, 'tool', side_effect=lambda name: name)
        tools.start()
        self.addCleanup(tools.stop)

    def start(self, options=None, kind='video', url=None):
        return downloads.run(kind, url or self.url, self.root, {}, options or {}, self.control,
                             self.logs.append, lambda n, msg: self.progress.append((n, msg)))

    def test_video_customization_and_progress(self):
        def run(args, report, *, control):
            self.assertIs(control, self.control)
            self.assertEqual(args[-2:], ['--', self.url])
            self.assertIn('deno:deno', args)
            self.assertIn('--write-thumbnail', args)
            self.assertIn('--write-subs', args)
            self.assertIn('--write-auto-subs', args)
            self.assertIn('res:1080,vcodec:h264,vext:mp4,aext:m4a', args)
            self.assertIn('%(upload_date)s_%(title).150B.%(ext)s', args)
            self.assertIn('socks5://127.0.0.1:1080', args)
            report('[download]  12.5% of  20MiB at 2MiB/s ETA 00:09')
            report('https://example.org/movie?token=secret')
            return 0

        with patch.object(media, 'run_tool', side_effect=run):
            self.start(dict(quality='1080', format='mp4', codec='h264', bySite=True,
                            subtitles='both', languages='zh.*,en', thumbnail=True,
                            template='{上传日期}_{标题}', proxy='socks5://127.0.0.1:1080'))
        self.assertTrue((self.root / 'YouTube').is_dir())
        self.assertEqual(self.progress[0], (12.5, '20MiB · 2MiB/s · 剩余 00:09'))
        self.assertEqual(self.progress[-1][0], 100)
        self.assertNotIn('secret', str(self.logs))

    def test_original_audio_and_existing_files(self):
        existing = self.root / 'demo.mp3'
        existing.write_bytes(b'first')

        def run(args, *unused, **kwargs):
            self.assertIn('--extract-audio', args)
            self.assertEqual(args[args.index('--audio-format') + 1], 'mp3')
            directory = Path(args[args.index('--paths') + 1])
            self.assertNotEqual(directory, self.root)
            (directory / 'demo.mp3').write_bytes(b'new')
            return 0

        with patch.object(media, 'run_tool', side_effect=run):
            self.start({'audio': 'mp3'})
            self.assertEqual(existing.read_bytes(), b'first')
            self.start({'audio': 'mp3', 'duplicate': 'number'})
            self.assertEqual((self.root / 'demo (2).mp3').read_bytes(), b'new')
        self.assertEqual(existing.read_bytes(), b'first')

    def test_image_options_and_numbered_output(self):
        def run(args, *unused, **kwargs):
            folder = Path(args[args.index('--directory') + 1])
            self.assertIn('extractor.proxy-env=false', args)
            self.assertIn('1-15', args)
            self.assertIn('20251002', args[args.index('--filter') + 1])
            (folder / 'photo.jpg').write_bytes(b'photo')
            return 0
        with patch.object(media, 'run_tool', side_effect=run):
            for _ in range(2):
                self.start(dict(site='twitter', limit=15, since='2025-10-02', proxy='direct',
                                duplicate='number'), 'image', '@demo')
        self.assertEqual((self.root / 'demo' / 'photo (2).jpg').read_bytes(), b'photo')

    def test_retries_and_diagnosis(self):
        with patch.object(self.control.cancelled, 'wait') as wait, patch.object(
                media, 'run_tool', side_effect=[1, 0]) as run:
            self.start({'retries': 1})
            wait.assert_called_once_with(1)
            self.assertEqual(run.call_count, 2)

        def failure(args, report, **kwargs):
            report('The provided YouTube account cookies are no longer valid.')
            report('ERROR: unable to download video data: HTTP Error 403: Forbidden')
            return 1

        with patch.object(media, 'run_tool', side_effect=failure), self.assertRaisesRegex(
                RuntimeError, 'Cookies 可能失效'):
            self.start({'retries': 0})

    def test_cookie_metadata_only(self):
        jar = self.root / 'test.txt'
        self.assertEqual(downloads.cookie_status('youtube', jar), '文件不存在')
        jar.write_text('[{}]', encoding='utf8')
        self.assertIn('格式错误', downloads.cookie_status('youtube', jar))
        row = '#N/A\n#HttpOnly_.youtube.com\tTRUE\t/\tTRUE\t1\tname\tvalue\n'
        jar.write_text('# Netscape HTTP Cookie File\n' + row, encoding='utf8')
        self.assertEqual(downloads.cookie_status('youtube', jar), '疑似已过期')
        self.assertIn('未找到', downloads.cookie_status('instagram', jar))
        with jar.open('a', encoding='utf8') as file:
            file.write('.youtube.com\tTRUE\t/\tTRUE\t0\ta\tb\n')
        self.assertEqual(downloads.cookie_status('youtube', jar), '已配置')

    def test_options_are_restricted(self):
        with patch.object(media, 'run_tool') as process:
            for options in ({'proxy':'file:///C:/'}, {'quality':'-1'}, {'retries':-1},
                            {'subtitles':'auto','languages':'(a+)+'}, {'template':'../{ID}'},
                            {'template':'%(title)s'}, {'template':'{未知}'}):
                with self.subTest(options=options), self.assertRaises(ValueError):
                    self.start(options)
            process.assert_not_called()

    def test_cancel_never_resumes_terminated_process(self):
        self.control.paused.set()
        with patch.object(self.control, '_change_processes') as change, patch.object(self.control, '_resume') as resume:
            self.control.cancel()
            change.assert_called_once_with('kill')
            resume.assert_not_called()
            self.assertFalse(self.control.paused.is_set())

    def test_child_process_pause_resume_and_cancel(self):
        command = [sys.executable, '-c', 'import time; time.sleep(30)']
        exceptions = []

        def run():
            try:
                media.run_tool(command, self.logs.append, control=self.control)
            except Exception as error:
                exceptions.append(error)

        worker = Thread(target=run)
        worker.start()
        try:
            deadline = time.monotonic() + 5
            while self.control.process is None and time.monotonic() < deadline:
                time.sleep(.02)
            self.assertIsInstance(self.control.process, subprocess.Popen)
            self.control.pause()
            self.assertTrue(self.control.paused.is_set())
            self.assertIsNone(self.control.process.poll())
            self.control.resume()
            self.assertFalse(self.control.paused.is_set())
            self.control.pause()
        finally:
            self.control.cancel()
            worker.join(timeout=3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(len(exceptions), 1)
        self.assertIsInstance(exceptions[0], media.TaskCancelled)


if __name__ == '__main__':
    unittest.main()
