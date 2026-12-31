"""
Script generation — provider chain (all free):
  1. Ollama (local, no key)          https://github.com/ollama/ollama
  2. Google Gemini free tier         https://aistudio.google.com/apikey
  3. Groq free tier                  https://console.groq.com/keys
  4. OpenRouter free models          https://openrouter.ai
  5. Built-in offline template writer (no key, no network) — flagged hard by the
     compliance engine so it can never be bulk-published untouched.

LLMs are asked for strict JSON scene lists with a hook, pattern interrupts
(visual_query changes every scene), chapters and source URLs — i.e. a script a
human then reviews/edits, which is what YouTube's reused-content policy wants.
"""
from __future__ import annotations

import hashlib
import json
import random
import re
import urllib.error
import urllib.request

from .config import Settings
from .models import Scene, VideoScript

SYSTEM = """You are a YouTube scriptwriter for a faceless educational channel.
Write an ORIGINAL script (never copy text from anywhere). Structure:
- Scene 1 (first 5 seconds): a specific curiosity hook — a question, surprising fact, or 'most people think X, actually Y'. No generic 'hey guys welcome back'.
- Middle scenes: one clear idea per scene, concrete example or everyday analogy, an open loop ('but that creates a second problem…') to hold attention. Change the visual angle every scene (pattern interrupt).
- Final scene: satisfying payoff + one useful takeaway the viewer can act on + soft CTA ('if this helped, subscribe for one idea like this every week').
Rules: spoken style, short sentences, no clickbait lies, no guaranteed-money/medical-cure claims, no copying. If the niche needs it, keep claims educational and hedged.
Return ONLY JSON: {"title_candidates": ["...", "...", "..."], "scenes": [{"text": "...", "on_screen_text": "3-6 word headline", "visual_query": "short stock search phrase", "chapter": "Chapter title or ''"}], "description_draft": "...", "sources": ["https://..."]}
Title candidates: under 60 chars, specific, honest curiosity — no ALL CAPS, no fake numbers."""


def _http_json(url: str, payload: dict, headers: dict | None = None, timeout: int = 120) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **(headers or {})}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (user-configured endpoints)
        return json.loads(r.read().decode())


def _parse_script(raw: str, topic: str, niche: str, provider: str) -> VideoScript:
    m = re.search(r"\{.*\}", raw, re.S)
    data = json.loads(m.group(0)) if m else json.loads(raw)
    scenes = [Scene.from_dict(s) for s in data.get("scenes", []) if str(s.get("text", "")).strip()]
    if not scenes:
        raise ValueError("LLM returned no scenes")
    return VideoScript(topic=topic, niche=niche,
                       title_candidates=[str(t) for t in data.get("title_candidates", [])][:5] or [topic],
                       scenes=scenes, description_draft=str(data.get("description_draft", "")),
                       sources=[str(s) for s in data.get("sources", [])][:10], provider=provider)


