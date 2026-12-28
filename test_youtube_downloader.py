"""Unit tests for youtube_downloader.py (stdlib only)."""

import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

# ---------------------------------------------------------------------------
# Stub out yt_dlp so the module can be imported without it installed.
# ---------------------------------------------------------------------------
yt_dlp_stub = types.ModuleType("yt_dlp")
yt_dlp_stub.utils = types.ModuleType("yt_dlp.utils")


class DownloadError(Exception):
    pass


yt_dlp_stub.utils.DownloadError = DownloadError
sys.modules["yt_dlp"] = yt_dlp_stub
sys.modules["yt_dlp.utils"] = yt_dlp_stub.utils

import shutil  # noqa: E402

from youtube_downloader import (  # noqa: E402
    CONFIG_FILE,
    DEFAULT_QUALITY,
    QUALITY_PRESETS,
    build_ydl_opts,
    check_ffmpeg,
    check_yt_dlp_update,
    download,
    download_batch,
    load_config,
    read_urls_from_file,
    save_config,
    setup_logging,
    _URL_RE,
)


class TestCheckFFmpeg(unittest.TestCase):
    def test_returns_true_when_ffmpeg_present(self):
        with mock.patch.object(shutil, "which", return_value="/usr/bin/ffmpeg"):
            self.assertTrue(check_ffmpeg())

    def test_returns_false_when_ffmpeg_absent(self):
        with mock.patch.object(shutil, "which", return_value=None):
            self.assertFalse(check_ffmpeg())


class TestURLRegex(unittest.TestCase):
    VALID = [
        "https://www.youtube.com/watch?v=abc123",
        "http://youtu.be/abc123",
        "https://m.youtube.com/watch?v=abc123",
    ]
    INVALID = ["not-a-url", "ftp://example.com/file", ""]

    def test_valid_urls(self):
        for url in self.VALID:
            with self.subTest(url=url):
                self.assertIsNotNone(_URL_RE.match(url))

    def test_invalid_urls(self):
        for url in self.INVALID:
            with self.subTest(url=url):
                self.assertIsNone(_URL_RE.match(url))


