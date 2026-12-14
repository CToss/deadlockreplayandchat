"""Update check against the repo's latest GitHub release, and a self-replace for the packaged .exe."""
import json, os, re, subprocess, sys, tempfile, urllib.request
from version import APP_VERSION, REPO, EXE_NAME

UA = {"User-Agent": "DeadlockReplayFinder-updater", "Accept": "application/vnd.github+json"}


def vtuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:4]) or (0,)


def latest_release(timeout=8):
    """{'version','url','asset_url','size','notes'} of the newest release, or None (offline, no release, private repo...)."""
    try:
        req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest", headers=UA)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            j = json.load(r)
        asset = next((a for a in j.get("assets", []) if a.get("name") == EXE_NAME), None)
        return {"version": str(j.get("tag_name", "")).lstrip("vV"), "url": j.get("html_url", ""),
                "asset_url": asset and asset.get("browser_download_url"), "size": asset and asset.get("size"),
                "notes": (j.get("body") or "").strip()}
    except Exception:
        return None


def newer(info):
    return bool(info) and vtuple(info["version"]) > vtuple(APP_VERSION)


def download(info, dest_dir, progress=None):
    """Download the release .exe into dest_dir; returns its path. Raises on any problem."""
    os.makedirs(dest_dir, exist_ok=True)
    path = os.path.join(dest_dir, EXE_NAME + ".new")
    req = urllib.request.Request(info["asset_url"], headers={"User-Agent": UA["User-Agent"]})
    with urllib.request.urlopen(req, timeout=30) as r, open(path, "wb") as f:
        total = int(r.headers.get("Content-Length") or info.get("size") or 0); got = 0
        while chunk := r.read(1 << 18):
            f.write(chunk); got += len(chunk)
            if progress and total: progress(got / total)
    with open(path, "rb") as f:
        if f.read(2) != b"MZ": raise RuntimeError("downloaded file is not a Windows program")
    if info.get("size") and os.path.getsize(path) != info["size"]: raise RuntimeError("download was incomplete")
    return path


def swap_and_restart(new_path, target=None):
    """Hand over to a tiny script that waits for this program to exit, replaces the .exe and starts it again."""
    target = target or sys.executable
    bat = os.path.join(tempfile.gettempdir(), "drf_update.bat")
    with open(bat, "w") as f:
        f.write('@echo off\nset n=0\n:retry\n'
                f'move /y "{new_path}" "{target}" >nul 2>&1\n'
                'if not errorlevel 1 goto done\nset /a n+=1\nif %n% GEQ 40 goto done\n'
                'ping -n 2 127.0.0.1 >nul\ngoto retry\n:done\n'
                f'start "" "{target}"\ndel "%~f0"\n')
    env = {k: v for k, v in os.environ.items() if not k.startswith(("_MEI", "_PYI"))}       # new copy must unpack itself afresh
    subprocess.Popen(["cmd", "/c", bat], env=env, creationflags=0x08000000 | 0x00000008, close_fds=True)   # no window, detached
