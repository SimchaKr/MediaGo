@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo Installing/upgrading PyInstaller and yt-dlp...
python -m pip install --upgrade pyinstaller yt-dlp

echo.
echo Building VideoDownloader.exe (folder build, with FFmpeg bundled)...
echo NOTE: switched from --onefile to --onedir. Onefile builds self-extract
echo and relaunch on every start, which on some Windows systems causes the
echo new window to be drawn but never receive real keyboard focus (looks
echo "hung" - no typing, no paste, even after clicking the field).
python -m PyInstaller --noconfirm --clean ^
  --onedir ^
  --windowed ^
  --name "VideoDownloader" ^
  --icon "downloader_icon.ico" ^
  --add-binary "ffmpeg-8.0.1-essentials_build\bin\ffmpeg.exe;." ^
  --collect-all yt_dlp ^
  --collect-all certifi ^
  --collect-all requests ^
  --collect-all urllib3 ^
  --collect-all charset_normalizer ^
  --collect-all idna ^
  youtube_downloader_gui.py

echo.
if exist "dist\VideoDownloader\VideoDownloader.exe" (
  echo Done: dist\VideoDownloader\VideoDownloader.exe
  echo Distribute the whole "dist\VideoDownloader" folder, not just the exe.
  for %%A in ("dist\VideoDownloader\VideoDownloader.exe") do echo Size: %%~zA bytes
) else (
  echo Build failed.
  exit /b 1
)
pause

@REM @echo off
@REM chcp 65001 >nul
@REM cd /d "%~dp0"

@REM echo Installing/upgrading PyInstaller and yt-dlp...
@REM python -m pip install --upgrade pyinstaller yt-dlp

@REM echo.
@REM echo Building VideoDownloader.exe (one file, with FFmpeg bundled)...
@REM python -m PyInstaller --noconfirm --clean ^
@REM   --onefile ^
@REM   --windowed ^
@REM   --name "VideoDownloader" ^
@REM   --icon "downloader_icon.ico" ^
@REM   --add-binary "ffmpeg-8.0.1-essentials_build\bin\ffmpeg.exe;." ^
@REM   --collect-all yt_dlp ^
@REM   --collect-all certifi ^
@REM   youtube_downloader_gui.py

@REM echo.
@REM if exist "dist\VideoDownloader.exe" (
@REM   echo Done: dist\VideoDownloader.exe
@REM   for %%A in ("dist\VideoDownloader.exe") do echo Size: %%~zA bytes
@REM ) else (
@REM   echo Build failed.
@REM   exit /b 1
@REM )
@REM pause
