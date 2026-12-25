# Live update

Tick **Live** in the picker and the tunic changes in the running game while you drag. A small program, the **bridge**, runs on the computer with the game and passes the colors from the browser to the emulator.

![The picker on top and Ocarina of Time running in RetroArch below: picking presets and dragging the color wheel changes Young Link's tunic in the game](images/live-game.gif)

![The picker's Apply to your game panel with Live ticked and RetroArch connected](images/live-update.png)

## Supported games

| Game | Emulator or port | Page |
| --- | --- | --- |
| Ocarina of Time (N64 NTSC, PAL and GameCube builds) | RetroArch + Mupen64Plus-Next | [RetroArch (N64)](RetroArch.md) |
| Ocarina of Time (PC port) | Ship of Harkinian 9.x | [Ship of Harkinian](Ship-of-Harkinian.md) |
| Ocarina of Time 3D (Europe, USA Rev 1) | Azahar | [Azahar (3DS)](Azahar.md) |
| Ocarina of Time (N64 NTSC-U 1.2) | Project64 4.x (Windows) | [Project64](Project64.md) |

The Switch 2 remake models are preview only: no live update.

## The bridge
- **Tunic Bridge app (recommended):** download `TunicBridge-windows.zip` (unzip it, then start `TunicBridge.exe` inside; if Windows warns, see [Windows says it's a virus](../app/README.md#windows-says-its-a-virus)) or `TunicBridge-linux-x86_64` from the [latest release](https://github.com/tunic-tuner/tunic-tuner/releases/latest) and start it. No Python, no terminal; a settings page (`http://127.0.0.1:8814/`) and a tray icon. Every setting below is on that page: see [app/README.md](../app/README.md).
- **Command line (developers, advanced):** `python tools/live_bridge.py` from the repo folder. Python 3 standard library only, nothing to install; `--help` lists its options. The app and the command line both use port 8814, so run one at a time.

![The Tunic Bridge app's settings page: game target, connection addresses, app options and live log](images/bridge-app.png)

- **With Docker:** the page in the container talks to the bridge from your browser, so run the bridge on the host where the game runs, not in Docker. The default bridge address `http://127.0.0.1:8814` works.
- **Game on another machine or in WSL:** set **Bind address** to `0.0.0.0` in the app (command line: `--bind 0.0.0.0`). This opens the bridge to your network. It has no password, so only do this on a network you trust (see [SECURITY.md](../SECURITY.md)).
- The bridge only accepts requests from pages on `localhost` / `127.0.0.1` and from the hosted picker, `https://tunic-tuner.github.io`. To test with another https page, start it with `--allow-origin https://host:port` (or set `TUNIC_BRIDGE_ORIGINS`); exact origins only, no wildcards.
- **From the hosted picker:** Chrome, Edge and Firefox ask once whether the site may "access other apps and services on this device" (address-bar prompt, or Site settings > Apps on device); allow it. **Safari blocks this from a hosted page**; use the local picker (`Start.bat` or Docker) instead.

## Which game gets the color
The picker sends to the game picked in its *Game* list. Colors from [Twitch](Twitch-chat.md) go to the game last used, if it still answers; otherwise Ship of Harkinian if connected, else RetroArch with a supported game, else Azahar with Ocarina of Time 3D, else Project64 if its script is connected.
