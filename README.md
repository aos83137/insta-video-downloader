# Instagram Video Downloader (Windows GUI)

Python(`Tkinter`)과 `yt-dlp`, `FFmpeg`를 이용해 인스타그램 게시물(`/p/`) 및 릴스(`/reel/`) 동영상을 최고 화질 MP4로 저장할 수 있는 간단한 Windows 데스크톱 앱입니다.

## 주요 기능

- **간편한 URL 입력**: 클립보드 붙여넣기 버튼 및 인스타그램 URL 유효성 검증
- **최고 화질 MP4 자동 병합**: `yt-dlp`로 영상·음성 스트림을 내려받고 `FFmpeg`로 자동 병합
- **FFmpeg 경로 자동 탐지**: 시스템 `PATH`뿐만 아니라 `WinGet` 패키지 경로까지 자동으로 검색
- **로그인/쿠키 지원**: 공개 게시물은 별도 로그인 없이 다운로드 가능하며, 로그인이 필요한 경우 Chrome / Edge / Firefox 쿠키 또는 `cookies.txt` 연동 지원
- **비동기 UI**: 백그라운드 스레드에서 다운로드를 처리하여 진행률 바 및 실시간 로그 확인 중에도 창이 멈추지 않음

## 요구 사항

- Windows 10 / 11
- Python 3.10 이상 (소스 실행 시)
- [FFmpeg](https://ffmpeg.org/) (`winget install Gyan.FFmpeg` 권장)

## 설치 및 실행 방법

### 1. 저장소 클론 및 가상환경 설정

```powershell
git clone https://github.com/aos83137/insta-video-downloader.git
cd insta-video-downloader

python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
```

### 2. 앱 실행

```powershell
.\.venv\Scripts\python.exe insta_downloader.py
```

또는 동봉된 `인스타_다운로더_실행.bat` 파일을 더블클릭해 실행할 수 있습니다.

### 3. Windows 단일 실행 파일(`.exe`) 빌드

```powershell
.\.venv\Scripts\pyinstaller.exe --noconfirm --onefile --windowed --name InstaDownloader insta_downloader.py
```

빌드가 완료되면 `dist\InstaDownloader.exe`가 생성됩니다.

## 사용 시 주의사항

- 본 도구는 **개인 학습 및 본인이 권리를 보유한 콘텐츠 백업 용도**로 제작되었습니다.
- 타인의 저작물을 무단으로 복제·배포하거나 인스타그램 서비스 이용약관에 위배되는 상업적/대량 스크래핑 용도로 사용하지 마세요.
- 브라우저 쿠키 연동 시 브라우저가 실행 중이면 쿠키 DB 잠금 오류가 발생할 수 있습니다. 이 경우 브라우저를 잠시 종료하거나 `cookies.txt` 파일을 지정해 주세요.

## 라이선스

[MIT License](LICENSE)
