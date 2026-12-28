# AGENTS.md - handoff for any AI coding agent

Vendor-neutral notes so any agent (or human) can continue this project. Read this first, then `README.md`.
Keep this file current: update "Current state" and "Open items" at the end of every work session.

## What this is
Deadlock Replay Finder: a Windows desktop app (Python + Tkinter, stdlib plus Pillow) that searches recent
Deadlock matches by rank/hero via the public deadlock-api.com, downloads replay files, and reads the in-game chat
out of a replay. Shipped as a single PyInstaller .exe through GitHub Releases; the app self-updates from the latest release.

## Layout
- `src/deadlock_replays.py` - main window `App` (search, result rows, downloads tab, UI scaling). Largest file.
- `src/chat_tab.py`, `src/demochat.py` - Chat tab and the replay (.dem) chat parser.
- `src/widgets.py`, `src/palette.py` - custom widgets, colours, `SCALE`/`sc()` scaling helpers.
- `src/inputs.py`, `src/tutorial.py` - input widgets, first-run tour.
- `src/paths.py` - where data lives (next to code from source; `%APPDATA%\DeadlockReplayFinder` when frozen).
- `src/updater.py`, `src/version.py` - update check; `APP_VERSION` and `REPO` live in version.py.
- `assets/` - icons/images bundled into the exe. `screenshots/` - README images (player names anonymised).
- `scripts/build_exe.ps1`, `scripts/publish_release.ps1`, `scripts/make_icon.py`.
- Git-ignored, generated per user: `settings.json names.json ranks.json library.json chats.json translations.json icons/ dist/ build/`.

## Run, build, release
- Run from source: `pip install pillow`, then `python src/deadlock_replays.py`.
- Build exe only: `pip install pyinstaller pillow`, then `./scripts/build_exe.ps1` -> `dist\DeadlockReplayFinder.exe`.
- Release: `./scripts/publish_release.ps1 -Version X.Y.Z -Notes "..."`. It bumps version.py, builds, runs `git add -A`,
  commits "Release vX.Y.Z", pushes, and creates the GitHub release with the exe. **Because of `git add -A`, anything
  uncommitted in the tree ships in the release.** Check `git status` first. Releases are made only on the owner's say-so.
- There is no automated test suite; verify by running the app.

## Rules
- Stdlib only apart from Pillow; Python 3.8+ compatible; Windows only.
- Repo is public: never commit emails, personal paths, tokens, player data or the git-ignored caches.
- Machine-specific notes go in `AGENTS.local.md` (git-ignored), not here.
- Do not publish a release, bump the version or push unfinished work without the owner's approval.
- Make one change at a time, show it running, and wait for the owner's verdict before the next.
- Do not call the API harder than needed (it is a community service); keep chunked requests as they are.
- UI sizes must go through `sc()`/`reg()` so they follow window scaling.
- Only send chat text to Google Translate when the opt-in is on (it asks before first use); keep that behaviour.

## Current state (2026-12-28)
- Latest release: v1.1.2 (HEAD `3b3378d`), pushed and live. Main is in sync with origin.
- **Uncommitted, unreleased work in `src/deadlock_replays.py`** (a match-ID feature, not yet reviewed or approved):
  - Matches / Low Priority: a "Match ID" box; paste one or more IDs (any text, 5+ digit runs are parsed; URLs and
    `playdemo` lines work) and Search looks those matches up via `/v1/matches/metadata` in chunks of 40, ignoring other filters.
  - Downloads: a "Match ID" box that filters the list by part of an ID.
  - Not yet tried by the owner, not in README, and not covered in the first-run tour. Next step: run it, show the owner, then commit.

## Open items
1. **Window-resize snap fix (NOT approved, not started in code).** On resize the UI scale changes in 0.1 steps
   after a 250 ms debounce (`on_root_configure` / `check_scale` / `apply_scale` in deadlock_replays.py), then rows are
   rebuilt, so the layout visibly "snaps" instead of following the drag smoothly. A fix was discussed but the owner has
   not approved any design; do not implement before asking. Exact fix details were not recorded; confirm intent with the owner.
2. Review and finish the match-ID feature above (README + tour text), then release as 1.1.3 or 1.2.0 when approved.
3. Exe is not code-signed, so Windows shows a SmartScreen warning (documented in the README).
