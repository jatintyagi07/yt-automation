"""
Antigravity Studio  |  YouTube 2D Shorts Automation  (app.py)

Install everything once with:

    pip install PySide6 edge-tts imageio imageio-ffmpeg numpy pillow google-api-python-client google-auth google-auth-oauthlib google-auth-httplib2 httplib2 tzdata

Folders created next to this file:  videos/  thumbnails/  music/
Drop any .mp3 / .wav into music/ and a random track is mixed under every generated video.
"""
import asyncio
import datetime
import json
import os
import random
import re
import shutil
import ssl
import subprocess
import sys
import textwrap
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from typing import Callable, Optional
from zoneinfo import ZoneInfo

import edge_tts
import google_auth_httplib2
import httplib2
import imageio.v2 as imageio
import numpy as np
from google.auth.exceptions import RefreshError, TransportError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload
from PIL import Image, ImageDraw, ImageFont
from PySide6.QtCore import Qt, QThread, QTimer, Signal, Slot
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

# ---------------- PATHS & CONSTANTS ----------------
BASE_DIR = Path(__file__).resolve().parent
CLIENT_SECRETS_FILE = BASE_DIR / "client_secrets.json"
TOKEN_FILE = BASE_DIR / "token.json"
SETTINGS_FILE = BASE_DIR / "settings.json"
HISTORY_FILE = BASE_DIR / "history.json"
QUOTA_FILE = BASE_DIR / "quota.json"
RENDER_STATS_FILE = BASE_DIR / "render_stats.json"
OUTPUT_DIR = BASE_DIR / "videos"
THUMB_DIR = BASE_DIR / "thumbnails"
MUSIC_DIR = BASE_DIR / "music"
for _d in (OUTPUT_DIR, THUMB_DIR, MUSIC_DIR):
    _d.mkdir(parents=True, exist_ok=True)

ANALYTICS_ENABLE_URL = (
    "https://console.developers.google.com/apis/api/youtubeanalytics.googleapis.com/overview"
)

FORCE_SSL_SCOPE = "https://www.googleapis.com/auth/youtube.force-ssl"
SCOPES = [
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    FORCE_SSL_SCOPE,  # needed for commentThreads.insert (auto-comment)
]

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
UTC = datetime.timezone.utc
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

MAX_DAILY_UPLOADS = 100
MAX_DAILY_UNITS = 10000          # default; editable in Automation -> "Daily API quota units"
UPLOAD_UNITS = 1600              # real YouTube Data API cost of videos.insert
THUMB_UNITS = 50
COMMENT_UNITS = 50

MIN_SLOT_LEAD = datetime.timedelta(minutes=30)   # publishAt must be >= 30 min ahead
AGY_TIMEOUT_SEC = 45 * 60                         # kill a hung agy run after 45 min
MAX_CONSECUTIVE_FAILURES = 3                      # stop loop / schedule after N failures in a row
EST_CTR_ASSUMPTION = 0.04                         # used ONLY for clearly-labelled "Estimated" reach

FILE_LOCK = threading.RLock()
TOKEN_LOCK = threading.RLock()

CATEGORY_PRESETS = {
    "What-If & Sci-Fi 2D Stories": ("24", "dramatic 2D animated What-If sci-fi storytelling with a twist ending"),
    "Tech & AI Facts": ("28", "fast-paced 2D illustrated tech and artificial intelligence facts"),
    "Space & Science Mysteries": ("28", "mind-bending 2D animated space and cosmic mysteries"),
    "Gaming Facts & Lore": ("20", "engaging 2D animated gaming lore, secrets, and hidden details"),
    "Dark Psychology & Human Behavior": ("22", "sharp 2D minimalist animations explaining dark psychology facts"),
    "Finance, Money & Side Hustles": ("27", "clean 2D motion-graphics explaining smart money and business lessons"),
    "Unsolved History & True Mysteries": ("27", "cinematic 2D illustrated historical mysteries and untold events"),
    "Anime & Movie Breakdowns": ("24", "dynamic 2D styled anime and movie theory breakdowns"),
    "Coding & Productivity Tips": ("28", "crisp 2D motion-graphics coding tricks and developer workflows"),
    "Daily Stoic & Mindset Motivation": ("22", "bold 2D illustrated stoic philosophy and discipline lessons"),
    "Custom Niche": ("28", "high-retention 2D animated faceless short"),
}

DEFAULT_PROMPT_TEMPLATE = (
    "You are running inside the 'faceless-shorts' project using the 'Faceless Shorts Engine Setup' workflow. "
    "COMPULSORY RULE: You MUST create a 2D ANIMATED video ONLY (2D illustration / 2D vector animation / 2D motion graphics). "
    "Strictly NO 3D renders, NO photorealistic live-action, and NO generic stock slideshows.\n\n"
    "Category/Niche: {niche} ({style_hint})\n"
    "Aspect Ratio: {aspect_ratio}\n"
    "Today's Trending Titles for inspiration: {trends}\n"
    "DO NOT repeat or closely copy any of these previous titles: {recent_titles}\n\n"
    "TASKS:\n"
    "1. Generate a viral, high-CTR Title (under 70 chars), an SEO Description/Caption, 8-12 Tags, and 5-8 Hashtags.\n"
    "2. Build and render the final 2D animated MP4 video strictly to: {video_path}\n"
    "3. Save the exact generated metadata JSON strictly to: {meta_path}\n"
    "JSON format: {{\"title\": \"...\", \"description\": \"...\", \"tags\": [\"...\"], \"hashtags\": [\"#...\"], \"scenes\": [\"...\"]}}"
)

DEFAULT_SETTINGS = {
    "faceless_project_dir": str(BASE_DIR / "faceless-shorts"),
    "conversation_name": "Faceless Shorts Engine Setup",
    "category_preset": "What-If & Sci-Fi 2D Stories",
    "custom_niche": "tech and AI facts",
    "region_code": "IN",
    "category_id": "24",
    "aspect_ratio": "9:16 Shorts",
    "privacy_status": "public",
    "schedule_start_date": "27-11-2026",
    "upload_times": ["09:00", "10:00", "11:00"],
    "completed_slots_for_date": [],
    "aggressive_mode": True,
    "continuous_loop": False,
    "loop_delay_sec": 20,
    "batch_cap": 3,
    "auto_thumbnail_16_9": True,
    "auto_cleanup": False,
    "cleanup_days": 7,
    "analytics_days": 28,
    "auto_comment": False,
    "allow_fallback_render": False,
    "bgm_enabled": True,
    "bgm_volume": 14,
    "telegram_token": "",
    "telegram_chat_id": "",
    "quota_unit_limit": MAX_DAILY_UNITS,
    "prompt_template": DEFAULT_PROMPT_TEMPLATE,
}

GLASS_QSS = """
QMainWindow { background-color: #0b0f14; }
QWidget {
    color: #e6edf3;
    font-family: "Segoe UI Variable", "Segoe UI", sans-serif;
    font-size: 13px;
}
QFrame#Sidebar {
    background-color: rgba(17, 22, 29, 0.92);
    border-right: 1px solid rgba(255, 255, 255, 0.08);
}
QFrame#GlassCard {
    background-color: rgba(22, 27, 34, 0.78);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 12px;
}
QFrame#Banner {
    background-color: rgba(22, 27, 34, 0.90);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 8px;
}
QPushButton#NavBtn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 10px 14px;
    text-align: left;
    color: #9fb0c0;
    font-weight: 500;
}
QPushButton#NavBtn:hover {
    background-color: rgba(255, 255, 255, 0.05);
    color: #e6edf3;
}
QPushButton#NavBtn[active="true"] {
    background-color: rgba(56, 139, 253, 0.18);
    border: 1px solid rgba(56, 139, 253, 0.38);
    color: #ffffff;
    font-weight: 600;
}
QPushButton {
    background-color: rgba(33, 40, 48, 0.92);
    border: 1px solid rgba(255, 255, 255, 0.1);
    border-radius: 8px;
    padding: 7px 12px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: rgba(48, 56, 67, 0.96);
    border-color: rgba(255, 255, 255, 0.2);
}
QPushButton:disabled {
    color: #6e7681;
    background-color: rgba(22, 27, 34, 0.5);
}
QPushButton#PrimaryBtn { background-color: #2563eb; border: 1px solid #3b82f6; color: #fff; }
QPushButton#PrimaryBtn:hover { background-color: #1d4ed8; }
QPushButton#DangerBtn { background-color: #b91c1c; border: 1px solid #ef4444; color: #fff; }
QPushButton#DangerBtn:hover { background-color: #991b1b; }
QPushButton#SuccessBtn { background-color: #15803d; border: 1px solid #22c55e; color: #fff; }
QPushButton#AmberBtn { background-color: #b45309; border: 1px solid #f59e0b; color: #fff; }
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit {
    background-color: rgba(13, 17, 23, 0.88);
    border: 1px solid rgba(255, 255, 255, 0.1);
    border-radius: 7px;
    padding: 6px 10px;
    color: #e6edf3;
}
QProgressBar {
    background-color: rgba(13, 17, 23, 0.92);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 6px;
    text-align: center;
    height: 16px;
    font-size: 11px;
    font-weight: 600;
}
QProgressBar::chunk { background-color: #2563eb; border-radius: 5px; }
QProgressBar#UploadBar::chunk { background-color: #16a34a; }
QTableWidget {
    background-color: rgba(13, 17, 23, 0.78);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 8px;
    gridline-color: rgba(255, 255, 255, 0.06);
}
QHeaderView::section {
    background-color: rgba(22, 27, 34, 0.95);
    color: #9fb0c0;
    padding: 7px;
    border: none;
    border-bottom: 1px solid rgba(255, 255, 255, 0.08);
    font-weight: 600;
}
QScrollArea { border: none; background: transparent; }
"""

GLASS_QSS += """
QComboBox QAbstractItemView {
    background-color: #0d1117;
    color: #e6edf3;
    selection-background-color: #2563eb;
    border: 1px solid rgba(255, 255, 255, 0.12);
}
QCheckBox { spacing: 8px; }
QLabel#Badge { border-radius: 6px; padding: 3px 10px; font-weight: 700; font-size: 11px; }
"""


# ---------------- EXCEPTIONS ----------------
class AbortError(Exception):
    """Raised inside a worker when the user pressed Force Stop."""


class AuthRequiredError(Exception):
    """YouTube login is missing / expired / revoked: user must click Re-authenticate."""


class UploadFatalError(Exception):
    """YouTube rejected the request in a way retrying cannot fix (quota, bad metadata...)."""


class MissingScopeError(Exception):
    """token.json was created before the force-ssl (comment) scope was added."""


class AgyQuotaError(Exception):
    """Antigravity reported RESOURCE_EXHAUSTED / quota reached: nothing can be generated until it resets."""


# ---------------- JSON / FILE HELPERS ----------------
def load_json(path: Path, default):
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            try:  # never silently destroy a corrupt file: keep a copy
                shutil.copy2(path, path.with_name(f"{path.name}.corrupt-{int(time.time())}"))
            except Exception:
                pass
    return json.loads(json.dumps(default))


def save_json(path: Path, data):
    """Atomic write (tmp file + replace) so a crash can never leave half a JSON file."""
    with FILE_LOCK:
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)


def load_history() -> list[dict]:
    data = load_json(HISTORY_FILE, [])
    return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []


def save_history(history: list):
    with FILE_LOCK:
        save_json(HISTORY_FILE, list(history))


def open_path(p) -> None:
    try:
        if hasattr(os, "startfile"):
            os.startfile(str(p))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p)])
    except Exception:
        pass


def as_list(value, default=None) -> list[str]:
    if isinstance(value, list):
        out = [str(x).strip() for x in value if str(x).strip()]
        if out:
            return out
    elif isinstance(value, str) and value.strip():
        return [x.strip() for x in re.split(r"[,\n]", value) if x.strip()]
    return list(default or [])


def extract_json_object(raw_text: str) -> dict:
    text = (raw_text or "").strip()
    try:
        data = json.loads(text)
        return data.get("structured_output", data) if isinstance(data, dict) else {}
    except Exception:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            try:
                data = json.loads(match.group(0))
                return data.get("structured_output", data) if isinstance(data, dict) else {}
            except Exception:
                pass
    return {}


def render_prompt(template: str, **kw) -> str:
    """str.format() that cannot crash on stray braces / unknown placeholders in a user-edited template."""
    try:
        return template.format(**kw)
    except (KeyError, IndexError, ValueError):
        out = template
        for k, v in kw.items():
            out = out.replace("{" + k + "}", str(v))
        return out.replace("{{", "{").replace("}}", "}")


# ---------------- DATE / SLOT HELPERS ----------------
def get_pacific_date_str() -> str:
    try:
        return datetime.datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()
    except Exception:
        return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-8))).date().isoformat()


def parse_dd_mm_yyyy(date_str: str) -> datetime.date:
    return datetime.datetime.strptime(date_str.strip(), "%d-%m-%Y").date()


def format_dd_mm_yyyy(d: datetime.date) -> str:
    return d.strftime("%d-%m-%Y")


def parse_rfc3339(value: str) -> datetime.datetime:
    s = str(value).strip()
    if s[-1:] in ("Z", "z"):
        s = s[:-1] + "+00:00"
    dt = datetime.datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=IST)
    return dt


def to_rfc3339_utc(dt: datetime.datetime) -> str:
    """Strict RFC 3339 in UTC, e.g. 2026-11-28T03:30:00Z  (== 09:00 IST)."""
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def valid_slot_times(settings: dict) -> list[str]:
    raw = settings.get("upload_times") or []
    good = sorted({t.strip() for t in raw if isinstance(t, str) and re.match(r"^(?:[01]\d|2[0-3]):[0-5]\d$", t.strip())})
    return good or ["09:00", "10:00", "11:00"]


def scheduled_slots_used(history: list[dict]) -> set:
    """
    ONLY videos that really made it to YouTube as scheduled count as occupied:
    status starts with 'Scheduled' AND video_id is non-empty AND a publish_at exists.
    Failed / Cancelled / Dry-Run / Uploading records never block a slot.
    """
    used = set()
    for rec in history:
        if not str(rec.get("status", "")).startswith("Scheduled"):
            continue
        if not str(rec.get("video_id", "")).strip():
            continue
        p_at = rec.get("publish_at")
        if not p_at:
            continue
        try:
            dt = parse_rfc3339(p_at).astimezone(IST)
            used.add((dt.date(), dt.strftime("%H:%M")))
        except Exception:
            continue
    return used


def get_upcoming_slots(history: list[dict], settings: dict, count: int = 1,
                       now: Optional[datetime.datetime] = None) -> list[tuple[str, str]]:
    """
    Returns [(rfc3339_utc, 'DD-MM-YYYY @ HH:MM IST'), ...] for the next `count` open slots.
    Walks day by day (3 slots on day 1 -> 3 slots on day 2 -> ...), skipping slots already
    taken by a successfully scheduled video and anything closer than 30 minutes from now.
    """
    now = (now or datetime.datetime.now(IST)).astimezone(IST)
    earliest = now + MIN_SLOT_LEAD
    used = scheduled_slots_used(history)
    slots = valid_slot_times(settings)
    try:
        start = parse_dd_mm_yyyy(settings.get("schedule_start_date", ""))
    except Exception:
        start = now.date()
    day = max(start, now.date())

    out: list[tuple[str, str]] = []
    for _ in range(730):
        for slot in slots:
            hh, mm = map(int, slot.split(":"))
            cand = datetime.datetime(day.year, day.month, day.day, hh, mm, tzinfo=IST)
            if cand >= earliest and (day, slot) not in used:
                out.append((to_rfc3339_utc(cand), cand.strftime("%d-%m-%Y @ %H:%M IST")))
                if len(out) >= count:
                    return out
        day += datetime.timedelta(days=1)
    if out:
        return out
    raise RuntimeError("Could not find an available future publishAt slot.")


def get_next_publish_slot(history: list[dict], settings: dict) -> tuple[str, str]:
    return get_upcoming_slots(list(history), settings, 1)[0]


def validate_publish_at(publish_at: str) -> str:
    """Raise ValueError unless publish_at is RFC 3339, tz-aware and >= 30 minutes ahead."""
    if not re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(Z|[+-]\d{2}:\d{2})$", publish_at or ""):
        raise ValueError(f"publishAt is not strict RFC 3339: {publish_at!r}")
    dt = parse_rfc3339(publish_at)
    if dt < datetime.datetime.now(UTC) + MIN_SLOT_LEAD - datetime.timedelta(minutes=1):
        raise ValueError(f"publishAt {publish_at} is less than 30 minutes in the future")
    return publish_at


