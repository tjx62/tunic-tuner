# Rainbow during a hype train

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

## Testing with the Twitch CLI (no real sign-in)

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
