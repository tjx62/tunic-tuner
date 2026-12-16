# Using the picker

![Picking the Goron, Zora and Gold presets, then dragging around the color wheel; both Links recolor](images/recolor.gif)

- HSV color wheel + brightness, donate-style hex input (`#` optional), canon presets (Kokiri/Goron/Zora + fun ones), random
- **N64 / 3DS / Remake version switch** (next to the model view): swap both Link models between Ocarina of Time (N64), Ocarina of Time 3D and the Switch 2 remake (preview only) without reloading; orbit and tunic color carry over. Default N64; the choice is remembered in the browser. N64 snaps the in-game color to 16-bit R5G5B5; on 3DS the game (and the OoT3D Randomizer's custom tunic colors) use plain 8-bit RRGGBB, so the in-game hex equals your hex
- Live preview on **Young Link** and **Adult Link** — the real N64 models (`object_link_child` / `object_link_boy`), rebaked as static GLBs with their original N64 textures embedded, and mirrored as base64
- Tunic recoloring: explicit per-model `TUNIC_MATS` lists in `app3d.js` pick the tunic and hat materials (shoulders, chest, hat, skirt), which are tinted directly; everything else keeps its original texture colors
- R8G8B8 → R5G5B5 quantization chips: shows the donated hex and the true in-game color OoT can display (16-bit palettes snap 8-bit codes)

## The three model sets

![Switching the models between N64, 3DS and Remake](images/versions.gif)

| N64 | 3DS | Remake |
| --- | --- | --- |
| ![N64 Young and Adult Link in a red tunic](images/version-n64.png) | ![3DS Young and Adult Link in a red tunic](images/version-3ds.png) | ![Remake Young and Adult Link in a red tunic](images/version-remake.png) |

## Looking around
Drag a model to orbit it, scroll to zoom. With **Rotate together** ticked both views move as one.

![Dragging the view through one full turn around both Links](images/orbit.gif)

## URL parameters

Add these to the address: `?version=n64|3ds|remake` (which game's models; overrides the saved choice), `?mode=3d` (open straight into the real-model view), `?hex=aabbcc` (initial color), `focus=child|adult` (with `mode=3d`) to center and frame that model; the other stays in the scene off to the side. Missing or unknown values keep the default view.

![The 3DS models framed one at a time with focus=child and focus=adult](images/focus.png)
