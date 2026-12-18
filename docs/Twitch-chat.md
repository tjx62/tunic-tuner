# Twitch chat

Viewers change the tunic colors from your Twitch chat. The bridge reads chat (scope `chat:read`) and can answer in it (scope `chat:edit`, see [Replies](#replies-in-chat)). Sign-in also asks to read channel point redemptions, bits and hype trains (`channel:read:redemptions`, `bits:read`, `channel:read:hype_train`): viewers can [spend channel points](Channel-points-and-bits.md#channel-point-rewards) or [cheer bits](Channel-points-and-bits.md#bits-cheers) for a color, and a [hype train turns the tunics rainbow](Hype-train.md). An older sign-in keeps working for chat without them. In the picker, tick **Live**: a **Twitch chat** section appears under it with sign-in, Connect/Disconnect, an on/off switch, the rules, the channel points, bits and [tips](StreamElements-tips.md) settings, and the recent requests (each marked chat, channel points, bits or tip). 

![The Twitch chat section, connected, with recent requests from chat, channel points and bits](images/twitch-chat.png)

![The chat rules and the channel points, bits and tips settings](images/twitch-settings.png)

The Tunic Bridge app's settings page does all of this with buttons (sign in, **Connect**, connect on start). The same steps from a terminal (on Windows PowerShell type `curl.exe`):

1. Start the bridge (the Tunic Bridge app, or `python tools/live_bridge.py`)
2. Sign in: `curl -X POST http://127.0.0.1:8814/twitch/login`. Open the `verification_uri` it returns, check the `user_code`, and approve.
3. Check `curl http://127.0.0.1:8814/twitch/status` shows `"signed_in": true`, then `curl -X POST http://127.0.0.1:8814/twitch/connect`. `"connected": true` means chat is being read (and [channel point rewards](Channel-points-and-bits.md#channel-point-rewards) and [bits cheers](Channel-points-and-bits.md#bits-cheers), if set up).
4. Next time it connects at start with **Connect on start** in the app (command line: `python tools/live_bridge.py --twitch`).

Options: `--twitch-channel NAME` (default: your own channel), `--config-dir DIR`, `--twitch-client-id ID` (your own Twitch app, registered as a **public** client; there is no client secret).

**Which game gets the color:** the one last used, if it still answers; otherwise Ship of Harkinian if connected, else RetroArch with a [supported game](RetroArch.md), else Azahar with Ocarina of Time 3D, else Project64 if its script is connected. With no game connected, commands are ignored (and start no cooldown). While Live is on, the picker follows colors chosen by chat; dragging it replaces them. On RetroArch, `reset` writes the game's original tunic colors; on SoH and Azahar it restores the game's own, and on Project64 it writes the original ones.

**Where things are stored** (the [Tunic Bridge app](../app/README.md#twitch-and-streamelements-files) uses the same folder, so a sign-in made in one is there in the other): `%APPDATA%\tunic-picker-bridge` on Windows, else `$XDG_CONFIG_HOME` or `~/.config/tunic-picker-bridge`. `twitch_token.json` holds the sign-in, with your account's name, numeric id and granted scopes (readable only by you where the system supports file modes; keep it private) `streamelements_token.json` holds your [StreamElements token](StreamElements-tips.md), if you saved one (same protection; `python tools/live_bridge.py --streamelements-logout` deletes it), and `chat.json` your chat settings. Tokens are never logged or returned over HTTP. `POST /twitch/logout` deletes the token file; to also revoke access, disconnect the app under Twitch's Settings > Connections. Twitch expires an unused sign-in after 30 days; then sign in again.

| HTTP route | What it does |
| --- | --- |
| `GET /twitch/status` | `signed_in`, `login`, `channel`, `connected`, `running`, `last_error`, `pending` (the code while a sign-in waits), `can_reply`, `reply_notice`, `last_send_error`, `redemptions_enabled`, `bits_enabled`, `missing_scopes` (which of the channel points and bits permissions the sign-in lacks: sign in again to get them; `null` when signed out), `eventsub` (the channel points and bits connection: `running`, `connected`, `last_error`, `subscriptions`, `notice`), `tips_enabled`, `tips` (the StreamElements connection: `has_token`, `running`, `connected`, `last_error`) |
| `POST /twitch/login` | Starts a sign-in: `user_code`, `verification_uri`, `expires_in` |
| `POST /twitch/logout`, `/twitch/connect`, `/twitch/disconnect` | Forget the sign-in; start or stop reading chat, channel point rewards, bits cheers and tips |
| `GET /chat/config`, `PUT /chat/config` | Read or replace the settings below (left-out settings go back to their defaults) |
| `GET /chat/recent` | The latest commands and what happened to each; `source` is `chat`, `redemption` (then `reward` is its title), `bits` (then `bits` is the amount) or `tip` (then `amount` and `currency`) |

Turn chat control off and keep the other settings by sending the whole object from `GET /chat/config` back with `"enabled": false`, or use `/twitch/disconnect`.

## Commands and rules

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
| `redemptions_enabled` | `false` | [Channel point rewards](Channel-points-and-bits.md#channel-point-rewards) change colors too |
| `redemption_rewards` | `[]` | Titles (any case) or ids of the rewards that count; empty = none |
| `bits_enabled` | `false` | [Bits cheers](Channel-points-and-bits.md#bits-cheers) change colors too |
| `bits_min` | `100` | Bits a cheer needs to count (1 or more) |
| `tips_enabled` | `false` | [StreamElements tips](StreamElements-tips.md) change colors too |
| `tips_min` | `5` | Amount a tip needs to count (above 0), in the tip's own currency |

Cooldowns and the limit apply to mods too, except that a mod's or broadcaster's `reset` is never held back. Refused commands start no cooldown.

## Replies in chat
The bridge answers as the signed-in account, threaded under the viewer's message, e.g. `@viewer you're on cooldown, try again in 16 s`. A sign-in made before this only allows reading: the panel and `/twitch/status` say **Sign in again to let the bridge reply in chat** (reading keeps working meanwhile). Per viewer there is one success reply per `reply_user_cooldown`. Refusals have their own budget: within `reply_refusal_cooldown` the same refusal is answered once, and at most 3 different ones. Each entry of `/chat/recent` has a `reply` field saying what happened (`sent`, `skipped: viewer limit`, `skipped: send limit`, `skipped: off`, `skipped: cannot post`, `skipped: own reply`, `skipped: other channel`, `skipped: anonymous`, `failed: send error`). In all there is at most one reply every 2 seconds (Twitch allows 20 messages per 30 s); extra replies are dropped, not queued. The wording is in `bridge/replies.py`.
