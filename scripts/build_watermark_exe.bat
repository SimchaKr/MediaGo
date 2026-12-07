@echo off
chcp 65001 >nul
cd /d "%~dp0.."

echo Installing PyInstaller...
python -m pip install --upgrade pyinstaller

echo.
echo Building WatermarkApp.exe (one file, with FFmpeg bundled)...
python -m PyInstaller --noconfirm --clean ^
  --distpath "dist" ^
  --workpath "build\watermark" ^
  "specs\WatermarkApp.spec"

echo.
if exist "dist\WatermarkApp.exe" (
  echo Done: dist\WatermarkApp.exe
  for %%A in ("dist\WatermarkApp.exe") do echo Size: %%~zA bytes
) else (
  echo Build failed.
  exit /b 1
)
pause
