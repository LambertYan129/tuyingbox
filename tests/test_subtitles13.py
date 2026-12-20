"""Offline subtitle regression suite; every media sample is generated locally."""
import io
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import conversion as cv
import media
import subtitles


def pgs_fixture():
    # A solid green 50x12 rectangle at (20, 70) from 500 to 1500 ms.
    def u16(i):
        return struct.pack('>H', i)

    def segment(t, kind, payload=b''):
        return b'PG' + struct.pack('>IIBH', int(t * 90000), 0, kind, len(payload)) + payload

    dimensions = u16(128) + u16(96) + b'\x10'
    rect = u16(20) + u16(70) + u16(50) + u16(12)
    image = rect[4:] + (b'\x01' * 50 + b'\0\0') * 12
    return b''.join([
        segment(.5, 0x16, dimensions + bytes([0, 0, 128, 0, 0, 1, 0, 0, 0, 0]) + rect[:4]),
        segment(.5, 0x17, b'\x01\x00' + rect),
        segment(.5, 0x14, bytes([0, 0, 1, 145, 34, 54, 255])),
        segment(.5, 0x15, bytes([0, 0, 0, 192, 0]) + u16(len(image)) + image),
        segment(.5, 0x80),
        segment(1.5, 0x16, dimensions + bytes([0, 1, 0, 0, 0, 0])),
        segment(1.5, 0x80),
    ])


def ffmpeg(*args):
    return subprocess.check_output([shutil.which('ffmpeg'), '-v', 'error', '-nostdin', *args],
                                   creationflags=media.NO_WINDOW)


