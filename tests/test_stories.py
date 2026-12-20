"""Stories integration tests use generated media, intercepted pages, and no user profile."""
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import requests
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
import conversion
import downloads
import instagram_stories as story
import media


ITEM = '4055590101505117163'
URL = f'https://www.instagram.com/stories/artist.name/{ITEM}/'
VIDEO = 'https://s.cdninstagram.com/video.mp4?signature=not-for-logs'
IMAGE = 'https://s.cdninstagram.com/photo.jpg'
KEY = ('artist.name', ITEM)
CHROME = ROOT / 'dist/v1.3.1/tools/chromium/chrome-headless-shell.exe'


class StoryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.logs = []
        self.progress = []
        self.control = downloads.DownloadControl()

    def start(self, kind, **options):
        return downloads.run(kind, URL + '?igsh=secret-share', self.folder, {},
                             dict(site='instagram', **options), self.control, self.logs.append,
                             lambda n, message: self.progress.append((n, message)))

    @staticmethod
    def gallery_error(status=500):
        def run(args, report, **kwargs):
            report(f"[instagram][error] HttpError: '{status} Error' for '{VIDEO}'")
            return 1
        return run

    @staticmethod
    def response(data):
        r = requests.Response()
        r.status_code, r._content = 200, data
        r.raw = io.BytesIO(data)
        r.headers['Content-Length'] = str(len(data))
        return r

    def test_links_without_share_token(self):
        self.assertEqual(story.parse_link(URL + '?igsh=secret'), KEY)
        self.assertEqual(story.parse_link(URL.rstrip('/')), KEY)
        self.assertEqual(story.parse_link(f'https://instagram.com/stories/Artist.Name/?story_media_id={ITEM}'), KEY)
        for link in ('https://instagram.com/reel/abc/', 'https://instagram.com/p/abc/',
                     'https://instagram.com/stories/artist/', 'https://instagram.com/stories/highlights/123/',
                     'https://elsewhere.example/stories/artist/123/'):
            self.assertIsNone(story.parse_link(link))
        for bad in ('https://instagram.com/stories/artist/12x3/', 'https://instagram.com/stories/a/?story_media_id='):
            with self.assertRaises(ValueError):
                story.parse_link(bad)

    def test_metadata_is_id_and_owner_specific_and_does_not_select_posters(self):
        photo = dict(pk=ITEM, media_type=1, image_versions2={'candidates': [{'url': IMAGE}]})
        video = dict(pk=int(ITEM), media_type=2, video_versions=[dict(url=VIDEO, width=1080)])
        other = dict(video, pk='333')
        self.assertEqual(story._from_json({'items': [video, other]}, KEY), ('视频', VIDEO, None))
        self.assertEqual(story._from_json([other, photo], KEY), ('图片', IMAGE, ''))
        self.assertEqual(story._from_json({'id': ITEM + '_321', 'display_url': IMAGE,
                                          'is_video': False}, KEY), ('图片', IMAGE, ''))
        graph = {'id': ITEM, 'video_resources': [{'src': VIDEO, 'config_width': 720}]}
        self.assertEqual(story._payload(json.dumps(graph, indent=2), KEY)[:2], ('视频', VIDEO))
        self.assertIsNone(story._from_json([other, dict(photo, media_type=2),
                                           dict(video, user=dict(username='different'))], KEY))
        for url in ('https://s.cdninstagram.com.example/file', 'https://user@cdn.fbcdn.net/foo',
                    'http://cdn.fbcdn.net/foo', 'https://127.0.0.1/', 'data:foo', None):
            self.assertFalse(story._cdn(url))

    def test_photo_and_duplicate_policy(self):
        def gallery(args, collect, **kwargs):
            self.assertEqual(args[-1], URL)
            self.assertEqual(args[args.index('--retries') + 1], '0')
            self.assertLessEqual(kwargs['stall_timeout'], 35)
            collect('STORY\t999\t' + VIDEO + '\t' + IMAGE)
            collect('STORY\t' + ITEM + '\tNone\t' + IMAGE)
            return 0
        data = io.BytesIO()
        Image.new('RGB', (32, 48)).save(data, 'JPEG')
        with patch.object(media, 'run_tool', gallery), patch.object(
                requests.Session, 'get', side_effect=lambda *a, **kw: self.response(data.getvalue())) as get:
            with self.assertRaisesRegex(ValueError, '图片，没有视频'):
                self.start('video')
            get.assert_not_called()
            for dup in ('skip', 'skip', 'number'):
                self.start('image', duplicate=dup)
            self.assertEqual(get.call_args.args[0], IMAGE)
            self.assertFalse(get.call_args.kwargs['allow_redirects'])
        self.assertEqual(len(list(self.folder.glob('*.jpg'))), 2)
        self.assertTrue((self.folder / f'artist.name_Story_{ITEM}.jpg').is_file())
        self.assertEqual(self.progress[-1], (100, '已完成'))

    def test_unauthorized_not_retried_and_no_sensitive_urls(self):
        with patch.object(story, '_browser') as player:
            for code in (401, 403, 429):
                with patch.object(media, 'run_tool', side_effect=self.gallery_error(code)) as run:
                    with self.assertRaisesRegex(ValueError, f'HTTP {code}'):
                        self.start('video', retries=10)
                    run.assert_called_once()
            player.assert_not_called()
        self.assertNotIn('secret-share', str(self.logs))
        self.assertNotIn('not-for-logs', str(self.logs))

    def test_timeout_falls_back_only_once_and_cancel_stops_entire_task(self):
        with patch.object(media, 'run_tool', side_effect=subprocess.TimeoutExpired('gallery', 1)), patch.object(
                story, '_browser', side_effect=RuntimeError('网页超时')) as player:
            with self.assertRaisesRegex(RuntimeError, '网页超时'):
                self.start('video', retries=10)
            player.assert_called_once()
        self.control.cancel()
        with patch.object(story, '_gallery') as gallery, self.assertRaises(media.TaskCancelled):
            self.start('image')
        gallery.assert_not_called()

    def test_no_false_completion_or_invalid_files(self):
        with patch.object(media, 'run_tool', return_value=0), patch.object(
                story, '_browser', return_value=('视频', VIDEO, IMAGE)), patch.object(
                requests.Session, 'get', return_value=self.response(b'<html>Sign in</html>')):
            with self.assertRaisesRegex(RuntimeError, 'MP4'):
                self.start('image')
        self.assertEqual(list(self.folder.iterdir()), [])
        self.assertNotIn('not-for-logs', str(self.logs))

    @unittest.skipUnless(media.tool('ffmpeg') and media.tool('ffprobe'), '需要 FFmpeg 工具')
    def test_500_falls_back_once_with_video_and_audio(self):
        data = subprocess.check_output([
            media.require_tool('ffmpeg'), '-loglevel', 'error', '-nostdin', '-f', 'lavfi',
            '-i', 'color=size=64x96:duration=0.3', '-f', 'lavfi', '-i', 'sine=duration=0.3',
            '-c:v', 'libx264', '-c:a', 'aac', '-movflags', 'frag_keyframe+empty_moov', '-f', 'mp4', '-',
        ], creationflags=media.NO_WINDOW)
        with patch.object(media, 'run_tool', side_effect=self.gallery_error()) as run, patch.object(
                story, '_browser', return_value=('视频', VIDEO, IMAGE)) as browser, patch.object(
                requests.Session, 'get', return_value=self.response(data)):
            self.start('image')
            run.assert_called_once()
            browser.assert_called_once()
        target = self.folder / f'artist.name_Story_{ITEM}.mp4'
        self.assertEqual(target.read_bytes(), data)
        self.assertTrue(conversion.audio_tracks(conversion.probe(target)))
        self.assertIn('HTTP 500', str(self.logs))
        self.assertNotIn('not-for-logs', str(self.logs))
        with patch.object(story, '_gallery', return_value=('视频', VIDEO, IMAGE)), patch.object(
                requests.Session, 'get', return_value=self.response(data)):
            self.start('video', audio='original')
        self.assertTrue(target.with_suffix('.m4a').is_file())

    @unittest.skipUnless(CHROME.is_file(), '需要本地便携版 Chromium 进行离线集成测试')
    def test_bundled_browser_with_intercepted_story_page(self):
        payload = {'items': [{'pk': '123', 'video_url': 'https://s.cdninstagram.com/other.mp4'},
                             {'pk': int(ITEM), 'video_versions': [{'url': VIDEO}]}]}
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=str(CHROME), headless=True)
            try:
                page = browser.new_page()
                def intercept(route):
                    if route.request.url == URL:
                        route.fulfill(content_type='text/html', body='<script>fetch("/graphql/")</script>')
                    elif route.request.url.endswith('/graphql/'):
                        route.fulfill(content_type='application/json', body=json.dumps(payload))
                    else:
                        route.abort()
                page.route('**/*', intercept)
                result = story._read_player(page, KEY, URL, 5, self.control, lambda *a: None)
                self.assertEqual(result[:2], ('视频', VIDEO))
            finally:
                browser.close()


if __name__ == '__main__':
    unittest.main()
