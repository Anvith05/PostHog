# Monetization compliance — what YouTube actually requires, and how this pipeline maps to it

> Not legal advice. Policies change; check YouTube's own pages before relying on this.
> Nothing here guarantees monetization. What it does is keep you on the right side of the rules that get most faceless channels rejected.

## The YouTube Partner Program (YPP) bar

- **1,000 subscribers** and either **4,000 valid public watch hours in 12 months**,
  or **10M valid Shorts views in 90 days**, plus adsense linkage, 2-Step Verification,
  and a channel in good standing. Rejected channels can usually re-apply after 30 days
  (longer for repeat rejections) — so *what* you upload early matters.
- Meeting the numbers is necessary, not sufficient: a human reviewer checks whether
  your content is original and follows the monetization policies below.

## The three rules that kill faceless automation channels

### 1. Reused content policy
Content must be **originally created by you** and provide significant educational/
entertainment value. Forbidden: re-uploading others' videos, compilations of clips
with minimal commentary, clips with a voiceover reading what is visually obvious,
and content where reused material is a substantial portion. Fair use is **not**
a free pass inside the YPP review.

**This pipeline:** scripts are generated/yours (never scraped from other videos),
visuals are licensed stock or our own generated graphics, and the compliance
engine blocks near-duplicate scripts vs. your back-catalogue. Your REVIEW.md step
exists precisely to add the transformative commentary/examples a reviewer looks for.

### 2. Mass-produced / repetitive content (2025 clarification)
YouTube clarified that *inauthentic, mass-produced* content is ineligible: templated
videos produced at scale, repetitive formats with only superficial changes
(different names/topics swapped into the same skeleton), and AI output published
without meaningful human creative input. An LLM + TTS + stock slideshow with
topic words swapped in is the canonical example that gets rejected.

**This pipeline:** the untouched offline template writer and placeholder voice are
hard-blocked from upload; script similarity, intra-script repetition, footage-reuse
ratio and hook quality are scored; upload requires a recorded human approval.
Use an LLM draft + your rewrite. Vary niches of angles, examples, visuals and
structures between videos — the system flags sameness, but *you* create the difference.

### 3. Synthetic/AI content disclosure
When a video contains realistic synthetic content (AI-generated voiceover of a
person-like narrator, synthetic scenes, altered media), YouTube requires creators
to disclose it at upload (`containsSyntheticMedia`). Not disclosing working
correctly = policy strikes risk.

**This pipeline:** uploads set the flag automatically when a TTS voice is used,
and the description carries a plain-language disclosure line.

## Other policies baked into the checks

| Risk | Guardrail in `compliance.py` |
|---|---|
| Misleading financial/medical claims ("guaranteed returns", "cures diabetes", "double your money") | Regex blockers; YMYL niches (finance/health) get a mandatory educational disclaimer + source warning |
| Copyright (footage/music) | Only Pexels/Pixabay/Wikimedia/generated assets are fetched; each records its licence; unlicensed asset = blocker; credits auto-written to description |
| Music claims | Music is **never auto-downloaded**. You supply a royalty-free file you own/have licensed (Pixabay Music, YouTube Audio Library). It is logged like any asset |
| Voice cloning | Only stock neural voices from edge-tts/Kokoro/Piper. Scripts asking to clone a real person's voice are blocked. Never clone anyone without written consent |
| Clickbait/spammy metadata | Title length ≤100, ALL-CAPS titles warned, thumbnail phrases limited to 5 honest words |
| Kids' content accidents | `madeForKids=false` unless you deliberately change it (MFY content can't be monetized the same way and COPPA rules apply) |
| Low-effort slideshows | Minimum scenes/length, hook check in first 25 words, repetition checks |

## The honest workflow that gets channels monetized

1. Pick a topic with real demand (your niche examples are starters).
2. `make` an LLM draft; rewrite ~30–50% in your own words with examples,
   numbers, and your take. Add sources to `script.json`.
3. Render (free neural voice), watch the whole thing once. Fix mismatched
   footage and caption errors.
4. Approve → upload **private** → check in YouTube Studio (captions attached?
   thumbnail readable at small size? disclosure on?) → publish.
5. Publish consistently, keep formats varied, respond to comments. Retention and
   satisfaction — not upload count — are what the algorithm and reviewers reward.

## Red lines (never do these with this tool)

- Downloading/copying other creators' videos, music or thumbnails (there is
  deliberately no code path for this)
- Voice-cloning real people (creators, celebrities, yourself-for-a-fake-persona)
- Fake engagement, misleading titles/thumbnails, guaranteed-income claims
- Bulk-generating near-identical videos and hoping one sticks — YouTube detects
  the pattern and it can permanently burn the channel's monetization eligibility
