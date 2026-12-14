param(
    [string]$FfmpegPath,
    [string]$NodePath
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).ProviderPath
python -c 'import yt_dlp_ejs'
if ($LASTEXITCODE) { throw 'Install yt-dlp with its default dependencies before building the connector.' }
if (!$FfmpegPath) {
    $FfmpegPath = Join-Path $root 'vendor\ffmpeg-8.0.1-essentials_build\bin\ffmpeg.exe'
}
$ffmpeg = (Resolve-Path -LiteralPath $FfmpegPath).ProviderPath
$buildArgs = @(
    '--noconfirm', '--onedir', '--console', '--name', 'MediaGoChromeHost',
    '--distpath', 'dist', '--workpath', 'build\chrome-host', '--specpath', 'build',
    '--collect-all', 'yt_dlp', '--collect-all', 'requests', '--collect-all', 'urllib3',
    '--collect-all', 'yt_dlp_ejs', '--copy-metadata', 'yt-dlp-ejs',
    '--collect-all', 'charset_normalizer', '--collect-all', 'idna', '--collect-all', 'certifi',
    '--add-binary', "$ffmpeg;."
)
if ($NodePath) {
    $node = (Resolve-Path -LiteralPath $NodePath).ProviderPath
    if ([IO.Path]::GetFileName($node) -ne 'node.exe') { throw 'Select node.exe.' }
    $buildArgs += @('--add-binary', "$node;.")
}

Push-Location -LiteralPath $root
try {
    python -m PyInstaller @buildArgs src\chrome_host.py
    if ($LASTEXITCODE) { throw "Chrome connector build failed ($LASTEXITCODE)." }
} finally {
    Pop-Location
}
