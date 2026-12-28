#!/usr/bin/env python3
"""
YouTube Video & Audio Downloader  v3.0
=======================================
Easy video/audio downloads with multiple quality options, playlist support,
metadata embedding, subtitles, config file, batch mode, and logging.

Requirements:
    pip install -r requirements.txt
    (Recommended:)
    sudo apt install ffmpeg   # or brew install ffmpeg / choco install ffmpeg

Usage:
    python youtube_downloader.py <URL> [options]
    python youtube_downloader.py --batch-file urls.txt --quality 720p
"""

import argparse
import json
import logging
import re
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

try:
    import yt_dlp
except ImportError:
    print("Error: 'yt-dlp' is not installed. Install it with:")
    print("    pip install -r requirements.txt")
    sys.exit(1)


__version__ = "3.0.0"

CONFIG_FILE = Path.home() / ".youtube_downloader.json"
DEFAULT_OUTPUT_DIR = Path.home() / "Downloads" / "YouTube"
DEFAULT_QUALITY = "best"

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
    format="%(levelname)s: %(message)s",
)
log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

def load_config(path: str | Path | None = None) -> dict:
    config_path = Path(path) if path else CONFIG_FILE
    if config_path.exists():
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            log.warning("Could not read config file %s: %s", config_path, e)
    return {}


def save_config(cfg: dict, path: str | Path | None = None) -> None:
    config_path = Path(path) if path else CONFIG_FILE
    try:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except OSError as e:
        log.warning("Could not write config file %s: %s", config_path, e)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def check_ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None


def check_yt_dlp_update() -> None:
    """Warn if yt-dlp looks outdated (best-effort, no network required)."""
    try:
        import importlib.metadata as md
        version = md.version("yt-dlp")
        log.info("yt-dlp version: %s", version)
    except Exception:  # noqa: BLE001
        pass


def progress_hook(d):
    if d["status"] == "downloading":
        total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
        downloaded = d.get("downloaded_bytes", 0)
        percent = (downloaded / total * 100) if total else 0.0
        speed = d.get("speed", 0)
        eta = d.get("eta", 0)
        speed_str = f"{speed / 1024 / 1024:.1f} MB/s" if speed else "N/A"
        eta_str = f"{eta}s" if eta else "N/A"
        print(
            f"\r  {percent:6.2f}%  {downloaded / 1024 / 1024:8.2f} MB / "
            f"{total / 1024 / 1024:8.2f} MB  @ {speed_str:>9}  ETA {eta_str:>5}",
            end="",
            flush=True,
        )
    elif d["status"] == "finished":
        print()
        print("  Download complete. Processing...")


def build_ydl_opts(
    quality_key: str,
    output_dir: Path,
    audio_only: bool = False,
    playlist: bool = False,
    embed_metadata: bool = False,
    subtitles: bool = False,
    subs_lang: str = "en",
    cookies: str | None = None,
    cookies_from_browser: str | None = None,
    rate_limit: str | None = None,
    max_filesize: str | None = None,
    outtmpl: str | None = None,
    dry_run: bool = False,
    log_file: str | None = None,
    show_progress: bool = True,
):
    preset = QUALITY_PRESETS[quality_key]

    if outtmpl is None:
        outtmpl = str(output_dir / "%(title)s.%(ext)s")

    opts = {
        "format": preset["format"],
        "outtmpl": outtmpl,
        "noplaylist": not playlist,
        "ignoreerrors": playlist,  # skip unavailable videos in playlists
        "retries": 5,
        "fragment_retries": 5,
        "concurrent_fragment_downloads": 5,
    }

    if show_progress:
        opts["progress_hooks"] = [progress_hook]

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
    if log_file:
        opts["logtostderr"] = False
        opts["logfile"] = log_file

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
                "preferredformat": "mp4",
            }
        )

    if embed_metadata:
        if check_ffmpeg():
            postprocessors.append(
                {
                    "key": "FFmpegMetadata",
                    "add_metadata": True,
                }
            )
            postprocessors.append(
                {
                    "key": "EmbedThumbnail",
                }
            )
            opts["writethumbnail"] = True
        else:
            log.warning(
                "embed_metadata requested but ffmpeg not found - skipping metadata embedding"
            )

    if subtitles:
        opts["writesubtitles"] = True
        opts["subtitleslangs"] = [subs_lang]
        if check_ffmpeg():
            opts["embedsubtitles"] = True
        else:
            log.warning(
                "subtitles requested but ffmpeg not found - subtitles will not be embedded"
            )

    if postprocessors:
        opts["postprocessors"] = postprocessors

    return opts


