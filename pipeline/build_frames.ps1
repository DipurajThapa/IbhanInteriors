<#
.SYNOPSIS
  Ibhan Interiors frame pipeline: normalize -> trim AI startup freeze -> seam MSE check -> xfade stitch -> WebP sequences.
#>
[CmdletBinding()]
param(
  [string]$RawDir          = "raw",
  [string]$WorkDir         = "build",
  [string]$SiteDir         = "site",
  [int]   $TrimFrames      = 6,
  [int]   $FadeFrames      = 4,
  [int]   $DesktopFps      = 24,
  [int]   $MobileFps       = 18,
  [int]   $MobileMaxFrames = 430
)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

function Invoke-Tool([string]$Exe, [string[]]$ToolArgs) {
  Write-Host "> $Exe $($ToolArgs -join ' ')" -ForegroundColor DarkGray
  & $Exe @ToolArgs
  if ($LASTEXITCODE -ne 0) { throw "$Exe failed with exit code $LASTEXITCODE" }
}

function Get-FrameCount([string]$Path) {
  $n = & ffprobe -v error -select_streams v:0 -count_packets -show_entries stream=nb_read_packets -of csv=p=0 $Path
  if ($LASTEXITCODE -ne 0) { throw "ffprobe failed on $Path" }
  return [int]($n | Select-Object -First 1).Trim()
}

foreach ($tool in "ffmpeg", "ffprobe", "python") {
  if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { throw "$tool not found on PATH." }
}

$clips = Get-ChildItem -Path $RawDir -Filter "clip*.mp4" |
  Sort-Object { [int]([regex]::Match($_.BaseName, '\d+').Value) }
if ($clips.Count -lt 1) { throw "No clips found in $RawDir (expected clip1.mp4 ... clip4.mp4)." }
Write-Host "Found $($clips.Count) clip(s): $($clips.Name -join ', ')" -ForegroundColor Cyan

New-Item -ItemType Directory -Force -Path $WorkDir | Out-Null
$inv = [System.Globalization.CultureInfo]::InvariantCulture

# 1. Normalize + trim AI startup freeze
$normalized = @()
$frameCounts = @()
foreach ($clip in $clips) {
  $out = Join-Path $WorkDir ("norm_" + $clip.BaseName + ".mp4")
  $vf = "fps=$DesktopFps,scale=1920:1080:force_original_aspect_ratio=increase:flags=lanczos," +
        "crop=1920:1080,setsar=1,trim=start_frame=$TrimFrames,setpts=PTS-STARTPTS,format=yuv420p"
  Invoke-Tool ffmpeg @("-hide_banner", "-loglevel", "error", "-y", "-i", $clip.FullName,
    "-vf", $vf, "-an", "-c:v", "libx264", "-preset", "slow", "-crf", "14",
    "-r", "$DesktopFps", "-video_track_timescale", "12288", $out)
  $n = Get-FrameCount $out
  Write-Host ("  {0}: {1} frames after trimming {2}" -f $clip.Name, $n, $TrimFrames)
  $normalized += $out
  $frameCounts += $n
}

# 1b. Seam MSE check
Invoke-Tool python @("pipeline/check_seams.py", $WorkDir)

# 2. xfade stitch
$master = Join-Path $WorkDir "master_$DesktopFps.mp4"
$fadeSec = $FadeFrames / $DesktopFps
$seams = @(0)

if ($normalized.Count -eq 1) {
  Copy-Item $normalized[0] $master -Force
} else {
  $inputs = @()
  foreach ($f in $normalized) { $inputs += @("-i", $f) }
  $filter = @()
  $accum = $frameCounts[0]
  $prev = "[0:v]"
  for ($k = 1; $k -lt $normalized.Count; $k++) {
    $offsetFrames = $accum - $FadeFrames
    $offsetSec = ($offsetFrames / $DesktopFps).ToString("0.######", $inv)
    $fadeStr = $fadeSec.ToString("0.######", $inv)
    $label = if ($k -eq $normalized.Count - 1) { "[vout]" } else { "[v$k]" }
    $filter += "$prev[$($k):v]xfade=transition=fade:duration=$($fadeStr):offset=$offsetSec$label"
    $seams += [int]($offsetFrames + [math]::Floor($FadeFrames / 2))
    $accum = $accum + $frameCounts[$k] - $FadeFrames
    $prev = $label
  }
  Invoke-Tool ffmpeg (@("-hide_banner", "-loglevel", "error", "-y") + $inputs + @(
    "-filter_complex", ($filter -join ";"), "-map", "[vout]",
    "-c:v", "libx264", "-preset", "slow", "-crf", "12", "-pix_fmt", "yuv420p",
    "-r", "$DesktopFps", $master))
}
$masterFrames = Get-FrameCount $master
Write-Host "Master: $masterFrames frames @ $DesktopFps fps -> $master" -ForegroundColor Cyan

