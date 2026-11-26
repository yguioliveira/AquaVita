param([string]$Python = "py")
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$taskPythonArgs = @()
if ($Python -eq "py") { $taskPythonArgs = @("-3.12") }
& $Python @taskPythonArgs -c "import sys; assert (3,11) <= sys.version_info[:2] < (3,14), 'Use Python 3.12 (3.11 a 3.13 aceitos)'"
if ($LASTEXITCODE -ne 0) { throw "Instale Python 3.12 ou informe -Python com o caminho do executavel." }
if (!(Test-Path -LiteralPath ".venv\Scripts\python.exe")) {
    & $Python @taskPythonArgs -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Nao foi possivel criar o ambiente Python." }
}
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "A instalacao falhou. Confira a conexao e a versao do Python." }
if (!(Test-Path -LiteralPath ".env")) { Copy-Item -LiteralPath ".env.example" -Destination ".env" }
Write-Host "Pronto. Configure GEMINI_API_KEY no .env para usar Gemini. Para iniciar: .\iniciar.ps1"
