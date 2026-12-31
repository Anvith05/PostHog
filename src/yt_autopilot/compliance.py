"""
YouTube monetization / policy compliance engine.

WHY THIS EXISTS
───────────────
YouTube's Partner Program rejects channels for "reused content" and, since the
2025 clarification of the mass-produced-content rules, for repetitive,
low-effort AI/template videos with no meaningful human creative input. A fully
unattended upload bot that reposts templated TTS slideshows is exactly what
gets demonetized. So this pipeline deliberately:

  1. scores the script for originality/duplicate similarity vs. your own
     back-catalogue (SQLite history),
  2. blocks risky claims (guaranteed returns, medical cures, ...),
  3. requires a licence record for every visual/music asset,
  4. requires AI-content disclosure flags,
  5. requires a human REVIEW + APPROVE step before anything can be uploaded.

This is a heuristic guardrail, NOT legal advice and NOT a monetization
guarantee. Read docs/COMPLIANCE.md.
"""
from __future__ import annotations

import re
from collections import Counter

from .models import ComplianceIssue, ComplianceReport, VideoScript

# Claims that routinely trigger demonetization / YMYL scrutiny. Patterns are deliberately narrow.
RISKY_CLAIMS = [
    (r"\bguaranteed\b[^.]{0,40}\b(profit|return|income|money|rich)\b", "Guaranteed-money/rich claim — YouTube restricts misleading financial promises."),
    (r"\bget rich (quick|fast)\b", "'Get rich quick' framing is a classic misleading-content trigger."),
    (r"\b(cures?|heals?|treats?)\s+(cancer|diabetes|all diseases)\b", "Unsubstantiated medical cure claim."),
    (r"\bdouble your money\b", "'Double your money' promise — misleading financial claim."),
    (r"\b100%\s+(safe|risk[- ]free|guaranteed)\b", "Absolute safety/guarantee claim."),
    (r"\bdoctor(s)?\s+(hate|don't want you to know)\b", "Conspiracy-style medical clickbait."),
]
# Things that must never appear: instructions facilitating copyright infringement / voice cloning of real people, etc.
BLOCK_TERMS = [
    (r"\bclone\s+(the\s+voice|voice)\s+of\b", "Voice-cloning a real person needs their consent — never do this for monetized content."),
    (r"\bdownload\s+(movies?|songs?|mp3s?)\s+for free\b", "Facilitating pirated downloads is a policy violation."),
    (r"\bno copyright intended\b", "'No copyright intended' does not make reused content yours."),
]
STOPWORDS = {
    "the", "a", "an", "and", "or", "to", "of", "in", "is", "are", "you", "your",
    "it", "this", "that", "with", "for", "on", "as", "be", "will", "can", "how", "what", "why",
}


