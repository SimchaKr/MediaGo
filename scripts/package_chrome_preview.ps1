$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).ProviderPath
$extension = Join-Path $root 'chrome-extension'
$connector = Join-Path $root 'dist\MediaGoChromeHost'
foreach ($file in @('MediaGoChromeHost.exe', '_internal\ffmpeg.exe', '_internal\node.exe')) {
    if (!(Test-Path -LiteralPath (Join-Path $connector $file) -PathType Leaf)) {
        throw 'Build the Chrome connector with FFmpeg and -NodePath before packaging.'
    }
}

$manifest = Get-Content -LiteralPath (Join-Path $extension 'manifest.json') -Raw | ConvertFrom-Json
$publicKey = (Get-Content -LiteralPath (Join-Path $PSScriptRoot 'chrome-preview-public-key.txt') -Raw).Trim()
$manifest | Add-Member -NotePropertyName key -NotePropertyValue $publicKey

$stage = Join-Path $root ('build\chrome-preview-package-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $stage | Out-Null
Copy-Item -LiteralPath $extension -Destination $stage -Recurse
Copy-Item -LiteralPath $connector -Destination $stage -Recurse
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'register_chrome_host.ps1') -Destination $stage
Copy-Item -Path (Join-Path $PSScriptRoot 'chrome-preview-setup\*') -Destination $stage
$manifestFile = Join-Path $stage 'chrome-extension\manifest.json'
[IO.File]::WriteAllText($manifestFile, ($manifest | ConvertTo-Json -Depth 8), [Text.UTF8Encoding]::new($false))

$archive = Join-Path $root ("dist\MediaGo-Chrome-$($manifest.version)-Windows-Preview.zip")
Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $archive -Force
Write-Output $archive
