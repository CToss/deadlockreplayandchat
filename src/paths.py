"""Where things live. Read-only resources (icons, emblems) sit next to the code, or inside the packaged .exe;
the app's own data (settings, caches) goes to a per-user folder when packaged, or next to the code when run from source."""
import os, re, sys

FROZEN = bool(getattr(sys, "frozen", False))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))               # repo root (source layout: src/ lives inside it)
BUNDLE = getattr(sys, "_MEIPASS", ROOT)                                          # contains assets/ (icons, emblems)
if FROZEN:
    DATA = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "DeadlockReplayFinder")
else:
    DATA = ROOT
try:
    os.makedirs(DATA, exist_ok=True)
except OSError:
    pass


def find_replay_dir():
    """Deadlock's replays folder in any Steam library, else a folder in Documents."""
    libs = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            steam = winreg.QueryValueEx(k, "SteamPath")[0]
        libs.append(steam)
        with open(os.path.join(steam, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="ignore") as f:
            libs += [p.replace("\\\\", "\\") for p in re.findall(r'"path"\s+"([^"]+)"', f.read())]
    except Exception:
        pass
    for lib in libs:
        game = os.path.join(lib, "steamapps", "common", "Deadlock")
        if os.path.isdir(game): return os.path.join(game, "game", "citadel", "replays")
    return os.path.join(os.path.expanduser("~"), "Documents", "Deadlock Replays")