def word_shingles(text: str, n: int = 5) -> set[str]:
    words = [w for w in re.findall(r"[a-z0-9']+", text.lower()) if w not in STOPWORDS]
    if len(words) < n:
        return {" ".join(words)} if words else set()
    return {" ".join(words[i:i + n]) for i in range(len(words) - n + 1)}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def evaluate(script: VideoScript, *, niche_cfg: dict, assets: list[dict] | None = None,
             voice_engine: str = "", prior_shingles: list[set[str]] | None = None,
             template_ratio: float = 0.0, strict: bool = True) -> ComplianceReport:
    """Run all checks. `template_ratio` = fraction of scenes produced by the offline
    template writer (1.0 = untouched template output)."""
    rep = ComplianceReport(score=100)
    text = script.full_text
    lower = text.lower()
    assets = assets or []

    def block(code: str, msg: str) -> None:
        rep.publish_blockers.append(ComplianceIssue(code, "block", msg))

    def warn(code: str, msg: str) -> None:
        rep.warnings.append(ComplianceIssue(code, "warn", msg))

    def ok(msg: str) -> None:
        rep.checks_passed.append(msg)

    # ── Script substance ──────────────────────────────────────────────────
    wc = script.word_count
    rep.details["word_count"], rep.details["scene_count"] = wc, len(script.scenes)
    rep.details["provider"] = script.provider
    rep.details["template_ratio"] = template_ratio
    rep.details["voice_engine"] = voice_engine
    if wc < 60:
        block("script_too_short", f"Script is only {wc} words. Thin/template scripts are the #1 'mass-produced content' rejection reason. Write/expand to a real, topic-specific script.")
    elif wc < 150:
        warn("script_short", f"Script is short ({wc} words). Fine for Shorts, thin for a long-form video.")
    else:
        ok(f"Script length OK ({wc} words).")

    if len(script.scenes) < 3:
        block("too_few_scenes", "Fewer than 3 scenes — looks like a slideshow, not a video. Add real structure: hook, body, payoff.")
    # Hook within the first scene / first ~25 words
    first_words = " ".join(text.split()[:25]).lower()
    if any(p in first_words for p in ("?", "imagine", "what if", "here's", "stop", "most people", "the truth", "actually", "think about", "nobody tells")) or len(script.scenes) and "?" in script.scenes[0].text:
        ok("Hook present in opening scene.")
    else:
        warn("weak_hook", "Opening 25 words have no question/curiosity hook. Rewrite the first 5 seconds — retention here decides everything.")

    # Repetition inside the script itself
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    dup_ratio = 1.0 - (len(set(sentences)) / len(sentences)) if sentences else 0.0
    rep.details["intra_script_duplication"] = round(dup_ratio, 3)
    if dup_ratio > 0.15:
        block("intra_duplication", f"{dup_ratio:.0%} of sentences repeat inside this script — repetitive content.")
    elif dup_ratio > 0.05:
        warn("intra_duplication", f"{dup_ratio:.0%} repeated sentences in-script.")

    # ── Originality vs your own back-catalogue (reused-content guard) ────
    shingles = word_shingles(text)
    worst = 0.0
    for prior in prior_shingles or []:
        worst = max(worst, jaccard(shingles, prior))
    rep.details["max_similarity_to_prior"] = round(worst, 3)
    if worst > 0.35:
        block("duplicate_of_prior", f"Script is {worst:.0%} similar to a previous video (5-word shingle Jaccard). YouTube flags this as reused/repetitive content — write a genuinely different script.")
    elif worst > 0.15:
        warn("similar_to_prior", f"Script is {worst:.0%} similar to a previous video. Differentiate angle/examples before publishing.")
    else:
        ok("No near-duplicate vs. your previous scripts.")

    if template_ratio >= 0.99:
        block("untouched_template", "This is untouched offline-template output. Template scripts published at scale are exactly what YouTube's mass-produced-content policy targets. Generate with an LLM (Ollama/Gemini/Groq/OpenRouter — all free options) and/or rewrite it yourself, then re-run.")
    elif template_ratio >= 0.5:
        warn("mostly_template", f"{template_ratio:.0%} of scenes came from the template writer. Heavily rewrite in your own words/examples before publishing.")

    # ── Risky claims / prohibited facilitation ────────────────────────────
    for pat, msg in RISKY_CLAIMS:
        if re.search(pat, lower):
            block("risky_claim", msg)
    for pat, msg in BLOCK_TERMS:
        if re.search(pat, lower):
            block("blocked_term", msg)
    if not rep.publish_blockers:
        ok("No blocked/risky claim patterns found.")

    # YMYL niches need a disclaimer + sources discipline
    if niche_cfg.get("disclaimer_required"):
        rep.details["disclaimer_required"] = True
        if not script.sources:
            warn("no_sources", "YMYL niche (finance/health) with no sources listed. Add source URLs — reviewers check credibility.")
    else:
        rep.details["disclaimer_required"] = False

    # ── Assets: every visual/music item needs a licence we can state ─────
    unlicensed = [a for a in assets if a.get("kind") in ("image", "video", "music") and not str(a.get("license", "")).strip()]
    rep.details["asset_count"] = len(assets)
    rep.details["sources"] = {
        s: sum(1 for a in assets if a.get("source") == s) for s in {a.get("source", "?") for a in assets}
    }
    if strict and unlicensed:
        block("unlicensed_asset", f"{len(unlicensed)} asset(s) have no licence record. Only use Pexels/Pixabay/Wikimedia/generated-by-you assets and keep the ledger (credits go in the description).")
    elif assets:
        ok(f"Asset licence ledger present ({len(assets)} assets).")

    # Reused-footage risk: same stock clip over and over = low transformative value
    paths = [a.get("path", "") for a in assets if a.get("kind") in ("image", "video")]
    if paths and len(paths) >= 4:
        reuse = 1.0 - len(set(paths)) / len(paths)
        rep.details["footage_reuse_ratio"] = round(reuse, 3)
        if reuse > 0.5:
            warn("footage_reuse", "Over half your visuals repeat. Vary b-roll per scene — visual monotony reads as low-effort mass production.")

    # ── Voice ─────────────────────────────────────────────────────────────
    if voice_engine == "placeholder":
        block("placeholder_voice", "Voiceover is the silent placeholder tone (real TTS was unavailable). Re-run on a machine with internet for edge-tts (free) — never upload a silent/placeholder video.")
    elif voice_engine in ("edge-tts", "kokoro", "piper"):
        ok(f"Human-like neural voice used ({voice_engine}).")
        rep.ai_disclosure_required = True  # synthetic voiceover → disclose in upload metadata
    details_voice = Counter()
    rep.details["voice"] = voice_engine or "unknown"

    # ── Metadata basics ───────────────────────────────────────────────────
    titles = script.title_candidates or []
    if not titles:
        block("no_title", "No title candidates generated.")
    for t in titles[:1]:
        if len(t) > 100:
            block("title_too_long", "Title exceeds YouTube's 100-character limit.")
        letters = [c for c in t if c.isalpha()]
        if letters and sum(c.isupper() for c in letters) / len(letters) > 0.8 and len(letters) > 8:
            warn("title_shouty", "Title is nearly ALL CAPS — reads as spammy clickbait.")
    if titles:
        ok("Title candidates present.")

    # ── Score ─────────────────────────────────────────────────────────────
    rep.score = max(0, 100 - 25 * len(rep.publish_blockers) - 6 * len(rep.warnings))
    if rep.publish_blockers:
        rep.score = min(rep.score, 49)
    return rep


