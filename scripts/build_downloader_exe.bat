@echo off
chcp 65001 >nul
cd /d "%~dp0.."

echo Installing/upgrading PyInstaller and yt-dlp...
python -m pip install --upgrade pyinstaller yt-dlp

echo.
echo Building MediaGo.exe (folder build, with FFmpeg bundled)...
echo NOTE: switched from --onefile to --onedir. Onefile builds self-extract
echo and relaunch on every start, which on some Windows systems causes the
echo new window to be drawn but never receive real keyboard focus (looks
echo "hung" - no typing, no paste, even after clicking the field).
python -m PyInstaller --noconfirm --clean ^
  --distpath "dist" ^
  --workpath "build\downloader" ^
  "specs\MediaGo.spec"
if errorlevel 1 exit /b 1

echo Building the Chrome connector...
python -m PyInstaller --noconfirm --clean --onefile --console ^
  --distpath "dist\MediaGo" ^
  --workpath "build\chrome-host" ^
  --specpath "build" ^
  --name MediaGoChromeHost ^
  "src\chrome_host.py"
if errorlevel 1 exit /b 1

echo.
if exist "dist\MediaGo\MediaGo.exe" (
  echo Done: dist\MediaGo\MediaGo.exe
  echo Distribute the whole "dist\MediaGo" folder, not just the exe.
  for %%A in ("dist\MediaGo\MediaGo.exe") do echo Size: %%~zA bytes
) else (
  echo Build failed.
  exit /b 1
)
pause
