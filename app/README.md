# Tunic Bridge app

The default way to run the live bridge (the `bridge/` package): a settings page and a tray icon, no Python or terminal. `python tools/live_bridge.py` is the alternative for developers and advanced users. The app starts every service `tools/live_bridge.py` starts (RetroArch, Ship of Harkinian, Azahar, Project64 and Twitch chat), from the same code (`bridge/services.py`).

## Download
CI (`.github/workflows/bridge-app.yml`) builds `TunicBridge-windows.zip` and `TunicBridge-linux-x86_64` as workflow artifacts; `v*` tags attach them, with `SHA256SUMS.txt`, to a GitHub release.

- **Windows:** unzip `TunicBridge-windows.zip` (right-click, Extract All) to a folder you keep, such as `Documents\TunicBridge`, then double-click `TunicBridge\TunicBridge.exe`. Don't run it from inside the zip, and keep the `_internal` folder next to the exe. "Start with Windows" points at the exe in that folder, so move the folder first, then switch it on. The exe is not signed, so Windows may warn before the first run (see [Windows says it's a virus](#windows-says-its-a-virus)).
- **Linux:** one file, `TunicBridge-linux-x86_64`; `chmod +x` it first.

The app has no console: messages go to `app.log` next to the settings file.

## Verify your download
Each release also has a `SHA256SUMS.txt` file and a signed build provenance attestation. In the folder with the downloaded files:

    sha256sum -c SHA256SUMS.txt --ignore-missing

On Windows (PowerShell), compare the result with the line for your file in `SHA256SUMS.txt`:

    Get-FileHash .\TunicBridge-windows.zip -Algorithm SHA256

To check that GitHub Actions built the file from this repository (needs the [GitHub CLI](https://cli.github.com/)):

    gh attestation verify TunicBridge-windows.zip -R tunic-tuner/tunic-tuner

## Windows says it's a virus
The app is open source but not code-signed yet, and it opens a local port and can start with Windows: things scanners score as suspicious. Microsoft Defender sometimes flags such builds by a guess (for example `Trojan:Win32/Wacatac.B!ml`, a machine-learning verdict, not a match with known malware). To lower the odds, the Windows build is a folder (nothing unpacks itself into `%TEMP%`), its bootloader is compiled by CI from source, and the exe carries product and version information.

If Windows still complains:

1. Check the download: the SHA-256 of `TunicBridge-windows.zip` must equal its line in the release's `SHA256SUMS.txt` (command above). If it differs, delete it and download again.
2. If it matches, you can restore the file from Defender's protection history (Windows Security, Virus & threat protection, Protection history), or build it yourself (below).
3. Report the false positive so Microsoft fixes it: <https://www.microsoft.com/en-us/wdsi/filesubmission> (choose "Software developer", upload the zip, say it is a false positive). Players can send it too.

## Updates
On start, and from **Check for updates**, the app asks the GitHub releases API for the newest `v*` release and shows a link when it is newer than `app/version.py`. Failures are silent (GitHub answers only for a public repository, since the app sends no sign-in). To release: change `app/version.py`, then push the matching `v*` tag; CI refuses a tag that differs.

## Build it yourself
From the repo root:

    python -m pip install -r app/requirements.txt
    python -m PyInstaller app/bridge_app.spec
    python app/smoke_test.py dist/TunicBridge          # Windows: the dist\TunicBridge folder (TunicBridge.exe inside)

Add `--tray` to the smoke test to also start the tray icon (needs a desktop, or `xvfb-run`).

## Run from source
From the repo root, Python 3.9+:

    python -m pip install -r app/requirements.txt
    python app/bridge_app.py

Without a tray (nothing to install): `python app/bridge_app.py --no-tray`, Ctrl+C to stop.

The settings page is at `http://127.0.0.1:8814/` (game target and its connection, picker link, Sail port, RetroArch and Azahar addresses, live log), next to the bridge's `/status`, `/state`, `/colors`, `/restore`, `/twitch/*` and `/chat/*`. The tray menu has **Open**, **Open picker** and **Quit**. Starting it a second time opens the running app's page and exits. Stop `tools/live_bridge.py` first: both use the same ports.

### Open picker (no Python, no Docker, no internet)
The settings page has an **Open picker** button and the tray menu an **Open picker** item. Both open your default browser at `http://127.0.0.1:8814/picker/index.html?mode=3d` (your own port if you changed it). The app serves the picker's static files itself, read-only, under `/picker/` (`app/picker_site.py`): the same list `tools/build_pages.py` builds the hosted site from, with the same Content-Security-Policy, and `connect-src` also names the app's own address. The page is on the app's own address, so Live needs no browser prompt and works in Safari too; its address field is filled in with that address. The Twitch panel needs the local picker (`Start.bat` or Docker), as on the hosted page. In the exe the files are bundled by `app/bridge_app.spec` (about 8 MiB compressed; the `.glb` models are inside `app3d.js`, so they are not stored twice). From source they are read from the repo.

On Linux the tray needs a desktop with a system tray (see the pystray docs for its backends).

## Settings
Stored in `%APPDATA%\TunicBridge\settings.json` (Windows) or `$XDG_CONFIG_HOME/tunic-bridge/settings.json` (default `~/.config/tunic-bridge`). A missing or broken file, or a broken value, means the default.

| Key | Default | Meaning |
| --- | --- | --- |
| `game_target` | `retroarch` | `soh`, `retroarch`, `azahar` or `pj64` (OoT3D, Europe or USA Rev 1); stored for the app, the picker still chooses the target per request |
| `http_port` | `8814` | page and bridge API (change the picker's bridge address to match) |
| `sail_port` | `43384` | Ship of Harkinian connects here; `0` = off |
| `retroarch` | `127.0.0.1:55355` | RetroArch network command `host:port` |
| `azahar` | `127.0.0.1:45987` | Azahar RPC server `host:port` ([how to turn it on](../docs/Azahar.md)) |
| `start_with_os` | `false` | start at sign-in (**Start with Windows** on the page); applies at once |
| `pj64_port` | `8815` | the Project64 script (`mods/project64/tunic-bridge.js`) connects here; `0` = off |
| `bind` | `127.0.0.1` | IPv4 address the page, the API and the game ports listen on |
| `twitch_connect_on_start` | `false` | read Twitch chat at start, if already signed in (the CLI's `--twitch`) |
| `twitch_channel` | empty | channel whose chat to read; empty = the signed-in account's (`--twitch-channel`) |
| `twitch_client_id` | the app's public Client ID | your own Twitch app, a public client (`--twitch-client-id`) |

A busy Sail or Project64 port only turns that one off (the log says so). `app/test_parity.py` fails when `tools/live_bridge.py` gets an option with no setting here.

### Twitch and StreamElements files
`settings.json` stays in the app's own folder, but the sign-in (`twitch_token.json`), the chat rules (`chat.json`) and the StreamElements token are in the **CLI's** folder, `%APPDATA%\tunic-picker-bridge` (or `~/.config/tunic-picker-bridge`). A streamer who signed in with `tools/live_bridge.py` is already signed in in the app, and the other way round. There is no setting for another folder (the CLI's `--config-dir`). The `/twitch/*` and `/chat/*` routes are the CLI's ([Twitch chat](../docs/Twitch-chat.md)); tokens are never logged, shown in the log view or returned over HTTP.

Autostart is a `TunicBridge` value under `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` on Windows, and `~/.config/autostart/tunic-bridge.desktop` on Linux.

`GET /settings` returns `{settings, defaults, restart_required}`. `POST /settings` (JSON, any subset of the keys) saves them; one bad value rejects the whole request. Port and address changes apply after a restart. Only the app's own page may call it.

### The settings page covers the whole CLI
The page sets every key above (ports, **Bind address**, Twitch channel and Client ID, connect on start). A bind address other than `127.0.0.1` shows the same warning as [SECURITY.md](../SECURITY.md): no password, anyone on the network can change colors and chat settings. Ports, addresses, channel and Client ID say "quit and open again", as before.

**Twitch** has sign in (the page shows the code big and a button that opens Twitch; it follows `/twitch/status` until you approve), sign out, Connect and Disconnect. The **chat rules** (command, mods only, cooldowns, rate limit) and the **channel points, bits, tips and hype train** switches use `GET`/`PUT /chat/config`; the page sends back the settings it does not show unchanged. The rest (blocked colors, allowed tunics, replies, rainbow speed) stays in the picker's Twitch panel: duplicating that whole editor here would be a second copy to keep in step.

**StreamElements token** (replaces `--streamelements-login` / `--streamelements-logout`): a password field with **Save token** and **Delete token**. `POST /streamelements/token` (`{"token": "..."}`) and `DELETE /streamelements/token` answer only the app's own page (like `/settings`). They return only `{has_token}`; the token is never returned, logged or shown in the log view (`app/test_server_token.py`), and the page clears the field when it sends it. A running tips reader restarts with a new token and stops when it is deleted. The page learns `has_token` from `GET /twitch/status` (`tips.has_token`). Tips, channel points and bits run only while chat is connected: the page says which step is left (sign in, tick the switch and Save chat rules, press Connect), shows a status line from `tips` / `eventsub`, and the live log gets `StreamElements tips: listening|stopped|<error>` and `Twitch channel points / bits: ...` when they change (`Bridge._watch_events`).

`GET /update` returns `{current, latest, available, url}`; `POST /update` asks GitHub first and adds `checked` (both app's own page only).

`GET /log` (app's own page only) returns `{lines: [{time, text}], link: {origin, seen_ago}}`: the last 200 log lines, kept in memory, and when a picker page last called the bridge. Other parts of the app add lines with `Bridge.log.add(text)`.

## Tests
`python -m unittest discover -s . -p 'test_*.py'` from the repo root (no display or extra packages needed), `node app/ui/test_logic.cjs` for the page logic, and `node tools/test_picker_link.cjs` for the picker's download link. `app/test_picker_site.py` covers `/picker/` (files, content types, traversal).