# ---------------- TEXT CLEANING ----------------
def sanitize_filename(title: str, fallback: str = "video") -> str:
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", title or "")
    clean = re.sub(r"[^\x20-\x7E]", "", clean)
    clean = re.sub(r"\s+", " ", clean).strip(" .")
    if re.match(r"^(con|prn|aux|nul|com\d|lpt\d)(\..*)?$", clean, re.IGNORECASE):
        clean = f"_{clean}"
    return clean[:80].strip(" .") if clean else fallback


def unique_title_path(folder: Path, title: str, suffix: str = ".mp4") -> Path:
    base = sanitize_filename(title, f"video_{int(time.time())}")
    cand = folder / f"{base}{suffix}"
    n = 2
    while cand.exists():
        cand = folder / f"{base}_{n}{suffix}"
        n += 1
    return cand


def clean_title(title: str, fallback: str = "2D Animated Short") -> str:
    t = re.sub(r"[<>]", "", str(title or ""))
    t = re.sub(r"\s+", " ", t).strip()
    return (t[:100].strip() or fallback)


def clean_description(desc: str) -> str:
    d = re.sub(r"[<>]", "", str(desc or "")).strip()
    while len(d.encode("utf-8")) > 4900:
        d = d[:-100]
    return d.strip()


def clean_tags(tags) -> list[str]:
    out, seen, total = [], set(), 0
    for t in as_list(tags):
        t = re.sub(r"[<>]", "", t).lstrip("#").strip()[:60]
        if not t or t.lower() in seen:
            continue
        cost = len(t) + (2 if " " in t else 0) + 1
        if total + cost > 450 or len(out) >= 15:
            break
        seen.add(t.lower())
        out.append(t)
        total += cost
    return out


COMMENT_TEMPLATES = [
    "Be honest: did you see that ending coming? 👀 Tell me below!",
    "Which part surprised you the most? I'm curious what you noticed first.",
    "Most people miss a tiny detail the first time. Did you catch it? 👇",
    "Want a Part 2? Comment YES and I'll make it.",
    "If you could ask this story one question, what would it be?",
    "Rewatch it once more. What did you notice the second time around?",
    "Would you have made the same choice? Drop your answer 👇",
    "Quick poll: mind-blown or already knew this? Let me know!",
]


def build_engagement_comment(meta_comment: str = "") -> str:
    mc = re.sub(r"[<>]", "", str(meta_comment or "")).strip()
    if 5 <= len(mc) <= 300:
        return mc
    return random.choice(COMMENT_TEMPLATES)


# ---------------- TELEGRAM (stdlib only) ----------------
def telegram_configured(settings: dict) -> bool:
    return bool(str(settings.get("telegram_token", "")).strip() and str(settings.get("telegram_chat_id", "")).strip())


def send_telegram_sync(token: str, chat_id: str, text: str) -> tuple[bool, str]:
    token, chat_id = token.strip(), str(chat_id).strip()
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = urllib.parse.urlencode({
        "chat_id": chat_id, "text": text[:4000], "disable_web_page_preview": "true",
    }).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = json.loads(resp.read().decode("utf-8", "replace") or "{}")
            return bool(body.get("ok")), "" if body.get("ok") else str(body.get("description", "unknown error"))
    except urllib.error.HTTPError as e:
        try:
            desc = json.loads(e.read().decode("utf-8", "replace")).get("description", "")
        except Exception:
            desc = ""
        return False, f"HTTP {e.code}: {desc or e.reason}"
    except Exception as e:
        return False, str(e).replace(token, "***")


def send_telegram_async(settings: dict, text: str) -> None:
    """Fire-and-forget; never raises, never touches the UI."""
    if not telegram_configured(settings):
        return
    token, chat = str(settings["telegram_token"]), str(settings["telegram_chat_id"])
    threading.Thread(target=lambda: send_telegram_sync(token, chat, text), daemon=True).start()


# ---------------- PROCESS CONTROL (abortable subprocesses) ----------------
def agy_executable() -> str:
    return shutil.which("agy") or "agy"


def kill_process_tree(proc: Optional[subprocess.Popen]) -> None:
    """Terminate a subprocess AND its children (agy spawns node/ffmpeg helpers)."""
    if proc is None or proc.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, creationflags=NOWIN, timeout=10)
        except Exception:
            pass
    else:
        try:
            import signal
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            pass
    try:
        proc.wait(timeout=2)
    except Exception:
        pass
    if proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=3)
        except Exception:
            pass
    if proc.poll() is None:
        try:
            proc.kill()
        except Exception:
            pass


def run_cancelable(args: list[str], cwd: Optional[Path], abort_event: threading.Event, holder: dict,
                   line_cb: Optional[Callable[[str], None]] = None,
                   timeout: Optional[float] = None) -> tuple[int, str]:
    """
    Run a subprocess, stream its output, and honour abort_event / timeout. Returns (rc, output).
    Output is read on a helper thread so a stray grandchild holding the pipe open can never hang us.
    """
    if abort_event.is_set():
        raise AbortError()
    extra = {} if os.name == "nt" else {"start_new_session": True}
    proc = subprocess.Popen(
        args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
        text=True, encoding="utf-8", errors="replace",
        cwd=str(cwd) if cwd else None, creationflags=NOWIN, **extra,
    )
    holder["proc"] = proc
    lines: list[str] = []

    def _reader():
        try:
            for line in proc.stdout:  # type: ignore[union-attr]
                lines.append(line)
                if line_cb:
                    try:
                        line_cb(line.rstrip("\r\n"))
                    except Exception:
                        pass
        except Exception:
            pass

    rt = threading.Thread(target=_reader, daemon=True)
    rt.start()
    started = time.time()
    timed_out = False
    try:
        while rt.is_alive():
            rt.join(0.25)
            if abort_event.is_set():
                kill_process_tree(proc)
                rt.join(3)
                break
            if timeout and time.time() - started > timeout:
                timed_out = True
                kill_process_tree(proc)
                rt.join(3)
                break
            if proc.poll() is not None:   # process is gone; give the pipe a short grace period
                rt.join(5)
                break
        try:
            proc.wait(timeout=5)
        except Exception:
            kill_process_tree(proc)
    finally:
        holder["proc"] = None
    if abort_event.is_set():
        raise AbortError()
    if timed_out:
        raise TimeoutError(f"Process timed out after {int(timeout or 0)}s and was killed.")
    return (proc.returncode if proc.returncode is not None else -1), "".join(lines)


# ---------------- AUTH & SERVICES ----------------
def token_scopes() -> set:
    data = load_json(TOKEN_FILE, {}) if TOKEN_FILE.exists() else {}
    sc = data.get("scopes") or []
    if isinstance(sc, str):
        sc = sc.split()
    return set(sc)


def token_has_scope(scope: str) -> bool:
    return scope in token_scopes()


def load_credentials() -> Credentials:
    """
    Loads token.json with the scopes it was ORIGINALLY granted (so an old token that lacks the
    new comment scope still refreshes fine). Never opens a browser from a background thread.
    """
    if not TOKEN_FILE.exists():
        raise AuthRequiredError("No YouTube login yet. Click 'Re-authenticate YouTube'.")
    try:
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE))
    except Exception as e:
        raise AuthRequiredError(f"token.json is unreadable ({e}). Click 'Re-authenticate YouTube'.") from e
    with TOKEN_LOCK:
        if not creds.valid:
            if not creds.refresh_token:
                raise AuthRequiredError("YouTube login expired. Click 'Re-authenticate YouTube'.")
            try:
                creds.refresh(Request())
                TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
            except RefreshError as e:
                raise AuthRequiredError(
                    f"YouTube login was revoked or expired ({e}). Click 'Re-authenticate YouTube'."
                ) from e
    return creds


def build_service(api: str, version: str, creds: Credentials, timeout: int = 30):
    """Google API client with a hard socket timeout so nothing can hang on 'Loading...' forever."""
    base_http = httplib2.Http(timeout=timeout)
    # HTTP 308 means "Resume Incomplete" for YouTube resumable uploads, NOT a redirect.
    # googleapiclient's own build_http() removes it; a custom Http() must do the same,
    # otherwise uploads fail with "Redirected but the response is missing a Location: header".
    base_http.redirect_codes = set(base_http.redirect_codes) - {308}
    http = google_auth_httplib2.AuthorizedHttp(creds, http=base_http)
    return build(api, version, http=http, cache_discovery=False)


def build_fresh_yt_service(timeout: int = 30):
    return build_service("youtube", "v3", load_credentials(), timeout=timeout)


def http_error_reason(err: HttpError) -> str:
    try:
        data = json.loads(err.content.decode("utf-8", "replace"))
        errs = data.get("error", {}).get("errors") or []
        return str(errs[0].get("reason", "")) if errs else str(data.get("error", {}).get("status", ""))
    except Exception:
        return ""


def http_error_summary(err: HttpError) -> str:
    status = getattr(err.resp, "status", "?")
    try:
        msg = json.loads(err.content.decode("utf-8", "replace")).get("error", {}).get("message", "")
    except Exception:
        msg = ""
    return f"HTTP {status} {http_error_reason(err)} {msg}".strip()[:240]


def api_disabled(err: HttpError) -> bool:
    c = (err.content or b"").decode("utf-8", "replace").lower()
    return any(k in c for k in ("accessnotconfigured", "has not been used", "service_disabled", "is disabled"))


def is_retryable_http_error(err: HttpError) -> bool:
    status = getattr(err.resp, "status", 0)
    if status in (401, 408, 429, 500, 502, 503, 504):
        return True
    return status == 403 and http_error_reason(err) in ("rateLimitExceeded", "userRateLimitExceeded")


def fetch_video_titles(yt, ids: list[str]) -> dict:
    """Batch-map videoId -> real title (50 ids per call, 1 API unit each)."""
    out: dict = {}
    uniq = [i for i in dict.fromkeys(ids) if i]
    for i in range(0, len(uniq), 50):
        chunk = uniq[i:i + 50]
        try:
            r = yt.videos().list(part="snippet", id=",".join(chunk)).execute(num_retries=2)
            for it in r.get("items", []):
                out[it["id"]] = it.get("snippet", {}).get("title", it["id"])
        except Exception:
            continue
    return out


def get_font(size: int) -> ImageFont.ImageFont:
    for fname in ("segoeuib.ttf", "arialbd.ttf", "arial.ttf"):
        p = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / fname
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size)
            except Exception:
                pass
    return ImageFont.load_default()


def generate_16_9_thumbnail(title: str, thumb_path: Path):
    w, h = 1280, 720
    img = Image.new("RGB", (w, h), (15, 23, 42))
    draw = ImageDraw.Draw(img)
    draw.polygon([(0, 0), (420, 0), (260, h), (0, h)], fill=(30, 58, 138))
    draw.rectangle([48, 48, w - 48, h - 48], outline=(245, 158, 11), width=6)
    font = get_font(72)
    wrapped = textwrap.fill(title.upper()[:65], width=18)
    bbox = draw.multiline_textbbox((0, 0), wrapped, font=font, spacing=18)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x, y = (w - tw) // 2, (h - th) // 2
    draw.multiline_text((x + 4, y + 4), wrapped, font=font, fill=(0, 0, 0), align="center", spacing=18)
    draw.multiline_text((x, y), wrapped, font=font, fill=(255, 255, 255), align="center", spacing=18)
    img.save(str(thumb_path), "JPEG", quality=92)


# ---------------- MEDIA HELPERS (ffmpeg via imageio-ffmpeg) ----------------
def get_ffmpeg() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def probe_media(ffmpeg_exe: str, path: Path) -> tuple[Optional[float], bool]:
    """(duration_seconds or None, has_audio_stream) by parsing `ffmpeg -i` output."""
    try:
        r = subprocess.run([ffmpeg_exe, "-hide_banner", "-i", str(path)], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", creationflags=NOWIN, timeout=30)
        txt = r.stderr or ""
    except Exception:
        return None, True
    dur = None
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", txt)
    if m:
        dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    has_audio = bool(re.search(r"Stream #\d+:\d+.*Audio:", txt))
    return dur, has_audio


def mix_background_music(video_path: Path, volume_pct: int, log_cb, abort_event: threading.Event,
                         holder: dict) -> bool:
    """Mix a random music/*.mp3|wav under the video's audio. Returns True if the file was replaced."""
    MUSIC_DIR.mkdir(parents=True, exist_ok=True)
    tracks = [p for p in MUSIC_DIR.iterdir() if p.is_file() and p.suffix.lower() in (".mp3", ".wav")]
    if not tracks:
        log_cb("INFO", "BGM: music/ folder is empty, skipping background music.")
        return False
    try:
        ffmpeg = get_ffmpeg()
    except Exception as e:
        log_cb("WARNING", f"BGM skipped (imageio-ffmpeg unavailable: {e}).")
        return False

    track = random.choice(tracks)
    vol = max(1, min(100, int(volume_pct))) / 100.0
    dur, has_audio = probe_media(ffmpeg, video_path)
    out_path = video_path.with_name(video_path.stem + "_bgm.mp4")
    if has_audio:
        # amix halves each input, so volume=2 restores the narration to 100% and leaves the music at `vol`
        filt = (f"[1:a]volume={vol:.3f}[m];[0:a][m]amix=inputs=2:duration=first:dropout_transition=0,"
                f"volume=2,alimiter=limit=0.95[a]")
    else:
        filt = f"[1:a]volume={min(1.0, vol * 2.2):.3f}[a]"
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-i", str(video_path), "-stream_loop", "-1", "-i", str(track),
           "-filter_complex", filt, "-map", "0:v:0", "-map", "[a]", "-c:v", "copy",
           "-c:a", "aac", "-b:a", "192k", "-shortest"]
    if dur:
        cmd += ["-t", f"{dur:.2f}"]
    cmd += ["-movflags", "+faststart", str(out_path)]

    log_cb("INFO", f"BGM: mixing '{track.name}' at {int(vol * 100)}% under the video audio...")
    try:
        rc, out = run_cancelable(cmd, None, abort_event, holder, timeout=600)
    except AbortError:
        out_path.unlink(missing_ok=True)
        raise
    except Exception as e:
        out_path.unlink(missing_ok=True)
        log_cb("WARNING", f"BGM mix failed ({e}); keeping original audio.")
        return False
    if rc == 0 and out_path.exists() and out_path.stat().st_size > 1000:
        os.replace(out_path, video_path)
        log_cb("SUCCESS", f"BGM mixed in ({track.name}).")
        return True
    out_path.unlink(missing_ok=True)
    tail = " | ".join(out.strip().splitlines()[-2:])
    log_cb("WARNING", f"BGM mix failed (ffmpeg rc={rc}: {tail}); keeping original audio.")
    return False


def render_2d_fallback_video(title: str, scenes: list[str], output_path: Path, aspect_ratio: str, log_cb,
                             abort_event: threading.Event, holder: dict):
    log_cb("WARNING", "Antigravity did not output an MP4. Running 2D Fallback Renderer + edge-tts voiceover...")
    is_shorts = "9:16" in aspect_ratio
    width, height = (720, 1280) if is_shorts else (1280, 720)
    fps = 24
    slides = [title] + [s for s in scenes if s.strip()]
    if len(slides) < 2:
        slides.append("Subscribe for daily 2D animated stories and facts.")

    audio_path = output_path.with_suffix(".mp3")
    has_audio = False
    try:
        async def _tts():
            comm = edge_tts.Communicate(". ".join(slides), voice="en-US-ChristopherNeural")
            await comm.save(str(audio_path))
        asyncio.run(_tts())
        has_audio = audio_path.exists() and audio_path.stat().st_size > 1000
    except Exception as e:
        log_cb("WARNING", f"edge-tts voiceover skipped ({e}); rendering 2D video.")

    sec_per_slide = 3.5
    ffmpeg_exe = None
    if has_audio:
        try:
            ffmpeg_exe = get_ffmpeg()
            adur, _ = probe_media(ffmpeg_exe, audio_path)
            if adur:  # stretch slides so the narration is never cut off
                sec_per_slide = max(3.5, (adur + 0.8) / len(slides))
        except Exception:
            pass

    raw_video = output_path.with_name(output_path.stem + "_raw.mp4") if has_audio else output_path
    title_font = get_font(52 if is_shorts else 58)
    body_font = get_font(40 if is_shorts else 44)
    frames_per_slide = int(sec_per_slide * fps)
    total_frames = max(1, len(slides) * frames_per_slide)
    frame_idx = 0

    with imageio.get_writer(str(raw_video), fps=fps, codec="libx264", macro_block_size=None) as writer:
        for idx, text in enumerate(slides):
            wrapped = textwrap.fill(text, width=20 if is_shorts else 34)
            font = title_font if idx == 0 else body_font
            for f in range(frames_per_slide):
                if f % 12 == 0 and abort_event.is_set():
                    raise AbortError()
                img = Image.new("RGB", (width, height), (18, 24, 38))
                draw = ImageDraw.Draw(img)
                shift = int((frame_idx * 2) % width)
                draw.ellipse([shift - 180, 120, shift + 180, 480], fill=(28, 42, 68))
                draw.rectangle([40, 40, width - 40, height - 40], outline=(59, 130, 246), width=4)

                y_off = int(max(0, 10 - f) * 4)
                bbox = draw.multiline_textbbox((0, 0), wrapped, font=font, spacing=14)
                tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
                x, y = (width - tw) // 2, (height - th) // 2 + y_off
                draw.multiline_text((x + 3, y + 3), wrapped, font=font, fill=(0, 0, 0), align="center", spacing=14)
                draw.multiline_text((x, y), wrapped, font=font, fill=(245, 248, 255), align="center", spacing=14)

                prog = (frame_idx + 1) / total_frames
                draw.rectangle([60, height - 56, width - 60, height - 46], fill=(45, 55, 72))
                draw.rectangle([60, height - 56, 60 + int((width - 120) * prog), height - 46], fill=(245, 158, 11))
                writer.append_data(np.array(img))
                frame_idx += 1

    if has_audio:
        try:
            ffmpeg_exe = ffmpeg_exe or get_ffmpeg()
            rc, _ = run_cancelable(
                [ffmpeg_exe, "-y", "-loglevel", "error", "-i", str(raw_video), "-i", str(audio_path),
                 "-c:v", "copy", "-c:a", "aac", "-shortest", str(output_path)],
                None, abort_event, holder, timeout=300,
            )
            if rc != 0 or not output_path.exists():
                raise RuntimeError(f"ffmpeg mux rc={rc}")
            raw_video.unlink(missing_ok=True)
            audio_path.unlink(missing_ok=True)
        except AbortError:
            raise
        except Exception:
            shutil.move(str(raw_video), str(output_path))
    log_cb("SUCCESS", f"2D Fallback video ready -> {output_path.name}")


