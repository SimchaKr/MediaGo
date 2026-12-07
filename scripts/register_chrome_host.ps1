param(
    [Parameter(Mandatory)]
    [ValidatePattern('\A[a-p]{32}\z')]
    [string]$ExtensionId,

    [string]$MediaGoFolder = (Join-Path $PSScriptRoot '..\dist\MediaGo')
)

$ErrorActionPreference = 'Stop'
$folder = (Resolve-Path -LiteralPath $MediaGoFolder).ProviderPath
$hostExe = Join-Path $folder 'MediaGoChromeHost.exe'
$appExe = Join-Path $folder 'MediaGo.exe'
if (!(Test-Path -LiteralPath $hostExe -PathType Leaf) -or
    !(Test-Path -LiteralPath $appExe -PathType Leaf)) {
    throw 'Select the MediaGo folder containing MediaGo.exe and MediaGoChromeHost.exe.'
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
    allowed_origins = @("chrome-extension://$ExtensionId/")
} | ConvertTo-Json
[IO.File]::WriteAllText($manifestPath, $manifest, [Text.UTF8Encoding]::new($false))

$registryPath = "HKCU:\Software\Google\Chrome\NativeMessagingHosts\$hostName"
New-Item -Path $registryPath -Force | Out-Null
Set-Item -LiteralPath $registryPath -Value $manifestPath
Write-Output 'MediaGo is ready. Reload your YouTube tab to see the download button.'
