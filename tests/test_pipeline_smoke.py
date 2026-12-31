"""Full offline E2E smoke: template script -> placeholder voice -> generated visuals -> ffmpeg edit -> thumbnails.
Skipped if ffmpeg (imageio-ffmpeg) is unavailable. Placeholder voice is blocklisted for upload by design,
so this asserts the render works AND that the pipeline correctly refuses to call it publishable."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


class PipelineSmoke(unittest.TestCase):
    def test_offline_render(self):
        try:
            import imageio_ffmpeg  # noqa: F401
        except Exception:
            self.skipTest("imageio-ffmpeg not installed")
        import tempfile, json
        from yt_autopilot.config import Settings
        from yt_autopilot.pipeline import make_video
        with tempfile.TemporaryDirectory() as d:
            s = Settings.load()
            s.output_dir = Path(d)
            run = make_video(s, "How compound interest works", niche="finance", mode="shorts",
                             engine="placeholder", use_stock=False, width=640)
            self.assertTrue((run / "final.mp4").is_file())
            self.assertGreater((run / "final.mp4").stat().st_size, 20_000)
            meta = json.loads((run / "metadata.json").read_text())
            self.assertIn(meta["category_id"], ("27", "28", "26"))
            comp = json.loads((run / "compliance.json").read_text())
            codes = [b["code"] for b in comp["publish_blockers"]]
            self.assertIn("placeholder_voice", codes)  # correctly blocked
            self.assertTrue((run / "REVIEW.md").is_file())
            self.assertTrue((run / "subtitles.srt").is_file())


if __name__ == "__main__":
    unittest.main()