# ---------------- ANTIGRAVITY METADATA ----------------
def detect_agy_quota_error(text: str) -> str:
    """Returns a human message if Antigravity output shows its quota is exhausted, else ''."""
    t = text or ""
    if not re.search(r"RESOURCE_EXHAUSTED|quota reached|code 429|\"error_code\"\s*:\s*429", t, re.IGNORECASE):
        return ""
    m = re.search(r"Resets in\s+((?:\d+h)?(?:\d+m)?(?:\d+s)?)", t)
    when = ""
    if m and m.group(1):
        h = re.search(r"(\d+)h", m.group(1))
        hours = int(h.group(1)) if h else 0
        when = f" It resets in {m.group(1)} (about {hours // 24} days {hours % 24} hours)."
    return "Antigravity quota exhausted (RESOURCE_EXHAUSTED)." + when


def generate_metadata_with_agy(topic_hint: str, cwd: Path, abort_event: threading.Event, holder: dict) -> dict:
    schema = json.dumps({
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "description": {"type": "string"},
            "tags": {"type": "array", "items": {"type": "string"}},
            "hashtags": {"type": "array", "items": {"type": "string"}},
            "scenes": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["title", "description", "tags", "hashtags", "scenes"],
    })
    rc, out = run_cancelable(
        [
            agy_executable(), "-p",
            f"Generate a viral YouTube title (under 70 chars), SEO description, 10 tags, 6 hashtags, and 4 short 2D scenes for: '{topic_hint}'.",
            "--output-format", "json", "--json-schema", schema,
        ],
        cwd, abort_event, holder, timeout=600,
    )
    quota_msg = detect_agy_quota_error(out)
    if quota_msg:
        raise AgyQuotaError(quota_msg)
    return extract_json_object(out)


# ---------------- RESILIENT UPLOAD HELPER ----------------
def upload_video_resilient(
    video_path: Path,
    title: str,
    description: str,
    tags: list[str],
    category_id: str,
    privacy_status: str,
    log_cb,
    progress_cb,
    abort_event: threading.Event,
    aggressive: bool = True,
    slot_getter: Optional[Callable[[], tuple[str, str]]] = None,
) -> tuple[dict, str, str]:
    """
    Uploads with a FRESH client on every attempt. Returns (response, publish_at_rfc3339, slot_label).
    If slot_getter is given the video is scheduled (privacyStatus=private + publishAt); the slot is
    re-resolved on every attempt, so a slow retry can never end up with a publishAt in the past.
    """
    if not video_path.exists():
        raise FileNotFoundError(f"Video file not found: {video_path}")

    max_attempts = 8 if aggressive else 4
    last_err: Optional[BaseException] = None
    for attempt in range(1, max_attempts + 1):
        if abort_event.is_set():
            raise AbortError()
        media = None
        try:
            publish_at, label = "", ""
            if slot_getter is not None:
                publish_at, label = slot_getter()
                validate_publish_at(publish_at)
                status_obj = {"privacyStatus": "private", "publishAt": publish_at,
                              "selfDeclaredMadeForKids": False}
            else:
                status_obj = {"privacyStatus": privacy_status, "selfDeclaredMadeForKids": False}

            body = {
                "snippet": {
                    "title": clean_title(title, video_path.stem[:100] or "2D Short"),
                    "description": clean_description(description),
                    "tags": clean_tags(tags),
                    "categoryId": str(category_id or "28"),
                },
                "status": status_obj,
            }
            yt = build_service("youtube", "v3", load_credentials(), timeout=120)
            media = MediaFileUpload(str(video_path), chunksize=2 * 1024 * 1024, resumable=True)
            req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
            resp = None
            while resp is None:
                if abort_event.is_set():
                    raise AbortError()
                status, resp = req.next_chunk(num_retries=5)
                if status:
                    progress_cb(int(status.progress() * 100))
            progress_cb(100)
            if not resp or not resp.get("id"):
                raise RuntimeError(f"YouTube returned no video id: {resp}")
            return resp, publish_at, label
        except HttpError as err:
            if not is_retryable_http_error(err):
                raise UploadFatalError(f"YouTube rejected the upload: {http_error_summary(err)}") from err
            last_err = err
        except (ssl.SSLError, OSError, TimeoutError, httplib2.HttpLib2Error, TransportError) as err:
            last_err = err
        except ValueError as err:  # invalid publishAt: retrying the same slot cannot help
            raise UploadFatalError(str(err)) from err
        finally:
            if media is not None:
                try:
                    media.stream().close()
                except Exception:
                    pass
        if attempt >= max_attempts:
            break
        wait_sec = min(30, attempt * 4)
        log_cb("WARNING", f"Upload attempt {attempt}/{max_attempts} hit error: {last_err}. Retrying in {wait_sec}s...")
        if abort_event.wait(wait_sec):
            raise AbortError()

    raise RuntimeError(f"Upload failed after {max_attempts} attempts: {last_err}")


# ---------------- AUTO-COMMENT ----------------
def post_engagement_comment(video_id: str, text: str) -> None:
    if not token_has_scope(FORCE_SSL_SCOPE):
        raise MissingScopeError("token.json has no comment permission yet.")
    yt = build_service("youtube", "v3", load_credentials(), timeout=30)
    yt.commentThreads().insert(
        part="snippet",
        body={"snippet": {"videoId": video_id, "topLevelComment": {"snippet": {"textOriginal": text[:500]}}}},
    ).execute(num_retries=2)


def try_post_comment(record: dict, history: list, log_cb, quota_cb) -> bool:
    """Posts record['comment_text'] on record['video_id']; updates the record; never raises."""
    record["comment_attempts"] = int(record.get("comment_attempts", 0)) + 1
    record["comment_last_try"] = time.time()
    try:
        post_engagement_comment(record["video_id"], record["comment_text"])
        record.update(pending_comment=False, comment_status="Posted")
        quota_cb(0, COMMENT_UNITS)
        log_cb("SUCCESS", f"Engagement comment posted: \"{record['comment_text']}\"")
        ok = True
    except MissingScopeError:
        record["comment_attempts"] = max(0, record["comment_attempts"] - 1)
        record.update(pending_comment=True, comment_status="Needs re-authentication")
        log_cb("WARNING", "Auto-comment skipped: click 'Re-authenticate YouTube' once to grant comment permission. "
                          "The comment stays queued and posts automatically afterwards.")
        ok = False
    except HttpError as he:
        reason = http_error_reason(he)
        give_up = record["comment_attempts"] >= 3 or reason in ("commentsDisabled", "forbidden", "insufficientPermissions")
        record.update(pending_comment=not give_up, comment_status=f"Failed ({reason or getattr(he.resp, 'status', '?')})")
        log_cb("WARNING", f"Comment not posted: {http_error_summary(he)}")
        ok = False
    except AuthRequiredError as e:
        record.update(pending_comment=True, comment_status="Needs re-authentication")
        log_cb("WARNING", f"Comment postponed: {e}")
        ok = False
    except Exception as e:
        give_up = record["comment_attempts"] >= 3
        record.update(pending_comment=not give_up, comment_status="Failed")
        log_cb("WARNING", f"Comment not posted: {e}")
        ok = False
    try:
        save_history(history)
    except Exception:
        pass
    return ok


def queue_or_post_comment(record: dict, settings: dict, history: list, log_cb, quota_cb, meta_comment: str = ""):
    """Scheduled (private) videos get their comment queued until publish time; others are commented now."""
    if not settings.get("auto_comment"):
        return
    record["comment_text"] = record.get("comment_text") or build_engagement_comment(meta_comment)
    record["comment_attempts"] = int(record.get("comment_attempts", 0))
    if record.get("publish_at"):
        record.update(pending_comment=True, comment_status="Waiting for publish time")
        save_history(history)
        log_cb("INFO", "Auto-comment queued: it will be posted automatically once the scheduled video goes public.")
        return
    try_post_comment(record, history, log_cb, quota_cb)


# ---------------- WORKER BASE (cooperative Force Stop) ----------------
class AbortableThread(QThread):
    def __init__(self):
        super().__init__()
        self.abort_event = threading.Event()
        self._holder: dict = {"proc": None}

    def request_abort(self):
        """Safe to call from the UI thread: never blocks."""
        self.abort_event.set()
        proc = self._holder.get("proc")
        if proc is not None:
            threading.Thread(target=kill_process_tree, args=(proc,), daemon=True).start()

    def check_abort(self):
        if self.abort_event.is_set():
            raise AbortError()


