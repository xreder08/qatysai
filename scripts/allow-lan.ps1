# Run manually as administrator only if the phone cannot reach the HTTPS server.
# Only this Python server, TCP 8443, private network and local subnet.
$ErrorActionPreference='Stop'
$taskRoot=Split-Path -Parent $PSScriptRoot
$pythonExe=Join-Path $taskRoot '.venv/Scripts/python.exe'
if(-not (Test-Path -LiteralPath $pythonExe)){throw 'Create the project virtual environment first'}
# Windows venv uses a launcher; the network socket belongs to the base interpreter.
$runtimeExe=(& $pythonExe -c 'import sys; print(sys._base_executable)').Trim()
if(-not (Test-Path -LiteralPath $runtimeExe)){throw 'Cannot resolve the running Python interpreter'}
if(-not (Get-NetFirewallRule -Name 'AI-Camera-LAN-8443' -ErrorAction SilentlyContinue)){
    New-NetFirewallRule -Name 'AI-Camera-LAN-8443' -DisplayName 'AI Camera local HTTPS' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8443 -Program $runtimeExe -Profile Private -RemoteAddress LocalSubnet | Out-Null
}else{
    Get-NetFirewallRule -Name 'AI-Camera-LAN-8443' | Get-NetFirewallApplicationFilter | Set-NetFirewallApplicationFilter -Program $runtimeExe | Out-Null
}
Write-Output 'Local subnet rule enabled; the firewall remains on.'
