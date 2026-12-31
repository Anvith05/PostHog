"""SQLite back-catalogue: stores script fingerprints so new scripts can be
duplicate-checked (the reused-content guardrail) and runs can be listed."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .compliance import word_shingles


class History:
    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(db_path))
        self.conn.execute(
            """CREATE TABLE IF NOT EXISTS runs (
                   id INTEGER PRIMARY KEY AUTOINCREMENT, slug TEXT, topic TEXT, niche TEXT,
                   mode TEXT, provider TEXT, voice TEXT, score INTEGER, publishable INTEGER,
                   shingles TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        self.conn.commit()

    def prior_shingles(self) -> list[set[str]]:
        rows = self.conn.execute("SELECT shingles FROM runs").fetchall()
        return [set(json.loads(r[0])) for r in rows if r[0]]

    def record(self, slug: str, script, mode: str, voice: str, report) -> None:
        self.conn.execute(
            "INSERT INTO runs (slug, topic, niche, mode, provider, voice, score, publishable, shingles) VALUES (?,?,?,?,?,?,?,?,?)",
            (slug, script.topic, script.niche, mode, script.provider, voice,
             report.score, int(report.publishable), json.dumps(sorted(word_shingles(script.full_text)))))
        self.conn.commit()

    def list_runs(self, limit: int = 50) -> list[dict]:
        cols = ["id", "slug", "topic", "niche", "mode", "provider", "voice", "score", "publishable", "created_at"]
        rows = self.conn.execute(
            f"SELECT {','.join(cols)} FROM runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(zip(cols, r)) for r in rows]