# ---------------- PIPELINE WORKER ----------------
class PipelineWorker(AbortableThread):
    log_sig = Signal(str, str)
    state_sig = Signal(str, str)
    agy_progress_sig = Signal(int, str, str)
    upload_progress_sig = Signal(int)
    quota_sig = Signal(int, int)
    history_updated_sig = Signal()
    notify_sig = Signal(str, str)
    finished_sig = Signal(bool, str, str)   # success, slot_key, outcome: ok | error | fatal | aborted

    def __init__(self, settings: dict, history: list, dry_run: bool = False,
                 slot_key: str = "", use_publish_at: bool = False):
        super().__init__()
        self.settings = json.loads(json.dumps(settings))
        self.history = history
        self.dry_run = dry_run
        self.slot_key = slot_key
        self.use_publish_at = use_publish_at
        self._stop_eta = threading.Event()

    # ----- helpers -----
    def _log(self, level: str, msg: str):
        self.log_sig.emit(level, msg)

    def _get_avg_render_sec(self) -> float:
        stats = load_json(RENDER_STATS_FILE, {"durations": []})
        durs = stats.get("durations", []) if isinstance(stats, dict) else []
        return float(sum(durs[-10:]) / len(durs[-10:])) if durs else 110.0

    def _save_render_sec(self, sec: float):
        stats = load_json(RENDER_STATS_FILE, {"durations": []})
        if not isinstance(stats, dict):
            stats = {"durations": []}
        stats.setdefault("durations", []).append(round(sec, 1))
        stats["durations"] = stats["durations"][-25:]
        save_json(RENDER_STATS_FILE, stats)

    def _run_agy_with_eta(self, args: list[str], cwd: Path) -> tuple[int, str]:
        avg_sec = self._get_avg_render_sec()
        start_ts = time.time()
        stage = ["Initializing Antigravity"]
        self._stop_eta.clear()

        def _eta_loop():
            while not self._stop_eta.is_set():
                elapsed = time.time() - start_ts
                pct = min(95, int((elapsed / max(15.0, avg_sec)) * 95))
                rem = max(0, int(avg_sec - elapsed))
                el_str = f"{int(elapsed // 60):02d}:{int(elapsed % 60):02d}"
                rem_str = f"~{rem // 60:02d}:{rem % 60:02d}" if rem > 0 else "Finishing..."
                self.agy_progress_sig.emit(pct, stage[0], f"Elapsed: {el_str}  |  ETA: {rem_str}")
                self._stop_eta.wait(0.5)

        def _on_line(clean: str):
            if not clean.strip():
                return
            self._log("AGY", clean.strip())
            low = clean.lower()
            if "script" in low or "title" in low or "json" in low:
                stage[0] = "Writing 2D Script & Metadata"
            elif "render" in low or "ffmpeg" in low or "mp4" in low or "frame" in low:
                stage[0] = "Rendering 2D Video"

        eta_t = threading.Thread(target=_eta_loop, daemon=True)
        eta_t.start()
        try:
            rc, out = run_cancelable(args, cwd, self.abort_event, self._holder,
                                     line_cb=_on_line, timeout=AGY_TIMEOUT_SEC)
        finally:
            self._stop_eta.set()
            eta_t.join(timeout=1.5)

        duration = time.time() - start_ts
        if rc == 0:
            self._save_render_sec(duration)
        self.agy_progress_sig.emit(100, "Verifying MP4", f"Completed in {int(duration)}s")
        return rc, out

    def _auto_cleanup(self):
        if not self.settings.get("auto_cleanup"):
            return
        try:
            cutoff = time.time() - (int(self.settings.get("cleanup_days", 7)) * 86400)
            protected = set()
            for h in list(self.history):  # never delete a file a Retry button still needs
                st = str(h.get("status", ""))
                if st.startswith(("Failed", "Cancelled", "Dry-Run", "Uploading")):
                    protected.add(str(h.get("file_path", "")))
            for f in OUTPUT_DIR.glob("*.mp4"):
                if str(f) in protected or f.name.startswith("temp_"):
                    continue
                if f.stat().st_mtime < cutoff:
                    f.unlink(missing_ok=True)
                    f.with_suffix(".json").unlink(missing_ok=True)
        except Exception as e:
            self._log("WARNING", f"Auto-cleanup skipped: {e}")

    def _mark_failed(self, record: Optional[dict], status: str = "Failed"):
        if record is not None and str(record.get("status", "")).startswith("Uploading"):
            record["status"] = status
            try:
                save_history(self.history)
            except Exception:
                pass
            self.history_updated_sig.emit()

    # ----- main -----
    def run(self):
        success = False
        outcome = "error"
        record: Optional[dict] = None
        temp_video: Optional[Path] = None
        temp_meta: Optional[Path] = None
        try:
            self.upload_progress_sig.emit(0)
            self.agy_progress_sig.emit(0, "Idle", "Elapsed: 00:00  |  ETA: --:--")
            self._auto_cleanup()

            # 0. Validate the YouTube login BEFORE spending any Antigravity quota
            if not self.dry_run:
                load_credentials()
            self.check_abort()

            # 1. Trends (optional: a failure here must never kill the run)
            self.state_sig.emit("Fetching Trends", "#38bdf8")
            trends: list[str] = []
            try:
                yt = build_service("youtube", "v3", load_credentials(), timeout=30)
                res = yt.videos().list(
                    part="snippet", chart="mostPopular", regionCode=self.settings["region_code"], maxResults=10
                ).execute(num_retries=2)
                self.quota_sig.emit(0, 1)
                trends = [i["snippet"]["title"] for i in res.get("items", [])]
            except AuthRequiredError:
                if not self.dry_run:
                    raise
                self._log("WARNING", "Trends skipped (not logged in to YouTube).")
            except Exception as e:
                self._log("WARNING", f"Trends skipped: {e}")
            self.check_abort()

            # 2. Generate 2D video & metadata with Antigravity
            self.state_sig.emit("Antigravity Generating 2D Video", "#f59e0b")
            preset = self.settings["category_preset"]
            cat_id, style_hint = CATEGORY_PRESETS.get(preset, ("28", "2D animated short"))
            niche = self.settings["custom_niche"] if preset == "Custom Niche" else preset
            recent_titles = [h.get("title", "") for h in list(self.history)[-20:]]

            ts_name = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
            temp_video = OUTPUT_DIR / f"temp_{ts_name}.mp4"
            temp_meta = OUTPUT_DIR / f"temp_{ts_name}.json"

            prompt = render_prompt(
                self.settings["prompt_template"],
                niche=niche,
                style_hint=style_hint,
                aspect_ratio=self.settings["aspect_ratio"],
                trends=trends,
                recent_titles=recent_titles,
                video_path=str(temp_video),
                meta_path=str(temp_meta),
            )

            proj_dir = Path(self.settings["faceless_project_dir"])
            if not proj_dir.exists():
                self._log("WARNING", f"Project folder not found ({proj_dir}); using {BASE_DIR}")
                proj_dir = BASE_DIR

            self._log("INFO", f"Running Antigravity in {proj_dir} ({self.settings['conversation_name']})")
            rc, raw_out = self._run_agy_with_eta(
                [agy_executable(), "-p", prompt, "--dangerously-skip-permissions"], proj_dir
            )
            quota_msg = detect_agy_quota_error(raw_out)
            if quota_msg and (rc != 0 or not temp_video.exists()):
                raise AgyQuotaError(quota_msg)
            if rc != 0:
                self._log("WARNING", f"Antigravity exited with code {rc}. Checking for output anyway...")

            # 3. Extract metadata (Antigravity-generated)
            meta = load_json(temp_meta, {}) if temp_meta.exists() else {}
            if not isinstance(meta, dict):
                meta = {}
            if not meta.get("title"):
                meta = extract_json_object(raw_out)
            if not meta.get("title"):
                meta = generate_metadata_with_agy(f"{niche} inspired by {trends[:4]}", proj_dir,
                                                  self.abort_event, self._holder)
            self.check_abort()

            if not meta.get("title") and not self.settings.get("allow_fallback_render", False):
                raise RuntimeError("Antigravity returned no title/metadata, so nothing was uploaded. "
                                   "(Enable 'Allow basic fallback video' in Automation to override.)")
            title = clean_title(meta.get("title") or f"2D Animated Story {ts_name}", f"2D Animated Story {ts_name}")
            hashtag_list = as_list(meta.get("hashtags"), ["#2DAnimation", "#Shorts"])
            description = clean_description(f"{str(meta.get('description', '')).strip()}\n\n{' '.join(hashtag_list)}")
            tags = clean_tags(as_list(meta.get("tags"), ["2D animation", "shorts"]))
            scenes = as_list(meta.get("scenes"))
            self._log("SUCCESS", f"Metadata Ready -> Title: {title}")

            # 4. Fallback 2D renderer if agy did not produce an MP4
            if not temp_video.exists() or temp_video.stat().st_size < 1000:
                if not self.settings.get("allow_fallback_render", False):
                    raise RuntimeError(f"Antigravity did not produce an MP4 (exit code {rc}), so nothing was uploaded. "
                                       "(Enable 'Allow basic fallback video' in Automation to override.)")
                self.state_sig.emit("Rendering 2D Fallback", "#f59e0b")
                render_2d_fallback_video(title, scenes, temp_video, self.settings["aspect_ratio"],
                                         self._log, self.abort_event, self._holder)
            self.check_abort()

            # 5. Rename to clean "<Title>.mp4" (+ matching .json)
            final_video = unique_title_path(OUTPUT_DIR, title, ".mp4")
            shutil.move(str(temp_video), str(final_video))
            temp_video = None
            final_meta = final_video.with_suffix(".json")
            save_json(final_meta, {"title": title, "description": description, "tags": tags,
                                   "hashtags": hashtag_list, "comment": str(meta.get("comment", ""))})
            temp_meta.unlink(missing_ok=True)
            self._log("INFO", f"Saved video as: {final_video.name}")

            # 5b. Background music (skips gracefully when music/ is empty)
            bgm_name = ""
            if self.settings.get("bgm_enabled", True):
                self.state_sig.emit("Mixing Background Music", "#a78bfa")
                try:
                    if mix_background_music(final_video, int(self.settings.get("bgm_volume", 14)),
                                            self._log, self.abort_event, self._holder):
                        bgm_name = "mixed"
                except AbortError:
                    raise
                except Exception as e:
                    self._log("WARNING", f"BGM skipped: {e}")

            record = {
                "id": ts_name,
                "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                "title": title,
                "description": description,
                "tags": tags,
                "category_id": self.settings.get("category_id", cat_id),
                "file_path": str(final_video),
                "status": "Dry-Run Local" if self.dry_run else "Uploading",
                "youtube_url": "",
                "video_id": "",
                "publish_at": "",
                "scheduled_mode": bool(self.use_publish_at),
                "bgm": bgm_name,
            }
            self.history.append(record)
            save_history(self.history)
            self.history_updated_sig.emit()

            if self.dry_run:
                self._log("SUCCESS", f"Dry-Run complete! Saved: {final_video.name}")
                success, outcome = True, "ok"
                return

            # 6. Upload (scheduled with publishAt when running the Auto-Schedule Loop)
            slot_getter = None
            if self.use_publish_at:
                slot_getter = lambda: get_next_publish_slot(self.history, self.settings)  # noqa: E731
                _, first_label = slot_getter()
                self._log("INFO", f"Scheduling on YouTube for: {first_label}")

            self.state_sig.emit("Uploading to YouTube", "#22c55e")
            resp, publish_iso, publish_label = upload_video_resilient(
                video_path=final_video,
                title=title,
                description=description,
                tags=tags,
                category_id=record["category_id"],
                privacy_status=self.settings["privacy_status"],
                log_cb=self._log,
                progress_cb=self.upload_progress_sig.emit,
                abort_event=self.abort_event,
                aggressive=self.settings.get("aggressive_mode", True),
                slot_getter=slot_getter,
            )
            self.quota_sig.emit(1, UPLOAD_UNITS)
            vid_id = resp["id"]
            record["video_id"] = vid_id
            record["youtube_url"] = f"https://youtu.be/{vid_id}"
            if publish_iso:
                record["publish_at"] = publish_iso
                record["status"] = f"Scheduled ({publish_label})"
            else:
                record["status"] = "Uploaded"
            save_history(self.history)  # persist immediately: the slot is now taken
            self.history_updated_sig.emit()

            # 7. Optional 16:9 thumbnail
            if "16:9" in self.settings["aspect_ratio"] and self.settings.get("auto_thumbnail_16_9"):
                try:
                    t_path = THUMB_DIR / f"{final_video.stem}.jpg"
                    generate_16_9_thumbnail(title, t_path)
                    build_fresh_yt_service().thumbnails().set(
                        videoId=vid_id, media_body=MediaFileUpload(str(t_path))
                    ).execute(num_retries=2)
                    self.quota_sig.emit(0, THUMB_UNITS)
                    self._log("SUCCESS", f"Uploaded 16:9 2D custom thumbnail (+{THUMB_UNITS} units).")
                except Exception as te:
                    self._log("WARNING", f"Thumbnail skipped: {te}")

            # 8. Optional engagement comment
            try:
                queue_or_post_comment(record, self.settings, self.history, self._log, self.quota_sig.emit,
                                      meta_comment=str(meta.get("comment", "")))
            except Exception as ce:
                self._log("WARNING", f"Auto-comment skipped: {ce}")

            save_history(self.history)
            self.history_updated_sig.emit()
            if publish_label:
                self._log("SUCCESS", f"Scheduled for {publish_label}: {record['youtube_url']}")
                self.notify_sig.emit(f"Scheduled ({publish_label})", title)
                send_telegram_async(self.settings, f"✅ Scheduled for {publish_label}\n{title}\n{record['youtube_url']}")
            else:
                self._log("SUCCESS", f"Uploaded: {record['youtube_url']}")
                self.notify_sig.emit("YouTube Upload Complete", title)
                send_telegram_async(self.settings, f"✅ Uploaded\n{title}\n{record['youtube_url']}")
            success, outcome = True, "ok"

        except AbortError:
            outcome = "aborted"
            self._log("WARNING", "Force Stop: pipeline aborted. Any partial file is kept for Retry.")
            self._mark_failed(record, "Cancelled")
        except (AuthRequiredError, UploadFatalError, AgyQuotaError) as e:
            outcome = "fatal"
            self._log("ERROR", f"Pipeline stopped: {e}")
            self._mark_failed(record)
            self.notify_sig.emit("Pipeline Error", str(e)[:120])
            send_telegram_async(self.settings, f"❌ Pipeline stopped: {str(e)[:300]}")
        except Exception as e:
            outcome = "error"
            self._log("ERROR", f"Pipeline Error: {e}")
            self._mark_failed(record)
            self.notify_sig.emit("Pipeline Error", str(e)[:120])
            send_telegram_async(self.settings, f"❌ Pipeline error: {str(e)[:300]}")
        finally:
            for p in (temp_video, temp_meta):
                try:
                    if p is not None and not success:
                        p.unlink(missing_ok=True)
                except Exception:
                    pass
            self.state_sig.emit("Idle", "#38bdf8")
            self.agy_progress_sig.emit(0, "Idle", "Elapsed: 00:00  |  ETA: --:--")
            self.finished_sig.emit(success, self.slot_key, outcome)


# ---------------- SINGLE-VIDEO AUTO-UPLOAD / RETRY WORKER ----------------
class SingleUploadWorker(AbortableThread):
    log_sig = Signal(str, str)
    progress_sig = Signal(int)
    quota_sig = Signal(int, int)
    history_updated_sig = Signal()
    done_sig = Signal(bool)

    def __init__(self, record: dict, history: list, settings: dict, auto_generate_meta: bool = False):
        super().__init__()
        self.record = record
        self.history = history
        self.settings = json.loads(json.dumps(settings))
        self.auto_generate_meta = auto_generate_meta

    def run(self):
        ok = False
        rec = self.record
        try:
            mp4_path = Path(rec["file_path"])
            if not mp4_path.exists():
                raise FileNotFoundError(f"MP4 file not found: {mp4_path}")
            load_credentials()  # fail fast, before spending Antigravity quota

            meta: dict = {}
            if self.auto_generate_meta or not rec.get("description"):
                json_cand = mp4_path.with_suffix(".json")
                meta = load_json(json_cand, {}) if json_cand.exists() else {}
                if not isinstance(meta, dict):
                    meta = {}
                if not meta.get("title"):
                    self.log_sig.emit("INFO", f"Asking Antigravity for Title, Description & Tags for '{mp4_path.name}'...")
                    proj_dir = Path(self.settings["faceless_project_dir"])
                    if not proj_dir.exists():
                        proj_dir = BASE_DIR
                    meta = generate_metadata_with_agy(mp4_path.stem.replace("_", " "), proj_dir,
                                                      self.abort_event, self._holder)
                self.check_abort()
                if meta.get("title"):
                    rec["title"] = clean_title(meta["title"], mp4_path.stem)
                    hashtags = " ".join(as_list(meta.get("hashtags"), ["#2DAnimation", "#Shorts"]))
                    rec["description"] = clean_description(f"{str(meta.get('description', '')).strip()}\n\n{hashtags}")
                    rec["tags"] = clean_tags(as_list(meta.get("tags"), ["2D animation", "shorts"]))
                    save_history(self.history)
                    self.history_updated_sig.emit()
                    self.log_sig.emit("SUCCESS", f"AI Metadata Ready -> {rec['title']}")
                else:
                    self.log_sig.emit("WARNING", "Antigravity returned no metadata; uploading with the file name as title.")

            slot_getter = None
            if rec.get("scheduled_mode"):  # a failed Auto-Schedule-Loop video is re-scheduled, not published instantly
                slot_getter = lambda: get_next_publish_slot(self.history, self.settings)  # noqa: E731
                self.log_sig.emit("INFO", f"Re-scheduling for: {slot_getter()[1]}")

            self.log_sig.emit("INFO", f"Uploading '{rec.get('title', mp4_path.stem)}' to YouTube...")
            resp, publish_iso, publish_label = upload_video_resilient(
                video_path=mp4_path,
                title=rec.get("title", mp4_path.stem),
                description=rec.get("description", ""),
                tags=rec.get("tags", []),
                category_id=rec.get("category_id", self.settings.get("category_id", "28")),
                privacy_status=self.settings["privacy_status"],
                log_cb=self.log_sig.emit,
                progress_cb=self.progress_sig.emit,
                abort_event=self.abort_event,
                aggressive=self.settings.get("aggressive_mode", True),
                slot_getter=slot_getter,
            )
            self.quota_sig.emit(1, UPLOAD_UNITS)
            vid_id = resp["id"]
            rec["video_id"] = vid_id
            rec["youtube_url"] = f"https://youtu.be/{vid_id}"
            if publish_iso:
                rec["publish_at"] = publish_iso
                rec["status"] = f"Scheduled ({publish_label})"
            else:
                rec["status"] = "Uploaded"
            save_history(self.history)
            self.history_updated_sig.emit()
            self.log_sig.emit("SUCCESS", f"Upload succeeded: {rec['youtube_url']}")

            try:
                queue_or_post_comment(rec, self.settings, self.history, self.log_sig.emit, self.quota_sig.emit,
                                      meta_comment=str(meta.get("comment", "")))
            except Exception as ce:
                self.log_sig.emit("WARNING", f"Auto-comment skipped: {ce}")

            send_telegram_async(self.settings, f"✅ {rec['status']}\n{rec.get('title', '')}\n{rec['youtube_url']}")
            ok = True
        except AbortError:
            rec["status"] = "Cancelled"
            self.log_sig.emit("WARNING", "Force Stop: upload cancelled.")
        except Exception as e:
            rec["status"] = "Failed"
            self.log_sig.emit("ERROR", f"Upload failed: {e}")
            send_telegram_async(self.settings, f"❌ Upload failed: {str(e)[:300]}")
        finally:
            try:
                save_history(self.history)
            except Exception:
                pass
            self.history_updated_sig.emit()
            self.done_sig.emit(ok)


# ---------------- PENDING-COMMENT WORKER ----------------
class CommentWorker(QThread):
    log_sig = Signal(str, str)
    quota_sig = Signal(int, int)
    history_updated_sig = Signal()
    done_sig = Signal()

    def __init__(self, record: dict, history: list):
        super().__init__()
        self.record = record
        self.history = history

    def run(self):
        try:
            self.log_sig.emit("INFO", f"Posting queued engagement comment on '{self.record.get('title', '')}'...")
            try_post_comment(self.record, self.history, self.log_sig.emit, self.quota_sig.emit)
        finally:
            self.history_updated_sig.emit()
            self.done_sig.emit()


# ---------------- RE-AUTH / TELEGRAM TEST WORKERS ----------------
class ReauthWorker(QThread):
    log_sig = Signal(str, str)
    done_sig = Signal(bool)

    def run(self):
        ok = False
        try:
            if not CLIENT_SECRETS_FILE.exists():
                raise FileNotFoundError("client_secrets.json not found next to app.py")
            self.log_sig.emit("INFO", "Opening browser for Google sign-in (5 minute limit)...")
            flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRETS_FILE), SCOPES)
            creds = flow.run_local_server(port=0, prompt="consent", timeout_seconds=300)
            with TOKEN_LOCK:
                TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
            self.log_sig.emit("SUCCESS", "OAuth token updated (upload, analytics and comment permissions).")
            ok = True
        except Exception as e:
            self.log_sig.emit("ERROR", f"OAuth error: {e}")
        finally:
            self.done_sig.emit(ok)


class TelegramTestWorker(QThread):
    result_sig = Signal(bool, str)

    def __init__(self, token: str, chat_id: str):
        super().__init__()
        self.token = token
        self.chat_id = chat_id

    def run(self):
        ok, err = send_telegram_sync(self.token, self.chat_id,
                                     "✅ Antigravity Studio: Telegram alerts are working.")
        self.result_sig.emit(ok, err)


