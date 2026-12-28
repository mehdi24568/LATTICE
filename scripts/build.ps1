# Builds the interface and copies it to ui\dist. Node packages stay in %USERPROFILE%\.lattice\ui-build,
# outside this folder, so cloud-synced project folders do not have to sync tens of thousands of files.
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$build = Join-Path $env:USERPROFILE ".lattice\ui-build"
New-Item -ItemType Directory -Force $build | Out-Null
Copy-Item "$root\package.json", "$root\package-lock.json" $build -Force
if (Test-Path "$build\ui") { Remove-Item "$build\ui" -Recurse -Force }
New-Item -ItemType Directory "$build\ui" | Out-Null
Get-ChildItem "$root\ui" -Exclude dist | Copy-Item -Destination "$build\ui" -Recurse
Push-Location $build
try {
  $stamp = "$build\node_modules\.lattice-lock"
  $hash = (Get-FileHash package-lock.json).Hash
  if (-not (Test-Path $stamp) -or (Get-Content $stamp) -ne $hash) {
    # npm ci deletes all packages first, which would leave a broken installation if LATTICE is running from them.
    if (Get-Process electron -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$build\*" }) {
      throw "The Node packages need an update. Close LATTICE, then run this again."
    }
    npm ci --no-audit --no-fund
    if ($LASTEXITCODE) { throw "npm ci failed" }
    Set-Content $stamp $hash
  }
  npm run build
  if ($LASTEXITCODE) { throw "The interface build failed" }
} finally { Pop-Location }
if (Test-Path "$root\ui\dist") { Remove-Item "$root\ui\dist" -Recurse -Force }
Copy-Item "$build\ui\dist" "$root\ui\dist" -Recurse
Write-Host "Interface built in ui\dist"
