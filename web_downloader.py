#!/usr/bin/env python3
"""
YouTube Video & Audio Downloader  — Web Edition (localhost)  v2.0
=================================================================
A Flask web front-end for yt-dlp. Runs on your machine at
http://localhost:5000  (or another port you choose).

Designed for Windows: double-click the .bat launcher, your browser opens
automatically, and everything happens in the browser — no terminal needed.

Requirements:
    pip install flask yt-dlp
    (Recommended:)
    Install ffmpeg (https://ffmpeg.org/download.html) and add it to PATH
    so that video+audio merging, MP3 conversion, metadata, and subtitles work.

Usage:
    python web_downloader.py
    python web_downloader.py --port 8080 --downloads-folder C:\\Users\\You\\Downloads\\YouTube
"""

import argparse
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import uuid
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Optional

try:
    import yt_dlp
    from flask import (
        Flask,
        jsonify,
        render_template_string,
        request,
        send_file,
        url_for,
    )
except ImportError as exc:
    missing = "flask" if "flask" in str(exc) else "yt-dlp"
    print(f"Error: '{missing}' is not installed. Install it with:")
    print(f"    pip install flask yt-dlp")
    sys.exit(1)


__version__ = "2.0.0-web"

# ---------------------------------------------------------------------------
# Flask app
# ---------------------------------------------------------------------------

app = Flask(__name__)

# In-memory job store (single-user localhost app)
JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.Lock()

# Persistent files (next to the script on Windows, or home dir elsewhere)
APP_DIR = Path(__file__).resolve().parent
SETTINGS_FILE = APP_DIR / "settings.json"
HISTORY_FILE = APP_DIR / "history.json"
ERROR_LOG_FILE = APP_DIR / "download_errors.log"
MAX_HISTORY = 500

# Default output folder (Windows-friendly: %USERPROFILE%\Downloads\YouTube)
DEFAULT_DOWNLOADS_DIR = Path.home() / "Downloads" / "YouTube"

# ---------------------------------------------------------------------------
# Quality presets
# ---------------------------------------------------------------------------

QUALITY_PRESETS = {
    "best": {
        "description": "Best available quality (video + audio)",
        "format": "bestvideo*+bestaudio/best",
        "merge": True,
    },
    "1080p": {
        "description": "1080p Full HD",
        "format": "bestvideo[height<=1080]+bestaudio/best[height<=1080]",
        "merge": True,
    },
    "720p": {
        "description": "720p HD",
        "format": "bestvideo[height<=720]+bestaudio/best[height<=720]",
        "merge": True,
    },
    "480p": {
        "description": "480p SD",
        "format": "bestvideo[height<=480]+bestaudio/best[height<=480]",
        "merge": True,
    },
    "360p": {
        "description": "360p Low",
        "format": "bestvideo[height<=360]+bestaudio/best[height<=360]",
        "merge": True,
    },
    "audio": {
        "description": "Audio only (MP3)",
        "format": "bestaudio/best",
        "merge": False,
        "audio": True,
    },
}

_URL_RE = re.compile(r"^https?://\S+$", re.IGNORECASE)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s: %(message)s",
)
log = logging.getLogger("web_downloader")
logging.getLogger("werkzeug").setLevel(logging.WARNING)


# ---------------------------------------------------------------------------
# Settings & history persistence
# ---------------------------------------------------------------------------

DEFAULT_SETTINGS = {
    "output_dir": str(DEFAULT_DOWNLOADS_DIR),
    "quality": "best",
    "playlist": False,
    "embed_metadata": False,
    "subtitles": False,
    "subs_lang": "en",
    "theme": "light",
    "ffmpeg_warning_shown": False,
    "auto_update_yt_dlp": True,
}


def load_settings() -> dict:
    if SETTINGS_FILE.exists():
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    merged = dict(DEFAULT_SETTINGS)
                    merged.update(data)
                    return merged
        except (json.JSONDecodeError, OSError) as e:
            log.warning("Could not read settings file %s: %s", SETTINGS_FILE, e)
    return dict(DEFAULT_SETTINGS)


def save_settings(settings: dict) -> None:
    try:
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2)
    except OSError as e:
        log.warning("Could not write settings file %s: %s", SETTINGS_FILE, e)


def load_history() -> list[dict]:
    if HISTORY_FILE.exists():
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return data[-MAX_HISTORY:]
        except (json.JSONDecodeError, OSError) as e:
            log.warning("Could not read history file %s: %s", HISTORY_FILE, e)
    return []


