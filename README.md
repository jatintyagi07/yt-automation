# Antigravity Studio: YouTube 2D Shorts Automation

A desktop app (Python + PySide6) that generates faceless **2D animated Shorts** with the Google Antigravity CLI (`agy`),
then uploads or **schedules** them on YouTube automatically.

## Features

| Area | What it does |
|---|---|
| **Pipeline** | Fetches trending titles, runs `agy` in your `faceless-shorts` project, takes the title / description / tags / hashtags from Antigravity, saves the video as a clean `<Title>.mp4`, uploads it. |
| **YouTube Auto-Schedule Loop** | Schedules videos with `publishAt` (RFC 3339, always at least 30 min ahead, uploaded as `private`). Fills slots day by day (3 on 27-11, then 3 on 28-11, ...) and resumes from the next open slot after a restart, based on `history.json`. |
| **Max Videos per Batch** | Stops the loop after N scheduled videos (0 = unlimited) so you do not burn your free Antigravity weekly quota. |
| **Live queue preview** | Dashboard shows `Batch: 1 / 3 | Next Slot: 28-11-2026 @ 09:00 IST` plus the next slots. |
| **Multi-Day Schedule** | Publishes at your local-clock times each day. Cannot run together with the Auto-Schedule Loop. |
| **Force Stop** | Kills the running `agy` process (and its children) and stops all loops. The app stays open. |
| **Analytics & CTR** | 7 / 28 / 90-day range, real video titles, top video, average views per video. Reach/CTR is labelled **Live**, **Estimated**, or **Data API (lifetime)**. |
| **Background music** | Put `.mp3` / `.wav` files in `music/`; a random one is mixed under the audio at ~14% (adjustable). Skipped if the folder is empty. |
| **Auto-comment** | Optional engagement comment after upload. Scheduled videos get it after they go public. |
| **Telegram alerts** | Optional. Message on scheduled/uploaded, batch complete, and errors. Includes a Test Alert button. |
| **History & Queue** | Every video with status; **Retry Upload**; **AI Auto-Upload** for any existing `.mp4` (Antigravity writes the metadata). |
| **Prompt Studio** | Edit the Antigravity prompt template (2D rule is built in). |

## Quick start (Windows)

1. Double-click **`setup.bat`**. It asks whether Python is installed (if not, it opens python.org), creates a virtual
   environment, installs packages, checks the Antigravity CLI and offers to sign you in.
2. Put your `client_secrets.json` next to `app.py` (see Step 7).
3. Start the app with **`run_app.bat`**.

## Manual setup

### Step 1. Download Antigravity
<https://antigravity.google/>

### Step 2. Set up Antigravity
1. Open Antigravity.
2. **Project -> New Project** and select your extracted **faceless-shorts template folder**.
3. In *local permission*, change *default* to *turbo* (optional).
4. In the AI chat paste:

   > Set up the faceless Shorts engine on my computer. Check if Node.js, FFmpeg, or Python are needed and install them. Also download the free voice and subtitle models.

### Step 3. Create a first test video (optional)
> Create a viral 35-second Tall Tale 3D video about: The man who bought an entire bank for $1. Start with a strong hook in the first 2 seconds.

This only checks that the engine works. The app itself always generates **2D** animation.

### Step 4. Install the Antigravity CLI (PowerShell)
```powershell
irm https://antigravity.google/cli/install.ps1 | iex
```

### Step 5. Verify
Close and reopen PowerShell, then:
```powershell
agy --version
```

### Step 6. Sign in
Run `agy` (no flags), complete the browser sign-in, then type `/exit`.

> **Free plan note:** the free tier refreshes weekly and meters total agent work. Use **Max Videos per Batch**
> instead of leaving the loop running unattended.

### Step 7. YouTube API credentials (`client_secrets.json`)
1. Create a project in [Google Cloud Console](https://console.cloud.google.com/).
2. Enable **YouTube Data API v3** and **YouTube Analytics API**.
3. **APIs & Services -> OAuth consent screen**: choose **External** and add your channel's Gmail under **Test users**.
4. **Credentials -> Create Credentials -> OAuth client ID -> Desktop app**.
5. Download the JSON, rename it `client_secrets.json`, put it next to `app.py`.

> While the consent screen is in **Testing**, Google expires the login after about **7 days**. If uploads start failing
> with a login error, click **Re-authenticate YouTube** again (or publish the consent screen).

### Step 8. Install and run
```powershell
git clone https://github.com/jatintyagi07/<your-repo-name>.git
cd <your-repo-name>
py -m pip install -r requirements.txt
py app.py
```

## First-time setup inside the app
1. Click **Re-authenticate YouTube** (top bar) and sign in with your channel. Do this again after updating the app if you
   want auto-comments (it adds the comment permission).
2. **Automation -> Project Folder -> Browse**, select your `faceless-shorts` folder.
3. Set **Start Date**, **Daily Time Slots (IST)** and **Category Preset**, then **Save Settings & Apply Schedule Date**.
4. On the Dashboard, press **Dry-Run (No Upload)** first, then **Run 1 Video Now**.
5. Set **Max Videos per Batch** (e.g. 3) and start the **YouTube Auto-Schedule Loop**.

## How to use each mode
- **Run 1 Video Now**: generate and upload one video immediately.
- **Dry-Run**: generate only, no upload (good for testing prompts and music).
- **Auto-Schedule Loop**: generate, upload as private, and schedule at the next free slot; repeats until the batch cap.
- **Multi-Day Schedule**: publishes at your local times each day (do not run with the loop).
- **Force Stop**: aborts everything right now.

## Important notes
- **API quota:** the default Google Cloud project has **10,000 units/day** (resets midnight Pacific Time). One video upload
  costs **1,600 units**, so about **6 uploads/day**. Request a quota increase in Cloud Console for more, then raise
  *Daily YouTube API quota units* in Automation.
- **Channel upload cap:** newer channels also have a rolling 24-hour upload limit even for scheduled videos. Verify your
  channel in YouTube Studio to unlock intermediate/advanced features.
- **Reach/CTR:** YouTube may not expose thumbnail impressions/CTR through the API. When it does not, the app shows an
  **Estimated** value (assumes a 4% CTR) and labels it clearly. Studio has the exact numbers.

## Security
Never commit `client_secrets.json`, `token.json` or `settings.json` (the included `.gitignore` already excludes them).
If you ever pushed them by mistake, revoke the credentials in Google Cloud Console / @BotFather and create new ones.

## Troubleshooting
| Message | Fix |
|---|---|
| `Redirected but the response is missing a Location: header` | Fixed in this version of `app.py`. Update and press **Retry Upload**. |
| `YouTube login was revoked or expired` | Click **Re-authenticate YouTube**. |
| `agy CLI not in PATH` (top bar) | Close and reopen the app/PowerShell after installing `agy`. |
| `Daily YouTube API quota nearly used` | Wait for midnight PT or raise the quota setting after Google approves more. |
| Comment not posted | Re-authenticate once to grant the comment permission. |
