<#
.SYNOPSIS
  Extract the exact last frame of a clip as PNG for Google Flow last-frame-to-first-frame conditioning.
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)][string]$Clip,
  [Parameter(Mandatory = $true)][string]$Out
)

$ErrorActionPreference = "Stop"
if (-not (Test-Path $Clip)) { throw "Clip not found: $Clip" }
$outDir = Split-Path -Parent $Out
if ($outDir) { New-Item -ItemType Directory -Force -Path $outDir | Out-Null }

& ffmpeg -hide_banner -loglevel error -y -sseof -0.12 -i $Clip -update 1 $Out
if ($LASTEXITCODE -ne 0) { throw "ffmpeg failed extracting last frame from $Clip" }
Write-Host "Extracted last frame -> $Out" -ForegroundColor Green
