# AI Agent Development Guide

## Project scope

This repository is v4.0 of a Windows desktop media utility. It contains:

- `src/youtube_downloader_gui.py`: Tkinter GUI for downloading, converting, and merging media.
- `src/youtube_downloader.py`: command-line downloader.
- `vendor/ffmpeg-*/`: local FFmpeg distribution used by the application when present.
- `assets/mediago.ico`: Windows application icon; `assets/mediago_logo.png` is the documentation/logo source.
- `scripts/`: Windows build entry points.
- `build/` and `dist/`: ignored PyInstaller intermediates and distributions.

The GUI supports single videos, playlists with unavailable items skipped, quality selection,
browser-cookie selection, pause/stop controls, conversion, and standalone media merging.

## Tools and responsibilities

- Python and Tkinter provide the application and GUI.
- `yt-dlp` handles site extraction and downloads. Keep it current because video sites change.
- FFmpeg performs audio extraction, conversion, stream joining, and re-encoding when inputs differ.
- PyInstaller creates the Windows distribution and must collect `yt_dlp`, `requests`, `urllib3`,
  `charset_normalizer`, `idna`, and `certifi` so the packaged application can start reliably.
- Git tracks every source and documentation change. Generated downloads, build folders, and local
  FFmpeg binaries are intentionally ignored.

## Required workflow for each change

1. Inspect the current source and existing Git status before editing.
2. Make one focused change at a time with `apply_patch`.
3. Run `python -m py_compile src/youtube_downloader_gui.py src/youtube_downloader.py`.
4. Run `git diff --check` and inspect the resulting diff.
5. Build or smoke-test the affected workflow when practical.
6. Commit the verified change with a short, specific message.
7. Confirm `git status` is clean before starting the next feature.

Do not reset or discard user changes. Do not commit downloaded media, browser cookies,
credentials, generated `dist`/`build` output, or temporary concat lists.

## GUI behavior notes

Playlist settings are shown only after checking “This URL is a playlist”. The default playlist
behavior creates a folder named after the playlist. Merge and delete-after-merge are opt-in.
The standalone Merge tab accepts selected files or all supported media files from a folder, keeps
the displayed order, and defaults the output name to `<folder_name>_merged` when a folder is added.

## Build notes

For a Windows build, include the local FFmpeg executable and collect the runtime dependencies:

```powershell
python -m PyInstaller --noconfirm --clean --distpath dist --workpath build/downloader `
  --onedir --windowed --name MediaGo --icon assets/mediago.ico `
  --add-binary "vendor\ffmpeg-8.0.1-essentials_build\bin\ffmpeg.exe;." `
  --collect-all yt_dlp --collect-all certifi --collect-all requests `
  --collect-all urllib3 --collect-all charset_normalizer --collect-all idna `
  src/youtube_downloader_gui.py
```

The final build should be tested from its distribution folder, including startup, URL paste,
single download, playlist skip behavior, conversion, and standalone merge.