def save_history(history: list[dict]) -> None:
    try:
        HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(history[-MAX_HISTORY:], f, indent=2)
    except OSError as e:
        log.warning("Could not write history file %s: %s", HISTORY_FILE, e)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def check_ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None


def check_yt_dlp_update() -> None:
    """Best-effort yt-dlp version log (no network required)."""
    try:
        import importlib.metadata as md
        version = md.version("yt-dlp")
        log.info("yt-dlp version: %s", version)
    except Exception:  # noqa: BLE001
        pass


def update_yt_dlp() -> tuple[bool, str]:
    """Attempt to update yt-dlp via pip. Returns (success, message)."""
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--upgrade", "yt-dlp"],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode == 0:
            return True, "yt-dlp updated successfully."
        return False, result.stderr.strip() or "pip upgrade failed."
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


def progress_hook_factory(job_id: str):
    """Return a yt-dlp progress hook that updates the in-memory job store."""

    def hook(d):
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes", 0)
            percent = (downloaded / total * 100) if total else 0.0
            speed = d.get("speed", 0)
            eta = d.get("eta", 0)
            with JOBS_LOCK:
                job = JOBS.get(job_id)
                if job:
                    job["progress"] = {
                        "percent": round(percent, 2),
                        "downloaded_mb": round(downloaded / 1024 / 1024, 2),
                        "total_mb": round(total / 1024 / 1024, 2),
                        "speed_mb_s": round(speed / 1024 / 1024, 2) if speed else 0,
                        "eta_seconds": eta,
                    }
        elif d["status"] == "finished":
            with JOBS_LOCK:
                job = JOBS.get(job_id)
                if job:
                    job["status"] = "processing"
                    job["progress"] = {
                        "percent": 100.0,
                        "message": "Download complete. Processing...",
                    }

    return hook


def build_ydl_opts(
    quality_key: str,
    output_dir: Path,
    audio_only: bool = False,
    playlist: bool = False,
    embed_metadata: bool = False,
    subtitles: bool = False,
    subs_lang: str = "en",
    cookies: Optional[str] = None,
    cookies_from_browser: Optional[str] = None,
    rate_limit: Optional[str] = None,
    max_filesize: Optional[str] = None,
    outtmpl: Optional[str] = None,
    dry_run: bool = False,
    job_id: Optional[str] = None,
    resume: bool = True,
):
    preset = QUALITY_PRESETS[quality_key]

    if outtmpl is None:
        outtmpl = str(output_dir / "%(title)s.%(ext)s")

    opts = {
        "format": preset["format"],
        "outtmpl": outtmpl,
        "noplaylist": not playlist,
        "ignoreerrors": playlist,
        "retries": 10,
        "fragment_retries": 10,
        "concurrent_fragment_downloads": 5,
    }

    if resume:
        opts["continuedl"] = True  # resume partial downloads

    if job_id:
        opts["progress_hooks"] = [progress_hook_factory(job_id)]

    if cookies:
        opts["cookiefile"] = cookies
    elif cookies_from_browser:
        opts["cookiesfrombrowser"] = cookies_from_browser
    if rate_limit:
        opts["ratelimit"] = rate_limit
    if max_filesize:
        opts["max_filesize"] = max_filesize
    if dry_run:
        opts["simulate"] = True

    postprocessors = []

    if audio_only:
        postprocessors.append(
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "0",
            }
        )
    elif preset["merge"] and check_ffmpeg():
        opts["merge_output_format"] = "mp4"
        postprocessors.append(
            {
                "key": "FFmpegVideoConvertor",
            }
        )

    if embed_metadata:
        if check_ffmpeg():
            postprocessors.append({"key": "FFmpegMetadata", "add_metadata": True})
            postprocessors.append({"key": "EmbedThumbnail"})
            opts["writethumbnail"] = True
        else:
            log.warning("embed_metadata requested but ffmpeg not found")

    if subtitles:
        opts["writesubtitles"] = True
        opts["subtitleslangs"] = [subs_lang]
        if check_ffmpeg():
            opts["embedsubtitles"] = True
        else:
            log.warning("subtitles requested but ffmpeg not found")

    if postprocessors:
        opts["postprocessors"] = postprocessors

    return opts


# ---------------------------------------------------------------------------
# Download worker
# ---------------------------------------------------------------------------