# ---------------- ANALYTICS WORKER ----------------
class AnalyticsWorker(QThread):
    data_ready_sig = Signal(int, dict)
    error_sig = Signal(int, str)

    def __init__(self, req_id: int, days: int):
        super().__init__()
        self.req_id = req_id
        self.days = days

    @staticmethod
    def _ctr_pct(raw) -> float:
        # Analytics may return a fraction (0.045) or a percentage (4.5)
        v = float(raw or 0.0)
        return round(v * 100, 2) if v <= 1.0 else round(v, 2)

    @staticmethod
    def _est_reach(views: int) -> int:
        return int(round(views / EST_CTR_ASSUMPTION)) if views > 0 else 0

    def run(self):
        try:
            self.data_ready_sig.emit(self.req_id, self._collect())
        except AuthRequiredError as e:
            self.error_sig.emit(self.req_id, str(e))
        except HttpError as e:
            self.error_sig.emit(self.req_id, f"YouTube API error: {http_error_summary(e)}")
        except Exception as e:
            self.error_sig.emit(self.req_id, str(e) or e.__class__.__name__)

    def _query(self, ana, start: str, end: str, metrics: str, dimension: str = ""):
        kw = dict(ids="channel==MINE", startDate=start, endDate=end, metrics=metrics)
        if dimension:
            kw.update(dimensions=dimension, sort="-views", maxResults=50)
        return ana.reports().query(**kw).execute(num_retries=2)

    def _collect(self) -> dict:
        creds = load_credentials()
        yt = build_service("youtube", "v3", creds, timeout=30)
        ch = yt.channels().list(part="snippet,statistics,contentDetails", mine=True).execute(num_retries=2)
        items = ch.get("items") or []
        if not items:
            raise RuntimeError("No YouTube channel found for the signed-in account.")
        ch_item = items[0]
        ch_stats = ch_item.get("statistics", {})
        uploads_pl = ch_item.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")

        end_d = datetime.date.fromisoformat(get_pacific_date_str())
        start_d = end_d - datetime.timedelta(days=self.days)
        start, end = start_d.isoformat(), end_d.isoformat()

        result = {
            "channel_name": ch_item.get("snippet", {}).get("title", "My Channel"),
            "subscribers": int(ch_stats.get("subscriberCount", 0) or 0),
            "days": self.days,
            "mode": "data_api",          # live | estimated | data_api
            "views_label": f"Views (Last {self.days} Days)",
            "period_views": 0,
            "minutes_total": None,
            "reach_text": "--",
            "ctr_text": "--",
            "rows": [],
            "needs_enable": False,
            "note": "",
        }

        try:
            ana = build_service("youtubeAnalytics", "v2", creds, timeout=30)
        except Exception as e:
            ana = None
            result["note"] = f"Analytics client unavailable ({e}). "

        if ana is not None:
            try:
                self._fill_live(ana, yt, start, end, result)
                return self._finish(result)
            except HttpError as he:
                if api_disabled(he):
                    result["needs_enable"] = True
                else:
                    try:
                        self._fill_core(ana, yt, start, end, result)
                        return self._finish(result)
                    except HttpError as he2:
                        if api_disabled(he2):
                            result["needs_enable"] = True
                result["note"] += f"Analytics API refused the request ({http_error_summary(he)}). "

        self._fill_data_api(yt, ch_stats, uploads_pl, result)
        return self._finish(result)

    # --- mode 1: LIVE thumbnail impressions + CTR ---
    def _fill_live(self, ana, yt, start, end, result):
        metrics = "views,estimatedMinutesWatched,videoThumbnailImpressions,videoThumbnailImpressionsClickRate"
        tot = self._query(ana, start, end, metrics)
        v_rep = self._query(ana, start, end, metrics, dimension="video")
        views = mins = impr = 0
        ctr = 0.0
        if tot.get("rows"):
            r = tot["rows"][0]
            views, mins, impr, ctr = int(r[0] or 0), int(r[1] or 0), int(r[2] or 0), self._ctr_pct(r[3])
        rows_raw = v_rep.get("rows", [])
        titles = fetch_video_titles(yt, [r[0] for r in rows_raw])
        rows = [{
            "video_id": r[0], "title": titles.get(r[0], r[0]), "views": int(r[1] or 0),
            "minutes": int(r[2] or 0), "reach": f"{int(r[3] or 0):,}",
            "ctr": f"{self._ctr_pct(r[4])}%", "likes": None,
        } for r in rows_raw]
        result.update(mode="live", period_views=views, minutes_total=mins, rows=rows,
                      reach_text=f"{impr:,}", ctr_text=f"{ctr}%",
                      note="LIVE: YouTube Analytics API v2 (thumbnail impressions & CTR are real numbers).")

    # --- mode 2: core metrics + clearly-labelled estimate ---
    def _fill_core(self, ana, yt, start, end, result):
        metrics = "views,estimatedMinutesWatched,likes,comments"
        tot = self._query(ana, start, end, metrics)
        v_rep = self._query(ana, start, end, metrics, dimension="video")
        views = mins = 0
        if tot.get("rows"):
            r = tot["rows"][0]
            views, mins = int(r[0] or 0), int(r[1] or 0)
        rows_raw = v_rep.get("rows", [])
        titles = fetch_video_titles(yt, [r[0] for r in rows_raw])
        pct = f"~{EST_CTR_ASSUMPTION * 100:.1f}% (assumed)"
        rows = [{
            "video_id": r[0], "title": titles.get(r[0], r[0]), "views": int(r[1] or 0),
            "minutes": int(r[2] or 0), "reach": f"~{self._est_reach(int(r[1] or 0)):,} (Est.)",
            "ctr": pct, "likes": int(r[3] or 0),
        } for r in rows_raw]
        result.update(mode="estimated", period_views=views, minutes_total=mins, rows=rows,
                      reach_text=f"~{self._est_reach(views):,} (Est.)", ctr_text=pct,
                      note=("ESTIMATED: YouTube does not expose thumbnail impressions / CTR for this channel via the API. "
                            f"Views, watch time and likes are live; Reach & CTR assume a {EST_CTR_ASSUMPTION * 100:.0f}% CTR "
                            "(Studio shows the exact figures)."))

    # --- mode 3: Data API v3 only (Analytics API disabled / blocked) ---
    def _fill_data_api(self, yt, ch_stats, uploads_pl, result):
        rows = []
        if uploads_pl:
            pl = yt.playlistItems().list(part="contentDetails", playlistId=uploads_pl, maxResults=25).execute(num_retries=2)
            ids = [i["contentDetails"]["videoId"] for i in pl.get("items", [])]
            if ids:
                vs = yt.videos().list(part="snippet,statistics", id=",".join(ids)).execute(num_retries=2)
                for v in vs.get("items", []):
                    st = v.get("statistics", {})
                    vv = int(st.get("viewCount", 0) or 0)
                    rows.append({
                        "video_id": v["id"], "title": v.get("snippet", {}).get("title", v["id"]), "views": vv,
                        "minutes": None, "reach": f"~{self._est_reach(vv):,} (Est.)",
                        "ctr": f"~{EST_CTR_ASSUMPTION * 100:.1f}% (assumed)", "likes": int(st.get("likeCount", 0) or 0),
                    })
                rows.sort(key=lambda r: r["views"], reverse=True)
        total = int(ch_stats.get("viewCount", 0) or 0)
        result.update(
            mode="data_api", views_label="Views (Lifetime)", period_views=total, rows=rows,
            reach_text=f"~{self._est_reach(total):,} (Est.)",
            ctr_text=f"~{EST_CTR_ASSUMPTION * 100:.1f}% (assumed)",
            note=(result.get("note", "") + "DATA API v3 fallback: lifetime views/likes of your latest uploads. "
                  "Reach & CTR are ESTIMATED. "
                  + ("Click 'Enable YouTube Analytics API' above for official date-range numbers." if result["needs_enable"]
                     else "Date-range filtering needs the YouTube Analytics API.")),
        )

    def _finish(self, result: dict) -> dict:
        rows = [r for r in result["rows"] if r["views"] > 0] or result["rows"]
        if rows:
            top = max(rows, key=lambda r: r["views"])
            result["top"] = {"title": top["title"], "views": top["views"]}
            result["avg_views"] = int(round(sum(r["views"] for r in rows) / len(rows)))
            result["video_count"] = len(rows)
        else:
            result["top"] = None
            result["avg_views"] = 0
            result["video_count"] = 0
        return result


