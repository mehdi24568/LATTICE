# Installs LATTICE for the current user. Everything goes to %USERPROFILE%\.lattice. If Python or Node.js
# is missing, it asks before installing them.
param([switch]$NoOptional, [switch]$NoDesktop)
$ErrorActionPreference = "Stop"

# Offers to install a missing program with winget, the package manager that comes with Windows. Never installs without a yes.
function Get-Missing($name, $id, $manual) {
  if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { throw $manual }
  Write-Host "$name is required and was not found."
  & choice.exe /c YN /m "Install it now with winget ($id)"
  if ($LASTEXITCODE -ne 1) { throw $manual }
  winget install --exact --id $id --source winget
  if ($LASTEXITCODE) { throw "Installing $name failed. $manual" }
  $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}
function Find-Python {
  foreach ($v in "3.13", "3.12") {
    if (Get-Command py -ErrorAction SilentlyContinue) { try { & py "-$v" -c "0" 2>$null } catch { }; if ($LASTEXITCODE -eq 0) { return @("py", "-$v") } }
  }
  # The Windows Store alias is also called python, so the version has to be checked.
  if (Get-Command python -ErrorAction SilentlyContinue) {
    try { $v = & python -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null } catch { $v = "" }
    if ($v -in "3.12", "3.13") { return @("python") }
  }
}

$root = Split-Path $PSScriptRoot -Parent
$venv = Join-Path $env:USERPROFILE ".lattice\venv"
$py = Join-Path $venv "Scripts\python.exe"
if (-not (Test-Path $py)) {
  $manual = "Install 64-bit Python 3.12 or 3.13 from python.org, then run this again."
  $base = @(Find-Python)
  if (-not $base) { Get-Missing "Python 3.13" "Python.Python.3.13" $manual; $base = @(Find-Python) }
  if (-not $base) { throw $manual }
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
  $manual = "The desktop app needs Node.js 22.12 or newer from nodejs.org. Use -NoDesktop to skip it."
  if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { Get-Missing "Node.js" "OpenJS.NodeJS.LTS" $manual }
  if (-not (Get-Command node -ErrorAction SilentlyContinue) -or [version](& node -p "process.versions.node") -lt [version]"22.12") { throw $manual }
  & "$PSScriptRoot\build.ps1"
  $e = Join-Path $env:USERPROFILE ".lattice\ui-build\node_modules\electron"
  if (-not (Test-Path "$e\dist\electron.exe")) {
    Write-Host "Downloading the Electron runtime from github.com/electron/electron (about 150 MB, checksum verified)"
    node "$e\install.js"
    if ($LASTEXITCODE) { throw "The Electron download failed" }
  }
}
Write-Host "Done. Start LATTICE with LATTICE.cmd, or go straight to the guided demo with: LATTICE.cmd demo"
