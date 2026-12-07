# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

ROOT = Path.cwd()


a = Analysis(
    [str(ROOT / 'src/watermark_app.py')],
    pathex=[],
    binaries=[(str(ROOT / 'vendor/ffmpeg-8.0.1-essentials_build/bin/ffmpeg.exe'), '.')],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='WatermarkApp',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
