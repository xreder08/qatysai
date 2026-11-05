param([switch]$Disable)
$projectRoot = Split-Path -Parent $PSScriptRoot
$supervisorFile = Join-Path $PSScriptRoot 'supervise.py'
$registryPath = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
if ($Disable) {
    Remove-ItemProperty -LiteralPath $registryPath -Name 'AiCameraLocal' -ErrorAction SilentlyContinue
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -and $_.CommandLine.Contains($supervisorFile) } | ForEach-Object { Stop-Process -Id $_.ProcessId -ErrorAction SilentlyContinue }
    Write-Output 'Startup disabled. Stop the running server separately before recovery.'
    exit
}
$pythonFile = Join-Path $projectRoot '.venv\Scripts\python.exe'
$launcher = Join-Path $projectRoot 'data\startup.vbs'
$vbs = 'CreateObject("WScript.Shell").Run """' + $pythonFile + '"" ""' + $supervisorFile + '""", 0, False'
Set-Content -LiteralPath $launcher -Value $vbs -Encoding Unicode
New-Item -Path $registryPath -Force | Out-Null
New-ItemProperty -LiteralPath $registryPath -Name 'AiCameraLocal' -Value ('wscript.exe "' + $launcher + '"') -PropertyType String -Force | Out-Null
Start-Process -FilePath $pythonFile -ArgumentList @('"' + $supervisorFile + '"') -WindowStyle Hidden
Write-Output 'QatysAI startup enabled for this Windows user; supervisor started.'
