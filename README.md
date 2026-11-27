# Antigravity Studio: YouTube 2D Shorts Automation

A desktop app (Python + PySide6) that generates faceless 2D animated Shorts with the Google Antigravity CLI (`agy`) and uploads or schedules them on YouTube automatically.

---

## Step 1: Download Antigravity
https://antigravity.google/

---

## Step 2: Set Up Antigravity
1. Open Antigravity.
2. Click **Project → New Project**.
3. Select the extracted template folder.
4. Go to **local permission** and change it from **default** to **turbo** (your wish).
5. Open the AI chat and paste this prompt:
> “Set up the faceless Shorts engine on my computer. Check if Node.js, FFmpeg, or Python are needed and install them. Also download the free voice and subtitle models.”

---

## Step 3: Create Your First Video
Give Antigravity this prompt:

> “Create a viral 35-second Tall Tale 3D video about: The man who bought an entire bank for $1. Start with a strong hook in the first 2 seconds.”

---

## Step 4: Run the Setup File
Double-click `setup.bat` to automatically set up everything (Python check, package installation, and `agy` check).

---

## Step 5: Download `client_secrets.json` (Fixes Your Error)
1. Go to [Google Cloud Console](https://console.cloud.google.com/) and sign in with the Google account linked to your YouTube channel.
2. Click the project dropdown at the top-left → **New Project** → name it `YT-Automation` → click **Create**, then select it.
3. In the left menu, go to **APIs & Services → Library**, search for **YouTube Data API v3**, and click **Enable**.
4. Go to **APIs & Services → OAuth consent screen**:
   - Choose **External** → click **Create**.
   - Enter an App name (e.g., `YT Auto`) and your email for support/developer contact → click **Save and Continue** through the remaining steps.
   - Under **Test users**, click **Add Users** and add your own Gmail address → **Save**.
5. Go to **APIs & Services → Credentials**:
   - Click **+ Create Credentials → OAuth client ID**.
   - Set Application type to **Desktop app** → click **Create**.
6. Click **Download JSON** on the popup.
7. Rename the downloaded file to `client_secrets.json` (make sure it is not `client_secrets.json.json`) and move it into the same folder as `app.py`.
8. Run `app.py` (or double-click `run_app.bat`).

---

## Important Notes
- **YouTube Daily Channel Cap:** Newer YouTube channels have a rolling 24-hour upload limit (often 3–10 videos/day) even for scheduled uploads. Enable **Intermediate & Advanced Features** in YouTube Studio to raise this cap.
- **API Quota:** YouTube Data API v3 provides 10,000 general units/day and 100 video uploads/day per Google Cloud project (resets at midnight Pacific Time).
---

## Features

| Area | What it does |
|---|---|
| **Pipeline** | Runs `agy` in your `faceless-shorts` project, takes the title, description, tags and hashtags from Antigravity, saves a clean `<Title>.mp4`, and uploads it. |
| **YouTube Auto-Schedule Loop** | Schedules with `publishAt` (RFC 3339, at least 30 minutes ahead, uploaded as private). Fills slots day by day and resumes from the next open slot using `history.json`. |
| **Max Videos per Batch** | Stops the loop after N scheduled videos (0 = unlimited) to protect your free Antigravity quota. |
| **Live queue preview** | Dashboard shows `Batch: 1 / 3 | Next Slot: 28-11-2026 @ 09:00 IST`. |
| **Multi-Day Schedule** | Publishes at your local-clock times each day. Cannot run together with the Auto-Schedule Loop. |
| **Force Stop** | Kills the running `agy` process and stops all loops without closing the app. |
| **Analytics & CTR** | 7 / 28 / 90-day range, real video titles, top video, average views. Reach/CTR is labelled Live, Estimated, or Data API (lifetime). |
| **Background music** | Put `.mp3` / `.wav` files in `music/` and a random track is mixed under the audio at about 14%. |
| **Auto-comment** | Optional engagement comment after upload (scheduled videos get it after they go public). |
| **Telegram alerts** | Optional alerts for scheduled/uploaded videos, batch complete, and errors, with a Test Alert button. |
| **History & Queue** | Every video with its status, **Retry Upload**, and **AI Auto-Upload** for any existing `.mp4`. |

## How to use
- **Run 1 Video Now:** generate and upload one video immediately.
- **Dry-Run (No Upload):** generate only, to test prompts and music.
- **YouTube Auto-Schedule Loop:** generate, upload as private and schedule at the next free slot, repeating until the batch cap.
- **Force Stop:** aborts everything immediately.

## Security
Never commit `client_secrets.json`, `token.json` or `settings.json`. The included `.gitignore` already excludes them.

## Troubleshooting
| Message | Fix |
|---|---|
| `YouTube login was revoked or expired` | Click **Re-authenticate YouTube**. With the consent screen in Testing mode, Google expires the login about every 7 days. |
| `agy CLI not in PATH` | Close and reopen PowerShell or the app after installing `agy`. |
| `Daily YouTube API quota nearly used` | Wait for midnight Pacific Time, or raise the quota setting after Google approves more. |
| Comment not posted | Click **Re-authenticate YouTube** once to grant the comment permission. |
