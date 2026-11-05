$ErrorActionPreference='Stop'
$taskRoot=Split-Path -Parent $PSScriptRoot
$ruleName='AI Camera temporary connectivity check'
try {
    New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8080 -LocalAddress 172.20.10.2 -RemoteAddress 172.20.10.1 -Profile Any | Out-Null
    & (Join-Path $taskRoot '.venv/Scripts/python.exe') (Join-Path $PSScriptRoot 'network_check.py')
} finally {
    Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue | Remove-NetFirewallRule
}