def _run_download(
    job_id: str,
    url: str,
    quality: str,
    output_dir: Path,
    playlist: bool,
    embed_metadata: bool,
    subtitles: bool,
    subs_lang: str,
    cookies: Optional[str],
    cookies_from_browser: Optional[str],
    rate_limit: Optional[str],
    max_filesize: Optional[str],
    outtmpl: Optional[str],
    dry_run: bool,
    resume: bool = True,
):
    """Background thread: perform the actual download and update the job store."""
    with JOBS_LOCK:
        JOBS[job_id]["status"] = "downloading"
        JOBS[job_id]["started_at"] = datetime.now().isoformat()

    try:
        if not _URL_RE.match(url):
            raise ValueError(f"Invalid URL: {url!r}")

        if not dry_run and not check_ffmpeg():
            log.warning(
                "ffmpeg not found - merge, MP3 conversion, metadata, subtitles limited"
            )

        audio_only = quality == "audio"
        ydl_opts = build_ydl_opts(
            quality_key=quality,
            output_dir=output_dir,
            audio_only=audio_only,
            playlist=playlist,
            embed_metadata=embed_metadata,
            subtitles=subtitles,
            subs_lang=subs_lang,
            cookies=cookies,
            cookies_from_browser=cookies_from_browser,
            rate_limit=rate_limit,
            max_filesize=max_filesize,
            outtmpl=outtmpl,
            dry_run=dry_run,
            job_id=job_id,
            resume=resume,
        )

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])

        if dry_run:
            with JOBS_LOCK:
                JOBS[job_id]["status"] = "completed"
                JOBS[job_id]["message"] = "Simulation complete (no files written)."
        else:
            with JOBS_LOCK:
                JOBS[job_id]["status"] = "completed"
                JOBS[job_id]["message"] = "Download complete."
                JOBS[job_id]["output_dir"] = str(output_dir.resolve())

    except Exception as exc:  # noqa: BLE001
        error_msg = str(exc)
        log.exception("Download job %s failed: %s", job_id, error_msg)
        # Persist error to file so user can see it even if server window closes
        try:
            ERROR_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
            with open(ERROR_LOG_FILE, "a", encoding="utf-8") as f:
                f.write(f"[{datetime.now().isoformat()}] Job {job_id}: {error_msg}\n")
        except OSError:
            pass
        with JOBS_LOCK:
            JOBS[job_id]["status"] = "failed"
            JOBS[job_id]["error"] = error_msg


