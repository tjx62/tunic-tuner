# Channel points and bits

## Channel point rewards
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
- A refused redemption is answered in chat with the reason (per the [reply settings](Twitch-chat.md#replies-in-chat)). **Points are not refunded**: an app can't refund rewards made in the Twitch dashboard. Refund by hand there if you want to; a cooldown on the reward itself avoids most refusals.
- Rewards are always those of the account you signed in with. With `--twitch-channel` set to someone else's channel, they are not answered in chat.
- Redemptions made while the bridge isn't connected are not applied later.

## Bits cheers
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
- A refused cheer is answered in chat with the reason (per the [reply settings](Twitch-chat.md#replies-in-chat)), except an anonymous one. **Bits are not refunded.**
- Cheers are always those on your own channel. With `--twitch-channel` set to someone else's, they are not answered in chat.
- Cheers made while the bridge isn't connected are not applied later.
