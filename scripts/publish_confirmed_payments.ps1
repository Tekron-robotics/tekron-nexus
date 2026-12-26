param()
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
if (Test-Path ".venv\Scripts\python.exe") { $py = ".venv\Scripts\python.exe" }
elseif (Test-Path ".venv312\Scripts\python.exe") { $py = ".venv312\Scripts\python.exe" }
else { $py = "python" }
& $py "scripts\publish_confirmed_payments.py"
exit $LASTEXITCODE