# ---------------------------------------------------------------------------
# HTML UI (with dark mode, file actions, retry, delete)
# ---------------------------------------------------------------------------

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>YouTube Downloader v{{ version }}</title>
<style>
  :root {
    --bg: #f5f7fa;
    --card: #ffffff;
    --text: #1a1a1a;
    --muted: #666;
    --border: #ddd;
    --accent: #ff0000;
    --accent-hover: #cc0000;
    --success: #2e7d32;
    --error: #c62828;
    --info: #1565c0;
  }
  [data-theme="dark"] {
    --bg: #121212;
    --card: #1e1e1e;
    --text: #e0e0e0;
    --muted: #999;
    --border: #333;
    --accent: #ff3333;
    --accent-hover: #ff6666;
    --success: #4caf50;
    --error: #f44336;
    --info: #2196f3;
  }
  * { box-sizing: border-box; }
  body { font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; margin: 0; background: var(--bg); color: var(--text); transition: background 0.3s, color 0.3s; }
  header { background: var(--accent); color: white; padding: 1rem 2rem; }
  header h1 { margin: 0; font-size: 1.5rem; }
  header p { margin: 0.25rem 0 0; opacity: 0.9; font-size: 0.9rem; }
  main { max-width: 900px; margin: 2rem auto; padding: 0 1rem; }
  .card { background: var(--card); border-radius: 10px; padding: 1.5rem; box-shadow: 0 2px 8px rgba(0,0,0,0.08); margin-bottom: 1rem; border: 1px solid var(--border); }
  label { display: block; font-weight: 600; margin-bottom: 0.4rem; font-size: 0.9rem; color: var(--text); }
  input[type="text"], input[type="number"], select { width: 100%; padding: 0.6rem; border: 1px solid var(--border); border-radius: 6px; font-size: 1rem; margin-bottom: 1rem; background: var(--card); color: var(--text); }
  input[type="checkbox"] { margin-right: 0.5rem; }
  .checkbox-group { display: flex; align-items: center; margin-bottom: 0.8rem; }
  .checkbox-group label { font-weight: normal; margin: 0; font-size: 0.95rem; }
  button { background: var(--accent); color: white; border: none; padding: 0.8rem 1.5rem; border-radius: 6px; font-size: 1rem; font-weight: 600; cursor: pointer; width: 100%; }
  button:disabled { background: #999; cursor: not-allowed; }
  button.secondary { background: var(--muted); margin-top: 0.5rem; }
  button.small { padding: 0.4rem 0.8rem; font-size: 0.85rem; width: auto; }
  button.danger { background: var(--error); }
  .hidden { display: none; }
  .progress-area { background: #f0f0f0; border-radius: 6px; padding: 1rem; margin-top: 1rem; }
  [data-theme="dark"] .progress-area { background: #2a2a2a; }
  .progress-bar { height: 24px; background: #e0e0e0; border-radius: 12px; overflow: hidden; margin-bottom: 0.5rem; }
  [data-theme="dark"] .progress-bar { background: #333; }
  .progress-fill { height: 100%; background: var(--accent); width: 0%; transition: width 0.2s; }
  .progress-text { font-size: 0.9rem; color: var(--muted); display: flex; justify-content: space-between; }
  .status { font-size: 0.95rem; margin-top: 0.5rem; }
  .status.ok { color: var(--success); }
  .status.err { color: var(--error); }
  .status.info { color: var(--info); }
  .download-link { display: inline-block; margin-top: 1rem; padding: 0.6rem 1rem; background: #e8f5e9; color: var(--success); text-decoration: none; border-radius: 6px; font-weight: 600; }
  [data-theme="dark"] .download-link { background: #2d4a3d; color: #81c784; }
  .download-link:hover { background: #c8e6c9; }
  [data-theme="dark"] .download-link:hover { background: #3d5e4d; }
  .ffmpeg-note { font-size: 0.85rem; color: var(--muted); background: #fff3e0; padding: 0.7rem; border-radius: 6px; margin-top: 1rem; }
  [data-theme="dark"] .ffmpeg-note { background: #4a3728; color: #d4a373; }
  .quality-option { border: 1px solid var(--border); border-radius: 6px; padding: 0.7rem; margin-bottom: 0.5rem; cursor: pointer; background: var(--card); }
  .quality-option.selected { border-color: var(--accent); background: #fff5f5; }
  [data-theme="dark"] .quality-option.selected { background: #3a1a1a; }
  .quality-option input { margin-right: 0.6rem; }
  table { width: 100%; border-collapse: collapse; margin-top: 0.5rem; }
  th, td { text-align: left; padding: 0.6rem; border-bottom: 1px solid var(--border); font-size: 0.9rem; }
  th { font-weight: 600; color: var(--muted); }
  tr.action-row td { padding: 0.5rem 0.6rem; font-size: 0.85rem; }
  .badge { padding: 0.15rem 0.5rem; border-radius: 10px; font-size: 0.75rem; font-weight: 600; }
  .badge.ok { background: #e8f5e9; color: var(--success); }
  .badge.err { background: #ffebee; color: var(--error); }
  .badge.running { background: #e3f2fd; color: var(--info); }
  .badge.pending { background: #f3e5f5; color: #7b1fa2; }
  .badge.processing { background: #fff3e0; color: #ef6c00; }
  [data-theme="dark"] .badge.ok { background: #2d4a3d; color: #81c784; }
  [data-theme="dark"] .badge.err { background: #4d2a2a; color: #ef9a9a; }
  [data-theme="dark"] .badge.running { background: #2a3a4d; color: #90caf9; }
  [data-theme="dark"] .badge.pending { background: #4a2d4d; color: #e1bee7; }
  [data-theme="dark"] .badge.processing { background: #4d3a2a; color: #ffcc80; }
  .theme-toggle { float: right; margin-top: -0.5rem; }
  .toast { position: fixed; bottom: 1rem; right: 1rem; padding: 1rem 1.5rem; border-radius: 6px; color: white; font-weight: 600; display: none; z-index: 1000; }
  .toast.show { display: block; }
  .toast.info { background: var(--info); }
  .toast.success { background: var(--success); }
  .toast.error { background: var(--error); }
</style>
</head>
<body data-theme="{{ theme }}">
<header>
  <h1>YouTube Downloader</h1>
  <p>Localhost web interface &bull; v{{ version }} &bull; ffmpeg: {{ ffmpeg }}</p>
  <button class="theme-toggle small" onclick="toggleTheme()" title="Toggle dark mode">🌓</button>
</header>
<main>
  <div class="card">
    <h2 style="margin-top:0">New Download</h2>
    <form id="downloadForm">
      <label>YouTube URL</label>
      <input type="text" id="url" name="url" placeholder="https://youtu.be/..." required>

      <label>Quality</label>
      <div id="qualityOptions">
        {% for key, preset in qualities.items() %}
        <label class="quality-option" onclick="selectQuality('{{ key }}')">
          <input type="radio" name="quality" value="{{ key }}" {% if key == 'best' %}checked{% endif %}>
          <strong>{{ key }}</strong> — {{ preset.description }}
        </label>
        {% endfor %}
      </div>
      <input type="hidden" id="quality" name="quality" value="best">

      <div class="checkbox-group">
        <input type="checkbox" id="playlist" name="playlist">
        <label for="playlist">Download entire playlist</label>
      </div>
      <div class="checkbox-group">
        <input type="checkbox" id="embedMetadata" name="embed_metadata">
        <label for="embedMetadata">Embed metadata &amp; thumbnail</label>
      </div>
      <div class="checkbox-group">
        <input type="checkbox" id="subtitles" name="subtitles">
        <label for="subtitles">Download subtitles</label>
      </div>
      <div class="checkbox-group">
        <input type="checkbox" id="resume" name="resume" checked>
        <label for="resume">Resume partial downloads</label>
      </div>

      <label>Output folder</label>
      <input type="text" id="output" value="{{ default_output }}">

      <div class="checkbox-group" style="margin-top:0.5rem">
        <input type="checkbox" id="dryRun" name="dry_run">
        <label for="dryRun">Dry run (simulate only)</label>
      </div>

      <button type="submit">Start Download</button>
      <button type="button" class="secondary" onclick="document.getElementById('downloadForm').reset(); return false;">Reset</button>
    </form>

    {% if not ffmpeg_available %}
    <div class="ffmpeg-note">
      <strong>ffmpeg not found.</strong> Video+audio merging, MP3 conversion, metadata embedding, and subtitles will be limited. Install ffmpeg and add it to PATH for full functionality.
    </div>
    {% endif %}
  </div>

  <div class="card hidden" id="progressCard">
    <h2>Download Progress</h2>
    <div class="progress-area">
      <div class="progress-bar"><div id="progressFill" class="progress-fill"></div></div>
      <div class="progress-text"><span id="progressPercent">0%</span> <span id="progressSpeed">-- MB/s</span></div>
      <div class="progress-text"><span id="progressDownloaded">0 MB</span> / <span id="progressTotal">0 MB</span> <span id="progressEta">ETA --s</span></div>
      <div class="status" id="statusText">Starting...</div>
    </div>
    <a id="downloadLink" class="download-link hidden" download>Open downloaded file</a>
    <button class="secondary" onclick="location.reload()">Back to home</button>
  </div>

  <div class="card">
    <h2>Download History</h2>
    <div style="display:flex; gap:0.5rem; margin-bottom:0.75rem; align-items:center;">
      <button class="small secondary" onclick="clearHistory()">Clear History</button>
      <button class="small secondary" onclick="showErrors()" style="background:#856404;color:#fff;">Show Errors</button>
      <span style="margin-left:auto; font-size:0.85rem; color:var(--muted);">{{ history_count }} job(s)</span>
    </div>
    <table id="jobsTable">
      <thead><tr><th>Time</th><th>URL</th><th>Quality</th><th>Status</th><th>Actions</th></tr></thead>
      <tbody id="jobsBody"></tbody>
    </table>
  </div>
</main>

<div class="toast info" id="toast"></div>

<div id="errorDisplay" style="display:none;background:#fff3cd;border:1px:#ffc107;color:#856404;padding:1rem;border-radius:6px;margin:1rem;max-height:300px;overflow-y:auto;font-family:monospace;font-size:0.85rem;"></div>

<script>
  let currentJobId = null;
  let pollInterval = null;
  let theme = localStorage.getItem('theme') || '{{ theme }}';
  document.body.setAttribute('data-theme', theme);

  function toggleTheme() {
    theme = theme === 'light' ? 'dark' : 'light';
    localStorage.setItem('theme', theme);
    document.body.setAttribute('data-theme', theme);
    fetch('/api/settings', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ theme }) });
  }

  function showToast(msg, type='info') {
    const t = document.getElementById('toast');
    t.textContent = msg;
    t.className = 'toast show ' + type;
    setTimeout(() => t.classList.remove('show'), 3000);
  }

  function selectQuality(key) {
    document.getElementById('quality').value = key;
    document.querySelectorAll('.quality-option').forEach(el => {
      el.classList.toggle('selected', el.querySelector('input').value === key);
    });
  }

  document.getElementById('downloadForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      const form = new FormData(e.target);
      const data = {
        url: form.get('url'),
        quality: document.getElementById('quality').value,
        playlist: form.get('playlist') === 'on',
        embed_metadata: form.get('embed_metadata') === 'on',
        subtitles: form.get('subtitles') === 'on',
        resume: form.get('resume') === 'on',
        output: document.getElementById('output').value,
        dry_run: form.get('dry_run') === 'on',
      };

      console.log('Sending download request:', data);

      const res = await fetch('/api/download', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(data),
      });
      console.log('Response status:', res.status);

      const json = await res.json();
      console.log('Response JSON:', json);

      if (!res.ok || json.error) {
        const el = document.getElementById('errorDisplay');
        el.innerHTML = '<strong>Server error:</strong> ' + (json.error || 'Failed to start download');
        el.style.display = 'block';
        alert(json.error || 'Failed to start download');
        return;
      }
      currentJobId = json.job_id;
      document.getElementById('progressCard').classList.remove('hidden');
      document.getElementById('downloadLink').classList.add('hidden');
      document.getElementById('statusText').textContent = 'Starting...';
      document.getElementById('statusText').className = 'status info';
      pollInterval = setInterval(pollJob, 1000);
      pollJob();
    } catch (err) {
      console.error('Download error:', err);
      const el = document.getElementById('errorDisplay');
      el.innerHTML = '<strong>Frontend error:</strong> ' + err.message;
      el.style.display = 'block';
      alert('Error: ' + err.message);
    }
  });

  async function pollJob() {
    const res = await fetch(`/api/job/${currentJobId}`);
    const job = await res.json();

    const p = job.progress || {};
    document.getElementById('progressFill').style.width = (p.percent || 0) + '%';
    document.getElementById('progressPercent').textContent = (p.percent || 0) + '%';
    document.getElementById('progressSpeed').textContent = (p.speed_mb_s || 0) + ' MB/s';
    document.getElementById('progressDownloaded').textContent = (p.downloaded_mb || 0) + ' MB';
    document.getElementById('progressTotal').textContent = (p.total_mb || 0) + ' MB';
    document.getElementById('progressEta').textContent = p.eta_seconds ? 'ETA ' + p.eta_seconds + 's' : 'ETA --s';

    const statusEl = document.getElementById('statusText');
    if (job.status === 'downloading') {
      statusEl.textContent = p.message || 'Downloading...';
      statusEl.className = 'status info';
    } else if (job.status === 'processing') {
      statusEl.textContent = p.message || 'Processing...';
      statusEl.className = 'status info';
    } else if (job.status === 'completed') {
      statusEl.textContent = job.message || 'Download complete!';
      statusEl.className = 'status ok';
      document.getElementById('progressFill').style.width = '100%';
      document.getElementById('progressPercent').textContent = '100%';
      clearInterval(pollInterval);
      const link = document.getElementById('downloadLink');
      link.classList.remove('hidden');
      if (job.output_dir) {
        link.href = '/api/open-folder?path=' + encodeURIComponent(job.output_dir);
        link.textContent = 'Open output folder';
      }
      showToast('Download complete!', 'success');
      loadJobs();
    } else if (job.status === 'failed') {
      statusEl.textContent = 'Failed: ' + (job.error || 'Unknown error');
      statusEl.className = 'status err';
      clearInterval(pollInterval);
      showToast('Download failed: ' + (job.error || 'Unknown error'), 'error');
      loadJobs();
    }
  }

  async function loadJobs() {
    const res = await fetch('/api/jobs');
    const jobs = await res.json();
    const body = document.getElementById('jobsBody');
    body.innerHTML = '';
    for (const job of jobs.slice(0, 20)) {
      const tr = document.createElement('tr');
      const badgeClass = job.status === 'completed' ? 'ok' :
                         job.status === 'failed' ? 'err' :
                         job.status === 'downloading' ? 'running' :
                         job.status === 'processing' ? 'processing' : 'pending';
      const urlShort = (job.url || '').length > 60 ? (job.url || '').substring(0, 60) + '…' : (job.url || '');
      tr.innerHTML = `
        <td>${job.created_at || ''}</td>
        <td title="${job.url || ''}">${urlShort}</td>
        <td>${job.quality || ''}</td>
        <td><span class="badge ${badgeClass}">${job.status}</span></td>
        <td class="action-row">
          ${job.status === 'completed' && job.output_dir
            ? `<button class="small" onclick="openFolder('${encodeURIComponent(job.output_dir)}')">Open Folder</button>`
            : ''}
          ${job.status === 'failed'
            ? `<button class="small secondary" onclick="retryJob('${job.job_id}')">Retry</button>`
            : ''}
          <button class="small danger" onclick="deleteJob('${job.job_id}')">Delete</button>
        </td>
      `;
      body.appendChild(tr);
    }
  }

  async function retryJob(jobId) {
    const res = await fetch(`/api/job/${jobId}`);
    const job = await res.json();
    if (!job) return;
    document.getElementById('url').value = job.url;
    document.getElementById('quality').value = job.quality;
    selectQuality(job.quality);
    document.getElementById('playlist').checked = job.playlist === true;
    document.getElementById('embedMetadata').checked = job.embed_metadata === true;
    document.getElementById('subtitles').checked = job.subtitles === true;
    document.getElementById('resume').checked = job.resume !== false;
    document.getElementById('output').value = job.output_dir || '{{ default_output }}';
    showToast('Settings loaded from history. Click Start Download.', 'info');
  }

  async function deleteJob(jobId) {
    if (!confirm('Delete this job from history?')) return;
    await fetch(`/api/job/${jobId}`, { method: 'DELETE' });
    loadJobs();
    showToast('Job deleted.', 'info');
  }

  async function clearHistory() {
    if (!confirm('Clear all download history?')) return;
    await fetch('/api/jobs', { method: 'DELETE' });
    loadJobs();
    showToast('History cleared.', 'info');
  }

  async function openFolder(path) {
    await fetch('/api/open-folder?path=' + encodeURIComponent(path));
  }

  async function showErrors() {
    const res = await fetch('/api/errors');
    const json = await res.json();
    const el = document.getElementById('errorDisplay');
    if (json.errors && json.errors.length > 0) {
      el.innerHTML = '<strong>Recent errors:</strong><br>' + json.errors.map(e => '&gt; ' + e).join('<br>');
      el.style.display = 'block';
    } else {
      el.innerHTML = '<strong>No recent errors.</strong>';
      el.style.display = 'block';
    }
  }

  setInterval(loadJobs, 5000);
  loadJobs();
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    settings = load_settings()
    return render_template_string(
        HTML_TEMPLATE,
        version=__version__,
        qualities=QUALITY_PRESETS,
        ffmpeg_available=check_ffmpeg(),
        default_output=settings.get("output_dir", str(DEFAULT_DOWNLOADS_DIR)),
        theme=settings.get("theme", "light"),
        history_count=len(load_history()),
    )


@app.route("/api/download", methods=["POST"])
def api_download():
    try:
        data = request.get_json(force=True) or {}
        url = (data.get("url") or "").strip()
        if not url:
            return jsonify({"error": "URL is required"}), 400
        if not _URL_RE.match(url):
            return jsonify({"error": "Invalid URL"}), 400

        job_id = str(uuid.uuid4())
        output_dir = Path(data.get("output") or load_settings().get("output_dir", str(DEFAULT_DOWNLOADS_DIR)))

        with JOBS_LOCK:
            JOBS[job_id] = {
                "job_id": job_id,
                "url": url,
                "quality": data.get("quality", "best"),
                "playlist": data.get("playlist", False),
                "embed_metadata": data.get("embed_metadata", False),
                "subtitles": data.get("subtitles", False),
                "resume": data.get("resume", True),
                "created_at": datetime.now().isoformat(),
                "status": "queued",
                "progress": {},
            }

        thread = threading.Thread(
            target=_run_download,
            args=(
                job_id,
                url,
                data.get("quality", "best"),
                output_dir,
                data.get("playlist", False),
                data.get("embed_metadata", False),
                data.get("subtitles", False),
                data.get("subs_lang", "en"),
                data.get("cookies"),
                data.get("cookies_from_browser"),
                data.get("rate_limit"),
                data.get("max_filesize"),
                data.get("outtmpl"),
                data.get("dry_run", False),
                data.get("resume", True),
            ),
            daemon=True,
        )
        thread.start()

        return jsonify({"job_id": job_id})
    except Exception as exc:  # noqa: BLE001
        log.exception("api_download failed")
        return jsonify({"error": str(exc)}), 500


@app.route("/api/job/<job_id>")
def api_job(job_id):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
    if not job:
        return jsonify({"error": "Job not found"}), 404
    return jsonify(job)


@app.route("/api/job/<job_id>", methods=["DELETE"])
def api_delete_job(job_id):
    with JOBS_LOCK:
        if job_id not in JOBS:
            return jsonify({"error": "Job not found"}), 404
        del JOBS[job_id]
    # Also remove from persistent history
    history = [h for h in load_history() if h.get("job_id") != job_id]
    save_history(history)
    return jsonify({"ok": True})


@app.route("/api/jobs", methods=["GET", "DELETE"])
def api_jobs():
    try:
        if request.method == "DELETE":
            with JOBS_LOCK:
                JOBS.clear()
            save_history([])
            return jsonify({"ok": True})
        with JOBS_LOCK:
            jobs = sorted(JOBS.values(), key=lambda j: j.get("created_at", ""), reverse=True)
        return jsonify(jobs)
    except Exception as exc:  # noqa: BLE001
        log.exception("api_jobs failed")
        return jsonify({"error": str(exc)}), 500


@app.route("/api/settings", methods=["GET", "POST"])
def api_settings():
    try:
        if request.method == "POST":
            data = request.get_json(force=True) or {}
            settings = load_settings()
            settings.update(data)
            save_settings(settings)
            return jsonify({"ok": True})
        return jsonify(load_settings())
    except Exception as exc:  # noqa: BLE001
        log.exception("api_settings failed")
        return jsonify({"error": str(exc)}), 500


@app.route("/api/open-folder")
def api_open_folder():
    try:
        folder = request.args.get("path")
        if not folder:
            return jsonify({"error": "path required"}), 400
        path = Path(folder)
        if not path.exists():
            return jsonify({"error": "folder not found"}), 404
        if sys.platform == "win32":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
        return jsonify({"ok": True})
    except Exception as exc:  # noqa: BLE001
        log.exception("api_open_folder failed")
        return jsonify({"error": str(exc)}), 500


@app.route("/api/errors")
def api_errors():
    """Return recent download errors from the error log file."""
    errors = []
    if ERROR_LOG_FILE.exists():
        try:
            with open(ERROR_LOG_FILE, "r", encoding="utf-8") as f:
                lines = f.readlines()
                errors = [line.strip() for line in lines[-20:] if line.strip()]
        except OSError:
            pass
    return jsonify({"errors": errors})


@app.route("/api/update-yt-dlp", methods=["POST"])
def api_update_yt_dlp():
    success, message = update_yt_dlp()
    return jsonify({"ok": success, "message": message})


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    global DEFAULT_DOWNLOADS_DIR
    parser = argparse.ArgumentParser(
        description="Run the YouTube Downloader web interface on localhost."
    )
    parser.add_argument(
        "--host", default="127.0.0.1", help="Host to bind (default: 127.0.0.1)"
    )
    parser.add_argument(
        "--port", type=int, default=5000, help="Port to bind (default: 5000)"
    )
    parser.add_argument(
        "--downloads-folder",
        type=Path,
        default=DEFAULT_DOWNLOADS_DIR,
        help="Default output folder",
    )
    parser.add_argument(
        "--debug", action="store_true", help="Enable Flask debug mode"
    )
    parser.add_argument(
        "--no-auto-update",
        action="store_true",
        help="Disable automatic yt-dlp update check",
    )
    args = parser.parse_args()

    settings = load_settings()
    DEFAULT_DOWNLOADS_DIR = args.downloads_folder or Path(
        settings.get("output_dir", str(DEFAULT_DOWNLOADS_DIR))
    )

    log.info("Starting YouTube Downloader web server at http://%s:%d/", args.host, args.port)
    if not check_ffmpeg():
        log.warning("ffmpeg not found - merge, MP3, metadata, and subtitles limited")

    if not args.no_auto_update and settings.get("auto_update_yt_dlp", True):
        check_yt_dlp_update()

    # Load persistent history into memory
    with JOBS_LOCK:
        for entry in load_history():
            JOBS[entry["job_id"]] = entry

    # Auto-open browser is handled by the .bat launcher on Windows.
    # If running manually, open http://127.0.0.1:5000 in your browser.

    app.run(host=args.host, port=args.port, debug=args.debug)


if __name__ == "__main__":
    main()