class TestBuildYdlOpts(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_audio_uses_ffmpeg_extract_audio(self):
        opts = build_ydl_opts("audio", self.tmp, audio_only=True)
        self.assertEqual(opts["format"], "bestaudio/best")
        self.assertTrue(opts["noplaylist"])
        self.assertEqual(opts["retries"], 5)
        pp = opts["postprocessors"]
        self.assertEqual(pp[0]["key"], "FFmpegExtractAudio")
        self.assertEqual(pp[0]["preferredcodec"], "mp3")

    @mock.patch("youtube_downloader.check_ffmpeg", return_value=True)
    def test_video_merges_when_ffmpeg_present(self, _mock_ffmpeg):
        opts = build_ydl_opts("1080p", self.tmp, audio_only=False)
        self.assertEqual(opts["merge_output_format"], "mp4")
        self.assertEqual(opts["postprocessors"][0]["key"], "FFmpegVideoConvertor")

    @mock.patch("youtube_downloader.check_ffmpeg", return_value=False)
    def test_video_no_merge_without_ffmpeg(self, _mock_ffmpeg):
        opts = build_ydl_opts("1080p", self.tmp, audio_only=False)
        self.assertNotIn("merge_output_format", opts)
        self.assertNotIn("postprocessors", opts)

    def test_outtmpl_contains_output_dir(self):
        opts = build_ydl_opts("best", self.tmp)
        self.assertIn(str(self.tmp), opts["outtmpl"])
        self.assertIn("%(title)s.%(ext)s", opts["outtmpl"])


class TestDownloadRejectsInvalidURL(unittest.TestCase):
    def test_invalid_url_raises_value_error(self):
        with self.assertRaises(ValueError) as ctx:
            download("not-a-url")
        self.assertIn("Invalid URL", str(ctx.exception))


class TestQualityPresets(unittest.TestCase):
    def test_default_quality_in_presets(self):
        self.assertIn(DEFAULT_QUALITY, QUALITY_PRESETS)

    def test_all_presets_have_required_keys(self):
        for key, preset in QUALITY_PRESETS.items():
            with self.subTest(key=key):
                self.assertIn("description", preset)
                self.assertIn("format", preset)
                self.assertIn("merge", preset)


class TestBuildYdlOptsCookiesFromBrowser(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_cookies_from_browser_sets_cookiesfrombrowser(self):
        opts = build_ydl_opts(
            "best", self.tmp, cookies_from_browser="chrome"
        )
        self.assertEqual(opts["cookiesfrombrowser"], "chrome")
        self.assertNotIn("cookiefile", opts)

    def test_cookiefile_takes_precedence_over_browser(self):
        opts = build_ydl_opts(
            "best", self.tmp, cookies="/tmp/cookies.txt",
            cookies_from_browser="chrome",
        )
        self.assertEqual(opts["cookiefile"], "/tmp/cookies.txt")
        self.assertNotIn("cookiesfrombrowser", opts)


class TestConfig(unittest.TestCase):
    def setUp(self):
        self.tmpdir = Path(tempfile.mkdtemp())
        self.config_path = self.tmpdir / "test_config.json"

    def test_load_config_returns_empty_dict_when_missing(self):
        result = load_config(self.config_path)
        self.assertEqual(result, {})

    def test_load_config_reads_valid_json(self):
        self.config_path.write_text(json.dumps({"quality": "720p", "playlist": True}))
        result = load_config(self.config_path)
        self.assertEqual(result, {"quality": "720p", "playlist": True})

    def test_load_config_handles_corrupt_json_gracefully(self):
        self.config_path.write_text("{not valid json")
        result = load_config(self.config_path)
        self.assertEqual(result, {})

    def test_save_config_writes_json(self):
        save_config({"quality": "1080p"}, path=self.config_path)
        result = json.loads(self.config_path.read_text())
        self.assertEqual(result, {"quality": "1080p"})

    def test_save_config_creates_parent_directories(self):
        nested = self.tmpdir / "sub" / "deep" / "config.json"
        save_config({"quality": "360p"}, path=nested)
        self.assertTrue(nested.exists())

    def test_save_config_handles_oserror_gracefully(self):
        readonly_dir = self.tmpdir / "readonly"
        readonly_dir.mkdir()
        os.chmod(readonly_dir, 0o444)
        try:
            save_config({"quality": "720p"}, path=readonly_dir / "config.json")
        finally:
            os.chmod(readonly_dir, 0o755)


class TestBuildYdlOptsExtra(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_show_progress_false_omits_progress_hooks(self):
        opts = build_ydl_opts("best", self.tmp, show_progress=False)
        self.assertNotIn("progress_hooks", opts)

    def test_show_progress_true_includes_progress_hooks(self):
        opts = build_ydl_opts("best", self.tmp, show_progress=True)
        self.assertIn("progress_hooks", opts)
        self.assertEqual(len(opts["progress_hooks"]), 1)

    def test_log_file_sets_yt_dlp_logfile(self):
        log_path = self.tmp / "yt-dlp.log"
        opts = build_ydl_opts("best", self.tmp, log_file=str(log_path))
        self.assertEqual(opts["logtostderr"], False)
        self.assertEqual(opts["logfile"], str(log_path))


class TestReadUrlsFromFile(unittest.TestCase):
    def setUp(self):
        self.tmpdir = Path(tempfile.mkdtemp())

    def test_reads_valid_urls_skips_comments_and_blanks(self):
        path = self.tmpdir / "urls.txt"
        path.write_text(
            "https://youtu.be/abc123\n"
            "# this is a comment\n"
            "\n"
            "https://youtu.be/def456\n"
            "   \n"
            "not-a-url\n"
        )
        urls = read_urls_from_file(path)
        self.assertEqual(urls, ["https://youtu.be/abc123", "https://youtu.be/def456"])

    def test_skips_invalid_urls_with_warning(self):
        path = self.tmpdir / "urls.txt"
        path.write_text("https://youtu.be/abc123\nftp://bad.url\n")
        urls = read_urls_from_file(path)
        self.assertEqual(urls, ["https://youtu.be/abc123"])


class TestSetupLogging(unittest.TestCase):
    def setUp(self):
        self.tmpdir = Path(tempfile.mkdtemp())
        self.log_path = self.tmpdir / "app.log"

    def test_setup_logging_creates_file_handler(self):
        setup_logging(str(self.log_path))
        root_logger = __import__("logging").getLogger()
        file_handlers = [
            h for h in root_logger.handlers
            if isinstance(h, __import__("logging").FileHandler)
        ]
        self.assertEqual(len(file_handlers), 1)
        # Clean up
        root_logger.removeHandler(file_handlers[0])

    def test_setup_logging_no_file_is_noop(self):
        # Should not raise
        setup_logging(None)
        setup_logging("")


class TestCheckYtDlpUpdate(unittest.TestCase):
    def test_does_not_crash(self):
        # Best-effort function; should not raise regardless of yt-dlp install state
        check_yt_dlp_update()


class TestDownloadBatch(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    @mock.patch("youtube_downloader.download")
    def test_batch_sequential_all_success(self, mock_download):
        mock_download.return_value = None
        results = download_batch(
            ["https://youtu.be/abc123", "https://youtu.be/def456"],
            output_dir=self.tmp,
            max_concurrent=1,
        )
        self.assertEqual(len(results), 2)
        self.assertTrue(all(ok for _, ok, _ in results))
        self.assertEqual(mock_download.call_count, 2)

    @mock.patch("youtube_downloader.download")
    def test_batch_sequential_mixed_results(self, mock_download):
        def side_effect(**kwargs):
            url = kwargs["url"]
            if url == "https://youtu.be/fail":
                raise Exception("boom")
        mock_download.side_effect = side_effect
        results = download_batch(
            ["https://youtu.be/ok", "https://youtu.be/fail"],
            output_dir=self.tmp,
            max_concurrent=1,
        )
        self.assertEqual(len(results), 2)
        ok_results = [r for r in results if r[1]]
        fail_results = [r for r in results if not r[1]]
        self.assertEqual(len(ok_results), 1)
        self.assertEqual(len(fail_results), 1)
        self.assertEqual(fail_results[0][0], "https://youtu.be/fail")
        self.assertIn("boom", fail_results[0][2])

    @mock.patch("youtube_downloader.download")
    def test_batch_concurrent(self, mock_download):
        mock_download.return_value = None
        results = download_batch(
            ["https://youtu.be/a", "https://youtu.be/b", "https://youtu.be/c"],
            output_dir=self.tmp,
            max_concurrent=3,
        )
        self.assertEqual(len(results), 3)
        self.assertTrue(all(ok for _, ok, _ in results))
        self.assertEqual(mock_download.call_count, 3)

    @mock.patch("youtube_downloader.download")
    def test_batch_disable_progress_when_concurrent(self, mock_download):
        mock_download.return_value = None
        download_batch(
            ["https://youtu.be/a", "https://youtu.be/b"],
            output_dir=self.tmp,
            max_concurrent=2,
        )
        for call in mock_download.call_args_list:
            kwargs = call.kwargs
            self.assertFalse(kwargs.get("show_progress", True))


if __name__ == "__main__":
    unittest.main()
