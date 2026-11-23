# Tunic Tint — OoT Tunic Color Picker

Pick a color, get the hex code, and watch it hit Young Link & Adult Link — Ocarina of Time style. Donate-hex approved.

## Run
- Double-click `Start.bat` (starts a local static server and opens the app), **or**
- `python -m http.server 8813 --directory C:/path/to/tunic-picker` then open `http://localhost:8813/index.html`

- **Docker:** `docker compose up -d` (stop with `docker compose down`), or `docker build -t tunic-picker . && docker run -d -p 8812:80 tunic-picker`, then open `http://localhost:8812/index.html`. To move it: `docker save tunic-picker | gzip > tunic-picker.tar.gz` on one machine and `docker load < tunic-picker.tar.gz` on another, or push the image to a registry.

An HTTP server is required because the app loads ES modules (three.js) for the real-model viewer.

## Features
- HSV color wheel + brightness, donate-style hex input (`#` optional), canon presets (Kokiri/Goron/Zora + fun ones), random
- **N64 / 3DS version switch** (next to the model view): swap both Link models between Ocarina of Time (N64) and Ocarina of Time 3D without reloading; orbit and tunic color carry over. Default N64; the choice is remembered in the browser. N64 snaps the in-game color to 16-bit R5G5B5; on 3DS the game (and the OoT3D Randomizer's custom tunic colors) use plain 8-bit RRGGBB, so the in-game hex equals your hex
- Live preview on **Young Link** and **Adult Link** — the real N64 models (`object_link_child` / `object_link_boy`), rebaked as static GLBs with their original N64 textures embedded, and mirrored as base64
- Tunic recoloring: explicit per-model `TUNIC_MATS` lists in `app3d.js` pick the tunic and hat materials (shoulders, chest, hat, skirt), which are tinted directly; everything else keeps its original texture colors
- R8G8B8 → R5G5B5 quantization chips: shows the donated hex and the true in-game color OoT can display (16-bit palettes snap 8-bit codes)

## Layout
- `index.html` — picker UI, presets, quantization chips, mode toggle
- `app3d.js` — three.js viewer module: loads the embedded GLBs, orbits, recolors only the `TUNIC_MATS` tunic + hat materials live
- `object_link_child.glb` / `object_link_boy.glb` — baked static meshes with original textures embedded (mirrored inside app3d.js as base64)
- `object_link_child_3ds.glb` / `object_link_boy_3ds.glb` — the OoT3D models (built by `tools/convert_3ds.cjs`), also mirrored in app3d.js as base64 and tinted via `TUNIC_MATS_3DS`
- `vendor/` — three.module.js + GLTFLoader/OrbitControls, vendored with relative imports (no importmap)
- `Dockerfile` / `docker-compose.yml` / `.dockerignore` — nginx (pinned alpine) image serving only the runtime files on port 80; compose maps host 8812 -> 80 with a healthcheck
- `docker/nginx.conf` — nginx site config: correct MIME types for `.js`/`.glb`, gzip, cache headers

URL params: `?version=n64|3ds` (which game's models; overrides the saved choice), `?mode=3d` (open straight into the real-model view), `?hex=aabbcc` (initial color), `focus=child|adult` (with `mode=3d`) to center and frame that model; the other stays in the scene off to the side. Missing or unknown values keep the default view.

## Contributing

See [AGENTS.md](AGENTS.md) for the full branching flow. In short:

- `main` changes only through a reviewed pull request.
- Each worktree works on its own branch off `main`.
- Task branches merge into their worktree branch.
- When a feature is done, open one PR from the worktree branch to `main`.
