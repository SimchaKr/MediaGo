@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo Installing PyInstaller...
python -m pip install --upgrade pyinstaller

echo.
echo Building WatermarkApp.exe (one file, with FFmpeg bundled)...
python -m PyInstaller --noconfirm --clean ^
  --onefile ^
  --windowed ^
  --name "WatermarkApp" ^
  --add-binary "ffmpeg-8.0.1-essentials_build\bin\ffmpeg.exe;." ^
  watermark_app.py

echo.
if exist "dist\WatermarkApp.exe" (
  echo Done: dist\WatermarkApp.exe
  for %%A in ("dist\WatermarkApp.exe") do echo Size: %%~zA bytes
) else (
  echo Build failed.
  exit /b 1
)
pause
