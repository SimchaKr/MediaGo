# MediaGo

Download • Convert • Merge

A simple Python script to download videos or audio from YouTube, Kan.org.il, and 1000+ other sites.

For the project-maintenance workflow used by AI coding agents and contributors, see
[AGENTS.md](AGENTS.md).

## Requirements

- Python 3.x
- yt-dlp (`pip install yt-dlp`)
- FFmpeg (included under `vendor/ffmpeg-8.0.1-essentials_build`)

## Setup

No manual setup needed! The scripts auto-detect FFmpeg from the `vendor/ffmpeg-*` folder.

Just run:
```powershell
pip install yt-dlp
```

## Usage

**Download video (best quality):**
```powershell
python src/youtube_downloader.py "https://www.youtube.com/watch?v=VIDEO_ID"
```

**Download audio only (MP3):**
```powershell
python src/youtube_downloader.py "https://www.youtube.com/watch?v=VIDEO_ID" --audio
```

**Download audio with higher quality (320kbps):**
```powershell
python src/youtube_downloader.py "https://www.youtube.com/watch?v=VIDEO_ID" --audio -q 320
```

**Save to specific folder:**
```powershell
python src/youtube_downloader.py "https://www.youtube.com/watch?v=VIDEO_ID" -o downloads
```

**Download from Kan.org.il (will ask about keeping video):**
```powershell
python src/youtube_downloader.py "https://www.kan.org.il/content/archive1/..." --audio
```

## Options

| Flag | Description |
|------|-------------|
| `-a`, `--audio` | Download audio only (MP3 format) |
| `-o`, `--output` | Output directory (default: current) |
| `-q`, `--quality` | Audio quality in kbps: 128, 192, 256, 320 (default: 192) |

## How Audio Download Works

1. **If audio-only format exists** → Downloads audio directly (no video needed)
2. **If only video available** → Downloads video, extracts audio, then asks:
   ```
   Do you want to KEEP the video file(s)? [Y/n]:
   ```
   - Press Enter or `Y` to keep the video
   - Press `N` to delete it