def light(img, top=False):
    y = 0 if top else img.height // 2
    box = img.crop((0, y, img.width, y + img.height // 2))
    return sum(channel > 64 for channel in box.convert('RGB').tobytes())


def frame(file, at):
    data = ffmpeg('-ss', str(at), '-i', file, '-frames:v', '1', '-f', 'image2pipe', '-c:v', 'png', '-')
    return Image.open(io.BytesIO(data))


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg and FFprobe required')
class SubtitleIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name) / "轨道 [test]; one's, A"
        cls.root.mkdir()
        cls.video = cls.root / '输入.mkv'
        cls.sup = cls.root / '外部.sup'
        cls.sup.write_bytes(pgs_fixture())
        cls.srt = cls.root / '文本.srt'
        cls.srt.write_text('1\n00:00:00,500 --> 00:00:01,500\nSubtitle\n', 'utf8')
        fonts = []
        font = Path('C:/Windows/Fonts/arial.ttf')
        if font.is_file():
            copied = cls.root / '附带字体.ttf'
            shutil.copyfile(font, copied)
            fonts = ['-attach', copied, '-metadata:s:t', 'mimetype=application/x-truetype-font']
        ffmpeg('-f', 'lavfi', '-i', 'color=black:s=128x96:r=10:d=2', '-f', 'lavfi', '-i', 'sine=d=2',
               '-i', cls.srt, '-itsoffset', '0.5', '-i', cls.sup,
               '-map', '0:v', '-map', '1:a', '-map', '1:a', '-map', '2:s', '-map', '3:s',
               '-c:v', 'libx264', '-c:a', 'flac', '-c:s', 'copy', '-metadata:s:a:1', 'language=jpn',
               '-metadata:s:s:0', 'language=eng', *fonts, cls.video)

    def setUp(self):
        self.out = Path(self.enterContext(TemporaryDirectory()))

    def process(self, action, subs, **kw):
        opts = {'subAction': action, 'subs': subs, 'encoder': 'cpu', **kw}
        reports = []
        result = subtitles.run(self.video, self.out, opts, reports.append, lambda _: None, media.ToolControl())
        self.assertEqual(reports[-1], 100)
        self.assertFalse(list(self.out.glob('.tuyingbox-*')))
        return result

    def preview(self, subs, time=1, **kw):
        opts = {'subAction': 'dual' if len(subs) == 2 else 'burn', 'subs': subs, **kw}
        return Image.open(io.BytesIO(subtitles.preview(self.video, opts, time)))

    def test_graphics_external_and_embedded_burn_preview_and_clear(self):
        for track in [{'path': str(self.sup)}, {'index': 4}]:
            with self.subTest(track=track):
                self.assertGreater(light(self.preview([track])), 400)
                result, = self.process('burn', [track], audioTracks=[])
                self.assertEqual(light(frame(result, .2)), 0)
                self.assertGreater(light(frame(result, 1)), 400)
                self.assertEqual(light(frame(result, 1.9)), 0)
                self.assertFalse(cv.audio_tracks(cv.probe(result)))
                self.assertEqual(light(self.preview([{**track, 'offset': .8}], .8)), 0)

    def test_dual_text_preserves_other_tracks_and_selects_audio(self):
        subs = [{'index': 3}, {'path': str(self.srt)}]
        img = self.preview(subs, fontsDir=str(self.root))
        self.assertGreater(light(img, True), 10)
        self.assertGreater(light(img), 10)
        result, = self.process('dual', subs, target='MKV', audioTracks=[1], keepSubs=True)
        streams = cv.probe(result)['streams']
        audio = [s for s in streams if s['codec_type'] == 'audio']
        self.assertEqual(len(audio), 1)
        self.assertEqual(audio[0]['tags']['language'], 'jpn')
        self.assertEqual([s['codec_name'] for s in streams if s['codec_type'] == 'subtitle'],
                         ['hdmv_pgs_subtitle'])
        self.assertGreater(light(frame(result, 1), True), 10)

    def test_only_fonts_are_staged_from_a_mixed_folder(self):
        track = subtitles.Track(self.srt, 0, 'subrip', 'SRT', '', 0, 0, False)
        subtitles._font_option(str(self.root), self.out, [track])
        staged = list((self.out / 'fonts').iterdir())
        self.assertEqual(len(staged), len(list(self.root.glob('*.ttf'))))
        self.assertTrue(all(path.suffix == '.ttf' for path in staged))

    def test_dual_bitmap_top(self):
        img = self.preview([{'index': 3}, {'index': 4}])
        self.assertGreater(light(img, True), 400)
        self.assertGreater(light(img), 10)

    def test_vobsub_pair(self):
        idx = self.out / '字幕.idx'
        sub = idx.with_suffix('.sub')
        ffmpeg('-i', self.sup, '-map', '0:s', '-c:s', 'dvdsub', '-f', 'vob', sub)
        # Set the DVD stop-display command to about one second. A PGS clear
        # packet is a separate event and is not part of the DVD bitmap itself.
        original = sub.read_bytes()
        sub.write_bytes(original.replace(b'\xff\xff\x00\x34\x02\xff', b'\x00\x58\x00\x34\x02\xff'))
        idx.write_text('# VobSub index file, v7 (do not modify this line!)\nsize: 128x96\npalette: '
                       + ', '.join(['00FF00'] * 16) +
                       '\nid: en, index: 0\ntimestamp: 00:00:00:500, filepos: 000000000\n', 'ascii')
        tracks = [dict(path=str(idx), index=0)]
        self.assertGreater(light(self.preview(tracks)), 400)
        out, = self.process('burn', tracks)
        self.assertEqual(light(frame(out, .2)), 0)
        self.assertGreater(light(frame(out, 1)), 400)
        self.assertEqual(light(frame(out, 1.9)), 0)
        mks, = self.process('extract', tracks)
        self.assertEqual(cv.probe(mks)['streams'][0]['codec_name'], 'dvd_subtitle')

    def test_ass_ssa_webvtt_and_mp4_text(self):
        for ext, codec in [('ass', 'ass'), ('ssa', 'ssa'), ('vtt', 'webvtt')]:
            with self.subTest(codec=codec):
                f = self.out / f'字幕.{ext}'
                ffmpeg('-i', self.srt, '-map', '0:s', '-c:s', codec, f)
                self.assertGreater(light(self.preview([dict(path=str(f))])), 10)
        mp4 = self.out / '电影.mp4'
        ffmpeg('-i', self.video, '-map', '0:v', '-map', '0:s:0', '-c:v', 'copy', '-c:s', 'mov_text', mp4)
        image = subtitles.preview(mp4, dict(subs=[dict(index=1)]), 1)
        self.assertGreater(light(Image.open(io.BytesIO(image))), 10)
        mkv, = subtitles.run(mp4, self.out, dict(subAction='soft', subs=[dict(path=str(self.srt))],
                                                keepSubs=True), lambda _: None, lambda _: None)
        self.assertEqual([s['codec_name'] for s in cv.probe(mkv)['streams']], ['h264', 'subrip', 'subrip'])

    def test_negative_offset_does_not_move_video(self):
        out, = self.process('soft', [dict(index=3, offset=-.75)], target='MKV')
        info = cv.probe(out)
        self.assertEqual(float(info['streams'][0]['start_time']), 0)
        restored, = subtitles.run(out, self.out, dict(subAction='extract', subs=[dict(index=3)]),
                                  lambda _: None, lambda _: None)
        self.assertIn('00:00:00,000 --> 00:00:00,750', restored.read_text('utf8'))

    def test_extraction_and_soft_mux(self):
        srt, sup = self.process('extract', [{'index': 3}, {'index': 4}])
        self.assertIn('Subtitle', srt.read_text('utf8'))
        self.assertEqual(sup.suffix, '.sup')
        self.assertTrue(sup.read_bytes().startswith(b'PG'))
        self.assertGreater(light(self.preview([{'path': str(sup)}])), 400)
        soft, = self.process('soft', [{'index': 4}, {'path': str(srt), 'offset': .25}], target='MKV')
        info = cv.probe(soft)
        tracks = [s['codec_name'] for s in info['streams'] if s['codec_type'] == 'subtitle']
        self.assertEqual(tracks, ['hdmv_pgs_subtitle', 'subrip'])
        restored, = subtitles.run(soft, self.out, dict(subAction='extract', subs=[dict(index=4)]),
                                  lambda _: None, lambda _: None)
        self.assertIn('00:00:00,750', restored.read_text('utf8'))

    def test_separate_with_delays_and_collision(self):
        p = self.out / '输入_字幕压制_same.mp4'
        p.write_bytes(b'do not overwrite')
        results = self.process('separate', [dict(index=3, label='same', offset=.6),
                                            dict(index=3, label='same', offset=-.3)])
        self.assertEqual(len(set(results)), 2)
        self.assertEqual(p.read_bytes(), b'do not overwrite')
        self.assertEqual(light(frame(results[0], .8)), 0)
        self.assertGreater(light(frame(results[1], .8)), 10)
        self.assertGreater(light(frame(results[0], 1.3)), 10)

    def test_reject_invalid_tracks_and_missing_pairs(self):
        for action, tracks in [('burn', [dict(index=1)]), ('dual', [dict(index=3)]),
                               ('burn', [{'path': str(self.out / 'only.idx')}])]:
            with self.assertRaises(ValueError):
                self.process(action, tracks)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_cancel_before_encoding(self):
        control = media.ToolControl()
        control.cancel()
        with self.assertRaises(media.TaskCancelled):
            subtitles.run(self.video, self.out, dict(subs=[dict(index=3)]), lambda _: None, lambda _: None, control)
        self.assertEqual(list(self.out.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
