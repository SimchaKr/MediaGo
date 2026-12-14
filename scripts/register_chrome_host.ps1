param(
    [Parameter(Mandatory)]
    [ValidatePattern('\A[a-p]{32}\z')]
    [string[]]$ExtensionId,

    [string]$MediaGoFolder
)

$ErrorActionPreference = 'Stop'
if (!$MediaGoFolder) {
    $MediaGoFolder = Join-Path $PSScriptRoot '..\dist\MediaGoChromeHost'
}
$folder = (Resolve-Path -LiteralPath $MediaGoFolder).ProviderPath
$hostExe = Join-Path $folder 'MediaGoChromeHost.exe'
if (!(Test-Path -LiteralPath $hostExe -PathType Leaf)) {
    throw 'Select the folder containing MediaGoChromeHost.exe.'
}

$hostName = 'com.mediago.chrome'
$manifestFolder = Join-Path $env:LOCALAPPDATA 'MediaGo'
New-Item -ItemType Directory -Path $manifestFolder -Force | Out-Null
$manifestPath = Join-Path $manifestFolder "$hostName.json"
$manifest = @{
    name = $hostName
    description = 'MediaGo for YouTube'
    path = $hostExe
    type = 'stdio'
    allowed_origins = @($ExtensionId | Select-Object -Unique | ForEach-Object { "chrome-extension://$_/" })
} | ConvertTo-Json
[IO.File]::WriteAllText($manifestPath, $manifest, [Text.UTF8Encoding]::new($false))

$registryPath = "HKCU:\Software\Google\Chrome\NativeMessagingHosts\$hostName"
New-Item -Path $registryPath -Force | Out-Null
Set-Item -LiteralPath $registryPath -Value $manifestPath
Write-Output 'MediaGo is ready. Open it from Chrome on a YouTube video or playlist.'
