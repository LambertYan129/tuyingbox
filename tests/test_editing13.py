"""Short synthetic media exercises the actual edit filters without network or user data."""
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import conversion as cv
import editing
import encoders
import media


class EditorTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(prefix="测试 渲染'")))
        self.log = []
        self.control = media.ToolControl()

    def apply(self, *paths, **opts):
        return editing.run(list(paths), self.root, {"encoder": "cpu", **opts}, lambda n: None,
                           self.log.append, self.control)[0]


class PhotoTests(EditorTests):
    def setUp(self):
        super().setUp()
        self.src = self.root / "横屏.jpg"
        exif = Image.Exif()
        exif[315] = "Test"
        exif[274] = 6
        with Image.new("RGB", (240, 140), "#173427") as image:
            image.save(self.src, exif=exif)

    def test_rotate_crop_watermark_resize_and_strip(self):
        raw = self.src.read_bytes()
        settings = dict(mode="image", target="JPG", crop=[0, 12, 100, 180], rotation=270, width=360,
                        imageQuality=89, watermark="图影盒", watermarkPosition="tl", stripExif=True)
        paths = [self.apply(self.src, **settings) for _ in range(2)]
        self.assertNotEqual(*paths)
        self.assertEqual(raw, self.src.read_bytes())
        with Image.open(paths[0]) as output:
            self.assertEqual(output.size, (360, 200))
            self.assertFalse(output.getexif())
            self.assertGreater(output.getextrema()[0][1], 180)

    def test_keep_tags_normalize_orientation(self):
        path = self.apply(self.src, mode="image", target="PNG", stripExif=False, scale=50)
        with Image.open(path) as out:
            self.assertEqual(out.getexif()[315], "Test")
            self.assertEqual(out.size, (70, 120))
            self.assertNotIn(274, out.getexif())

    def test_bounds_and_cancel(self):
        for opts in [dict(crop=[0, 0, 500, 500]), dict(width=20000, height=20000), dict(suffix="../")]:
            with self.assertRaises(ValueError):
                self.apply(self.src, mode="image", target="JPG", **opts)
        self.control.cancel()
        with self.assertRaises(media.TaskCancelled):
            self.apply(self.src, mode="image", target="JPG")
        self.assertEqual(list(self.root.iterdir()), [self.src])

    def test_animated(self):
        path = self.root / "anim.gif"
        with Image.new("RGB", (40, 20), "red") as a, Image.new("RGB", (40, 20), "green") as b:
            a.save(path, save_all=True, append_images=[b], duration=[50, 200], loop=3)
        dest = self.apply(path, mode="image", target="GIF", rotation=90)
        with Image.open(dest) as output:
            self.assertEqual(output.size, (20, 40))
            self.assertEqual(output.n_frames, 2)
            output.seek(1)
            self.assertEqual(output.info["duration"], 200)

    def test_encoder_fallback(self):
        args = []

        def invoke(codecs):
            args.append(codecs[1])
            if len(args) == 1:
                raise RuntimeError("GPU busy")

        with patch.object(encoders, "detect", return_value=["cpu", "nvenc"]):
            encoders.encode({"target": "MP4"}, invoke, self.log.append, self.control)
            self.assertEqual(args, ["h264_nvenc", "libx264"])
            self.assertIn("libvpx-vp9", encoders.video_args({"target": "WebM", "encoder": "nvenc"}))


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "需要 FFmpeg")
class AVTests(EditorTests):
    @staticmethod
    def generate(*args):
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", *args], check=True, timeout=15,
                       creationflags=media.NO_WINDOW)

    def setUp(self):
        super().setUp()
        self.src = self.root / "双语.mkv"
        title = self.root / "demo.srt"
        title.write_text("1\n00:00:00,100 --> 00:00:00,500\nHi\n")
        self.generate("-f", "lavfi", "-i", "testsrc2=s=320x240:r=25:d=1",
                      "-f", "lavfi", "-i", "sine=f=440:d=1:r=44100",
                      "-f", "lavfi", "-i", "sine=f=880:d=1:r=48000",
                      "-i", title, "-map", "0", "-map", "1", "-map", "2", "-map", "3",
                      "-metadata:s:a:1", "language=jpn", "-c:v", "libx264", "-c:a", "flac", self.src)

    def test_video_segments_and_speed(self):
        dest = self.apply(self.src, mode="video", target="MP4", crop=[2, 4, 144, 96], width=288, fps=30,
                          videoBitrate=500, start="00:00:00.2", end="0.8", audioTracks=[1])
        result = cv.probe(dest)
        video = editing._video(result)
        self.assertEqual((video["width"], video["height"]), (288, 192))
        self.assertEqual(video["r_frame_rate"], "30/1")
        self.assertEqual(len(cv.audio_tracks(result)), 1)
        self.assertEqual(cv.audio_tracks(result)[0]["tags"]["language"], "jpn")
        self.assertAlmostEqual(cv.source_duration(result), .6, delta=.05)
        dest = self.apply(self.src, mode="speed", target="MKV", by_duration=True, speed="2")
        self.assertIn("变速_2s", dest.name)
        result = cv.probe(dest)
        self.assertAlmostEqual(cv.source_duration(result), 2, delta=.08)
        self.assertEqual(len(cv.audio_tracks(result)), 2)

    def test_remux_with_subtitles_and_no_audio(self):
        dest = self.apply(self.src, mode="video", target="MKV", encoding="仅无损封装", audioTracks=[])
        result = cv.probe(dest)
        self.assertFalse(cv.audio_tracks(result))
        self.assertIn("subtitle", [s["codec_type"] for s in result["streams"]])

    def test_lossless_extract_and_merged_audio(self):
        audio = self.apply(self.src, mode="extract", target="MP3", track=1, lossless=True)
        self.assertEqual(audio.suffix, ".flac")
        self.assertEqual(cv.audio_tracks(cv.probe(audio))[0]["sample_rate"], "48000")
        ogg = self.apply(audio, mode="audio", target="OGG", quality="高画质 / 高音质")
        self.assertEqual(cv.audio_tracks(cv.probe(ogg))[0]["codec_name"], "vorbis")
        dest = self.apply(audio, mode="audio", target="WAV", start=0, end=.8, speed=2, sampleRate=32000, volume=0)
        result = cv.probe(dest)
        self.assertAlmostEqual(cv.source_duration(result), .4, delta=.01)
        self.assertEqual(cv.audio_tracks(result)[0]["sample_rate"], "32000")
        raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", dest, "-f", "s16le", "-"],
                                      creationflags=media.NO_WINDOW, timeout=10)
        self.assertTrue(raw)
        self.assertFalse(any(raw))
        merged = self.apply(dest, audio, mode="audio", target="MP3", sampleRate=44100, bitrate=128, merge=True)
        self.assertAlmostEqual(cv.source_duration(cv.probe(merged)), 1.4, delta=.08)

    def test_mixed_silent_video_merge(self):
        silent = self.root / "竖屏.mp4"
        self.generate("-f", "lavfi", "-i", "color=s=120x240:r=30:d=0.8", silent)
        merged = self.apply(self.src, silent, mode="video", target="MP4", merge=True)
        result = cv.probe(merged)
        self.assertAlmostEqual(cv.source_duration(result), 1.8, delta=.09)
        self.assertEqual(len(cv.audio_tracks(result)), 2)
        self.assertEqual(editing._shape(editing._video(result)), (320, 240))
        self.assertEqual(cv.audio_tracks(result)[1]["tags"]["language"], "jpn")

    def test_validation(self):
        with self.assertRaises(ValueError):
            self.apply(self.src, mode="video", target="MP4", start=.8, end=.7)
        with self.assertRaises(ValueError):
            self.apply(self.src, mode="video", target="MP4", encoding="仅无损封装", fps=60)
        with self.assertRaises(ValueError):
            self.apply(self.src, mode="video", target="MP4", audioTracks=[2])


if __name__ == "__main__":
    unittest.main()
