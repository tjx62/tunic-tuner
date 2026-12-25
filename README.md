# Tunic Tuner — Ocarina of Time Tunic Colors

Pick a tunic color, see its true in-game shade and try it on Young & Adult Link with N64, 3DS or Remake models. Then send it live to RetroArch, Ship of Harkinian, Azahar or Project64, or let your Twitch chat choose — donate-hex approved.

![Tunic Tuner with a purple tunic on Young and Adult Link next to the color wheel](docs/images/hero.png)

**Full documentation: the [Wiki](https://github.com/tunic-tuner/tunic-tuner/wiki)**, also in [`docs/`](docs/Home.md).

## Run
- **Hosted (easiest):** open <https://tunic-tuner.github.io/tunic-tuner/>. Nothing to install; for Live update you still run the [Tunic Bridge app](app/README.md) and allow the browser's "access other apps on this device" prompt. Safari can't do Live from the hosted page ([browsers](docs/Getting-started.md#browsers-and-the-hosted-picker)).
- **No internet, or you prefer local:** run the [Tunic Bridge app](app/README.md) and choose **Open picker** (button on its settings page, or the tray menu). It serves the picker itself from `http://127.0.0.1:8814/picker/index.html?mode=3d`: no Python, no Docker, Live works in every browser.
- **Developers:** `Start.bat` (Windows, <http://localhost:8812/index.html>), `docker compose up -d` (same address) or `python -m http.server 8813` (<http://localhost:8813/index.html>).

The local options need a local server: the page loads ES modules. More options: [Getting started](docs/Getting-started.md).

## Features
![Picking presets and dragging the color wheel while both Links' tunics recolor](docs/images/recolor.gif)

![Switching the models between N64, 3DS and Remake](docs/images/versions.gif)

- Color wheel, hex input (`#` optional), canon presets and random colors
- The real Young and Adult Link models from **Ocarina of Time (N64)**, **Ocarina of Time 3D** and the **Switch 2 remake** (preview only); only the tunic and hat are recolored
- Shows the color the game will really display: N64 snaps colors to 16-bit, 3DS uses your hex as is
- **Live update** in a running game through a small bridge program ([details](docs/Live-update.md)):

  ![The picker on top and Ocarina of Time running in RetroArch below: picking presets and dragging the color wheel changes Young Link's tunic in the game](docs/images/live-game.gif)

  | Game | Emulator or port | Setup |
  | --- | --- | --- |
  | OoT N64 (NTSC, PAL, GameCube builds) | RetroArch + Mupen64Plus-Next | [RetroArch](docs/RetroArch.md) |
  | OoT PC port | Ship of Harkinian 9.x | [Ship of Harkinian](docs/Ship-of-Harkinian.md) |
  | OoT 3D (Europe, USA Rev 1) | Azahar | [Azahar](docs/Azahar.md) |
  | OoT N64 (NTSC-U 1.2) | Project64 4.x (Windows) | [Project64](docs/Project64.md) |

- **Stream control:** [Twitch chat](docs/Twitch-chat.md) `!tunic` commands, [channel points and bits](docs/Channel-points-and-bits.md), a [rainbow during hype trains](docs/Hype-train.md) and [StreamElements tips](docs/StreamElements-tips.md)

## Quick start: live update
1. Start the bridge on the computer that runs the game: the [Tunic Bridge app](app/README.md) from the [latest release](https://github.com/tunic-tuner/tunic-tuner/releases/latest): on Windows unzip `TunicBridge-windows.zip` and start `TunicBridge.exe` (if Windows calls it a virus: [why and what to do](app/README.md#windows-says-its-a-virus)). Developers: `python tools/live_bridge.py`.
2. Turn on the emulator's remote control: see its page in the table above.
3. In the picker, pick the game and tick **Live**.

## Development
Setup, tests, the 3D models, security checks and pull requests: [Local development](docs/Local-development.md). What each file does: [Project layout](docs/Project-layout.md). Security reports and the threat model: [SECURITY.md](SECURITY.md).

## Contributing
`main` changes only through a reviewed pull request with all checks green; see [AGENTS.md](AGENTS.md) for the branching flow. Documentation lives in `docs/` and is copied to the Wiki when it changes on `main`, so update the docs in the same pull request as the code they describe.