# 3. WebP exports (staged before replacing checked-in frames)
$deskDir = Join-Path $SiteDir "frames/desktop"
$mobDir  = Join-Path $SiteDir "frames/mobile"
$deskStage = Join-Path $SiteDir "frames/desktop.staging"
$mobStage  = Join-Path $SiteDir "frames/mobile.staging"
foreach ($d in $deskStage, $mobStage) {
  if (Test-Path $d) { Remove-Item -Recurse -Force $d }
  New-Item -ItemType Directory -Force -Path $d | Out-Null
}

Invoke-Tool ffmpeg @("-hide_banner", "-loglevel", "error", "-y", "-i", $master,
  "-vf", "scale=1600:900:flags=lanczos,format=yuv420p",
  "-c:v", "libwebp", "-quality", "77", "-compression_level", "6", "-preset", "photo",
  "-start_number", "1", (Join-Path $deskStage "frame_%04d.webp"))

$effMobileFps = $MobileFps
while ([math]::Ceiling($masterFrames * $effMobileFps / $DesktopFps) -gt $MobileMaxFrames -and $effMobileFps -gt 8) {
  $effMobileFps--
}
if ($effMobileFps -lt $MobileFps) {
  Write-Host "Adjusted mobile FPS from $MobileFps to $effMobileFps to stay under $MobileMaxFrames-frame iOS memory guardrail." -ForegroundColor Yellow
}

Invoke-Tool ffmpeg @("-hide_banner", "-loglevel", "error", "-y", "-i", $master,
  "-vf", "fps=$effMobileFps,scale=-2:1280:flags=lanczos,crop=720:1280,setsar=1,format=yuv420p",
  "-c:v", "libwebp", "-quality", "72", "-compression_level", "6", "-preset", "photo",
  "-start_number", "1", (Join-Path $mobStage "frame_%04d.webp"))

$deskTotal = (Get-ChildItem $deskStage -Filter "frame_*.webp").Count
$mobTotal  = (Get-ChildItem $mobStage  -Filter "frame_*.webp").Count
if ($deskTotal -lt 1 -or $mobTotal -lt 1) {
  throw "Frame export validation failed (desktop=$deskTotal, mobile=$mobTotal). Existing frames preserved."
}

foreach ($pair in @(@($deskStage, $deskDir), @($mobStage, $mobDir))) {
  $src = $pair[0]
  $dst = $pair[1]
  if (Test-Path $dst) { Remove-Item -Recurse -Force $dst }
  Move-Item -Path $src -Destination $dst
}
$mobSeams  = $seams | ForEach-Object { [math]::Min($mobTotal - 1, [int][math]::Round($_ * $effMobileFps / $DesktopFps)) }

if ($mobTotal -gt $MobileMaxFrames) {
  Write-Warning "Mobile sequence has $mobTotal frames (> $MobileMaxFrames). Shorten clips or lower -MobileFps."
}

# 4. frames-config.js
$cfgPath = Join-Path $SiteDir "js/frames-config.js"
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $cfgPath) | Out-Null
$stamp = (Get-Date).ToString("s")
$ver   = (Get-Date).ToString("yyyyMMdd-HHmmss")
$cfg = @"
/* AUTO-GENERATED by pipeline/build_frames.ps1 on $stamp. Do not edit by hand. */
window.FRAMES_CONFIG = {
  version: '$ver',
  desktop: { path: 'frames/desktop/', total: $deskTotal, referenceTotal: $deskTotal, fps: $DesktopFps, width: 1600, height: 900, seams: [$($seams -join ', ')] },
  mobile:  { path: 'frames/mobile/',  total: $mobTotal, fps: $effMobileFps, width: 720, height: 1280, seams: [$($mobSeams -join ', ')] }
};
"@
Set-Content -Path $cfgPath -Value $cfg -Encoding UTF8

$deskMB = [math]::Round(((Get-ChildItem $deskDir | Measure-Object Length -Sum).Sum / 1MB), 1)
$mobMB  = [math]::Round(((Get-ChildItem $mobDir  | Measure-Object Length -Sum).Sum / 1MB), 1)
Write-Host ""
Write-Host "Desktop: $deskTotal frames ($deskMB MB)   seams: $($seams -join ', ')" -ForegroundColor Green
Write-Host "Mobile : $mobTotal frames ($mobMB MB)    seams: $($mobSeams -join ', ')" -ForegroundColor Green
Write-Host "Wrote $cfgPath" -ForegroundColor Green
