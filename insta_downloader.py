import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import yt_dlp


def get_app_dir() -> Path:
    """Return the base directory for script or PyInstaller frozen execution."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def find_ffmpeg() -> str | None:
    """Locate ffmpeg.exe in PATH, common directories, or WinGet packages."""
    found = shutil.which("ffmpeg")
    if found:
        return found

    local_app_data = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        Path(local_app_data) / "Microsoft" / "WinGet" / "Packages",
        Path("C:/ffmpeg/bin"),
        Path("C:/Program Files/ffmpeg/bin"),
    ]
    for base in candidates:
        if not base.exists():
            continue
        if base.name == "bin" and (base / "ffmpeg.exe").is_file():
            return str(base / "ffmpeg.exe")
        for exe_path in base.rglob("ffmpeg.exe"):
            if exe_path.is_file():
                return str(exe_path)
    return None


def validate_instagram_url(url: str) -> str | None:
    """Normalize and validate an Instagram post/reel/story URL."""
    cleaned = url.strip()
    if not cleaned:
        return None
    if not re.match(r"^https?://", cleaned, re.IGNORECASE):
        cleaned = "https://" + cleaned
    pattern = re.compile(
        r"^https?://(www\.)?instagram\.com/(p|reel|reels|tv|stories)/[^/?#\s]+",
        re.IGNORECASE,
    )
    if not pattern.match(cleaned):
        return None
    return cleaned


class _YtDlpLogger:
    """Forward yt-dlp logs to the UI log queue."""

    def __init__(self, log_fn):
        self._log_fn = log_fn

    def debug(self, msg: str) -> None:
        if msg.startswith("[debug]"):
            return
        if msg.strip():
            self._log_fn(msg.strip())

    def info(self, msg: str) -> None:
        if msg.strip():
            self._log_fn(msg.strip())

    def warning(self, msg: str) -> None:
        if msg.strip():
            self._log_fn(f"[WARN] {msg.strip()}")

    def error(self, msg: str) -> None:
        if msg.strip():
            self._log_fn(f"[ERROR] {msg.strip()}")


class InstaDownloaderApp:
    """Tkinter desktop GUI for downloading Instagram videos via yt-dlp."""

    COOKIE_OPTIONS = {
        "None (Public posts)": None,
        "Chrome Cookies": ("chrome",),
        "Edge Cookies": ("edge",),
        "Firefox Cookies": ("firefox",),
        "Select cookies.txt file": "file",
    }

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Instagram Video Downloader")
        self.root.geometry("680x540")
        self.root.minsize(580, 460)

        self.app_dir = get_app_dir()
        self.default_output_dir = self.app_dir / "downloads"
        self.default_output_dir.mkdir(parents=True, exist_ok=True)

        self.ffmpeg_path = find_ffmpeg()
        self.ui_queue: queue.Queue = queue.Queue()
        self.is_downloading = False
        self.downloaded_files: list[str] = []

        self.url_var = tk.StringVar()
        self.output_dir_var = tk.StringVar(value=str(self.default_output_dir))
        self.cookie_mode_var = tk.StringVar(value="None (Public posts)")
        self.cookie_file_var = tk.StringVar()
        self.open_after_var = tk.BooleanVar(value=True)
        self.status_var = tk.StringVar(value="Ready - Enter an Instagram URL.")
        self.progress_var = tk.DoubleVar(value=0.0)

        self._setup_style()
        self._build_ui()
        self._poll_queue()

        if self.ffmpeg_path:
            self._append_log(f"FFmpeg detected: {self.ffmpeg_path}")
        else:
            self._append_log("[INFO] FFmpeg not found. Falling back to single-stream MP4 when possible.")

    def _setup_style(self) -> None:
        style = ttk.Style(self.root)
        for theme in ("vista", "winnative", "clam"):
            if theme in style.theme_names():
                style.theme_use(theme)
                break
        default_font = ("Segoe UI", 10)
        self.root.option_add("*Font", default_font)
        style.configure("Title.TLabel", font=("Segoe UI", 13, "bold"))
        style.configure("Sub.TLabel", font=("Segoe UI", 9), foreground="#555555")
        style.configure("Accent.TButton", font=("Segoe UI", 10, "bold"))

    def _build_ui(self) -> None:
        main = ttk.Frame(self.root, padding=16)
        main.pack(fill=tk.BOTH, expand=True)
        main.columnconfigure(0, weight=1)
        main.rowconfigure(5, weight=1)

        # Header
        header = ttk.Frame(main)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        ttk.Label(header, text="Instagram Video Downloader", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            header,
            text="Download Instagram Reels (/reel/) and Posts (/p/) as best quality MP4.",
            style="Sub.TLabel",
        ).pack(anchor="w", pady=(2, 0))

        # URL Input Section
        url_frame = ttk.LabelFrame(main, text=" Post URL ", padding=10)
        url_frame.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        url_frame.columnconfigure(0, weight=1)

        self.url_entry = ttk.Entry(url_frame, textvariable=self.url_var)
        self.url_entry.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.url_entry.bind("<Return>", lambda _e: self.start_download())

        ttk.Button(url_frame, text="Paste", command=self._paste_url, width=8).grid(
            row=0, column=1, padx=(0, 4)
        )
        ttk.Button(url_frame, text="Clear", command=lambda: self.url_var.set(""), width=7).grid(
            row=0, column=2
        )

        # Output & Options Section
        opt_frame = ttk.LabelFrame(main, text=" Settings ", padding=10)
        opt_frame.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        opt_frame.columnconfigure(1, weight=1)

        ttk.Label(opt_frame, text="Save Folder:").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=3)
        ttk.Entry(opt_frame, textvariable=self.output_dir_var).grid(
            row=0, column=1, sticky="ew", padx=(0, 6), pady=3
        )
        ttk.Button(opt_frame, text="Browse", command=self._choose_dir, width=9).grid(
            row=0, column=2, padx=(0, 4), pady=3
        )
        ttk.Button(opt_frame, text="Open", command=self._open_output_dir, width=7).grid(
            row=0, column=3, pady=3
        )

        ttk.Label(opt_frame, text="Login/Cookies:").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=3)
        cookie_combo = ttk.Combobox(
            opt_frame,
            textvariable=self.cookie_mode_var,
            values=list(self.COOKIE_OPTIONS.keys()),
            state="readonly",
        )
        cookie_combo.grid(row=1, column=1, sticky="ew", padx=(0, 6), pady=3)
        cookie_combo.bind("<<ComboboxSelected>>", self._on_cookie_mode_changed)

        ttk.Checkbutton(
            opt_frame,
            text="Open folder when done",
            variable=self.open_after_var,
        ).grid(row=1, column=2, columnspan=2, sticky="w", pady=3)

        # Optional cookies.txt row
        self.cookie_file_row = ttk.Frame(opt_frame)
        self.cookie_file_row.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(4, 0))
        self.cookie_file_row.columnconfigure(1, weight=1)
        ttk.Label(self.cookie_file_row, text="Cookie File:").grid(row=0, column=0, sticky="w", padx=(0, 8))
        ttk.Entry(self.cookie_file_row, textvariable=self.cookie_file_var).grid(
            row=0, column=1, sticky="ew", padx=(0, 6)
        )
        ttk.Button(self.cookie_file_row, text="Browse File", command=self._choose_cookie_file, width=11).grid(
            row=0, column=2
        )
        self.cookie_file_row.grid_remove()

        # Download Button
        action_frame = ttk.Frame(main)
        action_frame.grid(row=3, column=0, sticky="ew", pady=(0, 10))
        action_frame.columnconfigure(0, weight=1)

        self.download_btn = ttk.Button(
            action_frame,
            text="Download Video",
            style="Accent.TButton",
            command=self.start_download,
        )
        self.download_btn.grid(row=0, column=0, sticky="ew", ipady=6)

        # Progress Bar
        prog_frame = ttk.Frame(main)
        prog_frame.grid(row=4, column=0, sticky="ew", pady=(0, 8))
        prog_frame.columnconfigure(0, weight=1)

        self.progress_bar = ttk.Progressbar(
            prog_frame,
            variable=self.progress_var,
            maximum=100.0,
            mode="determinate",
        )
        self.progress_bar.grid(row=0, column=0, sticky="ew")
        ttk.Label(prog_frame, textvariable=self.status_var, style="Sub.TLabel").grid(
            row=1, column=0, sticky="w", pady=(4, 0)
        )

        # Log Output
        log_frame = ttk.LabelFrame(main, text=" Activity Log ", padding=8)
        log_frame.grid(row=5, column=0, sticky="nsew")
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)

        self.log_text = tk.Text(
            log_frame,
            height=10,
            wrap=tk.WORD,
            state=tk.DISABLED,
            font=("Consolas", 9),
            bg="#FAFAFA",
            relief=tk.FLAT,
        )
        self.log_text.grid(row=0, column=0, sticky="nsew")

        scrollbar = ttk.Scrollbar(log_frame, orient=tk.VERTICAL, command=self.log_text.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.log_text.configure(yscrollcommand=scrollbar.set)

    def _on_cookie_mode_changed(self, _event=None) -> None:
        if self.COOKIE_OPTIONS.get(self.cookie_mode_var.get()) == "file":
            self.cookie_file_row.grid()
        else:
            self.cookie_file_row.grid_remove()

    def _paste_url(self) -> None:
        try:
            clip = self.root.clipboard_get().strip()
        except tk.TclError:
            clip = ""
        if clip:
            self.url_var.set(clip)

    def _choose_dir(self) -> None:
        selected = filedialog.askdirectory(initialdir=self.output_dir_var.get() or str(self.default_output_dir))
        if selected:
            self.output_dir_var.set(selected)

    def _choose_cookie_file(self) -> None:
        selected = filedialog.askopenfilename(
            title="Select cookies.txt",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
        )
        if selected:
            self.cookie_file_var.set(selected)

    def _open_output_dir(self) -> None:
        target = Path(self.output_dir_var.get().strip() or str(self.default_output_dir))
        target.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(target))
        except OSError:
            subprocess.Popen(["explorer", str(target)])

    def _append_log(self, text: str) -> None:
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.insert(tk.END, text + "\n")
        self.log_text.see(tk.END)
        self.log_text.configure(state=tk.DISABLED)

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                if kind == "log":
                    self._append_log(payload)
                elif kind == "status":
                    self.status_var.set(payload)
                elif kind == "progress":
                    self.progress_var.set(payload)
                elif kind == "done":
                    self._on_download_finished(payload)
                elif kind == "error":
                    self._on_download_error(payload)
        except queue.Empty:
            pass
        finally:
            self.root.after(100, self._poll_queue)

    def start_download(self) -> None:
        if self.is_downloading:
            return

        url = validate_instagram_url(self.url_var.get())
        if not url:
            messagebox.showwarning(
                "Invalid URL",
                "Please enter a valid Instagram URL.\nExample: https://www.instagram.com/p/DgWRXGsyCWb/",
            )
            return

        output_dir = Path(self.output_dir_var.get().strip() or str(self.default_output_dir))
        try:
            output_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            messagebox.showerror("Folder Error", f"Could not create output folder:\n{exc}")
            return

        cookie_choice = self.COOKIE_OPTIONS.get(self.cookie_mode_var.get())
        cookie_file = self.cookie_file_var.get().strip()
        if cookie_choice == "file" and (not cookie_file or not Path(cookie_file).is_file()):
            messagebox.showwarning("Cookie File Required", "Please select a valid cookies.txt file.")
            return

        self.is_downloading = True
        self.downloaded_files.clear()
        self.download_btn.configure(state=tk.DISABLED)
        self.progress_var.set(0.0)
        self.status_var.set("Fetching post metadata...")
        self._append_log("=" * 56)
        self._append_log(f"Target URL: {url}")
        self._append_log(f"Save Folder: {output_dir}")

        worker = threading.Thread(
            target=self._download_worker,
            args=(url, output_dir, cookie_choice, cookie_file),
            daemon=True,
        )
        worker.start()

    def _download_worker(self, url: str, output_dir: Path, cookie_choice, cookie_file: str) -> None:
        def post_log(msg: str) -> None:
            self.ui_queue.put(("log", msg))

        def progress_hook(d: dict) -> None:
            status = d.get("status")
            if status == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                downloaded = d.get("downloaded_bytes") or 0
                if total > 0:
                    pct = min(100.0, downloaded * 100.0 / total)
                    self.ui_queue.put(("progress", pct))
                    self.ui_queue.put(("status", f"Downloading... {pct:.1f}%"))
                else:
                    self.ui_queue.put(("status", f"Downloading... ({downloaded // 1024} KB)"))
            elif status == "finished":
                filepath = d.get("filename")
                if filepath:
                    self.downloaded_files.append(filepath)
                self.ui_queue.put(("progress", 100.0))
                self.ui_queue.put(("status", "Post-processing (merging)..."))

        def postprocessor_hook(d: dict) -> None:
            if d.get("status") == "finished":
                filepath = d.get("info_dict", {}).get("filepath")
                if filepath and filepath not in self.downloaded_files:
                    self.downloaded_files.append(filepath)

        ydl_opts: dict = {
            "outtmpl": str(output_dir / "%(uploader|instagram)s_%(id)s_%(autonumber)s.%(ext)s"),
            "format": "bv*+ba/b",
            "merge_output_format": "mp4",
            "noplaylist": False,
            "quiet": True,
            "no_warnings": False,
            "logger": _YtDlpLogger(post_log),
            "progress_hooks": [progress_hook],
            "postprocessor_hooks": [postprocessor_hook],
        }

        if self.ffmpeg_path:
            ydl_opts["ffmpeg_location"] = str(Path(self.ffmpeg_path).parent)

        if isinstance(cookie_choice, tuple):
            ydl_opts["cookiesfrombrowser"] = cookie_choice
        elif cookie_choice == "file":
            ydl_opts["cookiefile"] = cookie_file

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
            title = ""
            if isinstance(info, dict):
                title = info.get("title") or info.get("id") or ""
            self.ui_queue.put(("done", title))
        except Exception as exc:
            self.ui_queue.put(("error", str(exc)))

    def _on_download_finished(self, title: str) -> None:
        self.is_downloading = False
        self.download_btn.configure(state=tk.NORMAL)
        self.progress_var.set(100.0)
        self.status_var.set("Download complete!")
        if title:
            self._append_log(f"Completed: {title}")
        self._append_log("Saved successfully.")
        if self.open_after_var.get():
            self._open_output_dir()
        messagebox.showinfo("Complete", "Video download completed successfully.")

    def _on_download_error(self, err_msg: str) -> None:
        self.is_downloading = False
        self.download_btn.configure(state=tk.NORMAL)
        self.status_var.set("Download failed - check activity log.")
        self._append_log(f"[FAILED] {err_msg}")

        hint = ""
        lowered = err_msg.lower()
        if "login" in lowered or "cookie" in lowered or "rate-limit" in lowered or "401" in lowered:
            hint = (
                "\n\n[Tip] Instagram requested login or rate-limited the request.\n"
                "Try selecting Chrome/Edge cookies or a cookies.txt file.\n"
                "(If browser cookie extraction fails while the browser is open, close the browser and retry.)"
            )
        elif "no video formats" in lowered:
            hint = (
                "\n\n[Tip] This post may contain only images or require login to view video formats."
            )

        messagebox.showerror("Download Failed", f"An error occurred during download:\n{err_msg}{hint}")


def main() -> None:
    root = tk.Tk()
    InstaDownloaderApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
