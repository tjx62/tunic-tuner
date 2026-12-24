# Project layout

- `index.html` — picker page markup; its code and styles are in `picker.js` / `export_ui.js` / `live_ui.js` / `apply_ui.js` / `picker.css` (no inline script or style: the Pages CSP forbids it)
- `chat_logic.js` / `chat.js` — the Twitch chat panel: tested pure helpers, and the page code that talks to the bridge
- `app3d.js` — three.js viewer module: loads the embedded GLBs, orbits, recolors only the `TUNIC_MATS` tunic + hat materials live
- `object_link_child.glb` / `object_link_boy.glb` — baked static meshes with original textures embedded (mirrored inside app3d.js as base64)
- `object_link_child_3ds.glb` / `object_link_boy_3ds.glb` — the OoT3D models (built by `tools/convert_3ds.cjs`), also mirrored in app3d.js as base64 and tinted via `TUNIC_MATS_3DS`
- `object_link_child_remake.glb` / `object_link_boy_remake.glb` — the Switch 2 remake models (built from your own NUP Explorer export and game package: run `tools/extract_remake_maps.cjs`, then `tools/convert_remake.cjs`; usage is at the top of each file), mirrored in app3d.js as base64 and tinted via `TUNIC_MATS_REMAKE`
- `vendor/` — three.module.js + GLTFLoader/OrbitControls, vendored with relative imports (no importmap)
- `Dockerfile` / `docker-compose.yml` / `.dockerignore` — non-root nginx-unprivileged (pinned alpine) image serving only the runtime files on port 8080; compose maps host 8812 -> 8080 with a healthcheck
- `mods/oot3d/` — the optional [tunic mod](../mods/oot3d/README.md) for Ocarina of Time 3D: C source, build script and the built patches
- `mods/project64/tunic-bridge.js` — the script that runs inside [Project64](Project64.md) and writes the colors the bridge sends
- `tools/live_bridge.py` — command line of the live-update bridge (browser HTTP → RetroArch UDP / SoH Sail / Azahar UDP / Project64 TCP)
- `bridge/` — the bridge core: `colors.py` (checks and normalizes every color request), `state.py` (current colors, change listeners), `core.py` (applies a request to a game and records it), `outputs.py` (RetroArch, Sail, Project64, Azahar), `n64_versions.py` (which N64 build RetroArch is running and where its tunic colors are), `oot3d.py` (OoT3D tunic writer: where the game keeps Link's textures, or the tunic mod's mailbox; `etc1.py` is the texture format), `chat_rules.py` (chat commands and their rules), `twitch_auth.py` / `twitch_chat.py` / `twitch_service.py` (Twitch sign-in, chat reader, wiring to the game), `twitch_eventsub.py` (channel point and bits events over a WebSocket), `stream_tips.py` (StreamElements tips), `http_api.py` (the page's HTTP API, plus `GET /state`). Python standard library only; neither it nor `tools/` is part of the Docker image
- `tests/`, `tools/test_live_bridge.py` — bridge tests: `python -m unittest discover`
- `docker/nginx.conf` — nginx site config: correct MIME types for `.js`/`.glb`, gzip, cache headers (security headers/CSP are in `docker/security-headers.conf`)