def _llm_script(settings: Settings, topic: str, niche: str, cfg: dict, mode: str) -> VideoScript:
    target = "~110-140 words, 5-7 scenes, total under 60 seconds" if mode == "shorts" else "~350-450 words, 8-12 scenes, 2-3 minutes"
    user = (f"Topic: {topic}\nNiche audience: {cfg.get('audience', 'general')}\nTone: {cfg.get('tone', '')}\n"
            f"Length: {target}. Each scene's text = 1-3 spoken sentences.")
    errors: list[str] = []

    def via_openai(url: str, model: str, key: str, extra: dict | None = None) -> VideoScript:
        d = _http_json(url, {"model": model, "temperature": 0.8, "messages": [
            {"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
            **(extra or {})}, {"Authorization": f"Bearer {key}"} if key else {})
        return _parse_script(d["choices"][0]["message"]["content"], topic, niche, url.split("/")[2])

    # 1) Ollama local
    try:
        d = _http_json(f"{settings.ollama_base_url}/api/chat", {
            "model": settings.ollama_model, "stream": False, "format": "json",
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]}, timeout=20)
        return _parse_script(d["message"]["content"], topic, niche, "ollama")
    except Exception as e:  # not running / model missing → next provider
        errors.append(f"ollama: {e}")
    # 2) Gemini free tier
    if settings.gemini_api_key:
        try:
            d = _http_json(f"https://generativelanguage.googleapis.com/v1beta/models/{settings.gemini_model}:generateContent?key={settings.gemini_api_key}",
                           {"contents": [{"parts": [{"text": SYSTEM + "\n\n" + user}]}],
                            "generationConfig": {"temperature": 0.8, "responseMimeType": "application/json"}})
            return _parse_script(d["candidates"][0]["content"]["parts"][0]["text"], topic, niche, "gemini")
        except Exception as e:
            errors.append(f"gemini: {e}")
    # 3) Groq free tier
    if settings.groq_api_key:
        try:
            return via_openai("https://api.groq.com/openai/v1/chat/completions", settings.groq_model, settings.groq_api_key)
        except Exception as e:
            errors.append(f"groq: {e}")
    # 4) OpenRouter free models
    if settings.openrouter_api_key:
        try:
            return via_openai("https://openrouter.ai/api/v1/chat/completions", settings.openrouter_model, settings.openrouter_api_key)
        except Exception as e:
            errors.append(f"openrouter: {e}")
    raise RuntimeError("No LLM provider available (" + "; ".join(errors) + ") — using offline template writer")


# ── Offline template writer (fallback only — compliance blocks publishing it untouched) ──
_HOOKS = [
    "Most people get {t} wrong in exactly the same way — and fixing that one misunderstanding changes everything downstream.",
    "Here's what nobody tells you about {t}: the obvious explanation is the least useful part.",
    "What if {t} is actually simpler than it looks — once you see the one mechanism underneath it?",
    "Think about {t} for a second. The version in your head is probably missing the piece that matters most.",
]
_POINTS = [
    ("Start with the mechanism, not the label", "Strip away the jargon first. {T} becomes clear when you ask one plain question: what is actually happening, step by step, in order? Once you can tell that story without any technical words, you understand it."),
    ("Why the obvious answer misleads", "The obvious answer feels right because it's familiar, not because it's complete. With {t}, the shortcut hides the trade-off — and the trade-off is where all the real decisions live."),
    ("A concrete example you can check", "Take a tiny, everyday example and walk it through slowly. If your explanation of {t} can't survive contact with one specific example, it's a slogan, not an explanation."),
    ("The mistake almost everyone makes", "The common error with {t} is treating it as one thing instead of a chain. Break the chain into links, check each link, and the 'mystery' disappears — each link is ordinary on its own."),
    ("The constraint that decides the outcome", "Every good explanation of {t} ends at the same place: one constraint that limits everything else. Find yours, respect it in your decisions, and you stop fighting the system and start using it."),
    ("What changes when you apply this", "So the practical move is small and specific: apply the mechanism, not the label. Explain {t} to yourself in one sentence, test it against one example, and you'll remember it far longer than any list of facts."),
]
_OUTROS = [
    "That's the whole picture: not a trick, just a mechanism, an example, and one constraint. If that made {t} click for you, subscribe — one idea like this, properly explained, every week.",
    "One sentence to keep: understand the mechanism and {t} stops being mysterious. Subscribe for the next idea explained the same honest way.",
]


def _seeded(topic: str) -> random.Random:
    return random.Random(int(hashlib.sha256(topic.lower().encode()).hexdigest()[:8], 16))


def template_script(topic: str, niche: str, cfg: dict, mode: str) -> VideoScript:
    rng = _seeded(topic + niche)
    t = topic.rstrip(".")
    T = t[0].upper() + t[1:]
    n_points = 3 if mode == "shorts" else 5
    # Rotate (don't shuffle) the teaching points: narrative order stays coherent,
    # the starting point varies by topic so channels don't all sound identical.
    start = rng.randrange(len(_POINTS))
    points = [_POINTS[(start + i) % len(_POINTS)] for i in range(min(n_points, len(_POINTS)))]
    scenes: list[Scene] = [Scene(
        text=rng.choice(_HOOKS).format(t=t.lower()),
        on_screen_text=t[:42], visual_query=t, chapter="The hook")]
    chapters = ["The mechanism", "Why the obvious answer misleads", "A concrete example", "The common mistake", "The deciding constraint", "Putting it together"]
    for i, (headline, body) in enumerate(points):
        scenes.append(Scene(
            text=body.format(T=T, t=t.lower()), on_screen_text=headline,
            visual_query=f"{t} {headline.split()[0].lower()}", chapter=chapters[min(i, len(chapters) - 1)] if i == 0 or rng.random() < 0.4 else ""))
    scenes.append(Scene(text=rng.choice(_OUTROS).format(t=t.lower()), on_screen_text="The takeaway",
                        visual_query=t, chapter=""))
    short = t if len(t) <= 52 else t[:49] + "…"
    return VideoScript(topic=topic, niche=niche, provider="template-offline",
                       title_candidates=[short, f"{T}: The One Idea That Makes It Click", f"What Nobody Tells You About {T}"],
                       scenes=scenes,
                       description_draft="", sources=[])


def generate_script(settings: Settings, topic: str, niche: str, mode: str = "long",
                    script_file: str = "") -> VideoScript:
    cfg = settings.niche(niche)
    if script_file:
        data = json.loads(open(script_file, encoding="utf-8").read())
        s = VideoScript.from_dict({**data, "topic": topic or data.get("topic", ""), "niche": niche})
        s.provider = "user-file"
        return s
    try:
        return _llm_script(settings, topic, niche, cfg, mode)
    except Exception:
        return template_script(topic, niche, cfg, mode)


def template_ratio(script: VideoScript) -> float:
    return 1.0 if script.provider.startswith("template") else 0.0
