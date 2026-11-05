$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONUTF8='1'
& "$PSScriptRoot/.venv/Scripts/python.exe" "$PSScriptRoot/scripts/run.py"
