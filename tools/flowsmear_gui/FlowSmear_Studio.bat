@echo off
setlocal
set "SCRIPT_DIR=%~dp0"
set "WS_ROOT=%SCRIPT_DIR%..\..\.."
set "VENV_PYW=%WS_ROOT%\_venvs\flowsmear\Scripts\pythonw.exe"

if exist "%VENV_PYW%" (
    start "" "%VENV_PYW%" "%SCRIPT_DIR%flowsmear_app.py"
) else (
    start "" pythonw "%SCRIPT_DIR%flowsmear_app.py"
)
