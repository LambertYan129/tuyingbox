"""v1.3 controller, editor dispatch, per-episode mapping and migrations."""
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "src"))
import editor_tasks as editor
import jobs
from core import Service


class EditorJobs(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.app = Service(self.root, self.root, lambda msg:None)
        self.addCleanup(self.app.jobs.shutdown)

    def test_config_and_presets(self):
        for mode, new in (("audio", "audioEdit"), ("extract", "audioEdit"), ("image", "imageEdit"),
                          ("subtitle", "videoEdit"), ("speed", "videoEdit")):
            self.assertEqual(jobs.validated(dict(last="convert",convert=dict(mode=mode)))["last"], new)
        s = jobs.validated(dict(last="collage"))
        self.assertEqual((s["last"],s["convert"]["mode"]),("imageEdit","collage"))
        presets=[dict(id="13",page="videoEdit",tool="subtitle",name="简日",options=dict(subRule={"language":"chs"}))]
        self.app.call("settings",dict(editPresets=presets))
        self.assertEqual(jobs.Jobs(self.root,lambda _:None).settings["editPresets"],presets)
        self.assertEqual(self.app.call("init",{})["history"],[])
        self.assertIsNone(self.app.jobs._history)
        self.assertEqual(self.app.call("history",{}),[])

    def test_filename_episode_and_language(self):
        video=Path("第 1 季 S01E06.mkv")
        self.assertEqual(editor.affinity(video,Path("第 1 季 S01E06.srt")), "exact")
        self.assertEqual(editor.affinity(video,Path("第 1 季 S01E06.chs.srt")), "name")
        self.assertEqual(editor.affinity(video,Path("Episode EP06.eng.ass")), "episode")
        self.assertEqual(editor.affinity(video,Path("第 2 季 S02E06.ass")), "")
        self.assertEqual(editor.affinity(video,Path("EP60.ass")), "")
        for text,lang in [("字幕.jp","ja"),("[字幕组]简日双语","chs"),("name.TC","cht"),
                          ("movie.zh-hans","chs"),("ep22.eng", "en")]:
            self.assertEqual(editor.language(text),lang)

    def test_candidate_list_and_manual_override(self):
        source = self.root/"EP07.mkv"
        source.touch()
        (self.root/"EP07.chs.ass").touch()
        (self.root/"EP08.chs.ass").touch()
        external=self.root/"另外的字幕"
        external.mkdir()
        (external/"[CR] [07].eng.srt").touch()
        other=external/"独立文件.srt"
        other.touch()
        streams=[dict(index=4,codec_type="subtitle",codec_name="hdmv_pgs_subtitle",
                      tags={"title":"日文","language":"jpn"},disposition={"forced":1}),
                 dict(index=5,codec_type="attachment",tags={"filename":"poster.jpg"}),
                 dict(index=6,codec_type="attachment",tags={"filename":"my.ttf"})]
        with patch.object(editor,"probe",return_value=dict(streams=streams)):
            result=self.app.call("subtitleList",dict(path=str(source),folder=str(external),extra=[str(other)]))
        self.assertEqual(result["fonts"],["my.ttf"])
        self.assertEqual([t["match"] for t in result["tracks"]],["embedded","name","episode","manual"])
        self.assertTrue(result["tracks"][0]["forced"])
        self.assertEqual(result["tracks"][0]["codec"],"PGS")

    def test_per_file_track_selection_preflight_and_merge(self):
        data=dict(kind="edit",paths=["a.mkv","b.mkv"],options=dict(
            mode="subtitle",subMap={"a.mkv":[{"index":4}]},target="MP4"))
        with self.assertRaisesRegex(ValueError,"b.mkv"):
            self.app.call("submit", data)
        self.assertFalse(self.app.jobs.tasks)
        data["options"]["subMap"]["b.mkv"]=[dict(path="b.srt")]
        first,second=editor.split_tasks(data)
        self.assertEqual(first["options"]["subs"],[{"index":4}])
        self.assertEqual(second["options"]["subs"],[{"path":"b.srt"}])
        data.update(options=dict(mode="video",target="MP4",merge=True))
        self.assertEqual(len(editor.split_tasks(data)),1)
        data["options"]["merge"]=False
        self.assertEqual(len(editor.split_tasks(data)),2)

    def test_real_queue_edit_and_safe_names(self):
        input_path=self.root/"照片.png"
        Image.new("RGB",(24,16),"blue").save(input_path)
        data=dict(kind="edit",paths=[str(input_path)],output="",options=dict(
            mode="image",target="PNG",scale=50,suffix="_成品"))
        tasks = [self.app.call("submit",data)["ids"][0] for i in range(2)]
        deadline=time.monotonic()+10
        while self.app.jobs.active() and time.monotonic()<deadline:
            time.sleep(0.04)
        for key in tasks:
            self.assertEqual(self.app.jobs.tasks[key]["status"],"done")
        for suffix in [""," (2)"]:
            with Image.open(self.root/("照片_成品"+suffix+".png")) as img:
                self.assertEqual(img.size,(12,8))
        with Image.open(input_path) as img:
            self.assertEqual(img.size,(24,16))
