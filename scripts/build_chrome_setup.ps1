$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).ProviderPath
$archive = & (Join-Path $PSScriptRoot 'package_chrome_preview.ps1')
$manifest = Get-Content -LiteralPath (Join-Path $root 'chrome-extension\manifest.json') -Raw | ConvertFrom-Json
$name = "MediaGo-Chrome-$($manifest.version)-Setup"
$icon = Join-Path $root 'assets\mediago.ico'
Push-Location -LiteralPath $root
try {
    python -m PyInstaller --noconfirm --onefile --windowed --name $name `
        --distpath dist --workpath build\chrome-setup --specpath build `
        --icon $icon --add-data "$archive;." --add-data "$icon;." scripts\chrome_preview_installer.py
    if ($LASTEXITCODE) { throw "Chrome setup build failed ($LASTEXITCODE)." }
    Write-Output (Join-Path $root "dist\$name.exe")
} finally {
    Pop-Location
}
