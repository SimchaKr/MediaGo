# MediaGo

Download • Convert • Merge

A simple Python script to download videos or audio from YouTube, Kan.org.il, and 1000+ other sites.

For the project-maintenance workflow used by AI coding agents and contributors, see
[AGENTS.md](AGENTS.md).

## Chrome extension for YouTube (Windows)

Open a YouTube or YouTube Music track, video, Short, livestream, or playlist,
then click MediaGo in Chrome's toolbar. Use **Download playlist** to switch from the current item
to the whole playlist. This reveals playlist folder and merge options. The
option to delete individual items appears when merging is enabled. MediaGo
keeps the originals if merging fails or a playlist item is unavailable.

Click **Download** to save to Windows Downloads. To use another folder, click
**Change** under **Save to** and choose it in Windows. MediaGo remembers that
folder until you change it or select **Use Downloads**. Reopen the toolbar
popup at any point to see download and merge progress. Use the pause icon to
pause or resume a transfer, or the cancel icon to stop a download or merge.
Cancelling removes the current job's unfinished transfers and keeps any
files that finished downloading.
After a file is saved, the arrow beside Download opens its folder in File Explorer.

### Install the Windows preview

1. Double-click **MediaGo-Chrome-1.0.0-Setup.exe** and select **Install**.
2. Click **Copy extension folder** on Setup's next screen.
3. Click **Open Chrome Extensions**. Turn on **Developer mode** and click
   **Load unpacked**. Paste the path into the folder picker’s address bar,
   press Enter, and click **Select Folder**.
4. Open YouTube or YouTube Music and select **MediaGo for YouTube** from
   Chrome's Extensions menu.

To upgrade, run setup again and click **Reload** on the installed extension.
If Chrome is still using an old extracted ZIP folder, remove that unpacked
copy and load the folder shown by setup instead. The extension and connector
must come from the same preview build.

The setup executable includes the connector and its runtimes. To build it,
build the connector with `scripts\build_chrome_host.ps1 -NodePath <path-to-node.exe>`,
then run `scripts\build_chrome_setup.ps1`. Output is written to `dist`.

For a GitHub release candidate, run `scripts\package_chrome_release.ps1 -NoticesFolder <folder>`
after building Setup. The folder must contain the Node.js and FFmpeg license texts
for the bundled binaries. The resulting ZIP contains Setup, first-run instructions,
and a clean-PC test checklist.

### Install the Windows preview ZIP manually

1. Extract the preview ZIP and double-click **Install MediaGo.cmd**.
2. In Chrome Extensions, turn on **Developer mode**, choose **Load unpacked**,
   and select the installed extension folder printed by setup.
3. Open YouTube or YouTube Music and click **MediaGo for YouTube** in Chrome's
   Extensions menu. Pin it to the toolbar for one-click access.

The ZIP includes the connector and its runtimes. To create it locally, build the
connector with `scripts\build_chrome_host.ps1 -NodePath <path-to-node.exe>`, then run
`scripts\package_chrome_preview.ps1`. The ZIP is written to `dist`.

### Install from source

1. Clone this repository or download and extract its source ZIP from GitHub.
2. Install the Python requirements and PyInstaller. Place the
   [FFmpeg 8.0.1 essentials build](https://github.com/GyanD/codexffmpeg/releases/tag/8.0.1)
   at `vendor\ffmpeg-8.0.1-essentials_build\bin\ffmpeg.exe`. Install Node.js
   and restart Chrome so it sees the updated PATH, or pass `-NodePath` with
   the full path to `node.exe` when building.

   ```powershell
   python -m pip install "yt-dlp[default]>=2026.7.4" pyinstaller
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_chrome_host.ps1
   ```

   Keep the entire `dist\MediaGoChromeHost` folder together.
3. In Chrome, open `chrome://extensions`, turn on **Developer mode**, then
   click **Load unpacked** and select the repository's `chrome-extension` folder.
4. Copy the extension's ID from that page and run this in PowerShell from the
   repository root, replacing `EXTENSION_ID` with the copied ID.

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\register_chrome_host.ps1 -ExtensionId EXTENSION_ID
   ```

5. Open a YouTube video or playlist you have permission to download. Click
   **MediaGo for YouTube** in Chrome's Extensions menu and click **Download**.
   Pin MediaGo to the toolbar if you want to reach it in one click.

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

