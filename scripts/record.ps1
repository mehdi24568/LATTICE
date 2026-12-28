# Records the README screenshots, the demo video and the GIF from the running application.
# Uses an empty temporary results folder and draws offscreen, so it needs no screen space and never touches your results.
param([ValidateSet("all", "shots", "video")][string]$Only = "all")
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$out = Join-Path $root "recording"
$electron = Join-Path $env:USERPROFILE ".lattice\ui-build\node_modules\electron\dist\electron.exe"
$python = Join-Path $env:USERPROFILE ".lattice\venv\Scripts\python.exe"
$temp = Join-Path ([IO.Path]::GetTempPath()) ("lattice-recording-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Force $temp, $out | Out-Null
$old = @{}
$set = @{ LATTICE_HOME = $temp; LATTICE_SMOKE = "$out\result.json"; LATTICE_RECORD = $out; LATTICE_RECORD_ONLY = $(if ($Only -eq "all") { "" } else { $Only }) }
foreach ($k in $set.Keys) { $old[$k] = [Environment]::GetEnvironmentVariable($k); [Environment]::SetEnvironmentVariable($k, $set[$k]) }
try {
  Remove-Item "$out\result.json" -ErrorAction SilentlyContinue
  Start-Process $electron -ArgumentList "`"$root`"" -Wait
  $r = Get-Content "$out\result.json" -Raw | ConvertFrom-Json
  if (-not $r.passed) { throw $r.error }
  & $python -B "$PSScriptRoot\media.py" $out "$root\docs"
  if ($LASTEXITCODE) { throw "Preparing the images failed" }
} finally {
  foreach ($k in $old.Keys) { [Environment]::SetEnvironmentVariable($k, $old[$k]) }
  Remove-Item $temp -Recurse -Force -ErrorAction SilentlyContinue
}
Write-Host "Wrote docs\images and docs\media"
