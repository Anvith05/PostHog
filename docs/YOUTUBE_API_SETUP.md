# YouTube Data API v3 setup (free) — for the upload step

Rendering never needs this. Only `yt-autopilot upload` does. ~15 minutes, $0.

## 1. Create a Google Cloud project (free)
1. https://console.cloud.google.com → **Create Project** (any name, e.g. `yt-autopilot`).
2. **APIs & Services → Library → enable `YouTube Data API v3`**.
3. **APIs & Services → OAuth consent screen**:
   - User type: **External** (Publish app is fine for personal use; unverified-app
     warnings appear on the *first* consent — it's your own account, proceed).
   - App name: `yt-autopilot`. Support email: yours. Add your Gmail as a **Test user**.
   - Scopes: add `https://www.googleapis.com/auth/youtube.upload`.
   - Save. (You may leave the app in "Testing" — token refresh then lasts 7 days;
     click **Publish app** to get long-lived refresh tokens.)
4. **APIs & Services → Credentials → Create Credentials → OAuth client ID**:
   - Application type: **Desktop app**. Name: `yt-autopilot`.
   - Download JSON → save as `secrets/client_secrets.json` in this repo
     (the `secrets/` folder is gitignored — never commit it).

## 2. First upload (browser consent once, then token is cached)
```bash
pip install -r requirements-upload.txt
yt-autopilot approve output/<slug> --by "Your Name"     # human review first!
yt-autopilot upload  output/<slug>                      # opens browser → consent → uploads PRIVATE
```
A `secrets/token.json` is created and reused. Treat it like a password.

## 3. Quota reality check
Default quota = **10,000 units/day**. `videos.insert` costs **1,600 units** →
about **6 uploads/day** per project. That's plenty for a real channel.
Need more? In Cloud Console → APIs & Services → YouTube Data API v3 → Quotas,
request an increase (free, reviewed). Never evade quota by juggling projects
to spam uploads — that's a terms violation and exactly the mass-production
pattern YouTube rejects.

## 4. After upload (YouTube Studio, 2 minutes)
1. Open the private video → **Play** it end-to-end. Check burned captions + audio.
2. **Subtitles** → Add → Upload file → choose `subtitles.srt` (better than
   auto-captions; YouTube lets you edit them).
3. Confirm: AI/synthetic disclosure = Yes, Made for kids = No (unless applicable),
   thumbnail present, description credits correct.
4. **Publish** when satisfied. Consider scheduling it.

## Troubleshooting
- `quotaExceeded` → you hit today's free quota; wait for reset (midnight Pacific) or request more.
- `unauthorized_client / access_blocked` → re-check consent screen test users / publish the app.
- Upload succeeds but thumbnail missing → set it in Studio (thumbnails.set needs
  a verified channel sometimes; the uploader logs instead of failing).
- 403 on upload but search works → your OAuth scope must include `youtube.upload`.
