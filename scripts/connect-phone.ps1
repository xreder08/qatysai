param([string]$AdbPath = '')
$ErrorActionPreference = 'Stop'
if (-not $AdbPath) {
    $installed = Get-Command adb -ErrorAction SilentlyContinue
    if ($installed) { $AdbPath = $installed.Source }
    else { $AdbPath = Join-Path $env:USERPROFILE 'Documents\Codex\tools\platform-tools\adb.exe' }
}
if (-not (Test-Path -LiteralPath $AdbPath)) { throw 'ADB not found. Pass -AdbPath with your Android platform-tools adb.exe path.' }
$devices = & $AdbPath devices
$connected = @($devices | Where-Object { $_ -match '^\S+\s+device$' })
if ($connected.Count -ne 1) { throw 'Connect one Android phone by USB and allow USB debugging on its screen.' }
$serial = ($connected[0] -split '\s+')[0]
& $AdbPath -s $serial reverse tcp:8443 tcp:8443
if ($LASTEXITCODE -ne 0) { throw 'Could not configure USB forwarding.' }
Write-Host 'USB ready. Open the camera activation link from the Cameras section on the phone.'
Write-Host 'Use https://localhost:8443 on this phone. The project CA must be trusted on Android.'
