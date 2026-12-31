"""
Human-review dashboard (FastAPI, optional dependency).

Why a dashboard at all? Because the single most important monetization safeguard
is a human watching the render before it goes live. This page lists every run,
shows its thumbnail + compliance verdict, plays the video, and has Approve /
Reject buttons wired to the same approval.json gate the uploader checks.

Deploy note: run this on your own machine / a small VM / GitHub Actions.
Vercel can host a static/crypto-light front-end, but ffmpeg rendering does NOT
belong in serverless functions (timeouts, binary size) — see docs/DEPLOYMENT.md.
"""
from __future__ import annotations

import html
import json
from pathlib import Path

from .config import Settings

CSS = """
body{font-family:system-ui,sans-serif;background:#0f1115;color:#e8eaed;margin:0;padding:24px}
h1{font-size:22px} .card{background:#1a1d24;border:1px solid #2b2f3a;border-radius:12px;padding:16px;margin:14px 0}
.badge{display:inline-block;padding:2px 10px;border-radius:99px;font-size:12px;margin-right:6px}
.ok{background:#14532d;color:#bbf7d0}.bad{background:#7f1d1d;color:#fecaca}.warn{background:#713f12;color:#fde68a}
button{background:#2563eb;color:#fff;border:0;border-radius:8px;padding:8px 16px;cursor:pointer}
button.ghost{background:#2b2f3a} img.thumb{height:120px;border-radius:8px} video{max-width:480px;width:100%;border-radius:8px}
a{color:#93c5fd} code{background:#111827;padding:2px 6px;border-radius:6px}
"""


def _runs(settings: Settings) -> list[Path]:
    base = settings.output_dir
    return sorted([p for p in base.iterdir() if p.is_dir() and (p / "metadata.json").is_file()],
                  key=lambda p: p.stat().st_mtime, reverse=True) if base.is_dir() else []


def create_app(settings: Settings):
    from fastapi import FastAPI, HTTPException
    from fastapi.responses import HTMLResponse, FileResponse

    app = FastAPI(title="yt-autopilot review")

    @app.get("/health")
    def health():
        return {"ok": True, "runs": len(_runs(settings))}

    @app.get("/", response_class=HTMLResponse)
    def index():
        cards = []
        for run in _runs(settings):
            meta = json.loads((run / "metadata.json").read_text(encoding="utf-8"))
            comp = json.loads((run / "compliance.json").read_text(encoding="utf-8")) if (run / "compliance.json").is_file() else {}
            approved = (run / "approval.json").is_file()
            badge = ('<span class="badge ok">APPROVED ✓</span>' if approved else
                     '<span class="badge bad">BLOCKED</span>' if comp.get("publish_blockers") else
                     '<span class="badge warn">AWAITING HUMAN REVIEW</span>')
            thumbs = sorted((run / "thumbnails").glob("*.png")) if (run / "thumbnails").is_dir() else []
            thumb = f'<img class="thumb" src="/files/{run.name}/{thumbs[0].name}">' if thumbs else ""
            blockers = "".join(f"<li>⛔ {html.escape(b['message'])}</li>" for b in comp.get("publish_blockers", []))
            cards.append(f"""<div class="card">{badge}<span class="badge">score {comp.get('score','?')}/100</span>
              <h3 style="margin:8px 0">{html.escape(meta.get('title',''))}</h3>{thumb}
              <p>{html.escape(meta.get('description','')[:280])}…</p>
              {'<ul>'+blockers+'</ul>' if blockers else ''}
              <p><a href="/run/{run.name}">Open review page →</a></p></div>""")
        body = "".join(cards) or "<p>No runs yet. Render one: <code>yt-autopilot make --topic \"…\" --niche finance</code></p>"
        return HTMLResponse(f"<!doctype html><html><head><title>yt-autopilot</title><style>{CSS}</style></head>"
                            f"<body><h1>🎬 yt-autopilot — human review queue</h1>"
                            f"<p>Nothing publishes from here unattended: approve only after watching the full video.</p>{body}</body></html>")

    @app.get("/run/{slug}", response_class=HTMLResponse)
    def run_page(slug: str):
        run = settings.output_dir / slug
        if not (run / "metadata.json").is_file():
            raise HTTPException(404, "run not found")
        meta = json.loads((run / "metadata.json").read_text(encoding="utf-8"))
        comp = json.loads((run / "compliance.json").read_text(encoding="utf-8")) if (run / "compliance.json").is_file() else {}
        review = (run / "REVIEW.md").read_text(encoding="utf-8") if (run / "REVIEW.md").is_file() else ""
        video = f'<video controls src="/files/{slug}/final.mp4"></video>' if (run / "final.mp4").is_file() else "<p>No video rendered.</p>"
        thumbs = "".join(f'<img class="thumb" src="/files/{slug}/{t.name}">' for t in
                         sorted((run / "thumbnails").glob("*.png"))) if (run / "thumbnails").is_dir() else ""
        return HTMLResponse(f"<!doctype html><html><head><title>{html.escape(meta.get('title',''))}</title><style>{CSS}</style></head><body>"
                            f'<p><a href="/">← queue</a></p><h1>{html.escape(meta.get("title",""))}</h1>{video}<p>{thumbs}</p>'
                            f"<pre style='white-space:pre-wrap'>{html.escape(review)}</pre>"
                            f"<form method='post' action='/run/{slug}/approve'><input name='by' placeholder='your name' required> "
                            f"<button>Approve for upload (private)</button></form>"
                            f"<p>Upload (CLI, after approval): <code>yt-autopilot upload {html.escape(str(run))}</code></p></body></html>")

    @app.post("/run/{slug}/approve")
    def approve(slug: str, by: str = "dashboard"):
        from .pipeline import approve as do_approve
        run = settings.output_dir / slug
        if not run.is_dir():
            raise HTTPException(404, "run not found")
        do_approve(run, by or "dashboard")
        return {"approved": slug, "by": by}

    @app.get("/files/{slug}/{name}")
    def files(slug: str, name: str):
        if "/" in name or ".." in name or not name.replace(".", "").replace("-", "").replace("_", "").isalnum():
            raise HTTPException(400, "bad filename")
        run = settings.output_dir / slug
        for cand in [run / name, run / "thumbnails" / name]:
            if cand.is_file():
                return FileResponse(cand)
        raise HTTPException(404, "file not found")

    return app


def serve(settings: Settings, port: int = 8000) -> None:
    try:
        import uvicorn
    except ImportError:
        raise SystemExit("Dashboard needs: pip install -r requirements-dashboard.txt")
    uvicorn.run(create_app(settings), host="0.0.0.0", port=port)
