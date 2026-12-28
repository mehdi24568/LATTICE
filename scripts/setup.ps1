# Installs LATTICE for the current user. Everything goes to %USERPROFILE%\.lattice; nothing is installed system-wide.
param([switch]$NoOptional, [switch]$NoDesktop)
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$venv = Join-Path $env:USERPROFILE ".lattice\venv"
$py = Join-Path $venv "Scripts\python.exe"
if (-not (Test-Path $py)) {
  $base = $null
  foreach ($v in "3.13", "3.12") {
    if (Get-Command py -ErrorAction SilentlyContinue) { & py "-$v" -c "0" 2>$null; if ($LASTEXITCODE -eq 0) { $base = @("py", "-$v"); break } }
  }
  if (-not $base) {
    if (-not (Get-Command python -ErrorAction SilentlyContinue)) { throw "Install 64-bit Python 3.12 or 3.13 from python.org, then run this again." }
    $base = @("python")
  }
  Write-Host "Creating Python environment in $venv"
  $rest = @($base | Select-Object -Skip 1) + @("-m", "venv", $venv)
  & $base[0] @rest
  if ($LASTEXITCODE) { throw "Could not create the Python environment" }
}
Write-Host "Installing Python packages (about 1 GB on disk, mostly the CPU build of PyTorch)"
& $py -m pip install --disable-pip-version-check -r "$root\requirements.txt"
if ($LASTEXITCODE) { throw "Installing the required packages failed" }
if (-not $NoOptional) {
  Write-Host "Installing optional packages: STEP export, 3D solid check, XGBoost, tests"
  & $py -m pip install --disable-pip-version-check -r "$root\requirements-optional.txt"
  if ($LASTEXITCODE) { Write-Warning "Some optional packages did not install. LATTICE works without them." }
}
if (-not $NoDesktop) {
  if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw "The desktop app needs Node.js 22.12 or newer from nodejs.org. Use -NoDesktop to skip it." }
  & "$PSScriptRoot\build.ps1"
  $e = Join-Path $env:USERPROFILE ".lattice\ui-build\node_modules\electron"
  if (-not (Test-Path "$e\dist\electron.exe")) {
    Write-Host "Downloading the Electron runtime from github.com/electron/electron (about 150 MB, checksum verified)"
    node "$e\install.js"
    if ($LASTEXITCODE) { throw "The Electron download failed" }
  }
}
Write-Host "Done. Start LATTICE with LATTICE.cmd"
