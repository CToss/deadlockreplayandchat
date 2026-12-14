# Ships a new version: bumps version.py, builds the .exe, commits + pushes, and creates the GitHub release.
# Running copies of the app notice the new release at startup and offer to update themselves.
# Usage:  ./scripts/publish_release.ps1 -Version 1.2.0 -Notes "What changed"
param([Parameter(Mandatory)][string]$Version, [string]$Notes = "")
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)      # repo root
Set-Location $here
$gh = (Get-Command gh -ErrorAction SilentlyContinue).Source
if (-not $gh) { $gh = "C:\Program Files\GitHub CLI\gh.exe" }

(Get-Content src\version.py) -replace 'APP_VERSION = "[^"]*"', "APP_VERSION = `"$Version`"" | Set-Content src\version.py -Encoding utf8
Remove-Item "$here\dist\DeadlockReplayFinder.exe" -ErrorAction SilentlyContinue
$ErrorActionPreference = "Continue"          # PyInstaller writes progress to stderr, which must not abort the script
& "$here\scripts\build_exe.ps1" | Out-Host
$ErrorActionPreference = "Stop"
if (-not (Test-Path "$here\dist\DeadlockReplayFinder.exe")) { throw "Build failed - no .exe produced" }
$ErrorActionPreference = "Continue"          # git writes progress to stderr too; judge by exit codes instead
git add -A
git commit -m "Release v$Version"
git push
if ($LASTEXITCODE -ne 0) { throw "git push failed" }
& $gh release create "v$Version" "$here\dist\DeadlockReplayFinder.exe" --title "Deadlock Replay Finder v$Version" --notes $Notes
