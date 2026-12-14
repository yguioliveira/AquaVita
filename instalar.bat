@echo off
setlocal
cd /d "%~dp0"
py -3.12 -c "import sys; print(sys.version)" || goto erro
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv || goto erro
)
".venv\Scripts\python.exe" -m pip install -r requirements-windows-py312.lock.txt || goto erro
if not exist ".env" copy ".env.example" ".env" >nul
if not exist ".env" goto erro
echo Instalacao concluida. Configure GEMINI_API_KEY no .env se desejar usar o chat.
echo Execute iniciar.bat para abrir o AquaVita.
pause
exit /b 0
:erro
echo Falha na instalacao. Confira Python 3.12 de 64 bits e a conexao.
pause
exit /b 1
