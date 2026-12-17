# Azahar (3DS)

The bridge changes Link's tunic and hat in **Ocarina of Time 3D** running in [Azahar](https://azahar-emu.org/), the 3DS emulator. The unmodified game works; no Randomizer needed. Supported versions: **Europe** (title id `0004000000033600`) and **USA (Rev 1)** (`0004000000033500`). USA Rev 0 has not been tested. Any other game, including the Japanese version, gets a `501` saying so, and nothing is written.
1. In Azahar, with no game running (the box is greyed out while one runs): **Emulation → Configure → Debug → Enable RPC server**.
2. Start the game and load a save, then start the [Tunic Bridge app](../app/README.md) (it looks for Azahar at `127.0.0.1:45987`; change **Azahar** in its settings, or `--azahar HOST:PORT` on the command line, `python tools/live_bridge.py`). `http://127.0.0.1:8814/status` shows `"azahar_game": {"state": "ready", ...}` (or `waiting` before a save is loaded, `unsupported` for another game).
3. In the picker choose **3DS**, pick **Azahar (3DS)** in the *Game* list and tick **Live**. **Restore the game's colors** (or unticking Live) undoes it. Colors can also come from Twitch chat, or by hand:
   ```
   curl -X POST "http://127.0.0.1:8814/colors?target=azahar" -d '{"kokiri":"#d01818","goron":"#ffd000","zora":"#e040e0"}'
   curl -X POST "http://127.0.0.1:8814/restore?target=azahar"
   ```
- **Optional [tunic mod](../mods/oot3d/README.md):** a small patch you drop into Azahar's mods folder. The game then paints the tunic itself, so colors stay through area changes with no flash of green. The bridge finds it on its own; `/status` shows `"mode": "mod"`, or `"repaint"` without it.
- **Area changes without the mod:** the game reloads Link's own colors on every area change (door, loading zone, void-out). The bridge notices and paints again; you may see green for a moment. It also follows growing up and back, and changing tunics.
- Child Link wears only the Kokiri tunic, so only the `kokiri` color shows on them. Adult Link has a color for each of the three.
- `restore` puts the game's own colors back.
- The color is painted into the tunic's texture, so shading and the belt stay as they were.
- **Only on a network you trust.** Azahar's RPC server has no password and listens on **all network interfaces** (UDP 45987), so anyone who can reach your computer can read and write the game's memory while it is on. Turn it off when you don't need it, and don't let your firewall open it to others.
