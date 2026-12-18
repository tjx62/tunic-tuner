# Project64 (N64)

The bridge changes the tunics in **Ocarina of Time NTSC-U 1.2** running in [Project64](https://www.pj64-emu.com/) **4.x** (Windows only), through a small script that runs inside the emulator: [`mods/project64/tunic-bridge.js`](../mods/project64/tunic-bridge.js).
1. In Project64 turn on the debugger: **Options → Configuration**, on **General settings** untick **Hide advanced settings**, then on the **Advanced** page tick **Enable debugger**. Restart Project64.
2. Open **Debugger → Scripts...** Click the **...** button to open Project64's `Scripts` folder and copy `tunic-bridge.js` into it. Double-click `tunic-bridge.js` in the list to run it. To have it start with Project64, right-click it and choose **Autorun...**
3. Start the game, then the bridge on the same machine: `python tools/live_bridge.py`. The script connects to `127.0.0.1:8815` and the script console says *connected*; `http://127.0.0.1:8814/status` shows `"pj64": true`. The order does not matter: the script keeps retrying.
4. In the picker choose **N64**, pick **Project64** in the *Game* list and tick **Live**. **Restore the game's colors** (or unticking Live) undoes it. Colors can also come from Twitch chat, or by hand. In Windows PowerShell:
   ```
   Invoke-RestMethod -Method Post "http://127.0.0.1:8814/colors?target=pj64" -Body '{"kokiri":"#d01818","goron":"#ffd000","zora":"#e040e0"}'
   Invoke-RestMethod -Method Post "http://127.0.0.1:8814/restore?target=pj64"
   ```
   With curl in bash (Git Bash, WSL):
   ```
   curl -X POST "http://127.0.0.1:8814/colors?target=pj64" -d '{"kokiri":"#d01818","goron":"#ffd000","zora":"#e040e0"}'
   curl -X POST "http://127.0.0.1:8814/restore?target=pj64"
   ```
- The colors stay through a game reset or a loaded save state: the script writes them again. If the bridge restarts, the script reconnects; if Project64 or the script restarts, the bridge sends the current colors again.
- `restore` writes the game's original colors back (Kokiri `#1E691B`, Goron `#641400`, Zora `#003C64`).
- **NTSC-U 1.2 only.** With any other ROM (including randomizer seeds, which are built on 1.0) the script says so in its console and writes nothing. `"pj64": true` only means the script is connected, whatever game is loaded.
- It writes the exact hex to the tunic bytes at `0x800F8128` (+3 Goron, +6 Zora). Turn off any cheat that sets the tunic color, or the two will fight.
- Another port: start the bridge with `--pj64-port N` and change `PORT` at the top of the script (`--pj64-port 0` turns it off).
- **Security:** the bridge listens on `127.0.0.1` only, so only programs on your computer can connect. It has no password; `--bind 0.0.0.0` opens it to your network.
