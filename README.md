# MediaGo

Download • Convert • Merge

A simple Python script to download videos or audio from YouTube, Kan.org.il, and 1000+ other sites.

For the project-maintenance workflow used by AI coding agents and contributors, see
[AGENTS.md](AGENTS.md).

## Chrome extension for YouTube (Windows)

The extension adds a **Download with MediaGo** button to YouTube videos,
Shorts, and livestream pages, and a playlist download button on dedicated playlist
pages. Clicking it starts a job in the Windows app with MediaGo's default
download settings. Use the desktop window to see progress, pause, or stop.

1. Clone this repository or download and extract its source ZIP from GitHub.
2. Build the Windows app and connector with `scripts\build_downloader_exe.bat`.
   The build uses FFmpeg from `vendor\ffmpeg-8.0.1-essentials_build\bin\ffmpeg.exe`.
   If FFmpeg is missing, place the [FFmpeg 8.0.1 essentials build](https://github.com/GyanD/codexffmpeg/releases/tag/8.0.1)
   at that path first. Keep the entire `dist\MediaGo` folder together.
3. In Chrome, open `chrome://extensions`, turn on **Developer mode**, then
   click **Load unpacked** and select the repository's `chrome-extension` folder.
4. Copy the extension's ID from that page and run this in PowerShell from the
   repository root, replacing `EXTENSION_ID` with the copied ID.

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\register_chrome_host.ps1 -ExtensionId EXTENSION_ID
   ```

5. Reload YouTube and click the MediaGo button on a video or playlist you have
   permission to download. To download a whole playlist, open its dedicated
   playlist page. The button on a video page downloads that video.

If you move the app folder or Chrome assigns a different extension ID, run
registration again. Use `-MediaGoFolder` to point to a moved build. To remove the
connector, remove the extension from Chrome and run:

```powershell
Remove-Item -LiteralPath 'HKCU:\Software\Google\Chrome\NativeMessagingHosts\com.mediago.chrome'
Remove-Item -LiteralPath (Join-Path $env:LOCALAPPDATA 'MediaGo\com.mediago.chrome.json')
```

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

