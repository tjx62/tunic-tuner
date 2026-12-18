# StreamElements tips

Viewers tip through your StreamElements tip page and write a color as the message: `red`, `#3b9b24` or `zora blue`. Streamlabs is not supported ([why](Stream-tips-design.md)). Tested against StreamElements' documentation, not yet with a real tip: try one small tip yourself first.

1. In the StreamElements dashboard, click your avatar (top right), select your channel name, choose the channel and copy the **Overlay Token** (or the **JWT** if the overlay token is refused). Treat it like a password and don't show it on stream.
2. In the Tunic Bridge app, **sign in with Twitch** (Twitch chat section): tips are only read while the bridge is connected to your chat. The Connect button appears once you are signed in.
3. Paste the token into **StreamElements token** on the settings page and press **Save token**. Or, with the command line, on the bridge's machine run `python tools/live_bridge.py --streamelements-login` and paste it at the hidden prompt. Use the same `--config-dir` as the bridge, if you set one.
4. Tick **StreamElements tips change colors**, set the tip needed and press **Save chat rules**. (The picker's Twitch panel has the same switch under **Channel points, bits and tips**.)
5. Press **Connect** in the app's **Twitch chat** section (the first button there). If chat was already connected you don't need to Disconnect and Connect: saving the token or the chat rules starts the tips reader at once.

Where you see that it works:
- **App page**, StreamElements token section: **Listening for StreamElements tips**, or **No token saved**, **Tips off (...)**, **Not connected: <reason>**. The same page says what to do next (sign in, tick the switch, press Connect). The channel points and bits switches get the same kind of line.
- **App live log**: `StreamElements tips: listening` / `stopped` / the error, and the same for `Twitch channel points / bits`. The token is never logged.
- **Picker**, Twitch panel: **Listening for StreamElements tips**.

The whole tip message is read like what follows `!tunic` in chat, with or without typing `!tunic`. The same settings apply:
- A tip under `tips_min` does nothing. The number is compared as is, whatever the currency.
- **Cooldowns and `max_per_minute` are shared** with chat, channel points and bits. A tipper's name is whatever they typed, so it never counts as a mod, not even yours.
- Tips get no reply in chat; look under **Recent requests**. A refused tip is not refunded.
- Tips held for moderation don't count, even if you approve them later. Tips made while the bridge isn't connected are not applied.
- Tips are listened to while chat is, so you also need the Twitch sign-in above.
