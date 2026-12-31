import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from yt_autopilot.compliance import evaluate, jaccard, word_shingles
from yt_autopilot.models import Scene, VideoScript


def good_script(text_extra=""):
    body = (" ETFs spread risk across hundreds of companies automatically. "
            "You own a slice of the whole market rather than betting on one name. "
            "Your returns then track the market itself, for better and worse.") + text_extra
    return VideoScript(topic="How index funds work", niche="finance",
        title_candidates=["How Index Funds Work in 3 Minutes"],
        scenes=[Scene("Most people think picking stocks is investing. Actually, what if owning everything at once was simpler?", "The big idea", "stock market chart"),
                Scene("An index fund buys tiny slices of hundreds of companies at once." + body, "Diversification", "diversified portfolio"),
                Scene("When one company struggles, others balance it out, and fees stay near zero. That is the payoff.", "Why it works", "balance scale"),
                Scene("Keep costs low and stay invested. Subscribe for one money idea a week.", "The takeaway", "piggy bank")],
        sources=["https://example.com/source"])


class ComplianceTests(unittest.TestCase):
    def test_good_script_passes(self):
        r = evaluate(good_script(), niche_cfg={"disclaimer_required": True}, voice_engine="edge-tts",
                     assets=[{"kind": "image", "source": "generated", "license": "ours", "path": "a.jpg"}])
        self.assertTrue(r.publishable, r.to_dict())

    def test_duplicate_detected(self):
        s = good_script()
        r = evaluate(s, niche_cfg={}, prior_shingles=[word_shingles(s.full_text)])
        self.assertFalse(r.publishable)
        self.assertTrue(any(b.code == "duplicate_of_prior" for b in r.publish_blockers))

    def test_risky_claim_blocked(self):
        r = evaluate(good_script(" This is a guaranteed way to get rich quick and double your money."), niche_cfg={}, voice_engine="edge-tts")
        self.assertTrue(any(b.code == "risky_claim" for b in r.publish_blockers))

    def test_placeholder_voice_blocked(self):
        r = evaluate(good_script(), niche_cfg={}, voice_engine="placeholder")
        self.assertTrue(any(b.code == "placeholder_voice" for b in r.publish_blockers))

    def test_untouched_template_blocked(self):
        r = evaluate(good_script(), niche_cfg={}, voice_engine="edge-tts", template_ratio=1.0)
        self.assertTrue(any(b.code == "untouched_template" for b in r.publish_blockers))

    def test_unlicensed_asset_blocked(self):
        r = evaluate(good_script(), niche_cfg={}, voice_engine="edge-tts",
                     assets=[{"kind": "image", "source": "?", "license": "", "path": "x.jpg"}])
        self.assertTrue(any(b.code == "unlicensed_asset" for b in r.publish_blockers))

    def test_jaccard(self):
        self.assertEqual(jaccard({"a b c"}, {"a b c"}), 1.0)
        self.assertEqual(jaccard(set(), {"x"}), 0.0)


if __name__ == "__main__":
    unittest.main()
