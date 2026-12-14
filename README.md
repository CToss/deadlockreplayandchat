# Deadlock Replay Finder

A dark-themed desktop app for finding, downloading and reading **Deadlock** match replays.
Search recent matches by rank and hero, grab the replay files, and read the in-game chat of any replay
as game-style chat bubbles.

> Unofficial fan tool. Not affiliated with or endorsed by Valve. Match data comes from the community
> [deadlock-api.com](https://deadlock-api.com).

## Screenshots

Player names are anonymised.

**Matches**

![Matches tab](screenshots/matches.png)

**Downloads**

![Downloads tab](screenshots/downloads.png)

**Chat transcript**

![Chat tab](screenshots/chat.png)

## Features

- **Matches** - search recent matches by rank range, hero, date window and result count. Each row shows the
  winner, KDA, accuracy, average rank and both teams' heroes. Optional minimum-accuracy filter and sort by accuracy.
- **Low Priority** - the same search for low-priority (penalty queue) matches, with the players' ranks estimated.
- **Downloads** - everything saved on disk, with tags for replays the game saved itself (IN-GAME) and quick buttons
  to open a match's chat or delete the file. Filter by type and by where it came from.
- **Chat** - reads the chat straight out of a replay file (no game needed) and shows it like in-game: all chat vs
  team chat, hero heads on the side, search, copy transcript, and a zoom slider for the transcript only.
- **Translate** - optional translation of non-English chat lines shown under each bubble.
  It is off by default, asks before first use, and sends only the chat text to Google Translate.
- **Select, copy and download** - copy match IDs, save an ID list, copy a `playdemo` console command for
  Deadlock, or download the selected replays (optionally decompressed to `.dem`).
- First-run guided tour (replay it any time with the **?** button), a Show-log toggle, window-size UI scaling.

## Download

Grab **DeadlockReplayFinder.exe** from the [latest release](../../releases/latest). It is one file: no installer and no Python needed.
Windows may show a "Windows protected your PC" warning because the file isn't code-signed - click **More info -> Run anyway**.
It finds your Deadlock folder automatically (otherwise use **Browse**) and keeps its settings in `%APPDATA%\DeadlockReplayFinder`.

## Run from source

Requirements: Windows, Python 3 and [Pillow](https://pypi.org/project/pillow/) (used for icons and images).

```powershell
pip install pillow
python src/deadlock_replays.py
```

Replays are saved to the folder shown in the **Save to** box (found automatically from your Steam install; change it with **Browse**).
To play one in the game, use **Copy playdemo** and paste the command into Deadlock's console.

## Files it creates

Settings and caches (`settings.json`, `names.json`, `ranks.json`, `library.json`, `chats.json`,
`translations.json`, `icons/`) are created next to the script on first run (or in `%APPDATA%\DeadlockReplayFinder` for the .exe). They are git-ignored.

## Notes

- Replays are published by Deadlock a while after a match ends, so a very recent match may say
  "not ready yet" - try again later. Very old replays expire.
- Needs an internet connection for match search, downloads, names, ranks and optional translation.

## Build the .exe yourself

```powershell
pip install pyinstaller pillow
./scripts/build_exe.ps1
```

## Updates

The app checks this repo's latest release at startup (quietly, in the background). If a newer version exists it offers
**Update now**, **Later** or **Skip this version**; updating downloads the new .exe, replaces itself and restarts.
(This needs the repo to be public; if the check can't reach GitHub it does nothing.)

To publish an update as the maintainer:

```powershell
./scripts/publish_release.ps1 -Version 1.2.0 -Notes "What changed"
```
