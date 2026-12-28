# YouTube Video & Audio Downloader

A command-line tool (with optional tkinter GUI) for downloading YouTube videos and audio with multiple quality options, playlist support, metadata embedding, subtitles, batch mode, concurrent downloads, and config-file persistence. Built on [yt-dlp](https://github.com/yt-dlp/yt-dlp).

## Features

- Multiple quality presets: `best`, `1080p`, `720p`, `480p`, `360p`, `audio`
- Playlist downloads (`--playlist`)
- MP3 audio extraction and video+audio merge into MP4 (requires ffmpeg)
- Metadata & thumbnail embedding (`--embed-metadata`, requires ffmpeg)
- Subtitle download and embedding (`--subtitles`, `--subs-lang`, requires ffmpeg for embedding)
- Cookies file (`--cookies`) or browser cookie extraction (`--cookies-from-browser`)
- Rate limiting (`--rate-limit`) and max filesize (`--max-filesize`)
- Custom output filename template (`--outtmpl`)
- Dry run / simulation (`--dry-run`)
- **Batch mode**: download many URLs from a text file (`--batch-file`)
- **Concurrent downloads**: parallel batch downloads (`--max-concurrent`)
- **Log file**: write Python logs to a file (`--log-file`)
- JSON config file with `--save-config` and `--config-file`
- Optional tkinter GUI (`--gui`)
- Live progress indicator with ETA

## Installation

```bash
pip install -r requirements.txt
```

Or install from source:

```bash
pip install .
```

ffmpeg is optional but recommended for audio conversion, quality merges, metadata embedding, and subtitles:

```bash
# Debian/Ubuntu
sudo apt install ffmpeg

# macOS
brew install ffmpeg

# Windows
choco install ffmpeg
```

## Usage (CLI)

```bash
python youtube_downloader.py <URL> [options]
python youtube_downloader.py --gui
python youtube_downloader.py --batch-file urls.txt --quality 720p --max-concurrent 3
```

### Options

| Option | Description |
|--------|-------------|
| `URL` | YouTube video or playlist URL |
| `--gui` | Launch tkinter GUI |
| `--config-file` | Path to a custom config JSON file (default: `~/.youtube_downloader.json`) |
| `--batch-file` | Path to a text file with one URL per line (lines starting with `#` are ignored) |
| `-q, --quality` | Quality: best, 1080p, 720p, 480p, 360p, audio (default: best) |
| `-o, --output` | Output directory (default: `~/Downloads/YouTube`) |
| `--playlist` | Download entire playlist |
| `--embed-metadata` | Embed title, thumbnail, and metadata into the file |
| `--subtitles` | Download and embed subtitles |
| `--subs-lang` | Subtitle language code (default: en) |
| `--cookies` | Path to cookies.txt for age-restricted/private videos |
| `--cookies-from-browser` | Extract cookies from a browser (e.g. chrome, firefox, edge, safari) |
| `--rate-limit` | Download rate limit (e.g. 50K, 4.2M) |
| `--max-filesize` | Maximum file size (e.g. 500M, 2G) |
| `--outtmpl` | Custom output filename template |
| `--dry-run` | Simulate without saving files |
| `--max-concurrent` | Parallel downloads in batch mode (default: 1) |
| `--log-file` | Write Python logs to this file |
| `--list-qualities` | List quality options and exit |
| `--save-config` | Save current options as defaults in config file |
| `--version` | Show version and exit |

### Examples

```bash
# Best quality video + audio
python youtube_downloader.py https://youtu.be/xxxxxx

# 720p MP4 into a custom folder
python youtube_downloader.py https://youtu.be/xxxxxx -q 720p -o ./videos

# MP3 audio only
python youtube_downloader.py https://youtu.be/xxxxxx -q audio

# Entire playlist with metadata and subtitles
python youtube_downloader.py https://youtube.com/playlist?list=xxxx --playlist --embed-metadata --subtitles

# Use cookies from Chrome for age-restricted videos
python youtube_downloader.py https://youtu.be/xxxxxx --cookies-from-browser chrome

# Batch download from a file, 3 at a time
python youtube_downloader.py --batch-file urls.txt --quality 720p --max-concurrent 3

# Save CLI choices as defaults for next time
python youtube_downloader.py https://youtu.be/xxxxxx -q 1080p -o ./videos --save-config

# Use a custom config file
python youtube_downloader.py https://youtu.be/xxxxxx --config-file /path/to/config.json

# Launch GUI
python youtube_downloader.py --gui

# List available qualities
python youtube_downloader.py --list-qualities
```

### Batch file format

Create a text file with one URL per line. Blank lines and lines starting with `#` are ignored. Invalid URLs are skipped with a warning.

```
# My favorite videos
https://youtu.be/abc123
https://youtu.be/def456

# Another batch
https://youtu.be/ghi789
```

## Config file

Options can be persisted in a JSON config file (default: `~/.youtube_downloader.json`). Use `--save-config` to write current CLI choices, or edit the file directly. CLI flags always override config values. Use `--config-file` to specify a different path.

## GUI

Requires tkinter (usually bundled with Python on most systems). Launch with `--gui`. The GUI loads and saves to the same config file.

The GUI code lives in `gui.py` and is only imported when `--gui` is used, so the CLI works without tkinter.

## Usage (Web)

The easiest way to use it on Windows: double-click
`YouTube Downloader Web.bat`. It checks for Python, installs
`flask` + `yt-dlp` if needed, starts the server at
`http://localhost:5000`, and opens your browser automatically.

Or run directly:

```bash
python web_downloader.py
python web_downloader.py --port 8080
```

Web features:
- Browser-based interface (no terminal needed after launch)
- Auto-opens your browser on startup
- Dark mode toggle (persisted)
- Download history saved to `history.json` (survives restarts)
- Persistent settings in `settings.json`
- Resume partial downloads (`--resume` / checked by default)
- Retry failed downloads from the history table
- Open output folder in Explorer
- yt-dlp auto-update check

## Project layout

```
youtube_downloader.py   # main CLI + core download logic
web_downloader.py       # Flask web app (localhost GUI)
YouTube Downloader Web.bat  # Windows double-click launcher
gui.py                  # optional tkinter GUI (imported lazily)
test_youtube_downloader.py  # unit tests (stdlib unittest)
pyproject.toml          # packaging metadata
requirements.txt        # Python dependencies (flask, yt-dlp)
.gitignore              # excludes __pycache__, .pyc, settings.json, history.json
README.md               # this file
```

## Running tests

```bash
python3 -m unittest test_youtube_downloader -v
```

## License

MIT