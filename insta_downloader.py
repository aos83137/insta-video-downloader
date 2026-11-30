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
    """실행 환경(스크립트 또는 PyInstaller exe)에 맞는 기본 폴더를 반환합니다."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def find_ffmpeg() -> str | None:
    """PATH 및 WinGet 설치 경로에서 ffmpeg.exe 위치를 찾습니다."""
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
    """Instagram 게시물/릴스/스토리 URL 형식을 정규화하고 검증합니다."""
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
    """yt-dlp 내부 로그를 UI 큐로 전달하는 로거."""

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
            self._log_fn(f"[경고] {msg.strip()}")

    def error(self, msg: str) -> None:
        if msg.strip():
            self._log_fn(f"[오류] {msg.strip()}")


class InstaDownloaderApp:
    """Instagram 동영상 다운로더 Tkinter 윈도우 앱."""

    COOKIE_OPTIONS = {
        "사용 안 함 (공개 게시물)": None,
        "Chrome 쿠키 사용": ("chrome",),
        "Edge 쿠키 사용": ("edge",),
        "Firefox 쿠키 사용": ("firefox",),
        "cookies.txt 파일 지정": "file",
    }

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("인스타그램 동영상 다운로더")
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
        self.cookie_mode_var = tk.StringVar(value="사용 안 함 (공개 게시물)")
        self.cookie_file_var = tk.StringVar()
        self.open_after_var = tk.BooleanVar(value=True)
        self.status_var = tk.StringVar(value="대기 중 — 인스타그램 URL을 입력하세요.")
        self.progress_var = tk.DoubleVar(value=0.0)

        self._setup_style()
        self._build_ui()
        self._poll_queue()

        if self.ffmpeg_path:
            self._append_log(f"FFmpeg 감지됨: {self.ffmpeg_path}")
        else:
            self._append_log("[안내] FFmpeg를 찾지 못했습니다. 단일 스트림 MP4로 저장을 시도합니다.")

    def _setup_style(self) -> None:
        style = ttk.Style(self.root)
        for theme in ("vista", "winnative", "clam"):
            if theme in style.theme_names():
                style.theme_use(theme)
                break
        default_font = ("맑은 고딕", 10)
        self.root.option_add("*Font", default_font)
        style.configure("Title.TLabel", font=("맑은 고딕", 13, "bold"))
        style.configure("Sub.TLabel", font=("맑은 고딕", 9), foreground="#555555")
        style.configure("Accent.TButton", font=("맑은 고딕", 10, "bold"))

    def _build_ui(self) -> None:
        main = ttk.Frame(self.root, padding=16)
        main.pack(fill=tk.BOTH, expand=True)
        main.columnconfigure(0, weight=1)
        main.rowconfigure(5, weight=1)

        # 헤더
        header = ttk.Frame(main)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        ttk.Label(header, text="인스타그램 동영상 다운로더", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            header,
            text="릴스(/reel/) 및 게시물(/p/) 동영상을 최고 화질 MP4로 저장합니다.",
            style="Sub.TLabel",
        ).pack(anchor="w", pady=(2, 0))

        # URL 입력 영역
        url_frame = ttk.LabelFrame(main, text=" 게시물 URL ", padding=10)
        url_frame.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        url_frame.columnconfigure(0, weight=1)

        self.url_entry = ttk.Entry(url_frame, textvariable=self.url_var)
        self.url_entry.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.url_entry.bind("<Return>", lambda _e: self.start_download())

        ttk.Button(url_frame, text="붙여넣기", command=self._paste_url, width=9).grid(
            row=0, column=1, padx=(0, 4)
        )
        ttk.Button(url_frame, text="지우기", command=lambda: self.url_var.set(""), width=7).grid(
            row=0, column=2
        )

        # 저장 폴더 & 옵션 영역
        opt_frame = ttk.LabelFrame(main, text=" 저장 설정 ", padding=10)
        opt_frame.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        opt_frame.columnconfigure(1, weight=1)

        ttk.Label(opt_frame, text="저장 폴더:").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=3)
        ttk.Entry(opt_frame, textvariable=self.output_dir_var).grid(
            row=0, column=1, sticky="ew", padx=(0, 6), pady=3
        )
        ttk.Button(opt_frame, text="폴더 선택", command=self._choose_dir, width=10).grid(
            row=0, column=2, padx=(0, 4), pady=3
        )
        ttk.Button(opt_frame, text="열기", command=self._open_output_dir, width=6).grid(
            row=0, column=3, pady=3
        )

        ttk.Label(opt_frame, text="로그인/쿠키:").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=3)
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
            text="완료 후 폴더 열기",
            variable=self.open_after_var,
        ).grid(row=1, column=2, columnspan=2, sticky="w", pady=3)

        # cookies.txt 선택 행 (필요 시 활성화)
        self.cookie_file_row = ttk.Frame(opt_frame)
        self.cookie_file_row.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(4, 0))
        self.cookie_file_row.columnconfigure(1, weight=1)
        ttk.Label(self.cookie_file_row, text="쿠키 파일:").grid(row=0, column=0, sticky="w", padx=(0, 8))
        ttk.Entry(self.cookie_file_row, textvariable=self.cookie_file_var).grid(
            row=0, column=1, sticky="ew", padx=(0, 6)
        )
        ttk.Button(self.cookie_file_row, text="파일 찾기", command=self._choose_cookie_file, width=10).grid(
            row=0, column=2
        )
        self.cookie_file_row.grid_remove()

        # 실행 버튼
        action_frame = ttk.Frame(main)
        action_frame.grid(row=3, column=0, sticky="ew", pady=(0, 10))
        action_frame.columnconfigure(0, weight=1)

        self.download_btn = ttk.Button(
            action_frame,
            text="동영상 다운로드 시작",
            style="Accent.TButton",
            command=self.start_download,
        )
        self.download_btn.grid(row=0, column=0, sticky="ew", ipady=6)

        # 진행률 표시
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

        # 로그 창
        log_frame = ttk.LabelFrame(main, text=" 진행 로그 ", padding=8)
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
            title="cookies.txt 선택",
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
                "URL 확인",
                "올바른 인스타그램 URL을 입력하세요.\n예: https://www.instagram.com/p/DgWRXGsyCWb/",
            )
            return

        output_dir = Path(self.output_dir_var.get().strip() or str(self.default_output_dir))
        try:
            output_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            messagebox.showerror("폴더 오류", f"저장 폴더를 만들 수 없습니다:\n{exc}")
            return

        cookie_choice = self.COOKIE_OPTIONS.get(self.cookie_mode_var.get())
        cookie_file = self.cookie_file_var.get().strip()
        if cookie_choice == "file" and (not cookie_file or not Path(cookie_file).is_file()):
            messagebox.showwarning("쿠키 파일 확인", "유효한 cookies.txt 파일을 선택하세요.")
            return

        self.is_downloading = True
        self.downloaded_files.clear()
        self.download_btn.configure(state=tk.DISABLED)
        self.progress_var.set(0.0)
        self.status_var.set("게시물 정보를 가져오는 중...")
        self._append_log("=" * 56)
        self._append_log(f"요청 URL: {url}")
        self._append_log(f"저장 위치: {output_dir}")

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
                    self.ui_queue.put(("status", f"다운로드 중... {pct:.1f}%"))
                else:
                    self.ui_queue.put(("status", f"다운로드 중... ({downloaded // 1024} KB)"))
            elif status == "finished":
                filepath = d.get("filename")
                if filepath:
                    self.downloaded_files.append(filepath)
                self.ui_queue.put(("progress", 100.0))
                self.ui_queue.put(("status", "후처리(병합) 중..."))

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
        self.status_var.set("다운로드 완료!")
        if title:
            self._append_log(f"완료: {title}")
        self._append_log("저장이 완료되었습니다.")
        if self.open_after_var.get():
            self._open_output_dir()
        messagebox.showinfo("완료", "동영상 다운로드가 완료되었습니다.")

    def _on_download_error(self, err_msg: str) -> None:
        self.is_downloading = False
        self.download_btn.configure(state=tk.NORMAL)
        self.status_var.set("다운로드 실패 — 로그를 확인하세요.")
        self._append_log(f"[실패] {err_msg}")

        hint = ""
        lowered = err_msg.lower()
        if "login" in lowered or "cookie" in lowered or "rate-limit" in lowered or "401" in lowered:
            hint = "\n\n[팁] 인스타그램이 로그인을 요구하거나 요청 제한이 걸렸습니다.\n'로그인/쿠키'에서 Chrome/Edge를 선택하거나 cookies.txt를 지정해 보세요.\n(브라우저가 열려 있어 쿠키 읽기에 실패하면 브라우저를 잠깐 닫고 재시도하세요.)"
        elif "no video formats" in lowered:
            hint = "\n\n[팁] 해당 게시물에 동영상이 없거나(사진 전용 게시물), 로그인 후 접근 가능한 콘텐츠일 수 있습니다."

        messagebox.showerror("다운로드 실패", f"다운로드 중 오류가 발생했습니다:\n{err_msg}{hint}")


def main() -> None:
    root = tk.Tk()
    InstaDownloaderApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()

