param(
    [Parameter(Mandatory)]
    [string]$NoticesFolder
)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression.FileSystem
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).ProviderPath
$notices = (Resolve-Path -LiteralPath $NoticesFolder).ProviderPath
$version = (Get-Content -LiteralPath (Join-Path $root 'chrome-extension\manifest.json') -Raw | ConvertFrom-Json).version
$installer = Join-Path $root "dist\MediaGo-Chrome-$version-Setup.exe"
$archive = Join-Path $root "dist\MediaGo-Chrome-$version-Windows-x64.zip"
$required = @('Node-LICENSE.txt', 'FFmpeg-GPLv3.txt')
foreach ($file in $required) {
    if (!(Test-Path -LiteralPath (Join-Path $notices $file) -PathType Leaf)) {
        throw "Required third-party notice missing: $file"
    }
}

$stage = Join-Path $root ('build\chrome-release-' + [guid]::NewGuid().ToString('N'))
$licenseOutput = Join-Path $stage 'Third-party'
New-Item -ItemType Directory -Path $licenseOutput -Force | Out-Null
Copy-Item -LiteralPath $installer -Destination $stage
Copy-Item -Path (Join-Path $PSScriptRoot 'chrome-release\*') -Destination $stage
foreach ($file in $required) {
    Copy-Item -LiteralPath (Join-Path $notices $file) -Destination $licenseOutput
}

$pythonLicense = python -c 'import sys; from pathlib import Path; print(Path(sys.base_prefix) / ''LICENSE.txt'')'
if (!$LASTEXITCODE -and (Test-Path -LiteralPath $pythonLicense -PathType Leaf)) {
    Copy-Item -LiteralPath $pythonLicense -Destination (Join-Path $licenseOutput 'Python-LICENSE.txt')
}
$internal = Join-Path $root 'dist\MediaGoChromeHost\_internal'
$packagerLicense = python -c 'from importlib.metadata import distribution; d = distribution(''PyInstaller''); print(next(str(d.locate_file(f)) for f in d.files if f.name == ''COPYING.txt''))'
if (!$LASTEXITCODE -and (Test-Path -LiteralPath $packagerLicense -PathType Leaf)) {
    Copy-Item -LiteralPath $packagerLicense -Destination (Join-Path $licenseOutput 'PyInstaller-COPYING.txt')
}
$ffmpeg = Join-Path $internal 'ffmpeg.exe'
$ffmpegDetails = & $ffmpeg -version
if ($LASTEXITCODE) { throw 'Could not read the bundled FFmpeg build information.' }
$buildDetails = @("SHA-256: $((Get-FileHash -LiteralPath $ffmpeg -Algorithm SHA256).Hash)") + $ffmpegDetails
$buildDetails |
    Set-Content -LiteralPath (Join-Path $licenseOutput 'FFmpeg-build.txt') -Encoding ascii
Get-ChildItem -LiteralPath $internal -Directory | Where-Object {
    $_.Name -like '*.dist-info' -or $_.Name -in @('_tcl_data', '_tk_data')
} | ForEach-Object {
    $package = $_.Name
    Get-ChildItem -LiteralPath $_.FullName -File -Recurse | Where-Object {
        $_.Name -match '^(LICENSE|COPYING|NOTICE|UNLICENSE)'
    } | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $licenseOutput "$package-$($_.Name)")
    }
}

$temporaryArchive = Join-Path (Split-Path -Parent $stage) ("MediaGo-" + [guid]::NewGuid().ToString('N') + '.zip')
[IO.Compression.ZipFile]::CreateFromDirectory($stage, $temporaryArchive, [IO.Compression.CompressionLevel]::NoCompression, $false)
Move-Item -LiteralPath $temporaryArchive -Destination $archive -Force
$digest = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant()
Set-Content -LiteralPath "$archive.sha256" -Value "$digest  $([IO.Path]::GetFileName($archive))" -Encoding ascii
Write-Output $archive