# ---------------- MAIN WINDOW ----------------
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Antigravity Studio  |  YouTube 2D Automation")
        self.resize(1220, 820)
        self.setMinimumSize(1020, 700)

        self.settings = load_json(SETTINGS_FILE, DEFAULT_SETTINGS)
        if not isinstance(self.settings, dict):
            self.settings = json.loads(json.dumps(DEFAULT_SETTINGS))
        for k, v in DEFAULT_SETTINGS.items():
            self.settings.setdefault(k, v)
        self.history: list[dict] = load_history()
        for rec in self.history:  # an "Uploading" row at startup means the app died mid-upload
            if rec.get("status") == "Uploading":
                rec["status"] = "Failed (interrupted)"
        save_history(self.history)
        self.quota = self._load_quota()

        # workers + explicit busy flags (isRunning() stays True for a moment after the finished signal)
        self.worker: Optional[PipelineWorker] = None
        self.upload_worker: Optional[SingleUploadWorker] = None
        self.comment_worker: Optional[CommentWorker] = None
        self.analytics_worker: Optional[AnalyticsWorker] = None
        self.reauth_worker: Optional[ReauthWorker] = None
        self.tg_worker: Optional[TelegramTestWorker] = None
        self._workers: list[QThread] = []      # keeps every QThread alive until it really finished
        self._pipeline_busy = False
        self._upload_busy = False
        self._comment_busy = False
        self._ana_busy = False
        self._ana_req_id = 0
        self._current_is_loop = False
        self._current_sched_key = ""

        self.scheduler_active = False
        self.continuous_active = False
        self.batch_done = 0
        self.batch_failures = 0
        self._slot_fail: dict[str, int] = {}
        self._sched_block_until = 0.0
        self._tick_count = 0
        self._warned_comment_scope = False
        self.sidebar_collapsed = False

        self._setup_tray()
        self._build_ui()
        self._refresh_preflight()
        self._refresh_quota_ui()
        self._refresh_history_table()
        self._update_schedule_status_label()
        self._sync_buttons()
        self._ensure_music_hint()

        self.sched_timer = QTimer(self)
        self.sched_timer.timeout.connect(self._on_tick)
        self.sched_timer.start(5000)

        self.loop_timer = QTimer(self)
        self.loop_timer.setSingleShot(True)
        self.loop_timer.timeout.connect(self._loop_next)

        self.ana_watchdog = QTimer(self)
        self.ana_watchdog.setSingleShot(True)
        self.ana_watchdog.timeout.connect(self._on_ana_timeout)

    # ---------- quota ----------
    def _load_quota(self) -> dict:
        today_pt = get_pacific_date_str()
        q = load_json(QUOTA_FILE, {"date_pt": today_pt, "uploads": 0, "units": 0})
        if not isinstance(q, dict) or q.get("date_pt") != today_pt:
            q = {"date_pt": today_pt, "uploads": 0, "units": 0}
            save_json(QUOTA_FILE, q)
        q.setdefault("uploads", 0)
        q.setdefault("units", 0)
        return q

    @Slot(int, int)
    def _update_quota(self, up_delta: int, unit_delta: int):
        self.quota = self._load_quota()
        self.quota["uploads"] += up_delta
        self.quota["units"] += unit_delta
        save_json(QUOTA_FILE, self.quota)
        self._refresh_quota_ui()

    def _unit_limit(self) -> int:
        try:
            return max(1000, int(self.settings.get("quota_unit_limit", MAX_DAILY_UNITS)))
        except Exception:
            return MAX_DAILY_UNITS

    def _quota_check(self) -> tuple[bool, str]:
        self.quota = self._load_quota()
        limit = self._unit_limit()
        need = UPLOAD_UNITS + 60
        if self.quota["units"] + need > limit:
            return False, (f"Daily YouTube API quota nearly used ({self.quota['units']:,}/{limit:,} units; "
                           f"one upload costs {UPLOAD_UNITS:,}). It resets at midnight Pacific Time.")
        return True, ""

    # ---------- tray ----------
    def _setup_tray(self):
        pix = QPixmap(64, 64)
        pix.fill(QColor("#0b0f14"))
        p = QPainter(pix)
        p.setBrush(QColor("#2563eb"))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(6, 6, 52, 52, 12, 12)
        p.end()
        self.tray = QSystemTrayIcon(QIcon(pix), self)
        menu = QMenu()
        menu.addAction(QAction("Open Studio", self, triggered=self.showNormal))
        menu.addAction(QAction("Run 1 Video Now", self, triggered=lambda: self._manual_run(False)))
        menu.addAction(QAction("Force Stop", self, triggered=self._force_stop))
        menu.addAction(QAction("Quit", self, triggered=self.close))
        self.tray.setContextMenu(menu)
        self.tray.show()

    @Slot(str, str)
    def notify(self, title: str, msg: str):
        self.tray.showMessage(title, msg, QSystemTrayIcon.Information, 4000)

    # ---------- UI ----------
    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        lay = QHBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.sidebar = QFrame()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(220)
        sb = QVBoxLayout(self.sidebar)
        sb.setContentsMargins(12, 16, 12, 16)
        sb.setSpacing(6)

        top_sb = QHBoxLayout()
        self.brand_lbl = QLabel("ANTIGRAVITY")
        self.brand_lbl.setStyleSheet("font-size: 15px; font-weight: 700; letter-spacing: 1.5px;")
        top_sb.addWidget(self.brand_lbl)
        self.collapse_btn = QPushButton("«")
        self.collapse_btn.setFixedSize(30, 30)
        self.collapse_btn.clicked.connect(self._toggle_sidebar)
        top_sb.addWidget(self.collapse_btn)
        sb.addLayout(top_sb)
        sb.addSpacing(10)

        self.nav_btns = []
        for idx, name in enumerate(["Dashboard", "Analytics && CTR", "Automation", "Prompt Studio", "History && Queue"]):
            b = QPushButton(name)
            b.setObjectName("NavBtn")
            b.clicked.connect(lambda _, i=idx: self._switch_page(i))
            sb.addWidget(b)
            self.nav_btns.append(b)

        sb.addStretch()
        self.tray_btn = QPushButton("Minimize to Tray")
        self.tray_btn.clicked.connect(self.hide)
        sb.addWidget(self.tray_btn)
        lay.addWidget(self.sidebar)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(18, 14, 18, 14)
        rl.setSpacing(10)

        self.banner = QFrame()
        self.banner.setObjectName("Banner")
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(14, 8, 14, 8)
        self.banner_lbl = QLabel("Checking environment...")
        self.banner_lbl.setStyleSheet("font-weight: 600;")
        bl.addWidget(self.banner_lbl)
        bl.addStretch()
        self.reauth_btn = QPushButton("Re-authenticate YouTube")
        self.reauth_btn.clicked.connect(self._reauth_youtube)
        bl.addWidget(self.reauth_btn)
        rl.addWidget(self.banner)

        self.pages = QStackedWidget()
        self.pages.addWidget(self._build_dashboard_page())
        self.pages.addWidget(self._build_analytics_page())
        self.pages.addWidget(self._build_automation_page())
        self.pages.addWidget(self._build_prompt_page())
        self.pages.addWidget(self._build_history_page())
        rl.addWidget(self.pages)
        lay.addWidget(right, 1)
        self._switch_page(0)

    def _toggle_sidebar(self):
        self.sidebar_collapsed = not self.sidebar_collapsed
        self.sidebar.setFixedWidth(68 if self.sidebar_collapsed else 220)
        self.brand_lbl.setVisible(not self.sidebar_collapsed)
        self.tray_btn.setVisible(not self.sidebar_collapsed)
        self.collapse_btn.setText("»" if self.sidebar_collapsed else "«")
        labels = ["Dash", "Stats", "Auto", "Prompt", "Queue"] if self.sidebar_collapsed else [
            "Dashboard", "Analytics && CTR", "Automation", "Prompt Studio", "History && Queue"
        ]
        for b, t in zip(self.nav_btns, labels):
            b.setText(t)

    def _switch_page(self, idx: int):
        self.pages.setCurrentIndex(idx)
        for i, b in enumerate(self.nav_btns):
            b.setProperty("active", i == idx)
            b.style().unpolish(b)
            b.style().polish(b)

    @staticmethod
    def _repolish(w: QWidget):
        w.style().unpolish(w)
        w.style().polish(w)

    def _build_dashboard_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(10)

        ctrl = QFrame()
        ctrl.setObjectName("GlassCard")
        cl = QVBoxLayout(ctrl)
        cl.addWidget(QLabel("Pipeline Control", styleSheet="font-size: 15px; font-weight: 700;"))
        self.state_lbl = QLabel("Status: Idle")
        self.state_lbl.setStyleSheet("color: #38bdf8; font-weight: 600;")
        cl.addWidget(self.state_lbl)

        self.next_run_lbl = QLabel("Batch: idle | Next Slot: --")
        self.next_run_lbl.setStyleSheet("color: #e6edf3; font-weight: 600; font-size: 12px;")
        self.next_run_lbl.setWordWrap(True)
        cl.addWidget(self.next_run_lbl)
        self.queue_lbl = QLabel("")
        self.queue_lbl.setStyleSheet("color: #9fb0c0; font-size: 11px;")
        self.queue_lbl.setWordWrap(True)
        cl.addWidget(self.queue_lbl)

        r1 = QHBoxLayout()
        self.btn_run = QPushButton("Run 1 Video Now")
        self.btn_run.setObjectName("PrimaryBtn")
        self.btn_run.clicked.connect(lambda: self._manual_run(False))
        self.btn_dry = QPushButton("Dry-Run (No Upload)")
        self.btn_dry.clicked.connect(lambda: self._manual_run(True))
        r1.addWidget(self.btn_run)
        r1.addWidget(self.btn_dry)
        cl.addLayout(r1)

        self.btn_sched = QPushButton("Start Multi-Day Schedule")
        self.btn_sched.setObjectName("SuccessBtn")
        self.btn_sched.clicked.connect(self._toggle_scheduler)
        cl.addWidget(self.btn_sched)

        r3 = QHBoxLayout()
        self.btn_loop = QPushButton("Start YouTube Auto-Schedule Loop")
        self.btn_loop.setObjectName("AmberBtn")
        self.btn_loop.clicked.connect(self._toggle_continuous_loop)
        r3.addWidget(self.btn_loop, 1)
        self.batch_spin = QSpinBox()
        self.batch_spin.setRange(0, 200)
        self.batch_spin.setPrefix("Max Videos per Batch: ")
        self.batch_spin.setSpecialValueText("Max Videos per Batch: 0 = Unlimited")
        self.batch_spin.setValue(int(self.settings.get("batch_cap", 3)))
        self.batch_spin.setMinimumWidth(250)
        self.batch_spin.setToolTip("Stop the Auto-Schedule Loop after this many scheduled videos (0 = unlimited).")
        self.batch_spin.valueChanged.connect(self._on_batch_cap_changed)
        r3.addWidget(self.batch_spin)
        cl.addLayout(r3)

        self.btn_force = QPushButton("Force Stop")
        self.btn_force.setObjectName("DangerBtn")
        self.btn_force.setToolTip("Immediately kills the running Antigravity process and stops loops/schedules.")
        self.btn_force.clicked.connect(self._force_stop)
        cl.addWidget(self.btn_force)
        top.addWidget(ctrl, 1)

        qcard = QFrame()
        qcard.setObjectName("GlassCard")
        ql = QVBoxLayout(qcard)
        ql.addWidget(QLabel("YouTube API Quota (Resets Midnight PT)", styleSheet="font-size: 15px; font-weight: 700;"))
        self.up_quota_lbl = QLabel("Daily Uploads: 0 / 100")
        ql.addWidget(self.up_quota_lbl)
        self.up_quota_bar = QProgressBar()
        self.up_quota_bar.setRange(0, MAX_DAILY_UPLOADS)
        ql.addWidget(self.up_quota_bar)

        self.unit_quota_lbl = QLabel("General API Units: 0 / 10,000")
        ql.addWidget(self.unit_quota_lbl)
        self.unit_quota_bar = QProgressBar()
        self.unit_quota_bar.setRange(0, self._unit_limit())
        ql.addWidget(self.unit_quota_bar)
        ql.addStretch()
        top.addWidget(qcard, 1)
        lay.addLayout(top)

        pcard = QFrame()
        pcard.setObjectName("GlassCard")
        pl = QVBoxLayout(pcard)
        ah = QHBoxLayout()
        self.agy_stage_lbl = QLabel("Antigravity 2D Render: Idle")
        self.agy_stage_lbl.setStyleSheet("font-weight: 600;")
        self.agy_eta_lbl = QLabel("Elapsed: 00:00  |  ETA: --:--")
        self.agy_eta_lbl.setStyleSheet("color: #f59e0b; font-weight: 600;")
        ah.addWidget(self.agy_stage_lbl)
        ah.addStretch()
        ah.addWidget(self.agy_eta_lbl)
        pl.addLayout(ah)

        self.agy_bar = QProgressBar()
        self.agy_bar.setRange(0, 100)
        pl.addWidget(self.agy_bar)

        pl.addWidget(QLabel("YouTube Upload Progress:", styleSheet="font-weight: 600;"))
        self.upload_bar = QProgressBar()
        self.upload_bar.setObjectName("UploadBar")
        self.upload_bar.setRange(0, 100)
        pl.addWidget(self.upload_bar)
        lay.addWidget(pcard)

        lcard = QFrame()
        lcard.setObjectName("GlassCard")
        ll = QVBoxLayout(lcard)
        lh = QHBoxLayout()
        lh.addWidget(QLabel("Live Engine Console", styleSheet="font-weight: 700;"))
        lh.addStretch()
        clr = QPushButton("Clear")
        clr.setFixedWidth(70)
        clr.clicked.connect(lambda: self.console.clear())
        lh.addWidget(clr)
        ll.addLayout(lh)

        self.console = QPlainTextEdit()
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(5000)
        self.console.setStyleSheet('font-family: "Consolas", monospace; font-size: 12px;')
        ll.addWidget(self.console)
        lay.addWidget(lcard, 1)
        return page

    def _build_analytics_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setSpacing(10)

        hdr = QHBoxLayout()
        self.ana_title_lbl = QLabel("Channel Reach, Views & CTR")
        self.ana_title_lbl.setStyleSheet("font-size: 16px; font-weight: 700;")
        hdr.addWidget(self.ana_title_lbl)
        hdr.addStretch()

        self.ana_range_combo = QComboBox()
        self.ana_range_combo.addItems(["Last 7 Days", "Last 28 Days", "Last 90 Days"])
        days_map = {7: 0, 28: 1, 90: 2}
        self.ana_range_combo.setCurrentIndex(days_map.get(int(self.settings.get("analytics_days", 28)), 1))
        self.ana_range_combo.currentIndexChanged.connect(self._on_ana_range_changed)
        hdr.addWidget(self.ana_range_combo)

        self.btn_enable_ana = QPushButton("Enable YouTube Analytics API")
        self.btn_enable_ana.setObjectName("AmberBtn")
        self.btn_enable_ana.clicked.connect(lambda: webbrowser.open(ANALYTICS_ENABLE_URL))
        self.btn_enable_ana.setVisible(False)
        hdr.addWidget(self.btn_enable_ana)

        self.btn_ana_refresh = QPushButton("Refresh Analytics")
        self.btn_ana_refresh.setObjectName("PrimaryBtn")
        self.btn_ana_refresh.clicked.connect(self._refresh_analytics)
        hdr.addWidget(self.btn_ana_refresh)
        lay.addLayout(hdr)

        src_row = QHBoxLayout()
        src_row.addWidget(QLabel("Reach / CTR data source:", styleSheet="color: #9fb0c0; font-size: 12px;"))
        self.ana_src_lbl = QLabel("NOT LOADED")
        self.ana_src_lbl.setObjectName("Badge")
        self.ana_src_lbl.setStyleSheet("background-color: rgba(110,118,129,0.25); color: #9fb0c0;")
        src_row.addWidget(self.ana_src_lbl)
        src_row.addStretch()
        lay.addLayout(src_row)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.stat_views = self._card("Views", "--")
        self.stat_reach = self._card("Reach / Impressions", "--")
        self.stat_ctr = self._card("Click-Through Rate (CTR)", "--")
        self.stat_subs = self._card("Subscribers", "--")
        for c in (self.stat_views, self.stat_reach, self.stat_ctr, self.stat_subs):
            row.addWidget(c)
        lay.addLayout(row)

        row2 = QHBoxLayout()
        row2.setSpacing(10)
        self.stat_top = self._card("Top-Performing Video", "--", small=True)
        self.stat_avg = self._card("Average Views per Video", "--")
        self.stat_watch = self._card("Watch Time (minutes)", "--")
        row2.addWidget(self.stat_top, 2)
        row2.addWidget(self.stat_avg, 1)
        row2.addWidget(self.stat_watch, 1)
        lay.addLayout(row2)

        self.ana_note_lbl = QLabel("Pick a date range and click 'Refresh Analytics'.")
        self.ana_note_lbl.setWordWrap(True)
        self.ana_note_lbl.setStyleSheet("color: #9fb0c0; font-size: 12px;")
        lay.addWidget(self.ana_note_lbl)

        self.ana_table = QTableWidget(0, 6)
        self.ana_table.setHorizontalHeaderLabels(["Video", "Views", "Reach / Impressions", "CTR", "Watch Min", "Likes"])
        self.ana_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for c, w in ((1, 80), (2, 150), (3, 130), (4, 90), (5, 70)):
            self.ana_table.setColumnWidth(c, w)
        self.ana_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.ana_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        lay.addWidget(self.ana_table, 1)
        return page

    def _card(self, label: str, val: str, small: bool = False) -> QFrame:
        f = QFrame()
        f.setObjectName("GlassCard")
        fl = QVBoxLayout(f)
        t = QLabel(label)
        t.setStyleSheet("color: #9fb0c0; font-size: 12px;")
        v = QLabel(val)
        v.setWordWrap(True)
        v.setStyleSheet(f"font-size: {'14px' if small else '20px'}; font-weight: 700;")
        fl.addWidget(t)
        fl.addWidget(v)
        f.val_label = v          # type: ignore[attr-defined]
        f.title_label = t        # type: ignore[attr-defined]
        return f

    def _build_automation_page(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        wrap = QWidget()
        lay = QVBoxLayout(wrap)
        lay.setSpacing(12)

        wcard = QFrame()
        wcard.setObjectName("GlassCard")
        wl = QGridLayout(wcard)
        wl.addWidget(QLabel("Antigravity Faceless-Shorts Workspace", styleSheet="font-size: 15px; font-weight: 700;"), 0, 0, 1, 3)
        wl.addWidget(QLabel("Project Folder:"), 1, 0)
        self.proj_dir_in = QLineEdit(self.settings["faceless_project_dir"])
        wl.addWidget(self.proj_dir_in, 1, 1)
        b_br = QPushButton("Browse")
        b_br.clicked.connect(self._browse_proj)
        wl.addWidget(b_br, 1, 2)
        wl.addWidget(QLabel("Conversation Name:"), 2, 0)
        self.conv_in = QLineEdit(self.settings["conversation_name"])
        wl.addWidget(self.conv_in, 2, 1, 1, 2)
        lay.addWidget(wcard)

        ccard = QFrame()
        ccard.setObjectName("GlassCard")
        cl = QGridLayout(ccard)
        cl.addWidget(QLabel("2D Content & Category Presets", styleSheet="font-size: 15px; font-weight: 700;"), 0, 0, 1, 2)
        cl.addWidget(QLabel("Category Preset:"), 1, 0)
        self.cat_combo = QComboBox()
        self.cat_combo.addItems(list(CATEGORY_PRESETS.keys()))
        self.cat_combo.setCurrentText(self.settings["category_preset"])
        self.cat_combo.currentTextChanged.connect(lambda t: self.catid_in.setText(CATEGORY_PRESETS.get(t, ("28", ""))[0]))
        cl.addWidget(self.cat_combo, 1, 1)

        cl.addWidget(QLabel("Custom Niche:"), 2, 0)
        self.custom_niche_in = QLineEdit(self.settings["custom_niche"])
        cl.addWidget(self.custom_niche_in, 2, 1)

        cl.addWidget(QLabel("Aspect Ratio & Privacy:"), 3, 0)
        ap_row = QHBoxLayout()
        self.aspect_combo = QComboBox()
        self.aspect_combo.addItems(["9:16 Shorts", "16:9 Landscape"])
        self.aspect_combo.setCurrentText(self.settings["aspect_ratio"])
        self.priv_combo = QComboBox()
        self.priv_combo.addItems(["public", "unlisted", "private"])
        self.priv_combo.setCurrentText(self.settings["privacy_status"])
        ap_row.addWidget(self.aspect_combo)
        ap_row.addWidget(self.priv_combo)
        cl.addLayout(ap_row, 3, 1)

        cl.addWidget(QLabel("Region Code & Category ID:"), 4, 0)
        rc_row = QHBoxLayout()
        self.region_in = QLineEdit(self.settings["region_code"])
        self.catid_in = QLineEdit(self.settings["category_id"])
        rc_row.addWidget(self.region_in)
        rc_row.addWidget(self.catid_in)
        cl.addLayout(rc_row, 4, 1)
        lay.addWidget(ccard)

        scard = QFrame()
        scard.setObjectName("GlassCard")
        sl = QGridLayout(scard)
        sl.addWidget(QLabel("YouTube Auto-Schedule (publishAt) & Multi-Day Slots", styleSheet="font-size: 15px; font-weight: 700;"), 0, 0, 1, 2)

        sl.addWidget(QLabel("Start Date (DD-MM-YYYY):"), 1, 0)
        self.start_date_in = QLineEdit(self.settings["schedule_start_date"])
        sl.addWidget(self.start_date_in, 1, 1)

        sl.addWidget(QLabel("Daily Time Slots (24h HH:MM IST, e.g. 09:00, 10:00, 11:00):"), 2, 0)
        self.times_in = QLineEdit(", ".join(self.settings["upload_times"]))
        sl.addWidget(self.times_in, 2, 1)

        self.chk_aggr = QCheckBox("Aggressive Mode (No confirmations, auto-retry SSL/network errors)")
        self.chk_aggr.setChecked(self.settings["aggressive_mode"])
        sl.addWidget(self.chk_aggr, 3, 0, 1, 2)

        self.chk_thumb = QCheckBox("Auto-upload 16:9 2D Thumbnail on 16:9 Landscape videos (+50 API units)")
        self.chk_thumb.setChecked(self.settings["auto_thumbnail_16_9"])
        sl.addWidget(self.chk_thumb, 4, 0, 1, 2)

        c_row = QHBoxLayout()
        self.chk_clean = QCheckBox("Auto-Cleanup local MP4s older than (days):")
        self.chk_clean.setChecked(self.settings["auto_cleanup"])
        self.clean_spin = QSpinBox()
        self.clean_spin.setRange(1, 90)
        self.clean_spin.setValue(int(self.settings["cleanup_days"]))
        c_row.addWidget(self.chk_clean)
        c_row.addWidget(self.clean_spin)
        c_row.addStretch()
        sl.addLayout(c_row, 5, 0, 1, 2)

        q_row = QHBoxLayout()
        q_row.addWidget(QLabel("Daily YouTube API quota units (default project = 10,000; one upload = 1,600):"))
        self.quota_spin = QSpinBox()
        self.quota_spin.setRange(1000, 10_000_000)
        self.quota_spin.setSingleStep(1000)
        self.quota_spin.setValue(self._unit_limit())
        q_row.addWidget(self.quota_spin)
        q_row.addStretch()
        sl.addLayout(q_row, 6, 0, 1, 2)
        lay.addWidget(scard)

        mcard = QFrame()
        mcard.setObjectName("GlassCard")
        ml = QGridLayout(mcard)
        ml.addWidget(QLabel("Media & Engagement", styleSheet="font-size: 15px; font-weight: 700;"), 0, 0, 1, 3)

        self.chk_bgm = QCheckBox("Mix a random track from music/ under the video audio (needs .mp3 / .wav files)")
        self.chk_bgm.setChecked(bool(self.settings["bgm_enabled"]))
        ml.addWidget(self.chk_bgm, 1, 0, 1, 3)
        ml.addWidget(QLabel("Music volume (%):"), 2, 0)
        self.bgm_spin = QSpinBox()
        self.bgm_spin.setRange(1, 100)
        self.bgm_spin.setValue(int(self.settings["bgm_volume"]))
        ml.addWidget(self.bgm_spin, 2, 1)
        b_music = QPushButton("Open music Folder")
        b_music.clicked.connect(lambda: open_path(MUSIC_DIR))
        ml.addWidget(b_music, 2, 2)

        self.chk_comment = QCheckBox("Auto-post engagement comment after upload")
        self.chk_comment.setChecked(bool(self.settings["auto_comment"]))
        ml.addWidget(self.chk_comment, 3, 0, 1, 3)
        ml.addWidget(QLabel("Needs the comment permission: click 'Re-authenticate YouTube' once. "
                            "Scheduled videos are commented automatically after they go public (app must be running).",
                            styleSheet="color: #9fb0c0; font-size: 11px;", wordWrap=True), 4, 0, 1, 3)
        self.chk_fallback = QCheckBox("Allow basic fallback video when Antigravity fails (text slideshow; OFF = upload nothing)")
        self.chk_fallback.setChecked(bool(self.settings["allow_fallback_render"]))
        ml.addWidget(self.chk_fallback, 5, 0, 1, 3)
        lay.addWidget(mcard)

        tcard = QFrame()
        tcard.setObjectName("GlassCard")
        tl = QGridLayout(tcard)
        tl.addWidget(QLabel("Telegram Notifications (optional)", styleSheet="font-size: 15px; font-weight: 700;"), 0, 0, 1, 3)
        tl.addWidget(QLabel("Bot Token:"), 1, 0)
        self.tg_token_in = QLineEdit(self.settings["telegram_token"])
        self.tg_token_in.setEchoMode(QLineEdit.Password)
        self.tg_token_in.setPlaceholderText("123456:ABC-DEF... (from @BotFather)")
        tl.addWidget(self.tg_token_in, 1, 1, 1, 2)
        tl.addWidget(QLabel("Chat ID:"), 2, 0)
        self.tg_chat_in = QLineEdit(self.settings["telegram_chat_id"])
        self.tg_chat_in.setPlaceholderText("e.g. 123456789 (message your bot first, then use @userinfobot)")
        tl.addWidget(self.tg_chat_in, 2, 1)
        self.btn_tg_test = QPushButton("Test Alert")
        self.btn_tg_test.clicked.connect(self._test_telegram)
        tl.addWidget(self.btn_tg_test, 2, 2)
        self.tg_status_lbl = QLabel("Alerts: video scheduled/uploaded, batch complete, errors.")
        self.tg_status_lbl.setStyleSheet("color: #9fb0c0; font-size: 11px;")
        self.tg_status_lbl.setWordWrap(True)
        tl.addWidget(self.tg_status_lbl, 3, 0, 1, 3)
        lay.addWidget(tcard)

        save_b = QPushButton("Save Settings & Apply Schedule Date")
        save_b.setObjectName("PrimaryBtn")
        save_b.setFixedHeight(40)
        save_b.clicked.connect(self._save_settings)
        lay.addWidget(save_b)
        lay.addStretch()
        scroll.setWidget(wrap)
        return scroll

    def _build_prompt_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setSpacing(10)
        lay.addWidget(QLabel("Antigravity Prompt Studio (2D Compulsory + Self-Generated Title/Description/Tags)", styleSheet="font-size: 15px; font-weight: 700;"))
        self.prompt_edit = QPlainTextEdit(self.settings["prompt_template"])
        lay.addWidget(self.prompt_edit, 1)

        btns = QHBoxLayout()
        b_save = QPushButton("Save Prompt Template")
        b_save.setObjectName("PrimaryBtn")
        b_save.clicked.connect(self._save_settings)
        b_reset = QPushButton("Reset to Default")
        b_reset.clicked.connect(lambda: self.prompt_edit.setPlainText(DEFAULT_PROMPT_TEMPLATE))
        btns.addWidget(b_save)
        btns.addWidget(b_reset)
        btns.addStretch()
        lay.addLayout(btns)
        return page

    def _build_history_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setSpacing(10)

        up_card = QFrame()
        up_card.setObjectName("GlassCard")
        ul = QHBoxLayout(up_card)
        ul.setContentsMargins(14, 12, 14, 12)

        self.man_file_in = QLineEdit()
        self.man_file_in.setPlaceholderText("Select any .mp4 file — AI will auto-generate Title, Description & Tags and upload...")
        ul.addWidget(self.man_file_in, 1)

        b_pick = QPushButton("Select MP4")
        b_pick.clicked.connect(self._pick_manual_mp4)
        ul.addWidget(b_pick)

        self.btn_ai_upload = QPushButton("AI Auto-Upload to YouTube")
        self.btn_ai_upload.setObjectName("SuccessBtn")
        self.btn_ai_upload.clicked.connect(self._upload_selected_ai)
        ul.addWidget(self.btn_ai_upload)

        b_open = QPushButton("Open Videos Folder")
        b_open.clicked.connect(lambda: open_path(OUTPUT_DIR))
        ul.addWidget(b_open)
        lay.addWidget(up_card)

        self.hist_table = QTableWidget(0, 6)
        self.hist_table.setHorizontalHeaderLabels(["Date", "Title", "Status", "YouTube", "Retry", "Local File"])
        self.hist_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.hist_table.setColumnWidth(0, 125)
        self.hist_table.setColumnWidth(2, 235)
        self.hist_table.setColumnWidth(3, 80)
        self.hist_table.setColumnWidth(4, 110)
        self.hist_table.setColumnWidth(5, 90)
        self.hist_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        lay.addWidget(self.hist_table, 1)
        return page

    # ---------- LOGGING, PREFLIGHT, BUSY STATE ----------
    @Slot(str, str)
    def log(self, level: str, msg: str):
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        self.console.appendPlainText(f"[{ts}] [{level}] {msg}")

    def _ensure_music_hint(self):
        try:
            if not any(p.suffix.lower() in (".mp3", ".wav") for p in MUSIC_DIR.iterdir()):
                self.log("INFO", f"Tip: drop .mp3/.wav files into {MUSIC_DIR} to get automatic background music.")
        except Exception:
            pass

    def _refresh_preflight(self):
        issues = []
        if not CLIENT_SECRETS_FILE.exists():
            issues.append("client_secrets.json missing")
        if shutil.which("agy") is None:
            issues.append("agy CLI not in PATH")
        if issues:
            self.banner_lbl.setText("Action Needed: " + "  |  ".join(issues))
            self.banner_lbl.setStyleSheet("color: #f87171; font-weight: 600;")
        elif not TOKEN_FILE.exists():
            self.banner_lbl.setText("Click 'Re-authenticate YouTube' once to save token.json.")
            self.banner_lbl.setStyleSheet("color: #facc15; font-weight: 600;")
        elif self.settings.get("auto_comment") and not token_has_scope(FORCE_SSL_SCOPE):
            self.banner_lbl.setText("Auto-comment is ON but token.json lacks comment permission: click 'Re-authenticate YouTube' once.")
            self.banner_lbl.setStyleSheet("color: #facc15; font-weight: 600;")
        else:
            self.banner_lbl.setText("System Ready  |  Faceless-Shorts 2D Engine Connected")
            self.banner_lbl.setStyleSheet("color: #4ade80; font-weight: 600;")

    def _refresh_quota_ui(self):
        self.quota = self._load_quota()
        limit = self._unit_limit()
        self.up_quota_lbl.setText(f"Daily Uploads: {self.quota['uploads']} / {MAX_DAILY_UPLOADS}")
        self.up_quota_bar.setValue(min(MAX_DAILY_UPLOADS, self.quota["uploads"]))
        self.unit_quota_lbl.setText(f"General API Units: {self.quota['units']:,} / {limit:,}")
        self.unit_quota_bar.setRange(0, limit)
        self.unit_quota_bar.setValue(min(limit, self.quota["units"]))

    def _job_running(self) -> bool:
        return self._pipeline_busy or self._upload_busy

    def _sync_buttons(self):
        busy = self._job_running()
        self.btn_run.setEnabled(not busy)
        self.btn_dry.setEnabled(not busy)
        self.btn_ai_upload.setEnabled(not busy)
        self.btn_force.setEnabled(busy or self.continuous_active or self.scheduler_active)

    def _track_worker(self, w: QThread):
        self._workers.append(w)
        w.finished.connect(self._reap_workers)

    @Slot()
    def _reap_workers(self):
        self._workers = [w for w in self._workers if w.isRunning()]

    def _set_loop_ui(self, active: bool):
        self.btn_loop.setText("Stop Auto-Schedule Loop" if active else "Start YouTube Auto-Schedule Loop")
        self.btn_loop.setObjectName("DangerBtn" if active else "AmberBtn")
        self._repolish(self.btn_loop)

    def _set_sched_ui(self, active: bool):
        self.btn_sched.setText("Stop Multi-Day Schedule" if active else "Start Multi-Day Schedule")
        self.btn_sched.setObjectName("DangerBtn" if active else "SuccessBtn")
        self._repolish(self.btn_sched)

    # ---------- HISTORY TABLE ----------
    @staticmethod
    def _is_retryable(rec: dict) -> bool:
        return str(rec.get("status", "")).startswith(("Failed", "Cancelled", "Uploading", "Dry-Run"))

    def _refresh_history_table(self):
        snapshot = list(self.history)
        self.hist_table.setRowCount(0)
        for rec in reversed(snapshot):
            r = self.hist_table.rowCount()
            self.hist_table.insertRow(r)
            self.hist_table.setRowHeight(r, 38)
            self.hist_table.setItem(r, 0, QTableWidgetItem(str(rec.get("date", ""))))
            self.hist_table.setItem(r, 1, QTableWidgetItem(str(rec.get("title", ""))))
            status = str(rec.get("status", ""))
            if rec.get("pending_comment"):
                status += "  + comment queued"
            self.hist_table.setItem(r, 2, QTableWidgetItem(status))

            if rec.get("youtube_url"):
                b_yt = QPushButton("Open")
                b_yt.clicked.connect(lambda _, u=rec["youtube_url"]: webbrowser.open(u))
                self.hist_table.setCellWidget(r, 3, b_yt)

            if self._is_retryable(rec):
                b_retry = QPushButton("Retry Upload")
                b_retry.setObjectName("PrimaryBtn")
                b_retry.clicked.connect(lambda _, item=rec: self._retry_record(item))
                self.hist_table.setCellWidget(r, 4, b_retry)

            fp = rec.get("file_path")
            if fp and os.path.exists(fp):
                b_play = QPushButton("Play MP4")
                b_play.clicked.connect(lambda _, p=fp: open_path(p))
                self.hist_table.setCellWidget(r, 5, b_play)

    @Slot()
    def _on_history_updated(self):
        self._refresh_history_table()
        self._update_schedule_status_label()

    # ---------- 1-CLICK AI UPLOAD & RETRY ----------
    def _pick_manual_mp4(self):
        p, _ = QFileDialog.getOpenFileName(self, "Select MP4 Video", str(OUTPUT_DIR), "MP4 Videos (*.mp4)")
        if p:
            self.man_file_in.setText(p)

    def _upload_selected_ai(self):
        if self._job_running():
            self.log("WARNING", "Another job is running. Wait for it or press Force Stop.")
            return
        fp = self.man_file_in.text().strip()
        if not fp or not os.path.isfile(fp):
            self.log("ERROR", "Select a valid .mp4 file first.")
            return
        ok, msg = self._quota_check()
        if not ok:
            self.log("ERROR", msg)
            return
        rec = {
            "id": datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S"),
            "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "title": Path(fp).stem,
            "description": "",
            "tags": [],
            "category_id": self.settings.get("category_id", "28"),
            "file_path": fp,
            "status": "Uploading",
            "youtube_url": "",
            "video_id": "",
            "publish_at": "",
            "scheduled_mode": False,
        }
        self.history.append(rec)
        save_history(self.history)
        self._refresh_history_table()
        self._run_single_upload(rec, auto_generate_meta=True)

    def _retry_record(self, rec: dict):
        if self._job_running():
            self.log("WARNING", "Another job is running. Wait for it or press Force Stop.")
            return
        ok, msg = self._quota_check()
        if not ok:
            self.log("ERROR", msg)
            return
        rec["status"] = "Uploading"
        save_history(self.history)
        self._refresh_history_table()
        self._run_single_upload(rec, auto_generate_meta=False)

    def _run_single_upload(self, rec: dict, auto_generate_meta: bool = False):
        self._upload_busy = True
        self.upload_bar.setValue(0)
        self._switch_page(0)
        w = SingleUploadWorker(rec, self.history, self.settings, auto_generate_meta=auto_generate_meta)
        self.upload_worker = w
        w.log_sig.connect(self.log)
        w.progress_sig.connect(self.upload_bar.setValue)
        w.quota_sig.connect(self._update_quota)
        w.history_updated_sig.connect(self._on_history_updated)
        w.done_sig.connect(self._on_single_done)
        self._track_worker(w)
        self._sync_buttons()
        w.start()

    @Slot(bool)
    def _on_single_done(self, ok: bool):
        self._upload_busy = False
        self._sync_buttons()
        self._refresh_history_table()
        self._update_schedule_status_label()

    # ---------- SETTINGS ----------
    def _browse_proj(self):
        d = QFileDialog.getExistingDirectory(self, "Select faceless-shorts Folder", self.proj_dir_in.text())
        if d:
            self.proj_dir_in.setText(d)

    @Slot(int)
    def _on_batch_cap_changed(self, v: int):
        self.settings["batch_cap"] = int(v)
        try:
            save_json(SETTINGS_FILE, self.settings)
        except Exception:
            pass
        self._update_schedule_status_label()

    def _save_settings(self):
        raw_date = self.start_date_in.text().strip()
        try:
            clean_date = format_dd_mm_yyyy(parse_dd_mm_yyyy(raw_date))
        except ValueError:
            self.log("ERROR", "Invalid date! Use DD-MM-YYYY (e.g. 27-11-2026).")
            return False

        times = [t.strip() for t in self.times_in.text().split(",") if re.match(r"^(?:[01]\d|2[0-3]):[0-5]\d$", t.strip())]
        times = sorted(set(times))
        if not times:
            self.log("ERROR", "Invalid time slots! Use 24h HH:MM (e.g. 09:00, 10:00, 11:00).")
            return False

        date_changed = (clean_date != self.settings.get("schedule_start_date"))
        self.settings.update({
            "faceless_project_dir": self.proj_dir_in.text().strip(),
            "conversation_name": self.conv_in.text().strip(),
            "category_preset": self.cat_combo.currentText(),
            "custom_niche": self.custom_niche_in.text().strip(),
            "aspect_ratio": self.aspect_combo.currentText(),
            "privacy_status": self.priv_combo.currentText(),
            "region_code": self.region_in.text().strip().upper() or "IN",
            "category_id": self.catid_in.text().strip() or "28",
            "schedule_start_date": clean_date,
            "upload_times": times,
            "completed_slots_for_date": [] if date_changed else self.settings.get("completed_slots_for_date", []),
            "aggressive_mode": self.chk_aggr.isChecked(),
            "auto_thumbnail_16_9": self.chk_thumb.isChecked(),
            "auto_cleanup": self.chk_clean.isChecked(),
            "cleanup_days": self.clean_spin.value(),
            "quota_unit_limit": self.quota_spin.value(),
            "batch_cap": self.batch_spin.value(),
            "bgm_enabled": self.chk_bgm.isChecked(),
            "bgm_volume": self.bgm_spin.value(),
            "auto_comment": self.chk_comment.isChecked(),
            "allow_fallback_render": self.chk_fallback.isChecked(),
            "telegram_token": self.tg_token_in.text().strip(),
            "telegram_chat_id": self.tg_chat_in.text().strip(),
            "prompt_template": self.prompt_edit.toPlainText(),
        })
        save_json(SETTINGS_FILE, self.settings)
        self._refresh_quota_ui()
        self._refresh_preflight()
        self._update_schedule_status_label()
        self.log("SUCCESS", f"Saved! Start Date: {clean_date} | Slots: {', '.join(times)} IST")
        return True

    def _test_telegram(self):
        token, chat = self.tg_token_in.text().strip(), self.tg_chat_in.text().strip()
        if not token or not chat:
            self.tg_status_lbl.setText("Enter both Bot Token and Chat ID first.")
            self.tg_status_lbl.setStyleSheet("color: #f87171; font-size: 11px;")
            return
        self.btn_tg_test.setEnabled(False)
        self.tg_status_lbl.setText("Sending test alert...")
        self.tg_status_lbl.setStyleSheet("color: #9fb0c0; font-size: 11px;")
        w = TelegramTestWorker(token, chat)
        self.tg_worker = w
        w.result_sig.connect(self._on_telegram_result)
        self._track_worker(w)
        w.start()

    @Slot(bool, str)
    def _on_telegram_result(self, ok: bool, err: str):
        self.btn_tg_test.setEnabled(True)
        if ok:
            self.tg_status_lbl.setText("Test alert delivered. Click 'Save Settings' to keep these credentials.")
            self.tg_status_lbl.setStyleSheet("color: #4ade80; font-size: 11px;")
        else:
            self.tg_status_lbl.setText(f"Telegram failed: {err}")
            self.tg_status_lbl.setStyleSheet("color: #f87171; font-size: 11px;")

    # ---------- MULTI-DAY SCHEDULER (local clock, publishes immediately) ----------
    def _toggle_scheduler(self):
        if not self.scheduler_active:
            if self.continuous_active:
                self.log("WARNING", "Stop the YouTube Auto-Schedule Loop first: the two modes cannot run together.")
                return
            if not self._save_settings():
                return
            self.scheduler_active = True
            self._slot_fail.clear()
            self._sched_block_until = 0.0
            self._set_sched_ui(True)
            self.log("SUCCESS", f"Local Clock Schedule STARTED from {self.settings['schedule_start_date']}.")
        else:
            self.scheduler_active = False
            self._set_sched_ui(False)
            self.log("INFO", "Local Clock Schedule STOPPED.")
        self._sync_buttons()
        self._update_schedule_status_label()

    def _tick_multi_day_scheduler(self):
        if not self.scheduler_active or self.continuous_active or self._job_running():
            return
        if time.time() < self._sched_block_until:
            return

        try:
            sched_date = parse_dd_mm_yyyy(self.settings["schedule_start_date"])
        except ValueError:
            sched_date = datetime.date.today()

        today = datetime.date.today()
        slots = valid_slot_times(self.settings)
        done_slots = set(self.settings.get("completed_slots_for_date", []))

        if all(s in done_slots for s in slots):
            next_day = sched_date + datetime.timedelta(days=1)
            self.settings["schedule_start_date"] = format_dd_mm_yyyy(next_day)
            self.settings["completed_slots_for_date"] = []
            self.start_date_in.setText(self.settings["schedule_start_date"])
            save_json(SETTINGS_FILE, self.settings)
            sched_date = next_day
            done_slots = set()
            self._slot_fail.clear()

        for slot in slots:
            if slot in done_slots:
                continue
            hh, mm = map(int, slot.split(":"))
            slot_dt = datetime.datetime(sched_date.year, sched_date.month, sched_date.day, hh, mm)
            if sched_date < today or (sched_date == today and datetime.datetime.now() >= slot_dt):
                self.log("INFO", f"Triggering scheduled slot {format_dd_mm_yyyy(sched_date)} @ {slot}")
                self._current_sched_key = f"{format_dd_mm_yyyy(sched_date)}|{slot}"
                if not self.start_pipeline(dry_run=False, slot_key=slot, use_publish_at=False):
                    self._sched_block_until = time.time() + 60
                return

    # ---------- LIVE QUEUE PREVIEW ----------
    def _update_schedule_status_label(self):
        cap = self.batch_spin.value()
        cap_txt = str(cap) if cap else "Unlimited"
        if self.continuous_active:
            prog = f"Batch: {self.batch_done} / {cap_txt}"
            if self._pipeline_busy and self._current_is_loop:
                prog += f"  (video {self.batch_done + 1} in progress)"
        else:
            prog = f"Batch: idle (cap {cap_txt})"
        try:
            remaining = (cap - self.batch_done) if (cap and self.continuous_active) else 3
            n = max(1, min(3, remaining))
            slots = get_upcoming_slots(list(self.history), self.settings, count=n)
            self.next_run_lbl.setText(f"{prog}  |  Next Slot: {slots[0][1]}")
            self.queue_lbl.setText("Then: " + "  ·  ".join(s[1] for s in slots[1:]) if len(slots) > 1 else "")
        except Exception:
            self.next_run_lbl.setText(f"{prog}  |  Next Slot: --")
            self.queue_lbl.setText("")
        if self.scheduler_active:
            self.queue_lbl.setText((self.queue_lbl.text() + "   " if self.queue_lbl.text() else "") + "Multi-Day Schedule: ON")

    # ---------- PIPELINE ----------
    def _manual_run(self, dry_run: bool):
        if self.continuous_active:
            self.log("WARNING", "The Auto-Schedule Loop is running. Stop it (or press Force Stop) before a manual run.")
            return
        self.start_pipeline(dry_run=dry_run)

    def start_pipeline(self, dry_run: bool = False, slot_key: str = "", use_publish_at: bool = False) -> bool:
        if self._job_running():
            self.log("WARNING", "Another job is already running.")
            return False
        if not dry_run:
            ok, msg = self._quota_check()
            if not ok:
                self.log("ERROR", msg)
                return False
        self._pipeline_busy = True
        self._current_is_loop = use_publish_at
        w = PipelineWorker(self.settings, self.history, dry_run=dry_run, slot_key=slot_key, use_publish_at=use_publish_at)
        self.worker = w
        w.log_sig.connect(self.log)
        w.state_sig.connect(self._on_state)
        w.agy_progress_sig.connect(self._on_agy_prog)
        w.upload_progress_sig.connect(self.upload_bar.setValue)
        w.quota_sig.connect(self._update_quota)
        w.history_updated_sig.connect(self._on_history_updated)
        w.notify_sig.connect(self.notify)
        w.finished_sig.connect(self._on_pipeline_done)
        self._track_worker(w)
        self._sync_buttons()
        self._update_schedule_status_label()
        w.start()
        return True

    @Slot(str, str)
    def _on_state(self, s: str, color: str):
        self.state_lbl.setText(f"Status: {s}")
        self.state_lbl.setStyleSheet(f"color: {color}; font-weight: 600;")

    @Slot(int, str, str)
    def _on_agy_prog(self, pct: int, stage: str, eta: str):
        self.agy_bar.setValue(pct)
        self.agy_stage_lbl.setText(f"Antigravity 2D Render: {stage}")
        self.agy_eta_lbl.setText(eta)

    @Slot(bool, str, str)
    def _on_pipeline_done(self, success: bool, slot_key: str, outcome: str):
        self._pipeline_busy = False
        was_loop = self._current_is_loop
        self._current_is_loop = False
        self._sync_buttons()
        self._refresh_history_table()

        if success and slot_key:
            done = self.settings.get("completed_slots_for_date", [])
            if slot_key not in done:
                done.append(slot_key)
                self.settings["completed_slots_for_date"] = done
                save_json(SETTINGS_FILE, self.settings)
            self._slot_fail.pop(self._current_sched_key, None)

        if outcome == "aborted":
            self._update_schedule_status_label()
            return

        if slot_key and not success and self.scheduler_active:
            n = self._slot_fail.get(self._current_sched_key, 0) + 1
            self._slot_fail[self._current_sched_key] = n
            if outcome == "fatal" or n >= MAX_CONSECUTIVE_FAILURES:
                self.scheduler_active = False
                self._set_sched_ui(False)
                msg = f"Multi-Day Schedule stopped after {n} failed attempt(s) on slot {slot_key}."
                self.log("ERROR", msg)
                send_telegram_async(self.settings, f"⛔ {msg}")
                self._sync_buttons()
            else:
                self._sched_block_until = time.time() + 120
                self.log("WARNING", f"Slot {slot_key} failed ({n}/{MAX_CONSECUTIVE_FAILURES}); retrying in 2 minutes.")

        if was_loop and self.continuous_active:
            self._advance_loop(success, outcome)
        self._update_schedule_status_label()

    # ---------- YOUTUBE AUTO-SCHEDULE LOOP ----------
    def _toggle_continuous_loop(self):
        if not self.continuous_active:
            if self.scheduler_active:
                self.log("WARNING", "Stop the Multi-Day Schedule first: the two modes cannot run together.")
                return
            if self._job_running():
                self.log("WARNING", "Another job is running. Wait for it or press Force Stop.")
                return
            if not self._save_settings():
                return
            ok, msg = self._quota_check()
            if not ok:
                self.log("ERROR", msg)
                return
            try:
                first = get_next_publish_slot(self.history, self.settings)[1]
            except Exception as e:
                self.log("ERROR", f"Cannot start loop: {e}")
                return
            self.continuous_active = True
            self.batch_done = 0
            self.batch_failures = 0
            self._set_loop_ui(True)
            cap = self.batch_spin.value()
            self.log("WARNING", f"Auto-Schedule Loop STARTED. Batch cap: {cap if cap else 'unlimited'}. First slot: {first}")
            if not self.start_pipeline(dry_run=False, use_publish_at=True):
                self._stop_loop("Could not start the first video.", "ERROR")
        else:
            self.loop_timer.stop()
            self._stop_loop("YouTube Auto-Schedule Loop STOPPED. Next start auto-resumes from history.json.", "INFO")
        self._update_schedule_status_label()

    def _stop_loop(self, reason: str, level: str = "INFO"):
        self.continuous_active = False
        self.loop_timer.stop()
        self._set_loop_ui(False)
        self.log(level, reason)
        self._sync_buttons()
        self._update_schedule_status_label()

    def _advance_loop(self, success: bool, outcome: str):
        if success:
            self.batch_done += 1
            self.batch_failures = 0
        else:
            self.batch_failures += 1

        cap = self.batch_spin.value()
        if outcome == "fatal":
            msg = "Auto-Schedule Loop stopped: a fatal error needs your attention (login, YouTube quota or Antigravity quota). See the console."
            self._stop_loop(msg, "ERROR")
            send_telegram_async(self.settings, f"⛔ {msg}")
            return
        if cap and self.batch_done >= cap:
            self._finish_batch()
            return
        if self.batch_failures >= MAX_CONSECUTIVE_FAILURES:
            msg = f"Auto-Schedule Loop stopped after {self.batch_failures} failures in a row (protecting your Antigravity quota)."
            self._stop_loop(msg, "ERROR")
            send_telegram_async(self.settings, f"⛔ {msg}")
            return

        delay = 10 if (not success and self.settings.get("aggressive_mode")) else int(self.settings.get("loop_delay_sec", 20))
        self.log("INFO", f"Auto-Schedule Loop: next video in {delay}s...  (batch {self.batch_done}/{cap if cap else '∞'})")
        self.loop_timer.start(delay * 1000)

    def _finish_batch(self):
        try:
            nxt = get_next_publish_slot(self.history, self.settings)[1]
        except Exception:
            nxt = "--"
        msg = f"Batch complete: {self.batch_done} video(s) scheduled. Next open slot: {nxt}."
        self._stop_loop(msg, "SUCCESS")
        self.notify("Batch Complete", msg)
        send_telegram_async(self.settings, f"🎬 {msg}")

    @Slot()
    def _loop_next(self):
        if not self.continuous_active:
            return
        if self._job_running():
            self.loop_timer.start(5000)
            return
        cap = self.batch_spin.value()
        if cap and self.batch_done >= cap:
            self._finish_batch()
            return
        ok, msg = self._quota_check()
        if not ok:
            self._stop_loop(f"Auto-Schedule Loop stopped: {msg}", "ERROR")
            send_telegram_async(self.settings, f"⛔ Auto-Schedule Loop stopped: {msg}")
            return
        if not self.start_pipeline(dry_run=False, use_publish_at=True):
            self.loop_timer.start(10000)

    # ---------- FORCE STOP ----------
    def _force_stop(self):
        self.loop_timer.stop()
        self.continuous_active = False
        self.scheduler_active = False
        self._set_loop_ui(False)
        self._set_sched_ui(False)
        stopped = False
        for w in (self.worker, self.upload_worker):
            if w is not None and w.isRunning():
                w.request_abort()
                stopped = True
        if stopped:
            self.log("WARNING", "FORCE STOP: terminating Antigravity / upload and stopping all schedules...")
        else:
            self.log("WARNING", "FORCE STOP: schedules and loop stopped (nothing was running).")
        self._sync_buttons()
        self._update_schedule_status_label()

    # ---------- BACKGROUND TICK ----------
    @Slot()
    def _on_tick(self):
        self._tick_count += 1
        try:
            self._tick_multi_day_scheduler()
        except Exception as e:
            self.log("ERROR", f"Scheduler tick error: {e}")
        if self._tick_count % 12 == 0:
            self._tick_pending_comments()
        self._update_schedule_status_label()

    def _tick_pending_comments(self):
        if self._comment_busy or self._job_running():
            return
        if not token_has_scope(FORCE_SSL_SCOPE):
            if any(r.get("pending_comment") for r in self.history) and not self._warned_comment_scope:
                self._warned_comment_scope = True
                self.log("WARNING", "Queued comments are waiting: click 'Re-authenticate YouTube' to grant comment permission.")
            return
        now = datetime.datetime.now(UTC)
        for rec in list(self.history):
            if not (rec.get("pending_comment") and rec.get("video_id") and rec.get("comment_text")):
                continue
            if int(rec.get("comment_attempts", 0)) >= 3:
                continue
            if time.time() - float(rec.get("comment_last_try", 0)) < 600:
                continue
            p_at = rec.get("publish_at")
            if p_at:
                try:
                    if now < parse_rfc3339(p_at) + datetime.timedelta(minutes=2):
                        continue
                except Exception:
                    pass
            self._comment_busy = True
            w = CommentWorker(rec, self.history)
            self.comment_worker = w
            w.log_sig.connect(self.log)
            w.quota_sig.connect(self._update_quota)
            w.history_updated_sig.connect(self._on_history_updated)
            w.done_sig.connect(self._on_comment_done)
            self._track_worker(w)
            w.start()
            return

    @Slot()
    def _on_comment_done(self):
        self._comment_busy = False

    # ---------- RE-AUTH ----------
    def _reauth_youtube(self):
        if self.reauth_worker is not None and self.reauth_worker.isRunning():
            return
        self.reauth_btn.setEnabled(False)
        w = ReauthWorker()
        self.reauth_worker = w
        w.log_sig.connect(self.log)
        w.done_sig.connect(self._on_reauth_done)
        self._track_worker(w)
        w.start()

    @Slot(bool)
    def _on_reauth_done(self, ok: bool):
        self.reauth_btn.setEnabled(True)
        self._warned_comment_scope = False
        self._refresh_preflight()

    # ---------- ANALYTICS ----------
    def _ana_days(self) -> int:
        return (7, 28, 90)[max(0, min(2, self.ana_range_combo.currentIndex()))]

    @Slot(int)
    def _on_ana_range_changed(self, _idx: int):
        self.settings["analytics_days"] = self._ana_days()
        try:
            save_json(SETTINGS_FILE, self.settings)
        except Exception:
            pass
        self._refresh_analytics()

    def _refresh_analytics(self):
        if self._ana_busy:
            self.ana_note_lbl.setText("Analytics is still loading, please wait a few seconds...")
            return
        days = self._ana_days()
        self._ana_busy = True
        self._ana_req_id += 1
        self.btn_ana_refresh.setEnabled(False)
        self.ana_range_combo.setEnabled(False)
        self.ana_note_lbl.setText(f"Fetching last {days} days: views, reach & CTR...")
        w = AnalyticsWorker(self._ana_req_id, days)
        self.analytics_worker = w
        w.data_ready_sig.connect(self._on_ana_ready)
        w.error_sig.connect(self._on_ana_error)
        self._track_worker(w)
        self.ana_watchdog.start(120_000)   # never stay on "Loading..." forever
        w.start()

    def _ana_idle(self):
        self._ana_busy = False
        self.ana_watchdog.stop()
        self.btn_ana_refresh.setEnabled(True)
        self.ana_range_combo.setEnabled(True)

    @Slot()
    def _on_ana_timeout(self):
        if self._ana_busy:
            self._ana_req_id += 1       # any late result from the stuck worker is ignored
            self._ana_idle()
            self.ana_note_lbl.setText("Analytics timed out (network too slow). Click 'Refresh Analytics' to try again.")

    @Slot(int, str)
    def _on_ana_error(self, req_id: int, msg: str):
        if req_id != self._ana_req_id:
            return
        self._ana_idle()
        self.ana_note_lbl.setText(f"Analytics error: {msg}")

    @Slot(int, dict)
    def _on_ana_ready(self, req_id: int, d: dict):
        if req_id != self._ana_req_id:
            return
        self._ana_idle()
        self.ana_title_lbl.setText(f"{d['channel_name']}  |  Channel Analytics  |  Last {d['days']} Days")
        self.stat_views.title_label.setText(d["views_label"])
        self.stat_views.val_label.setText(f"{d['period_views']:,}")
        self.stat_reach.val_label.setText(str(d["reach_text"]))
        self.stat_ctr.val_label.setText(str(d["ctr_text"]))
        self.stat_subs.val_label.setText(f"{d['subscribers']:,}")
        mt = d.get("minutes_total")
        self.stat_watch.val_label.setText(f"{mt:,}" if mt is not None else "n/a")

        top = d.get("top")
        if top:
            self.stat_top.val_label.setText(f"{top['title']}  ({top['views']:,} views)")
            self.stat_avg.val_label.setText(f"{d['avg_views']:,}")
            self.stat_avg.title_label.setText(f"Average Views per Video ({d['video_count']} videos)")
        else:
            self.stat_top.val_label.setText("No video data in this range")
            self.stat_avg.val_label.setText("--")
            self.stat_avg.title_label.setText("Average Views per Video")

        badge = {
            "live": ("REACH & CTR: LIVE", "background-color: rgba(34,197,94,0.22); color: #4ade80;"),
            "estimated": ("REACH & CTR: ESTIMATED", "background-color: rgba(245,158,11,0.22); color: #fbbf24;"),
            "data_api": ("DATA API (LIFETIME) · REACH ESTIMATED", "background-color: rgba(56,189,248,0.2); color: #38bdf8;"),
        }.get(d["mode"], ("UNKNOWN", ""))
        self.ana_src_lbl.setText(badge[0])
        self.ana_src_lbl.setStyleSheet(badge[1])
        self.ana_note_lbl.setText(d["note"])
        self.btn_enable_ana.setVisible(bool(d.get("needs_enable")))

        self.ana_table.setRowCount(0)
        for i, row in enumerate(d["rows"]):
            r = self.ana_table.rowCount()
            self.ana_table.insertRow(r)
            cells = [
                row["title"], f"{row['views']:,}", row["reach"], row["ctr"],
                f"{row['minutes']:,}" if row.get("minutes") is not None else "—",
                f"{row['likes']:,}" if row.get("likes") is not None else "—",
            ]
            for c, text in enumerate(cells):
                item = QTableWidgetItem(str(text))
                item.setToolTip(row["video_id"])
                if top and row["title"] == top["title"] and row["views"] == top["views"]:
                    item.setForeground(QColor("#4ade80"))
                self.ana_table.setItem(r, c, item)

    # ---------- WINDOW CLOSE ----------
    def closeEvent(self, event):
        self.continuous_active = False
        self.scheduler_active = False
        self.loop_timer.stop()
        for w in list(self._workers):
            if w.isRunning() and hasattr(w, "request_abort"):
                w.request_abort()
        for w in list(self._workers):
            if w.isRunning():
                w.wait(8000)
        try:
            self.tray.hide()
        except Exception:
            pass
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(GLASS_QSS)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
