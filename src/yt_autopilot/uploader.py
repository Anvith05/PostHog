"""
YouTube Data API v3 upload (docs/YOUTUBE_API_SETUP.md).

Safety defaults, deliberate:
 - privacyStatus = "private" always at upload time. You watch it in YouTube
   Studio, confirm captions/thumbnail/disclosures, THEN flip it public yourself.
 - Upload is BLOCKED unless: compliance has no blockers, a human approval file
   exists, and the voice is a real TTS voice (not the placeholder).
 - Cost: videos.insert = 1,600 quota units of the default 10,000/day — roughly
   six uploads/day on a fresh project. Request more in Google Cloud Console if needed.
Dry-run (default in the pipeline) writes upload_package.json and prints the plan.
"""
from __future__ import annotations

import json
from pathlib import Path

QUOTA_COST_UNITS = 1600


def build_body(metadata: dict) -> dict:
    return {
        "snippet": {
            "title": metadata["title"],
            "description": metadata["description"],
            "tags": metadata["tags"],
            "categoryId": str(metadata["category_id"]),
            "defaultLanguage": "en",
            "defaultAudioLanguage": "en",
            "containsSyntheticMedia": bool(metadata.get("contains_synthetic_media", True)),
        },
        "status": {
            "privacyStatus": metadata.get("privacy_status", "private"),
            "selfDeclaredMadeForKids": bool(metadata.get("made_for_kids", False)),
            "license": "youtube",
            "embeddable": True,
        },
    }


def upload(video_path: Path, thumbnail_path: Path | None, metadata: dict,
           client_secrets: str, token_file: str) -> dict:
    """Real upload via google-api-python-client (pip install -r requirements-upload.txt)."""
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
    except ImportError as e:
        raise RuntimeError("Upload dependencies missing. Run: pip install -r requirements-upload.txt") from e

    scopes = ["https://www.googleapis.com/auth/youtube.upload"]
    creds = None
    tok = Path(token_file)
    if tok.is_file():
        creds = Credentials.from_authorized_user_file(str(tok), scopes)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(client_secrets, scopes)
            creds = flow.run_local_server(port=0)
        tok.parent.mkdir(parents=True, exist_ok=True)
        tok.write_text(creds.to_json())
    yt = build("youtube", "v3", credentials=creds)
    media = MediaFileUpload(str(video_path), chunksize=8 * 1024 * 1024, resumable=True, mimetype="video/mp4")
    req = yt.videos().insert(part="snippet,status", body=build_body(metadata), media_body=media)
    resp, video_id = None, None
    while resp is None:
        status, resp = req.next_chunk()
        if status:
            print(f"  upload {int(status.progress() * 100)}%")
    video_id = resp["id"]
    if thumbnail_path and Path(thumbnail_path).is_file():
        try:
            yt.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(str(thumbnail_path))).execute()
        except Exception as e:  # thumbnail can be set later in Studio; don't fail the upload
            print(f"  thumbnail set failed (set it in YouTube Studio): {e}")
    return {"video_id": video_id, "url": f"https://youtu.be/{video_id}", "quota_cost_units": QUOTA_COST_UNITS}


def dry_run_package(video_path: Path, thumbnail_path: Path | None, metadata: dict, run_dir: Path) -> Path:
    pkg = {
        "dry_run": True,
        "quota_cost_units": QUOTA_COST_UNITS,
        "note": "Run `yt-autopilot upload <dir>` after human approval to upload for real. "
                "Uploads go PRIVATE by default — review in YouTube Studio, then publish.",
        "video": str(video_path), "thumbnail": str(thumbnail_path or ""),
        "body": build_body(metadata),
    }
    p = run_dir / "upload_package.json"
    p.write_text(json.dumps(pkg, indent=2), encoding="utf-8")
    return p
