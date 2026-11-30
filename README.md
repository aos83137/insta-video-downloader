# Instagram Video Downloader (Windows GUI)

![Instagram Video Downloader](assets/thumbnail.png)

A lightweight Windows desktop application built with Python (`Tkinter`), `yt-dlp`, and `FFmpeg` to download Instagram posts (`/p/`) and Reels (`/reel/`) in the highest available MP4 quality.

## Features

- **Simple URL Input**: One-click clipboard paste and automatic Instagram URL validation (`/p/`, `/reel/`, `/reels/`, `/tv/`, `/stories/`).
- **Best Quality MP4 Auto-Merge**: Downloads video and audio streams via `yt-dlp` and merges them automatically using `FFmpeg`.
- **Automatic FFmpeg Detection**: Searches system `PATH`, common installation folders, and `WinGet` package directories automatically.
- **Browser Cookie Support**: Works without login for public posts, and supports **Chrome / Edge / Firefox** browser cookies or a `cookies.txt` file when authentication is required.
- **Non-Blocking UI**: Runs downloads in a background thread with a live progress bar and real-time log output.

## Requirements

- Windows 10 / 11
- Python 3.10+ (when running from source)
- [FFmpeg](https://ffmpeg.org/) (`winget install Gyan.FFmpeg` recommended)

## Installation & Usage

### 1. Clone the repository and set up a virtual environment

```powershell
git clone https://github.com/aos83137/insta-video-downloader.git
cd insta-video-downloader

python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
```

### 2. Run the app

```powershell
.\.venv\Scripts\python.exe insta_downloader.py
```

Or double-click `run_app.bat`.

### 3. Build a standalone Windows executable (`.exe`)

```powershell
.\.venv\Scripts\pyinstaller.exe --noconfirm --onefile --windowed --name InstaDownloader insta_downloader.py
```

The compiled executable will be created at `dist\InstaDownloader.exe`.

## Notes & Disclaimer

- This tool is intended **for personal learning and backing up content you own or have permission to download**.
- Do not use this software for unauthorized redistribution, copyright infringement, or automated bulk scraping that violates Instagram's Terms of Service.
- When using browser cookie extraction on Windows, close the target browser if you encounter a cookie database lock error, or provide a `cookies.txt` file instead.

## License

[MIT License](LICENSE)
