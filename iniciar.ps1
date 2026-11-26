param([int]$Porta = 0, [switch]$SemNavegador)
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
if (!(Test-Path -LiteralPath ".venv\Scripts\python.exe")) { throw "Execute instalar.ps1 primeiro." }
$taskAppArgs = @("app.py")
if ($Porta -gt 0) { $taskAppArgs += @("--porta", "$Porta") }
if ($SemNavegador) { $taskAppArgs += "--sem-navegador" }
& ".\.venv\Scripts\python.exe" @taskAppArgs
exit $LASTEXITCODE