def list_qualities() -> None:
    print("\nAvailable quality options:\n")
    for key, preset in QUALITY_PRESETS.items():
        marker = " (default)" if key == DEFAULT_QUALITY else ""
        print(f"  {key:10s} - {preset['description']}{marker}")
    print()


def download(
    url: str,
    quality: str = DEFAULT_QUALITY,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    playlist: bool = False,
    embed_metadata: bool = False,
    subtitles: bool = False,
    subs_lang: str = "en",
    cookies: str | None = None,
    cookies_from_browser: str | None = None,
    rate_limit: str | None = None,
    max_filesize: str | None = None,
    outtmpl: str | None = None,
    dry_run: bool = False,
    log_file: str | None = None,
    show_progress: bool = True,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    if not _URL_RE.match(url):
        raise ValueError(f"Invalid URL: {url!r}")

    if not dry_run and not check_ffmpeg():
        log.warning(
            "ffmpeg not found - audio/video merge, MP3 conversion, metadata, "
            "and subtitles will be disabled or limited."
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
        log_file=log_file,
        show_progress=show_progress,
    )

    mode = "DRY RUN (simulation)" if dry_run else "download"
    log.info("URL: %s", url)
    log.info("Quality: %s (%s)", quality, QUALITY_PRESETS[quality]["description"])
    log.info("Output: %s", output_dir.resolve())
    log.info("Mode: %s", mode)
    print()

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([url])
    if not dry_run:
        log.info("Saved to: %s", output_dir.resolve())
    else:
        log.info("Simulation complete (no files were written).")


def download_batch(
    urls: list[str],
    quality: str = DEFAULT_QUALITY,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    playlist: bool = False,
    embed_metadata: bool = False,
    subtitles: bool = False,
    subs_lang: str = "en",
    cookies: str | None = None,
    cookies_from_browser: str | None = None,
    rate_limit: str | None = None,
    max_filesize: str | None = None,
    outtmpl: str | None = None,
    dry_run: bool = False,
    log_file: str | None = None,
    max_concurrent: int = 1,
) -> list[tuple[str, bool, str | None]]:
    """Download multiple URLs, optionally in parallel.

    Returns a list of (url, ok, error) tuples. Callers decide how to handle
    failures; this function never calls sys.exit().
    """
    output_dir.mkdir(parents=True, exist_ok=True)

    if max_concurrent < 1:
        max_concurrent = 1

    log.info("Batch download: %d URL(s), max_concurrent=%d", len(urls), max_concurrent)

    # Suppress per-download progress bars when running concurrently to avoid
    # garbled terminal output from interleaved carriage-return lines.
    show_progress = max_concurrent <= 1 or dry_run

    results: list[tuple[str, bool, str | None]] = []

    def _one(url: str) -> tuple[str, bool, str | None]:
        try:
            download(
                url=url,
                quality=quality,
                output_dir=output_dir,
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
                log_file=log_file,
                show_progress=show_progress,
            )
            return url, True, None
        except Exception as e:  # noqa: BLE001
            return url, False, str(e)

    if max_concurrent > 1 and not dry_run:
        with ThreadPoolExecutor(max_workers=max_concurrent) as pool:
            futures = {pool.submit(_one, u): u for u in urls}
            for future in as_completed(futures):
                results.append(future.result())
    else:
        for url in urls:
            results.append(_one(url))

    # Summary
    failures = [(u, e) for u, ok, e in results if not ok]
    log.info("Batch complete: %d succeeded, %d failed", len(results) - len(failures), len(failures))
    for url, err in failures:
        log.error("Failed: %s -> %s", url, err)

    return results


def read_urls_from_file(path: Path) -> list[str]:
    urls: list[str] = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if not _URL_RE.match(line):
                log.warning("Skipping invalid URL in %s: %r", path, line)
                continue
            urls.append(line)
    return urls


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Download YouTube videos and audio with multiple quality options.",
        epilog=(
            "Examples:\n"
            "  python youtube_downloader.py https://youtu.be/xxxxx --quality 720p\n"
            "  python youtube_downloader.py https://youtube.com/playlist?list=xxxx --playlist --quality 1080p\n"
            "  python youtube_downloader.py https://youtu.be/xxxxx --quality audio --embed-metadata --subtitles\n"
            "  python youtube_downloader.py --batch-file urls.txt --quality 720p --max-concurrent 3\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("url", nargs="?", help="YouTube video or playlist URL")
    parser.add_argument(
        "--config-file",
        help="Path to a custom config JSON file (default: ~/.youtube_downloader.json)",
    )
    parser.add_argument(
        "--batch-file",
        type=Path,
        help="Path to a text file with one URL per line (lines starting with # are ignored)",
    )
    parser.add_argument(
        "-q", "--quality",
        choices=list(QUALITY_PRESETS.keys()),
        default=None,
        help="Download quality (default: best)",
    )
    parser.add_argument(
        "-o", "--output",
        type=Path,
        default=None,
        help="Output directory (default: ~/Downloads/YouTube)",
    )
    parser.add_argument(
        "--playlist",
        action="store_true",
        help="Download entire playlist instead of a single video",
    )
    parser.add_argument(
        "--embed-metadata",
        action="store_true",
        help="Embed title, thumbnail, and metadata into the file",
    )
    parser.add_argument(
        "--subtitles",
        action="store_true",
        help="Download and embed subtitles",
    )
    parser.add_argument(
        "--subs-lang",
        default=None,
        help="Subtitle language code (default: en)",
    )
    parser.add_argument(
        "--cookies",
        help="Path to a cookies.txt file for age-restricted or private videos",
    )
    parser.add_argument(
        "--cookies-from-browser",
        help="Extract cookies from a browser (e.g. chrome, firefox, edge, safari)",
    )
    parser.add_argument(
        "--rate-limit",
        help="Download rate limit (e.g. 50K, 4.2M)",
    )
    parser.add_argument(
        "--max-filesize",
        help="Maximum file size (e.g. 500M, 2G)",
    )
    parser.add_argument(
        "--outtmpl",
        help="Custom output filename template (yt-dlp format)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate the download without saving any file",
    )
    parser.add_argument(
        "--list-qualities",
        action="store_true",
        help="List available quality options and exit",
    )
    parser.add_argument(
        "--save-config",
        action="store_true",
        help="Save current CLI options as defaults in the config file",
    )
    parser.add_argument(
        "--max-concurrent",
        type=int,
        default=1,
        help="Number of concurrent downloads for batch mode (default: 1)",
    )
    parser.add_argument(
        "--log-file",
        help="Also write Python logs to this file",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def setup_logging(log_file: str | None) -> None:
    """Attach a file handler if requested."""
    if not log_file:
        return
    try:
        handler = logging.FileHandler(log_file, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
        logging.getLogger().addHandler(handler)
    except OSError as e:
        log.warning("Could not open log file %s: %s", log_file, e)


def main_cli() -> None:
    parser = build_cli_parser()
    args = parser.parse_args()

    if args.list_qualities:
        list_qualities()
        return

    setup_logging(args.log_file)
    check_yt_dlp_update()

    # Load config defaults, CLI overrides them
    config_path = args.config_file
    cfg = load_config(config_path)
    quality = args.quality or cfg.get("quality") or DEFAULT_QUALITY
    output_dir = args.output or Path(cfg.get("output_dir") or str(DEFAULT_OUTPUT_DIR))
    subs_lang = args.subs_lang or cfg.get("subs_lang") or "en"
    cookies = args.cookies or cfg.get("cookies")
    cookies_from_browser = args.cookies_from_browser or cfg.get("cookies_from_browser")

    # Batch mode
    if args.batch_file:
        if not args.batch_file.exists():
            log.error("Batch file not found: %s", args.batch_file)
            sys.exit(1)
        urls = read_urls_from_file(args.batch_file)
        if not urls:
            log.error("No valid URLs found in %s", args.batch_file)
            sys.exit(1)
        results = download_batch(
            urls=urls,
            quality=quality,
            output_dir=output_dir,
            playlist=args.playlist or cfg.get("playlist", False),
            embed_metadata=args.embed_metadata or cfg.get("embed_metadata", False),
            subtitles=args.subtitles or cfg.get("subtitles", False),
            subs_lang=subs_lang,
            cookies=cookies,
            cookies_from_browser=cookies_from_browser,
            rate_limit=args.rate_limit or cfg.get("rate_limit"),
            max_filesize=args.max_filesize or cfg.get("max_filesize"),
            outtmpl=args.outtmpl or cfg.get("outtmpl"),
            dry_run=args.dry_run or cfg.get("dry_run", False),
            log_file=args.log_file,
            max_concurrent=args.max_concurrent,
        )
        failures = [r for r in results if not r[1]]
        if failures:
            sys.exit(1)
        if args.save_config:
            save_config({
                "quality": quality,
                "output_dir": str(output_dir),
                "playlist": args.playlist,
                "embed_metadata": args.embed_metadata,
                "subtitles": args.subtitles,
                "subs_lang": subs_lang,
                "cookies": cookies,
                "cookies_from_browser": cookies_from_browser,
                "rate_limit": args.rate_limit,
                "max_filesize": args.max_filesize,
                "outtmpl": args.outtmpl,
                "dry_run": args.dry_run,
            }, path=config_path)
            log.info("Config saved to %s", config_path or CONFIG_FILE)
        return

    if not args.url:
        parser.error("the following arguments are required: url")

    try:
        download(
            url=args.url,
            quality=quality,
            output_dir=output_dir,
            playlist=args.playlist or cfg.get("playlist", False),
            embed_metadata=args.embed_metadata or cfg.get("embed_metadata", False),
            subtitles=args.subtitles or cfg.get("subtitles", False),
            subs_lang=subs_lang,
            cookies=cookies,
            cookies_from_browser=cookies_from_browser,
            rate_limit=args.rate_limit or cfg.get("rate_limit"),
            max_filesize=args.max_filesize or cfg.get("max_filesize"),
            outtmpl=args.outtmpl or cfg.get("outtmpl"),
            dry_run=args.dry_run or cfg.get("dry_run", False),
            log_file=args.log_file,
        )
    except ValueError as e:
        log.error("%s", e)
        sys.exit(1)
    except yt_dlp.utils.DownloadError as e:
        log.error("Download failed: %s", e)
        sys.exit(1)
    except Exception as e:  # noqa: BLE001
        log.exception("Unexpected error: %s", e)
        sys.exit(1)

    if args.save_config:
        save_config({
            "quality": quality,
            "output_dir": str(output_dir),
            "playlist": args.playlist,
            "embed_metadata": args.embed_metadata,
            "subtitles": args.subtitles,
            "subs_lang": subs_lang,
            "cookies": cookies,
            "cookies_from_browser": cookies_from_browser,
            "rate_limit": args.rate_limit,
            "max_filesize": args.max_filesize,
            "outtmpl": args.outtmpl,
            "dry_run": args.dry_run,
        }, path=config_path)
        log.info("Config saved to %s", config_path or CONFIG_FILE)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    main_cli()
