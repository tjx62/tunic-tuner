# Tips with a color: StreamElements and Streamlabs

Design note, 2026-12. Goal: a viewer tips, writes a color (`#ff0000`, `red`, `zora blue`) in the tip message, and Link's tunic changes.

**Decision: StreamElements is built** (`bridge/stream_tips.py`, off by default). Streamlabs is not.

## Options

| | StreamElements (Astro gateway) | Streamlabs (Socket API) |
| --- | --- | --- |
| Address | `wss://astro.streamelements.com` | `https://sockets.streamlabs.com?token=…` |
| Protocol | Plain WebSocket, JSON messages | Socket.IO over WebSocket (the docs' sample loads client 2.0.3) |
| Subscribe | `{"type":"subscribe","data":{"topic":"channel.tips","token":…,"token_type":…}}` | None: listen for `event`, keep `type: "donation"` |
| Token | Overlay token or JWT, in the message | Socket API token, **in the URL** |
| Keepalive | WebSocket pings every 30 s | Socket.IO / Engine.IO heartbeats, our job to speak them |
| Our `WebSocket` class (`bridge/twitch_eventsub.py`) | Reused. It only needed to send frames over 125 bytes | Reusable for the transport only: Engine.IO and Socket.IO framing would have to be written on top |
| Tip fields | `amount` (number), `currency`, `message`, `status`, `approved`, `_id` | `amount` (a string in the sample), `currency`, `message`, `id` |

Another option for either is polling a REST API (Streamlabs `GET /donations`). It needs an OAuth app and adds delay, so it was not pursued.

### Why StreamElements first

It is the simple one: JSON on a WebSocket we already speak. Streamlabs needs a hand-written Socket.IO client against an old protocol version that its docs don't pin down, and we could not test it without a real account. That is not "simple and safe", so it waits until someone asks for it.

## Credentials

The streamer copies one of these from the StreamElements dashboard (avatar, top right > channel name > pick the channel > copy the token):

- **Overlay token** (`token_type: "apikey"`)
- **JWT** (`token_type: "jwt"`)

The bridge tells them apart by shape. StreamElements' docs **don't say** what each may do or when it expires. Treat both as a password to the StreamElements account; the JWT in particular is generally regarded as the account-wide one. Try the overlay token first, and use the JWT if StreamElements refuses it.

A Streamlabs streamer would paste the "Socket API token" from their dashboard's API settings.

**Storage:** `<config dir>/streamelements_token.json`, written like `twitch_token.json` (file `0600` in a `0700` folder; on Windows it relies on the user profile's permissions). It is entered with `python tools/live_bridge.py --streamelements-login` (hidden prompt) and removed with `--streamelements-logout`. **No HTTP route accepts, returns or deletes it**, so a web page can't read it or swap in its own. It is sent only to `astro.streamelements.com` over TLS, and never logged: errors carry only StreamElements' error code, never its text.

## Rules

- `tips_enabled` (default `false`) and `tips_min` (default `5`). The minimum is compared to the number as it comes, **in whatever currency the tip was made**; there is no conversion.
- Only tips with `status: "success"` and `approved: "allowed"` count. With tip moderation on, a held tip does nothing, even if approved later (that is a different topic, `channel.tips.moderation`, with a wider permission).
- The message is read like what follows `!tunic`, prefix optional: `red`, `#3b9b24`, `zora blue`. The whole message must be the command; "love the stream red" is refused. Picking a color out of free text would turn ordinary words ("gold", "tan") into commands.
- The same cooldowns, `max_per_minute`, `allowed_tunics`, `blocked_colors`, `min_luminance`, `enabled` switch and `live_target()` as chat.
- The tipper's name is whatever they typed. It never counts as mod or broadcaster, so `mods_only` shuts tips out and `reset` needs `reset_mods_only` off.
- No chat reply: "@name" could ping an unrelated Twitch user. `/chat/recent` shows the outcome, with `"source": "tip"`, `amount` and `currency`. The tipper's email, which StreamElements sends, is dropped.
- Tips are listened to while chat is connected (the Connect button), like channel points and bits. That means a Twitch sign-in is needed too.
- Repeats are dropped by tip id. Tips made while disconnected are not applied later.

## Risks

| Risk | Handling |
| --- | --- |
| The token leaks | Private file, never over HTTP or in logs. A process running as you can read it. If it leaks, reset it in StreamElements |
| A refused or refunded tip | A tip refused by a rule is still paid; the bridge can't refund. Say the rules where viewers tip. A later chargeback doesn't undo a color |
| Changing the name to dodge the per-viewer cooldown | Each try costs a tip, and the global cooldown and per-minute limit still apply |
| StreamElements changes its API | The connection fails or tips are ignored; chat keeps working |
| Docs gaps: no word on duplicates, replay, test tips, or the default `room` | Duplicates dropped by id. We send no `room`, and if the confirmation names one, messages for any other room are ignored |

## What has and hasn't been checked

- Against the real gateway (2026-12-10), with made-up tokens of both kinds: the handshake works, the subscribe message is understood, and the answer is `err_unauthorized`.
- With fakes (`tests/test_tips.py`): everything else.
- **Not checked: a real token or a real tip.** The success reply and tip payload are coded from the docs. In particular, that leaving out `room` delivers your own channel's tips is an assumption (the docs call the default "global"). If a real token connects but no tip ever arrives, look there first: the fix is to send your channel id as `room`.

## Recommendation

Ship StreamElements, off by default. Before telling viewers about it, make one small real tip and see it under **Recent requests**. Add Streamlabs only if a streamer needs it.

## Sources

- <https://docs.streamelements.com/websockets>
- <https://docs.streamelements.com/websockets/topics/channel-tips>
- <https://docs.streamelements.com/websockets/topics/channel-tips-moderation>
- <https://dev.streamlabs.com/docs/socket-api>
- <https://dev.streamlabs.com/docs/scopes>
