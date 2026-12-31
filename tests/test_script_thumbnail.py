import sys, unittest, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from yt_autopilot.config import Settings
from yt_autopilot.script_generator import template_script
from yt_autopilot.subtitles import caption_cues, write_srt
from yt_autopilot.thumbnail import make_thumbnails, thumbnail_phrases
from PIL import Image


class ScriptTests(unittest.TestCase):
    def test_template_varies_by_topic(self):
        s = Settings.load()
        a = template_script("How index funds work", "finance", s.niche("finance"), "long")
        b = template_script("Why the sky is blue", "science", s.niche("science"), "long")
        self.assertNotEqual(a.full_text, b.full_text)
        self.assertGreaterEqual(len(a.scenes), 5)
        self.assertTrue(a.title_candidates)

    def test_shorts_is_shorter(self):
        s = Settings.load()
        a = template_script("Sleep cycles", "science", s.niche("science"), "shorts")
        self.assertLess(a.word_count, 400)


class MediaTests(unittest.TestCase):
    def test_thumbnails_are_youtube_size(self):
        with tempfile.TemporaryDirectory() as d:
            files = make_thumbnails("How Index Funds Work in 3 Minutes", "How index funds work", Path(d))
            self.assertEqual(len(files), 3)
            for f in files:
                self.assertEqual(Image.open(f).size, (1280, 720))

    def test_srt_format(self):
        s = template_script("Gravity explained simply", "science", Settings.load().niche("science"), "shorts")
        cues = caption_cues(s.scenes, [4.0] * len(s.scenes))
        self.assertTrue(all(c["end"] > c["start"] for c in cues))
        with tempfile.TemporaryDirectory() as d:
            p = write_srt(cues, Path(d) / "c.srt")
            txt = p.read_text()
            self.assertIn("-->", txt)
            self.assertIn("1\n00:00:00,000", txt)

    def test_phrases_short(self):
        for p in thumbnail_phrases("How Index Funds Work", "index funds"):
            self.assertLessEqual(len(p.split()), 5)


if __name__ == "__main__":
    unittest.main()