def render_review_markdown(script: VideoScript, rep: ComplianceReport) -> str:
    lines = [
        f"# HUMAN REVIEW — {script.topic}",
        "",
        "> **Do not upload until a human has watched/read this and fixed every blocker below.**",
        "> YouTube monetization (YPP) rejects mass-produced, repetitive AI content. Your job in review:",
        "> 1. Is the script accurate? Add your own examples/opinions (transformative commentary).",
        "> 2. Does the footage match what is being said? Replace wrong/generic clips.",
        "> 3. Watch the full render once with sound. Fix caption mistakes.",
        "> 4. Confirm credits/disclaimer/AI-disclosure in metadata.json.",
        "> 5. Run: `yt-autopilot approve <this-folder> --by <your-name>`",
        "",
        f"- Compliance score (heuristic): **{rep.score}/100** — publishable: **{rep.publishable}**",
        f"- AI disclosure required at upload: **{rep.ai_disclosure_required}**",
        f"- Script provider: `{script.provider}` · Words: {script.word_count} · Scenes: {len(script.scenes)}",
        "",
        "## Blockers (must fix)",
    ]
    lines += [f"- ⛔ [{i.code}] {i.message}" for i in rep.publish_blockers] or ["- none 🎉"]
    lines += ["", "## Warnings"]
    lines += [f"- ⚠️ [{i.code}] {i.message}" for i in rep.warnings] or ["- none"]
    lines += ["", "## Passed"]
    lines += [f"- ✅ {c}" for c in rep.checks_passed] or ["- —"]
    lines += ["", "## Script", "", script.full_text, ""]
    return "\n".join(lines)
