# RetroArch (N64)

Drag the picker and watch the tunic change in the running game: RetroArch + Mupen64Plus-Next, Ocarina of Time **NTSC, PAL and GameCube builds** ([supported builds and live testing](#supported-n64-builds)). A small bridge (the [Tunic Bridge app](../app/README.md); or `tools/live_bridge.py` for developers) forwards the colors from the browser to RetroArch's network commands.

![The picker on top and Ocarina of Time running in RetroArch below: picking presets and dragging the color wheel changes Young Link's tunic in the game](images/live-game.gif)

1. In RetroArch: **Settings → Network → Network Commands: ON** (UDP port 55355), then start the game.
2. On the machine that runs your browser and RetroArch, start the [Tunic Bridge app](../app/README.md) (listens on `127.0.0.1:8814`; its settings page has the port and the **RetroArch** address). Command line instead: `python tools/live_bridge.py` (options `--port`, `--retroarch HOST:PORT`).
3. In the app, tick **Live: connect to RetroArch** (below the model view). The status names the game it found (*RetroArch connected: OoT NTSC 1.2*), or says *unsupported game version*, *Bridge not found* or *RetroArch not found*. Same and per-tunic modes are both followed; writes are throttled while you drag.
- **Docker:** the page in the container talks to the bridge from your browser, so run the bridge on the host (where RetroArch runs), not in Docker. Use the app at `http://localhost:8812/index.html`; the default bridge address `http://127.0.0.1:8814` works. If RetroArch is on another machine, set **RetroArch** to `HOST:55355` in the app (command line: `--retroarch HOST:55355`) (the bridge address field is under "How to set it up").
- The bridge only accepts requests from pages on `localhost` / `127.0.0.1`. It writes the exact hex (no 5-bit snapping) to the three tunic colors (Kokiri, Goron +3, Zora +6), using the core's word-swapped memory (`address ^ 3`). Disable any RetroArch cheat that sets the tunic color, or it will overwrite the live values every frame.
- **Game versions:** before writing, the bridge reads the game's build date from memory and picks that build's address. Any other game gets nothing written (see below).
- Test: `python -m unittest discover` from the repo folder runs all the bridge tests (fake RetroArch, Sail, Azahar and Project64, no emulator or game).

## Supported N64 builds

This table is for **RetroArch**. [Project64](Project64.md) works with NTSC-U 1.2 only.

| Build | Tunic color address | Tested |
| --- | --- | --- |
| NTSC 1.2 | `0x800F8128` | **Live**, in RetroArch + Mupen64Plus-Next: detected, and Link's tunic changes on screen |
| NTSC 1.0 | `0x800F7AD8` | From published sources only, never run |
| NTSC 1.1 | `0x800F7C98` | From published sources only, never run |
| GameCube Master Quest (Europe) | `0x800F4938` | From published sources only, never run |
| PAL 1.0 | `0x800F5A38` | From sourced table, not tested live |
| PAL 1.1 | `0x800F5A78` | From sourced table, not tested live |
| GameCube (Japan) | `0x800F6FF8` | From sourced table, not tested live |
| GameCube Master Quest (Japan) | `0x800F6FD8` | From sourced table, not tested live |
| GameCube (USA) | `0x800F6FD8` | From sourced table, not tested live |
| GameCube Master Quest (USA) | `0x800F6FB8` | From sourced table, not tested live |
| GameCube (Europe) | `0x800F4958` | From sourced table, not tested live |
| GameCube Collector's Edition (Japan) | `0x800F6FD8` | From sourced table, not tested live |

The sources for each address are in [`bridge/n64_versions.py`](../bridge/n64_versions.py). Everything else writes nothing and says *unsupported game version*:
- **OoT Randomizer:** it is built on NTSC 1.0 but does not use 1.0's tunic colors. It points the game at its own table, which moves between Randomizer releases, so writing to the 1.0 address would change nothing you see. The bridge spots the changed code and refuses it. Set tunic colors in the Randomizer's cosmetic settings instead. (Found by reading its source; no randomized ROM has been run.)
- **Other ROM hacks that change the build date, and other games.**

The refusal was also tried live, by changing the build date in a running 1.2 game's memory. The Randomizer check is covered by unit tests only.
