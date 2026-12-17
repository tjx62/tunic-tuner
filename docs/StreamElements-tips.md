# StreamElements tips

Viewers tip through your StreamElements tip page and write a color as the message: `red`, `#3b9b24` or `zora blue`. Streamlabs is not supported ([why](Stream-tips-design.md)). Tested against StreamElements' documentation, not yet with a real tip: try one small tip yourself first.

1. In the StreamElements dashboard, click your avatar (top right), select your channel name, choose the channel and copy the **Overlay Token** (or the **JWT** if the overlay token is refused). Treat it like a password and don't show it on stream.
2. In the Tunic Bridge app, paste it into **StreamElements token** on the settings page and press **Save token**. Or, with the command line, on the bridge's machine run `python tools/live_bridge.py --streamelements-login` and paste it at the hidden prompt. Use the same `--config-dir` as the bridge, if you set one.
3. Start the Tunic Bridge app (or the command line bridge), open **Channel points, bits and tips** in the picker, tick **Tips change colors** and set **Minimum tip amount**.
4. Press **Connect** (or Disconnect, then Connect, if it was already connected). The panel says **Listening for StreamElements tips**.

The whole tip message is read like what follows `!tunic` in chat, with or without typing `!tunic`. The same settings apply:
- A tip under `tips_min` does nothing. The number is compared as is, whatever the currency.
- **Cooldowns and `max_per_minute` are shared** with chat, channel points and bits. A tipper's name is whatever they typed, so it never counts as a mod, not even yours.
- Tips get no reply in chat; look under **Recent requests**. A refused tip is not refunded.
- Tips held for moderation don't count, even if you approve them later. Tips made while the bridge isn't connected are not applied.
- Tips are listened to while chat is, so you also need the Twitch sign-in above.
