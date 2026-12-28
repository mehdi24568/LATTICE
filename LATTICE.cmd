@echo off
rem Starts LATTICE and installs it first if needed. "LATTICE.cmd demo" opens the guided demo directly.
setlocal
set "LATTICE_ELECTRON=%USERPROFILE%\.lattice\ui-build\node_modules\electron\dist\electron.exe"
set "LATTICE_READY="
if exist "%LATTICE_ELECTRON%" if exist "%USERPROFILE%\.lattice\venv\Scripts\python.exe" if exist "%~dp0ui\dist\index.html" set "LATTICE_READY=1"
if defined LATTICE_READY goto run
echo LATTICE is not set up on this computer yet.
echo Setup downloads about 1 GB, takes about ten minutes and uses 2 GB of disk space.
echo Everything goes to %USERPROFILE%\.lattice. It needs an internet connection once.
echo.
choice /c YN /m "Set up LATTICE now"
if errorlevel 2 exit /b 1
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup.ps1"
if errorlevel 1 (
  echo.
  echo Setup did not finish. The message above says why. Run LATTICE.cmd again to continue.
  pause
  exit /b 1
)
:run
start "" "%LATTICE_ELECTRON%" "%~dp0." %*
