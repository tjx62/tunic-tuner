# Tunic Tuner — Ocarina of Time Tunic Colors

Pick a tunic color, see its true in-game shade and try it on Young & Adult Link with N64, 3DS or Remake models. Then send it live to RetroArch, Ship of Harkinian or Project64, or let your Twitch chat choose — donate-hex approved.

## Run
- Double-click `Start.bat` (starts a local static server and opens the app), **or**
- `python -m http.server 8813 --directory C:/path/to/tunic-picker` then open `http://localhost:8813/index.html`

- **Docker:** `docker compose up -d` (stop with `docker compose down`), or `docker build -t tunic-picker . && docker run -d -p 8812:8080 tunic-picker`, then open `http://localhost:8812/index.html`. To move it: `docker save tunic-picker | gzip > tunic-picker.tar.gz` on one machine and `docker load < tunic-picker.tar.gz` on another, or push the image to a registry.

An HTTP server is required because the app loads ES modules (three.js) for the real-model viewer.

Security: see [SECURITY.md](SECURITY.md) for how to report a vulnerability and the localhost API threat model.

## Features
- HSV color wheel + brightness, donate-style hex input (`#` optional), canon presets (Kokiri/Goron/Zora + fun ones), random
- **N64 / 3DS / Remake version switch** (next to the model view): swap both Link models between Ocarina of Time (N64), Ocarina of Time 3D and the Switch 2 remake (preview only) without reloading; orbit and tunic color carry over. Default N64; the choice is remembered in the browser. N64 snaps the in-game color to 16-bit R5G5B5; on 3DS the game (and the OoT3D Randomizer's custom tunic colors) use plain 8-bit RRGGBB, so the in-game hex equals your hex
- Live preview on **Young Link** and **Adult Link** — the real N64 models (`object_link_child` / `object_link_boy`), rebaked as static GLBs with their original N64 textures embedded, and mirrored as base64
- Tunic recoloring: explicit per-model `TUNIC_MATS` lists in `app3d.js` pick the tunic and hat materials (shoulders, chest, hat, skirt), which are tinted directly; everything else keeps its original texture colors
- R8G8B8 → R5G5B5 quantization chips: shows the donated hex and the true in-game color OoT can display (16-bit palettes snap 8-bit codes)

## Live update in RetroArch (optional)
Drag the picker and watch the tunic change in the running game: RetroArch + Mupen64Plus-Next, Ocarina of Time **NTSC, PAL and GameCube builds** ([supported builds and live testing](#supported-n64-builds)). A small bridge (`tools/live_bridge.py`, Python 3 standard library, nothing to install) forwards the colors from the browser to RetroArch's network commands.
1. In RetroArch: **Settings → Network → Network Commands: ON** (UDP port 55355), then start the game.
2. On the machine that runs your browser and RetroArch, start the bridge from the repo folder: `python tools/live_bridge.py` (listens on `127.0.0.1:8814`; options `--port`, `--retroarch HOST:PORT`).
3. In the app, tick **Live: connect to RetroArch** (below the model view). The status names the game it found (*RetroArch connected: OoT NTSC 1.2*), or says *unsupported game version*, *Bridge not found* or *RetroArch not found*. Same and per-tunic modes are both followed; writes are throttled while you drag.
- **Docker:** the page in the container talks to the bridge from your browser, so run the bridge on the host (where RetroArch runs), not in Docker. Use the app at `http://localhost:8812/index.html`; the default bridge address `http://127.0.0.1:8814` works. If RetroArch is on another machine, use `--retroarch HOST:55355` (the bridge address field is under "How to set it up").
- The bridge only accepts requests from pages on `localhost` / `127.0.0.1`. It writes the exact hex (no 5-bit snapping) to the three tunic colors (Kokiri, Goron +3, Zora +6), using the core's word-swapped memory (`address ^ 3`). Disable any RetroArch cheat that sets the tunic color, or it will overwrite the live values every frame.
- **Game versions:** before writing, the bridge reads the game's build date from memory and picks that build's address. Any other game gets nothing written (see below).
- Test: `python -m unittest discover` from the repo folder runs all the bridge tests (fake RetroArch, Sail, Azahar and Project64, no emulator or game).

### Supported N64 builds

This table is for **RetroArch**. [Project64](#live-update-in-project64) works with NTSC-U 1.2 only.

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

The sources for each address are in [`bridge/n64_versions.py`](bridge/n64_versions.py). Everything else writes nothing and says *unsupported game version*:
- **OoT Randomizer:** it is built on NTSC 1.0 but does not use 1.0's tunic colors. It points the game at its own table, which moves between Randomizer releases, so writing to the 1.0 address would change nothing you see. The bridge spots the changed code and refuses it. Set tunic colors in the Randomizer's cosmetic settings instead. (Found by reading its source; no randomized ROM has been run.)
- **Other ROM hacks that change the build date, and other games.**

The refusal was also tried live, by changing the build date in a running 1.2 game's memory. The Randomizer check is covered by unit tests only.

### Live update in Ship of Harkinian

Same bridge, same Live box: pick **Ship of Harkinian** in the *Game* list.
1. Start the bridge on the machine where SoH runs: `python tools/live_bridge.py`. Besides the browser port (8814) it **listens on `127.0.0.1:43384`** (`--sail-port` to change, `0` to turn off).
2. In SoH (9.x) open the menu and turn on **Network > Sail > Enable**. SoH's Sail remote is a TCP *client* that connects to that port (CVars `gRemote.Sail.Host` / `gRemote.Sail.Port` / `gRemote.Sail.Enabled`). The app shows *Waiting for SoH* until it connects, then *Connected to Ship of Harkinian*. If SoH was started first it keeps retrying; if you restart SoH it reconnects and gets the current colors again.
3. Tick **Live**. Dragging the picker sends, per tunic, `set gCosmetics.Link.KokiriTunic.Value #RRGGBBFF` and `set gCosmetics.Link.KokiriTunic.Changed 1` (same for `GoronTunic`, `ZoraTunic`) as NUL-terminated JSON. Same / per-tunic mode is followed. Colors are throttled and coalesced (latest wins). Unticking Live sets `Changed 0`, so the vanilla colors come back.
- **Running Crowd Control too?** It also uses port 43384 by default. Move Sail to another port, for example 43386: set SoH's `gRemote.Sail.Port` to `43386` and start the bridge with `python tools/live_bridge.py --sail-port 43386`.
- SoH gets the exact picker hex: it renders the tunic's color directly, so none of the N64 conversion is needed.
- **Docker setup** (compose project `tunic-picker`, app on `http://localhost:8812`): the bridge is *not* in the container. The game runs on the Windows host, so run the bridge on the Windows host too (`python tools/live_bridge.py`); your browser reaches it at `http://127.0.0.1:8814` and SoH connects to `127.0.0.1:43384`, both on the same host. If the game runs in WSL or another machine, start the bridge with `--bind 0.0.0.0` and point SoH's Sail host (`gRemote.Sail.Host`) at the bridge machine.

### Live update in Azahar (3DS)

The bridge changes Link's tunic and hat in **Ocarina of Time 3D** running in [Azahar](https://azahar-emu.org/), the 3DS emulator. The unmodified game works; no Randomizer needed. Supported versions: **Europe** (title id `0004000000033600`) and **USA (Rev 1)** (`0004000000033500`). USA Rev 0 has not been tested. Any other game, including the Japanese version, gets a `501` saying so, and nothing is written.
1. In Azahar, with no game running (the box is greyed out while one runs): **Emulation → Configure → Debug → Enable RPC server**.
2. Start the game and load a save, then start the bridge: `python tools/live_bridge.py` (it looks for Azahar at `127.0.0.1:45987`; `--azahar HOST:PORT` to change). `http://127.0.0.1:8814/status` shows `"azahar_game": {"state": "ready", ...}` (or `waiting` before a save is loaded, `unsupported` for another game).
3. In the picker choose **3DS**, pick **Azahar (3DS)** in the *Game* list and tick **Live**. **Restore the game's colors** (or unticking Live) undoes it. Colors can also come from Twitch chat, or by hand:
   ```
   curl -X POST "http://127.0.0.1:8814/colors?target=azahar" -d '{"kokiri":"#d01818","goron":"#ffd000","zora":"#e040e0"}'
   curl -X POST "http://127.0.0.1:8814/restore?target=azahar"
   ```
- **Optional [tunic mod](mods/oot3d/README.md):** a small patch you drop into Azahar's mods folder. The game then paints the tunic itself, so colors stay through area changes with no flash of green. The bridge finds it on its own; `/status` shows `"mode": "mod"`, or `"repaint"` without it.
- **Area changes without the mod:** the game reloads Link's own colors on every area change (door, loading zone, void-out). The bridge notices and paints again; you may see green for a moment. It also follows growing up and back, and changing tunics.
- Child Link wears only the Kokiri tunic, so only the `kokiri` color shows on them. Adult Link has a color for each of the three.
- `restore` puts the game's own colors back.
- The color is painted into the tunic's texture, so shading and the belt stay as they were.
- **Only on a network you trust.** Azahar's RPC server has no password and listens on **all network interfaces** (UDP 45987), so anyone who can reach your computer can read and write the game's memory while it is on. Turn it off when you don't need it, and don't let your firewall open it to others.

### Live update in Project64

The bridge changes the tunics in **Ocarina of Time NTSC-U 1.2** running in [Project64](https://www.pj64-emu.com/) **4.x** (Windows only), through a small script that runs inside the emulator: [`mods/project64/tunic-bridge.js`](mods/project64/tunic-bridge.js).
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

## Twitch chat

Viewers change the tunic colors from your Twitch chat. The bridge reads chat (scope `chat:read`) and can answer in it (scope `chat:edit`, see [Replies](#replies-in-chat)). Sign-in also asks to read channel point redemptions, bits and hype trains (`channel:read:redemptions`, `bits:read`, `channel:read:hype_train`): viewers can [spend channel points](#channel-point-rewards) or [cheer bits](#bits-cheers) for a color, and a [hype train turns the tunics rainbow](#rainbow-during-a-hype-train). An older sign-in keeps working for chat without them. In the picker, tick **Live**: a **Twitch chat** section appears under it with sign-in, Connect/Disconnect, an on/off switch, the rules, the channel points, bits and [tips](#streamelements-tips) settings, and the recent requests (each marked chat, channel points, bits or tip). The same steps from a terminal (on Windows PowerShell type `curl.exe`):

1. Start the bridge: `python tools/live_bridge.py`
2. Sign in: `curl -X POST http://127.0.0.1:8814/twitch/login`. Open the `verification_uri` it returns, check the `user_code`, and approve.
3. Check `curl http://127.0.0.1:8814/twitch/status` shows `"signed_in": true`, then `curl -X POST http://127.0.0.1:8814/twitch/connect`. `"connected": true` means chat is being read (and [channel point rewards](#channel-point-rewards) and [bits cheers](#bits-cheers), if set up).
4. Next time, `python tools/live_bridge.py --twitch` connects at start.

Options: `--twitch-channel NAME` (default: your own channel), `--config-dir DIR`, `--twitch-client-id ID` (your own Twitch app, registered as a **public** client; there is no client secret).

**Which game gets the color:** the one last used, if it still answers; otherwise Ship of Harkinian if connected, else RetroArch with a [supported game](#live-update-in-retroarch-optional), else Azahar with Ocarina of Time 3D, else Project64 if its script is connected. With no game connected, commands are ignored (and start no cooldown). While Live is on, the picker follows colors chosen by chat; dragging it replaces them. On RetroArch, `reset` writes the game's original tunic colors; on SoH and Azahar it restores the game's own, and on Project64 it writes the original ones.

**Where things are stored:** `%APPDATA%\tunic-picker-bridge` on Windows, else `$XDG_CONFIG_HOME` or `~/.config/tunic-picker-bridge`. `twitch_token.json` holds the sign-in, with your account's name, numeric id and granted scopes (readable only by you where the system supports file modes; keep it private) `streamelements_token.json` holds your [StreamElements token](#streamelements-tips), if you saved one (same protection; `python tools/live_bridge.py --streamelements-logout` deletes it), and `chat.json` your chat settings. Tokens are never logged or returned over HTTP. `POST /twitch/logout` deletes the token file; to also revoke access, disconnect the app under Twitch's Settings > Connections. Twitch expires an unused sign-in after 30 days; then sign in again.

| HTTP route | What it does |
| --- | --- |
| `GET /twitch/status` | `signed_in`, `login`, `channel`, `connected`, `running`, `last_error`, `pending` (the code while a sign-in waits), `can_reply`, `reply_notice`, `last_send_error`, `redemptions_enabled`, `bits_enabled`, `missing_scopes` (which of the channel points and bits permissions the sign-in lacks: sign in again to get them; `null` when signed out), `eventsub` (the channel points and bits connection: `running`, `connected`, `last_error`, `subscriptions`, `notice`), `tips_enabled`, `tips` (the StreamElements connection: `has_token`, `running`, `connected`, `last_error`) |
| `POST /twitch/login` | Starts a sign-in: `user_code`, `verification_uri`, `expires_in` |
| `POST /twitch/logout`, `/twitch/connect`, `/twitch/disconnect` | Forget the sign-in; start or stop reading chat, channel point rewards, bits cheers and tips |
| `GET /chat/config`, `PUT /chat/config` | Read or replace the settings below (left-out settings go back to their defaults) |
| `GET /chat/recent` | The latest commands and what happened to each; `source` is `chat`, `redemption` (then `reward` is its title), `bits` (then `bits` is the amount) or `tip` (then `amount` and `currency`) |

Turn chat control off and keep the other settings by sending the whole object from `GET /chat/config` back with `"enabled": false`, or use `/twitch/disconnect`.

### Commands and rules

| Command | What it does |
| --- | --- |
| `!tunic ff0000`, `!tunic #f00`, `!tunic red` | Color the tunic(s): all three in `same` mode, `default_tunic` in `per-tunic` mode |
| `!tunic zora blue`, `!tunic kokiri 3b9b24` | Color one tunic (`kokiri`, `goron`, `zora`, or `all`) |
| `!tunic reset` | Back to the game's own colors (mods and broadcaster only by default) |

Commands and names ignore case. Built-in names: red, crimson, maroon, orange, gold, yellow, lime, green, forest, olive, mint, teal, cyan, aqua, sky, blue, navy, indigo, purple, violet, lavender, magenta, pink, salmon, coral, brown, tan, beige, white, silver, gray, grey, black.

Settings (`Config`, saved as JSON; any subset may be given):

| Setting | Default | Meaning |
| --- | --- | --- |
| `enabled` | `true` | Chat control on or off |
| `prefix` | `"!tunic"` | The command word |
| `mode`, `default_tunic` | `"same"`, `"kokiri"` | What a command naming no tunic colors (`"same"` or `"per-tunic"`) |
| `mods_only` | `false` | Only mods and the broadcaster may use commands |
| `reset_mods_only` | `true` | Only mods and the broadcaster may reset |
| `user_cooldown` | `30` | Seconds between one user's changes (`0` = off) |
| `global_cooldown` | `5` | Seconds between any two changes (`0` = off) |
| `max_per_minute` | `20` | Changes accepted in any 60 seconds (`0` = no limit) |
| `allowed_tunics` | all three | Tunics chat may color; an "all" command colors only these |
| `blocked_colors` | `[]` | Hex or names that are refused (exact color only) |
| `min_luminance` | `0` | Refuse colors darker than this, 0 to 1 (`0` = off; pure blue is about 0.07, navy 0.04) |
| `names` | `{}` | Extra color names, e.g. `{"hylia": "#1e90ff"}`; may override a built-in |
| `log_size` | `50` | Recent commands kept (who, what, result), up to 1000 |
| `reply_on_errors` | `true` | Answer in chat when a command is refused |
| `reply_on_success` | `false` | Answer when it worked |
| `reply_kinds` | all | Refusals that get a reply: `usage`, `bad_color`, `tunic_not_allowed`, `color_blocked`, `color_too_dark`, `mods_only`, `cooldown`, `global_cooldown`, `rate_limit`, `off`, `no_game` |
| `reply_user_cooldown` | `30` | Seconds between success replies to one viewer |
| `reply_refusal_cooldown` | `10` | Window for refusal replies to one viewer, counted apart from success replies |
| `redemptions_enabled` | `false` | [Channel point rewards](#channel-point-rewards) change colors too |
| `redemption_rewards` | `[]` | Titles (any case) or ids of the rewards that count; empty = none |
| `bits_enabled` | `false` | [Bits cheers](#bits-cheers) change colors too |
| `bits_min` | `100` | Bits a cheer needs to count (1 or more) |
| `tips_enabled` | `false` | [StreamElements tips](#streamelements-tips) change colors too |
| `tips_min` | `5` | Amount a tip needs to count (above 0), in the tip's own currency |

Cooldowns and the limit apply to mods too, except that a mod's or broadcaster's `reset` is never held back. Refused commands start no cooldown.

### Replies in chat
The bridge answers as the signed-in account, threaded under the viewer's message, e.g. `@viewer you're on cooldown, try again in 16 s`. A sign-in made before this only allows reading: the panel and `/twitch/status` say **Sign in again to let the bridge reply in chat** (reading keeps working meanwhile). Per viewer there is one success reply per `reply_user_cooldown`. Refusals have their own budget: within `reply_refusal_cooldown` the same refusal is answered once, and at most 3 different ones. Each entry of `/chat/recent` has a `reply` field saying what happened (`sent`, `skipped: viewer limit`, `skipped: send limit`, `skipped: off`, `skipped: cannot post`, `skipped: own reply`, `skipped: other channel`, `skipped: anonymous`, `failed: send error`). In all there is at most one reply every 2 seconds (Twitch allows 20 messages per 30 s); extra replies are dropped, not queued. The wording is in `bridge/replies.py`.

### Channel point rewards
Viewers spend channel points on a color. Twitch only has channel points for Affiliates and Partners.

1. In the Twitch dashboard (**Viewer Rewards > Channel Points > Manage Rewards**), add a custom reward, for example **Change tunic color**, and turn on **Require Viewer to Enter Text**. Say in its description what to type: `red`, `#3b9b24` or `zora blue`.
2. In the picker, open **Channel points, bits and tips**, tick **Rewards change colors** and type the reward's title. Or with `curl`: `PUT` replaces all settings, so send back everything from `GET /chat/config` with these two changed:
   ```json
   "redemptions_enabled": true, "redemption_rewards": ["Change tunic color"]
   ```
3. If you signed in before this, sign in again for the new permission (`POST /twitch/login`). Until then chat keeps working and `/twitch/status` says **Sign in again to enable channel points** (`eventsub.notice`).
4. Connect as for chat. `"eventsub": {"connected": true, ...}` in `/twitch/status` means rewards are being listened to.

What the viewer types is read like what follows `!tunic` in chat (`red`, `zora blue`, `reset`), and the same settings apply:
- **Cooldowns and `max_per_minute` are shared with chat**: a viewer who just used `!tunic` is on cooldown for a reward too, and the other way round.
- `enabled: false` turns rewards off as well. `allowed_tunics`, `blocked_colors`, `min_luminance` and the choice of game are as for chat.
- Twitch doesn't say whether a redeemer is a mod, so everyone but you counts as a viewer: with `mods_only` only you can redeem, and with `reset_mods_only` only your `reset` works.
- A refused redemption is answered in chat with the reason (per the [reply settings](#replies-in-chat)). **Points are not refunded**: an app can't refund rewards made in the Twitch dashboard. Refund by hand there if you want to; a cooldown on the reward itself avoids most refusals.
- Rewards are always those of the account you signed in with. With `--twitch-channel` set to someone else's channel, they are not answered in chat.
- Redemptions made while the bridge isn't connected are not applied later.

### Bits cheers
Viewers cheer bits with a color in the message, for example `Cheer100 red` or `Cheer500 zora blue`. Twitch only has bits for Affiliates and Partners.

1. In the picker, open **Channel points, bits and tips**, tick **Cheers change colors** and set **Minimum bits per cheer**. Or with `curl`: `PUT` replaces all settings, so send back everything from `GET /chat/config` with these two changed:
   ```json
   "bits_enabled": true, "bits_min": 100
   ```
2. If you signed in before the bridge asked for bits, sign in again (`POST /twitch/login`). Until then chat keeps working and `/twitch/status` says **Sign in again to enable bits** (`eventsub.notice`).
3. Connect as for chat. In `/twitch/status`, look for `eventsub.connected` to be true and the `channel.cheer` subscription to show `enabled`.
4. Tell your viewers the amount and what to type, for example in a panel under your stream.

Cheermotes (`Cheer100`, `BibleThump50`, any other word of letters followed by digits that isn't a color) are removed from the message; the rest is read like what follows `!tunic` in chat, with or without typing `!tunic`. The same settings apply:
- A cheer under `bits_min` does nothing and gets no reply; `/chat/recent` shows it as below the minimum. Several small cheers don't add up.
- A cheer of enough bits with anything but a color command in it (or nothing) is refused like a mistyped command.
- **Cooldowns and `max_per_minute` are shared with chat and channel points.** All anonymous cheers share one viewer cooldown.
- `enabled: false` turns cheers off as well. `allowed_tunics`, `blocked_colors`, `min_luminance` and the choice of game are as for chat.
- As with rewards, only you count as more than a viewer.
- A refused cheer is answered in chat with the reason (per the [reply settings](#replies-in-chat)), except an anonymous one. **Bits are not refunded.**
- Cheers are always those on your own channel. With `--twitch-channel` set to someone else's, they are not answered in chat.
- Cheers made while the bridge isn't connected are not applied later.

### Rainbow during a hype train

While a Twitch hype train runs on your channel, the bridge cycles the tunics through a rainbow in the connected game (Ship of Harkinian, RetroArch or Azahar) and the picker's preview follows. When the train ends, the colors from before come back. They also come back if the connection to Twitch is lost or you turn the setting off.

**Settings** (picker: **Hype train rainbow** under the Twitch section; or `chat.json` / `PUT /chat/config`):

| Setting | Default | |
|---|---|---|
| `hype_train_rainbow` | `true` | Turn the rainbow on or off |
| `hype_train_speed` | `0.2` | Rainbow cycles per second at level 1 (0.05 to 1.5); it speeds up with the train's level, up to 2x |
| `hype_train_offset` | `0` | Degrees of hue between the tunics: 0 = all three the same, 120 = Kokiri, Goron and Zora apart |
| `hype_train_during` | `after` | A command sent during the train: `after` = the latest one applies when it ends, `ignore` = dropped |

**New permission.** Hype train events need the scope `channel:read:hype_train`. A sign-in made before this feature lacks it: chat, channel points and bits keep working, and `/twitch/status` says **Sign in again to enable hype train** (`eventsub.notice`; the picker shows it too). Sign in again (`POST /twitch/login`, or **Sign in with Twitch**) once to add it. The bridge subscribes to the EventSub types `channel.hype_train.begin`, `.progress` and `.end` (version 2) for your own channel.

**Commands during a train.** Chat, channel point, bit and tip commands are accepted as usual (cooldowns, replies and **Recent requests** work the same), but the game is not touched while the rainbow runs. With `hype_train_during` = `after`, the latest command is applied when the train ends; with `ignore` they are dropped.

**Test hype train.** The **Test hype train (20 s)** button in the picker (or `POST /twitch/hype-test`) runs a 20 second rainbow without Twitch and without the permission above; press it again to restart. `GET /twitch/status` has `hype_train` (what Twitch last said) and `hype_rainbow` (the current colors).

#### Testing with the Twitch CLI (no real sign-in)

The [Twitch CLI](https://github.com/twitchdev/twitch-cli) can run a mock EventSub server and send fake hype train events to it. Developer testing only.

1. Install the CLI: download the Linux/macOS/Windows release from [github.com/twitchdev/twitch-cli/releases](https://github.com/twitchdev/twitch-cli/releases) and put `twitch` on your PATH (in WSL without sudo: `~/.local/bin`).
2. Start the mock server (any free port; 8080 is the default but is often taken): `twitch event websocket start-server -p 8791 -S`
3. Start the bridge against it, with a fake sign-in that never touches Twitch: `python3 tools/mock_twitch.py --mock 127.0.0.1:8791 --port 8815`. It sets `TUNIC_TWITCH_MOCK_EVENTSUB=127.0.0.1:8791`, which makes the bridge use plain `ws://` and `http://` to that loopback address instead of Twitch (loopback only, off unless set, and it is not a setting anywhere else). The sign-in is a throwaway file in a temp folder. In the picker, set the bridge address to `http://127.0.0.1:8815`. Chat itself will report a sign-in error: the fake token is worthless, only EventSub is mocked.
4. Wait for `eventsub.connected` in `GET /twitch/status` and the three `channel.hype_train.*` subscriptions to say `enabled`. To see the colors, connect a game, or watch `hype_rainbow.colors` in the status.
5. Send a train. The user id (`-t`) must be `12826`, the fake sign-in's:
   ```
   twitch event trigger channel.hype_train.begin    --transport=websocket --version=1 -t 12826
   twitch event trigger channel.hype_train.progress --transport=websocket --version=1 -t 12826
   twitch event trigger channel.hype_train.end      --transport=websocket --version=1 -t 12826
   ```
   The rainbow starts on `begin`, speeds up with the level on `progress`, and the old colors return on `end`.

**`--version=1`:** real Twitch only sends hype train version 2 (the bridge subscribes to it, and ignores version 1). The CLI's mock only knows version 1, whose fields the bridge uses are the same, so with the mock switch on the bridge subscribes to and accepts version 1 instead. Version 2's `type` field is not exercised by the mock. Only a real hype train (or the **Test** button) covers the rest.

### StreamElements tips
Viewers tip through your StreamElements tip page and write a color as the message: `red`, `#3b9b24` or `zora blue`. Streamlabs is not supported ([why](docs/stream-tips.md)). Tested against StreamElements' documentation, not yet with a real tip: try one small tip yourself first.

1. In the StreamElements dashboard, click your avatar (top right), select your channel name, choose the channel and copy the **Overlay Token** (or the **JWT** if the overlay token is refused). Treat it like a password and don't show it on stream.
2. On the bridge's machine run `python tools/live_bridge.py --streamelements-login` and paste it at the hidden prompt. Use the same `--config-dir` as the bridge, if you set one.
3. Start the bridge, open **Channel points, bits and tips** in the picker, tick **Tips change colors** and set **Minimum tip amount**.
4. Press **Connect** (or Disconnect, then Connect, if it was already connected). The panel says **Listening for StreamElements tips**.

The whole tip message is read like what follows `!tunic` in chat, with or without typing `!tunic`. The same settings apply:
- A tip under `tips_min` does nothing. The number is compared as is, whatever the currency.
- **Cooldowns and `max_per_minute` are shared** with chat, channel points and bits. A tipper's name is whatever they typed, so it never counts as a mod, not even yours.
- Tips get no reply in chat; look under **Recent requests**. A refused tip is not refunded.
- Tips held for moderation don't count, even if you approve them later. Tips made while the bridge isn't connected are not applied.
- Tips are listened to while chat is, so you also need the Twitch sign-in above.

## Tests
GitHub Actions (`.github/workflows/tests.yml`) runs them on every pull request. Locally: see [Local development](#5-run-the-tests-as-ci-does). The top of the workflow says where new tests go.

## Layout
- `index.html` — picker UI, presets, quantization chips, mode toggle
- `chat_logic.js` / `chat.js` — the Twitch chat panel: tested pure helpers, and the page code that talks to the bridge
- `app3d.js` — three.js viewer module: loads the embedded GLBs, orbits, recolors only the `TUNIC_MATS` tunic + hat materials live
- `object_link_child.glb` / `object_link_boy.glb` — baked static meshes with original textures embedded (mirrored inside app3d.js as base64)
- `object_link_child_3ds.glb` / `object_link_boy_3ds.glb` — the OoT3D models (built by `tools/convert_3ds.cjs`), also mirrored in app3d.js as base64 and tinted via `TUNIC_MATS_3DS`
- `object_link_child_remake.glb` / `object_link_boy_remake.glb` — the Switch 2 remake models (built from your own NUP Explorer export and game package: run `tools/extract_remake_maps.cjs`, then `tools/convert_remake.cjs`; usage is at the top of each file), mirrored in app3d.js as base64 and tinted via `TUNIC_MATS_REMAKE`
- `vendor/` — three.module.js + GLTFLoader/OrbitControls, vendored with relative imports (no importmap)
- `Dockerfile` / `docker-compose.yml` / `.dockerignore` — non-root nginx-unprivileged (pinned alpine) image serving only the runtime files on port 8080; compose maps host 8812 -> 8080 with a healthcheck
- `mods/oot3d/` — the optional [tunic mod](mods/oot3d/README.md) for Ocarina of Time 3D: C source, build script and the built patches
- `mods/project64/tunic-bridge.js` — the script that runs inside [Project64](#live-update-in-project64) and writes the colors the bridge sends
- `tools/live_bridge.py` — command line of the live-update bridge (browser HTTP → RetroArch UDP / SoH Sail / Azahar UDP / Project64 TCP)
- `bridge/` — the bridge core: `colors.py` (checks and normalizes every color request), `state.py` (current colors, change listeners), `core.py` (applies a request to a game and records it), `outputs.py` (RetroArch, Sail, Project64, Azahar), `n64_versions.py` (which N64 build RetroArch is running and where its tunic colors are), `oot3d.py` (OoT3D tunic writer: where the game keeps Link's textures, or the tunic mod's mailbox; `etc1.py` is the texture format), `chat_rules.py` (chat commands and their rules), `twitch_auth.py` / `twitch_chat.py` / `twitch_service.py` (Twitch sign-in, chat reader, wiring to the game), `twitch_eventsub.py` (channel point and bits events over a WebSocket), `stream_tips.py` (StreamElements tips), `http_api.py` (the page's HTTP API, plus `GET /state`). Python standard library only; neither it nor `tools/` is part of the Docker image
- `tests/`, `tools/test_live_bridge.py` — bridge tests: `python -m unittest discover`
- `docker/nginx.conf` — nginx site config: correct MIME types for `.js`/`.glb`, gzip, cache headers (security headers/CSP are in `docker/security-headers.conf`)

URL params: `?version=n64|3ds|remake` (which game's models; overrides the saved choice), `?mode=3d` (open straight into the real-model view), `?hex=aabbcc` (initial color), `focus=child|adult` (with `mode=3d`) to center and frame that model; the other stays in the scene off to the side. Missing or unknown values keep the default view.

## Local development

How to set up a copy of this repo for changing it. Using the app is covered under [Run](#run) and the bridge sections above.

### 1. Prerequisites
- `git`
- Python 3.12 (what CI uses; 3.9+ is enough for the app, see [app/README.md](app/README.md#run-from-source))
- Node.js LTS, for `tools/*.cjs` and the JS tests. There is no `package.json`: nothing to `npm install`.
- Docker, optional (the container, the security checks)
- On Windows, WSL works for all of this (the commands below are bash; Windows differences are marked).

### 2. Clone and run the picker
```bash
git clone https://github.com/tjx62/tunic-tuner.git && cd tunic-tuner
python -m http.server 8813
```
Open <http://localhost:8813/index.html?mode=3d>. A server is required (ES modules); opening the file directly won't work. Add `&focus=child` or `&focus=adult` to frame one model, `&version=3ds` or `&version=remake` for the other models. On Windows `Start.bat` does the same on **port 8812** and opens the browser.

The Docker container also uses 8812, so run one of them or give the Python server another port.

### 3. Docker
```bash
docker compose up -d --build     # http://localhost:8812
docker compose down
```
This builds a non-root nginx image that serves only the runtime files, with the CSP and security headers from [SECURITY.md](SECURITY.md) (check: `curl -I http://localhost:8812/index.html`). The image holds a copy of the files, so after every change run `docker compose up -d --build` again. To run a second copy next to it, skip compose and pick a free host port: `docker build -t tunic-dev . && docker run --rm -d -p 8821:8080 tunic-dev`. If you add a runtime file, add it to the `COPY` line in the `Dockerfile`.

### 4. The bridge from source
The bridge itself needs nothing installed: `python tools/live_bridge.py` (see [Live update in RetroArch](#live-update-in-retroarch-optional), [Ship of Harkinian](#live-update-in-ship-of-harkinian) and [Twitch chat](#twitch-chat)). The tray app needs two packages; use a virtual environment:
```bash
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
python -m pip install -r app/requirements.txt
python app/bridge_app.py              # or --no-tray
```
On Debian/Ubuntu the `venv` step may need `sudo apt install python3-venv` first. Settings page, ports and building the executable: [app/README.md](app/README.md). The tool and the app both use port 8814, so run one at a time. Testing against a real game: see the RetroArch notes in [AGENTS.md](AGENTS.md).

### 5. Run the tests as CI does
From the repo root:
```bash
python -m unittest discover -p "test_*.py"
python -m unittest discover -s . -p "test_*.py"   # the Bridge app workflow's form; same tests
node tools/test_cosmetics.cjs
node app/ui/test_logic.cjs
node tools/test_picker_link.cjs
node tools/test_chat.cjs
node tools/test_pj64_script.cjs
```
Both workflows ([`tests.yml`](.github/workflows/tests.yml), [`bridge-app.yml`](.github/workflows/bridge-app.yml)) run these. New Python tests go in a `test_*.py` file under `tests/`, `tools/` or `bridge/`, and every folder on the way needs an `__init__.py` (unittest skips it silently otherwise); import from the repo root and use only the standard library. A new Node test needs a `node <file>` line in the `node` job of `tests.yml`; the header comment of that file says the same.

### 6. Working on the 3D models
Each model exists twice: as a `.glb` file and as a base64 constant in `app3d.js` (`CHILD_GLB_B64` / `ADULT_GLB_B64`, and the `_3DS_` and `_REMAKE_` ones). They must stay in sync. After changing a `.glb`, run
```bash
node tools/sync_b64.cjs
```
which rewrites all six constants from the files (no change if they already match). Commit both. The other scripts in `tools/` (`convert_3ds.cjs`, `bake_textures.cjs`, the `fix_*` ones) say in their header comment when to run `sync_b64.cjs`.

`TUNIC_MATS` (and `TUNIC_MATS_3DS`, `TUNIC_MATS_REMAKE`) in `app3d.js` list exactly which materials the picker tints: tunic and hat only. Hair, collar, belt, boots and skin keep their colors, so don't add them.

### 7. Security checks before you push
The same checks CI runs, through Docker, from the repo root:
```bash
# secrets (CI: secrets.yml)
docker run --rm -v "$PWD":/src:ro trufflesecurity/trufflehog:latest git file:///src --results=verified,unknown --exclude-paths=/src/.github/trufflehog-exclude.txt --fail --no-update
# workflow files (CI: security.yml)
docker run --rm -v "$PWD":/src -w /src ghcr.io/zizmorcore/zizmor --no-progress .github/workflows
# Dockerfile
docker run --rm -i hadolint/hadolint < Dockerfile
# config and misconfiguration
docker run --rm -v "$PWD":/src -w /src aquasec/trivy config --severity HIGH,CRITICAL --exit-code 1 --skip-dirs vendor --skip-files app3d.js .
```
Each exits 0 when clean. The `trufflehog` line needs a normal clone (it cannot read a git worktree). CI also scans the built image with Trivy when the `Dockerfile` or `docker/` change. CodeQL (Python and JavaScript) runs only in CI.

## Contributing

See [AGENTS.md](AGENTS.md) for the full branching flow. In short:

- `main` changes only through a reviewed pull request.
- Each worktree works on its own branch off `main`.
- Task branches merge into their worktree branch.
- When a feature is done, open one PR from the worktree branch to `main`.
- Branch off `main` and open the pull request into `main`. It accepts only a pull request with these checks green: `python`, `node`, both Bridge app builds, CodeQL `analyze (python)` and `analyze (javascript-typescript)`, `trufflehog`, `zizmor`, `hadolint` and `trivy`. No force-pushes. Run them yourself first: [tests](#5-run-the-tests-as-ci-does), [security checks](#7-security-checks-before-you-push).
