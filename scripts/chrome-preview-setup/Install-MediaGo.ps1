param(
    [switch]$SkipOpenChrome,
    [ValidatePattern('\A[a-p]{32}\z')]
    [string[]]$AdditionalExtensionId = @()
)

$ErrorActionPreference = 'Stop'
$extension = Join-Path $PSScriptRoot 'chrome-extension'
$connector = Join-Path $PSScriptRoot 'MediaGoChromeHost'
$manifest = Get-Content -LiteralPath (Join-Path $extension 'manifest.json') -Raw | ConvertFrom-Json
$hashAlgorithm = [Security.Cryptography.SHA256]::Create()
try {
    $digest = $hashAlgorithm.ComputeHash([Convert]::FromBase64String($manifest.key))
} finally {
    $hashAlgorithm.Dispose()
}
$id = -join ($digest[0..15] | ForEach-Object {
    [char](97 + ($_ -shr 4))
    [char](97 + ($_ -band 15))
})

$destination = Join-Path $env:LOCALAPPDATA 'MediaGo\ChromePreview'
New-Item -ItemType Directory -Path $destination -Force | Out-Null
Copy-Item -LiteralPath $extension,$connector -Destination $destination -Recurse -Force
& (Join-Path $PSScriptRoot 'register_chrome_host.ps1') -ExtensionId (@($id) + $AdditionalExtensionId) -MediaGoFolder (Join-Path $destination 'MediaGoChromeHost')
$extensionPath = Join-Path $destination 'chrome-extension'
Write-Output ''
Write-Output 'In Chrome Extensions, turn on Developer mode and click Load unpacked.'
Write-Output "Select this folder: $extensionPath"

if (!$SkipOpenChrome) {
    $chrome = @(
        (Join-Path $env:ProgramFiles 'Google\Chrome\Application\chrome.exe')
        (Join-Path $env:LOCALAPPDATA 'Google\Chrome\Application\chrome.exe')
    ) | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
    if ($chrome) {
        Start-Process -FilePath $chrome -ArgumentList 'chrome://extensions/'
    }
}
