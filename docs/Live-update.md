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
- **From source:** `python tools/live_bridge.py` from the repo folder. Python 3 standard library only, nothing to install. It listens on `127.0.0.1:8814` for the browser. `python tools/live_bridge.py --help` lists its options.
- **Bridge app:** `TunicBridge.exe` (Windows) or `TunicBridge-linux-x86_64`, from the [latest release](https://github.com/tjx62/tunic-tuner/releases/latest). The same bridge with a settings page and a tray icon, no Python needed: see [app/README.md](../app/README.md). The app and the command line both use port 8814, so run one at a time.

![The Tunic Bridge app's settings page: game target, connection addresses, app options and live log](images/bridge-app.png)

- **With Docker:** the page in the container talks to the bridge from your browser, so run the bridge on the host where the game runs, not in Docker. The default bridge address `http://127.0.0.1:8814` works.
- **Game on another machine or in WSL:** `--bind 0.0.0.0` opens the bridge to your network. It has no password, so only do this on a network you trust (see [SECURITY.md](../SECURITY.md)).
- The bridge only accepts requests from pages on `localhost` / `127.0.0.1`.

## Which game gets the color
The picker sends to the game picked in its *Game* list. Colors from [Twitch](Twitch-chat.md) go to the game last used, if it still answers; otherwise Ship of Harkinian if connected, else RetroArch with a supported game, else Azahar with Ocarina of Time 3D, else Project64 if its script is connected.
