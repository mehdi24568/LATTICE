@echo off
set "LATTICE_ELECTRON=%USERPROFILE%\.lattice\ui-build\node_modules\electron\dist\electron.exe"
if not exist "%LATTICE_ELECTRON%" (
  echo LATTICE is not set up yet. Run:  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
  pause
  exit /b 1
)
start "" "%LATTICE_ELECTRON%" "%~dp0."
