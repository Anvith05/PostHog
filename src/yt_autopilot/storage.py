"""Optional Supabase sync (Postgres + Storage). Local SQLite remains the source of
truth for rendering; this only mirrors run metadata when SUPABASE_URL +
SUPABASE_SERVICE_ROLE_KEY are set. Uses plain HTTPS (no SDK dependency).
Schema: supabase/schema.sql — apply it to YOUR project first (see docs/DEPLOYMENT.md)."""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path


def enabled(settings) -> bool:
    return bool(getattr(settings, "supabase_url", "") and getattr(settings, "supabase_service_role_key", ""))


def sync_run(settings, slug: str, script, metadata: dict, report, run_dir: Path) -> bool:
    if not enabled(settings):
        return False
    try:
        payload = {
            "slug": slug, "topic": script.topic, "niche": script.niche,
            "title": metadata.get("title", ""), "provider": script.provider,
            "score": report.score, "publishable": report.publishable,
            "files": {"video": (run_dir / "final.mp4").name if (run_dir / "final.mp4").is_file() else ""},
        }
        req = urllib.request.Request(
            f"{settings.supabase_url}/rest/v1/runs",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json",
                     "apikey": settings.supabase_service_role_key,
                     "Authorization": f"Bearer {settings.supabase_service_role_key}",
                     "Prefer": "resolution=merge-duplicates,return=minimal"},
            method="POST")
        with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310
            return 200 <= r.status < 300
    except Exception:
        return False
