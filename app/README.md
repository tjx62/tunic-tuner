# Tunic Bridge app

The live bridge (the `bridge/` package, reused unchanged) with a settings page and a tray icon.

## Run from source
From the repo root, Python 3.9+:

    python -m pip install -r app/requirements.txt
    python app/bridge_app.py

Without a tray (nothing to install): `python app/bridge_app.py --no-tray`, Ctrl+C to stop.

The settings page is at `http://127.0.0.1:8814/` (game target and its connection, picker link, Sail port, RetroArch address, live log), next to the bridge's `/status`, `/state`, `/colors` and `/restore`. The tray menu has **Open** and **Quit**. Starting it a second time opens the running app's page and exits. Stop `tools/live_bridge.py` first: both use the same ports.

On Linux the tray needs a desktop with a system tray (see the pystray docs for its backends).

## Settings
Stored in `%APPDATA%\TunicBridge\settings.json` (Windows) or `$XDG_CONFIG_HOME/tunic-bridge/settings.json` (default `~/.config/tunic-bridge`). A missing or broken file, or a broken value, means the default.

| Key | Default | Meaning |
| --- | --- | --- |
| `game_target` | `retroarch` | `soh` or `retroarch`; stored for the app, the picker still chooses the target per request |
| `http_port` | `8814` | page and bridge API (change the picker's bridge address to match) |
| `sail_port` | `43384` | Ship of Harkinian connects here; `0` = off |
| `retroarch` | `127.0.0.1:55355` | RetroArch network command `host:port` |

`GET /settings` returns `{settings, defaults, restart_required}`. `POST /settings` (JSON, any subset of the keys) saves them; one bad value rejects the whole request. Port and address changes apply after a restart. Only the app's own page may call it.

`GET /log` (app's own page only) returns `{lines: [{time, text}], link: {origin, seen_ago}}`: the last 200 log lines, kept in memory, and when a picker page last called the bridge. Other parts of the app add lines with `Bridge.log.add(text)`.

## Tests
`python -m unittest discover -s . -p 'test_*.py'` from the repo root (no display or extra packages needed), and `node app/ui/test_logic.cjs` for the page logic.
