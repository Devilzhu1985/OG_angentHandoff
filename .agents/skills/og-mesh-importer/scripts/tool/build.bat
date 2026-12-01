@echo off
rem Mesh Importer - one-step setup, test and build on a fresh machine.
rem   build.bat            venv + tests + exe   (dist\Mesh_Importer.exe)
rem   build.bat package    ... then the full release zip (outputs\Mesh_Importer_v*.zip)
rem Needs Python 3.12 (python.org installer, with tcl/tk) on PATH as "py -3.12" or "python",
rem or set PY=<path to python.exe> before running.
setlocal
cd /d "%~dp0"

if "%PY%"=="" (
    py -3.12 --version >nul 2>&1 && (set "PY=py -3.12") || (set "PY=python")
)
if not exist ".venv\Scripts\python.exe" (
    echo [1/4] creating .venv with %PY%
    %PY% -m venv .venv || goto :fail
)
set "VPY=%~dp0.venv\Scripts\python.exe"

echo [2/4] installing requirements
"%VPY%" -m pip install --disable-pip-version-check -q -r requirements.txt || goto :fail

echo [3/4] running tests
for %%t in (_t_mesh _t_mesh_gui _t_mesh_ue _t_gltf _t_mesh_lang _t_mesh_size _t_mesh_formats) do (
    "%VPY%" %%t.py > "%TEMP%\mi_%%t.log" 2>&1 || (type "%TEMP%\mi_%%t.log" & echo TEST FAILED: %%t & goto :fail)
    for /f "delims=" %%l in ('powershell -NoProfile -Command "Get-Content '%TEMP%\mi_%%t.log' -Tail 1"') do echo     %%t: %%l
)

if /i "%~1"=="package" (
    echo [4/4] building release zip
    "%VPY%" _make_package_mesh.py || goto :fail
    goto :ok
)

echo [4/4] building exe
pushd build
"%VPY%" -m PyInstaller --noconfirm --distpath ..\dist --workpath ..\_work Mesh_Importer.spec > "%TEMP%\mi_build.log" 2>&1 || (popd & type "%TEMP%\mi_build.log" & goto :fail)
popd
"%~dp0dist\Mesh_Importer.exe" --selftest x > "%TEMP%\mi_selftest.log" 2>&1
type "%TEMP%\mi_selftest.log"
echo built: %~dp0dist\Mesh_Importer.exe

:ok
echo DONE
exit /b 0
:fail
echo FAILED
exit /b 1
