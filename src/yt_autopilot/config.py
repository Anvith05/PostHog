"""Settings from environment / .env. Stdlib-only dotenv parsing (no extra dependency)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key, val = key.strip(), val.strip().strip('"').strip("'")
        os.environ.setdefault(key, val)


@dataclass
class Settings:
    output_dir: Path = field(default_factory=lambda: ROOT / "output")
    voice: str = "en-IN-NeerjaNeural"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    openrouter_api_key: str = ""
    openrouter_model: str = "meta-llama/llama-3.3-70b-instruct:free"
    pexels_api_key: str = ""
    pixabay_api_key: str = ""
    piper_model: str = ""
    yt_client_secrets: str = "secrets/client_secrets.json"
    yt_token_file: str = "secrets/token.json"
    yt_privacy: str = "private"
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    music_path: str = ""

    @classmethod
    def load(cls, env_file: Path | None = None) -> "Settings":
        _load_dotenv(env_file or (ROOT / ".env"))
        g = os.getenv
        return cls(
            output_dir=Path(g("OUTPUT_DIR", str(ROOT / "output"))),
            voice=g("YT_VOICE", "en-IN-NeerjaNeural"),
            ollama_base_url=g("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/"),
            ollama_model=g("OLLAMA_MODEL", "llama3.2"),
            gemini_api_key=g("GEMINI_API_KEY", ""),
            gemini_model=g("GEMINI_MODEL", "gemini-2.0-flash"),
            groq_api_key=g("GROQ_API_KEY", ""),
            groq_model=g("GROQ_MODEL", "llama-3.3-70b-versatile"),
            openrouter_api_key=g("OPENROUTER_API_KEY", ""),
            openrouter_model=g("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free"),
            pexels_api_key=g("PEXELS_API_KEY", ""),
            pixabay_api_key=g("PIXABAY_API_KEY", ""),
            piper_model=g("PIPER_MODEL", ""),
            yt_client_secrets=g("YT_CLIENT_SECRETS", "secrets/client_secrets.json"),
            yt_token_file=g("YT_TOKEN_FILE", "secrets/token.json"),
            yt_privacy=g("YT_PRIVACY", "private").lower(),
            supabase_url=g("SUPABASE_URL", "").rstrip("/"),
            supabase_service_role_key=g("SUPABASE_SERVICE_ROLE_KEY", ""),
            music_path=g("YT_MUSIC_PATH", ""),
        )

    def niche(self, name: str) -> dict:
        path = ROOT / "config" / "niches.json"
        data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        return data.get(name) or data.get("explainer", {})

    def niche_names(self) -> list[str]:
        path = ROOT / "config" / "niches.json"
        if not path.is_file():
            return ["explainer"]
        return list(json.loads(path.read_text(encoding="utf-8")).keys())
