"""Optional tkinter GUI for the YouTube downloader."""

from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from youtube_downloader import (
    CONFIG_FILE,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_QUALITY,
    QUALITY_PRESETS,
    _URL_RE,
    check_ffmpeg,
    download,
    load_config,
    save_config,
    __version__,
)


class DownloaderGUI:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(f"YouTube Downloader v{__version__}")
        self.root.geometry("700x520")

        self.cfg = load_config()

        # URL
        ttk.Label(root, text="YouTube URL:").pack(anchor="w", padx=12, pady=(12, 2))
        self.url_var = tk.StringVar(value=self.cfg.get("url", ""))
        ttk.Entry(root, textvariable=self.url_var, width=80).pack(
            padx=12, pady=(0, 8), fill="x"
        )

        # Quality
        ttk.Label(root, text="Quality:").pack(anchor="w", padx=12)
        self.quality_var = tk.StringVar(
            value=self.cfg.get("quality", DEFAULT_QUALITY)
        )
        quality_frame = ttk.Frame(root)
        quality_frame.pack(anchor="w", padx=12, pady=(0, 8))
        for key in QUALITY_PRESETS:
            ttk.Radiobutton(
                quality_frame,
                text=f"{key}  ({QUALITY_PRESETS[key]['description']})",
                variable=self.quality_var,
                value=key,
            ).pack(anchor="w")

        # Output dir
        ttk.Label(root, text="Output folder:").pack(anchor="w", padx=12)
        out_frame = ttk.Frame(root)
        out_frame.pack(anchor="w", padx=12, pady=(0, 8), fill="x")
        self.output_var = tk.StringVar(
            value=self.cfg.get("output_dir", str(DEFAULT_OUTPUT_DIR))
        )
        ttk.Entry(out_frame, textvariable=self.output_var).pack(
            side="left", fill="x", expand=True
        )
        ttk.Button(out_frame, text="Browse", command=self.browse).pack(
            side="left", padx=(6, 0)
        )

        # Options
        opts_frame = ttk.LabelFrame(root, text="Options")
        opts_frame.pack(anchor="w", padx=12, pady=(0, 8), fill="x")

        self.playlist_var = tk.BooleanVar(value=self.cfg.get("playlist", False))
        ttk.Checkbutton(
            opts_frame, text="Download playlist", variable=self.playlist_var
        ).pack(anchor="w", padx=8, pady=2)

        self.metadata_var = tk.BooleanVar(value=self.cfg.get("embed_metadata", False))
        ttk.Checkbutton(
            opts_frame, text="Embed metadata & thumbnail", variable=self.metadata_var
        ).pack(anchor="w", padx=8, pady=2)

        self.subs_var = tk.BooleanVar(value=self.cfg.get("subtitles", False))
        ttk.Checkbutton(
            opts_frame, text="Download subtitles", variable=self.subs_var
        ).pack(anchor="w", padx=8, pady=2)

        subs_lang_frame = ttk.Frame(opts_frame)
        subs_lang_frame.pack(anchor="w", padx=8, pady=2)
        ttk.Label(subs_lang_frame, text="Subtitle language:").pack(side="left")
        self.subs_lang_var = tk.StringVar(value=self.cfg.get("subs_lang", "en"))
        ttk.Entry(subs_lang_frame, textvariable=self.subs_lang_var, width=6).pack(
            side="left", padx=(6, 0)
        )

        self.dry_run_var = tk.BooleanVar(value=self.cfg.get("dry_run", False))
        ttk.Checkbutton(
            opts_frame, text="Dry run (simulate only)", variable=self.dry_run_var
        ).pack(anchor="w", padx=8, pady=2)

        # Cookies / rate limit / max size
        adv_frame = ttk.LabelFrame(root, text="Advanced")
        adv_frame.pack(anchor="w", padx=12, pady=(0, 8), fill="x")

        ttk.Label(adv_frame, text="Cookies file:").pack(anchor="w", padx=8)
        self.cookies_var = tk.StringVar(value=self.cfg.get("cookies", ""))
        cook_frame = ttk.Frame(adv_frame)
        cook_frame.pack(anchor="w", padx=8, pady=(0, 6), fill="x")
        ttk.Entry(cook_frame, textvariable=self.cookies_var).pack(
            side="left", fill="x", expand=True
        )
        ttk.Button(cook_frame, text="Browse", command=self.browse_cookies).pack(
            side="left", padx=(6, 0)
        )

        ttk.Label(adv_frame, text="Rate limit (e.g. 50K, 4.2M):").pack(anchor="w", padx=8)
        self.rate_var = tk.StringVar(value=self.cfg.get("rate_limit", ""))
        ttk.Entry(adv_frame, textvariable=self.rate_var).pack(
            anchor="w", padx=8, pady=(0, 6), fill="x"
        )

        ttk.Label(adv_frame, text="Max file size (e.g. 500M, 2G):").pack(anchor="w", padx=8)
        self.maxsize_var = tk.StringVar(value=self.cfg.get("max_filesize", ""))
        ttk.Entry(adv_frame, textvariable=self.maxsize_var).pack(
            anchor="w", padx=8, pady=(0, 6), fill="x"
        )

        # Buttons
        btn_frame = ttk.Frame(root)
        btn_frame.pack(pady=12)
        ttk.Button(btn_frame, text="Download", command=self.start_download).pack(
            side="left", padx=6
        )
        ttk.Button(btn_frame, text="Save config", command=self.save_cfg).pack(
            side="left", padx=6
        )
        ttk.Button(btn_frame, text="Quit", command=root.quit).pack(side="left", padx=6)

        # Status / log
        self.log_text = tk.Text(root, height=10, state="disabled", wrap="word")
        self.log_text.pack(padx=12, pady=(0, 12), fill="both", expand=True)
        scroll = ttk.Scrollbar(
            root, command=self.log_text.yview
        )
        scroll.pack(side="right", fill="y")
        self.log_text.config(yscrollcommand=scroll.set)

        # ffmpeg notice
        if not check_ffmpeg():
            self.log("Note: ffmpeg not found - merge, MP3, metadata, and subtitles limited.")

    def log(self, msg: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", msg + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def browse(self) -> None:
        d = filedialog.askdirectory(initialdir=self.output_var.get())
        if d:
            self.output_var.set(d)

    def browse_cookies(self) -> None:
        f = filedialog.askopenfilename(
            title="Select cookies.txt",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
        )
        if f:
            self.cookies_var.set(f)

    def save_cfg(self) -> None:
        cfg = {
            "url": self.url_var.get(),
            "quality": self.quality_var.get(),
            "output_dir": self.output_var.get(),
            "playlist": self.playlist_var.get(),
            "embed_metadata": self.metadata_var.get(),
            "subtitles": self.subs_var.get(),
            "subs_lang": self.subs_lang_var.get(),
            "cookies": self.cookies_var.get(),
            "rate_limit": self.rate_var.get(),
            "max_filesize": self.maxsize_var.get(),
            "dry_run": self.dry_run_var.get(),
        }
        save_config(cfg)
        self.log("Config saved to " + str(CONFIG_FILE))
        messagebox.showinfo("Config", "Settings saved.")

    def start_download(self) -> None:
        url = self.url_var.get().strip()
        if not url:
            messagebox.showerror("Error", "Please enter a YouTube URL.")
            return
        if not _URL_RE.match(url):
            messagebox.showerror("Error", "Invalid URL.")
            return

        output_dir = Path(self.output_var.get())
        try:
            output_dir.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            messagebox.showerror("Error", f"Cannot create output folder: {e}")
            return

        self.log(f"Starting download: {url}")
        self.log(f"Quality: {self.quality_var.get()}")
        self.log(f"Output: {output_dir.resolve()}")

        try:
            download(
                url=url,
                quality=self.quality_var.get(),
                output_dir=output_dir,
                playlist=self.playlist_var.get(),
                embed_metadata=self.metadata_var.get(),
                subtitles=self.subs_var.get(),
                subs_lang=self.subs_lang_var.get(),
                cookies=self.cookies_var.get() or None,
                rate_limit=self.rate_var.get() or None,
                max_filesize=self.maxsize_var.get() or None,
                dry_run=self.dry_run_var.get(),
            )
            self.log("Download complete.")
            messagebox.showinfo("Done", "Download finished successfully.")
        except Exception as e:  # noqa: BLE001
            self.log(f"Error: {e}")
            messagebox.showerror("Error", str(e))


def launch_gui() -> None:
    root = tk.Tk()
    DownloaderGUI(root)
    root.mainloop()
