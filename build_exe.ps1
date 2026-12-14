# Builds dist\DeadlockReplayFinder.exe (single file, no Python needed to run it).
# Needs: pip install pyinstaller pillow
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $here
$py = if ($env:PYTHON) { $env:PYTHON } else { "python" }
& $py -m PyInstaller --noconfirm --clean --onefile --windowed --name DeadlockReplayFinder `
  --icon "$here\app.ico" --add-data "$here\assets;assets" --add-data "$here\app.ico;." --add-data "$here\app_preview.png;." `
  --distpath "$here\dist" --workpath "$here\build" --specpath "$here\build" deadlock_replays.py
