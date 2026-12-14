# Builds dist\DeadlockReplayFinder.exe (single file, no Python needed to run it).
# Needs: pip install pyinstaller pillow   (set $env:PYTHON if `python` isn't on your PATH)
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $root
$py = if ($env:PYTHON) { $env:PYTHON } else { "python" }
& $py -m PyInstaller --noconfirm --clean --onefile --windowed --name DeadlockReplayFinder `
  --icon "$root\assets\app.ico" --add-data "$root\assets;assets" --paths "$root\src" `
  --distpath "$root\dist" --workpath "$root\build" --specpath "$root\build" "$root\src\deadlock_replays.py"
