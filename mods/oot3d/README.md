# Tunic mod for Ocarina of Time 3D

A tiny code patch that makes the game paint Link's tunic itself. Optional: without it the live bridge still works by repainting from outside.

With the mod:
- colors stay through every area change, with nothing to apply again (and no flash of green);
- the bridge only writes a few bytes, with no memory search;
- colors stay until the game is closed, even if the bridge stops.

Supported: **Europe** (`0004000000033600`) and **USA (Rev 1)** (`0004000000033500`). **Do not install it on another revision** (USA Rev 0, Japan): the patch would land in the wrong place and the game would crash.

## Install in Azahar

1. In Azahar, right-click the game → **Open → Mods Location**. (It is `load/mods/<title id>/` inside Azahar's data folder: `%APPDATA%\Azahar\` on Windows, `~/.local/share/azahar-emu/` on Linux.)
2. Make a folder named `exefs` there and copy the `code.ips` for your version into it:
   - Europe: [`patch/0004000000033600/code.ips`](patch/0004000000033600/code.ips)
   - USA (Rev 1): [`patch/0004000000033500/code.ips`](patch/0004000000033500/code.ips)
3. Close the game and start it again. **Start from the in-game save, not a save state** made without the mod: a save state brings back the unpatched game.
4. Use the bridge as usual ([main README](../../README.md#live-update-in-azahar-3ds)). Once you are in the game, `/status` shows `"mode": "mod"` (without the mod: `"mode": "repaint"`).

To remove it, delete the `code.ips` and restart the game.

## On a 3DS (untested)

Luma3DS reads the same file from `/luma/titles/<title id>/code.ips`, with **Enable game patching** on. It has not been tried on hardware, and the bridge has no way to reach a real console.

## Build

```
./build.sh
```

Needs only Docker: it builds both patches with devkitARM in a pinned container image. (With a local devkitARM: `make -B`.) The built patches are committed in `patch/` so nobody needs a toolchain to install them; they hold only this folder's code, no game data. Rebuild and commit them after changing anything in `src/`; the same source gives the same bytes. CI checks this: a pull request whose patches don't match the source fails.

## How it works

- One instruction near the start of `GlobalContext_Update` (`0x4523B0` Europe, `0x452390` USA) becomes a call into the mod, so it runs once per frame of play.
- The code goes in the unused end of the game's last code page (`0x4C99A8`–`0x4CA000`, 1624 bytes), its variables and the mailbox in the unused end of the last data page. No `exheader.bin` is needed.
- Each frame it looks at Link's tunic textures: adult Link's three in linear memory, child Link's one in video memory. If they don't match the mailbox (new color, or a scene load put the originals back) it repaints them from the game's own green texture, with the same rule as the bridge, so shading and the belt stay.
- It writes only when the target holds the tunic texture it expects.

Unlike the [OoT3D Randomizer](https://github.com/gamestabled/OoT3D_Randomizer), whose hook addresses were a guide, it does not change Link's model or materials to use a constant color: that needs altered game textures and extra animation files. Repainting the texture needs neither.

## The mailbox

At `0x005C6F00` in both versions ([`src/mailbox.h`](src/mailbox.h)). All little-endian.

| Offset | Size | Written by | |
|---|---|---|---|
| `0x00` | 4 | mod | `TNIC` |
| `0x04` | 1 | mod | layout version, `1` |
| `0x08` | 4 | you | change counter: add 1 after changing the colors |
| `0x0C` | 4 | mod | the last counter value it has acted on |
| `0x10` | 1 | you | mask: bit 0 Kokiri, 1 Goron, 2 Zora. Clear = the game's own color |
| `0x11` | 9 | you | R, G, B for Kokiri, Goron, Zora |

The mod appears in memory on the first frame of play, not on the title screen.
