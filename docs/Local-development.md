# Local development

How to set up a copy of this repo for changing it. Using the app is covered in [Getting started](Getting-started.md) and [Live update](Live-update.md).

## 1. Prerequisites
- `git`
- Python 3.12 (what CI uses; 3.9+ is enough for the app, see [app/README.md](../app/README.md#run-from-source))
- Node.js LTS, for `tools/*.cjs` and the JS tests. There is no `package.json`: nothing to `npm install`.
- Docker, optional (the container, the security checks)
- On Windows, WSL works for all of this (the commands below are bash; Windows differences are marked).

## 2. Clone and run the picker
```bash
git clone https://github.com/tunic-tuner/tunic-tuner.git && cd tunic-tuner
python -m http.server 8813
```
Open <http://localhost:8813/index.html?mode=3d>. A server is required (ES modules); opening the file directly won't work. Add `&focus=child` or `&focus=adult` to frame one model, `&version=3ds` or `&version=remake` for the other models. On Windows `Start.bat` does the same on **port 8812** and opens the browser.

The Docker container also uses 8812, so run one of them or give the Python server another port.

## 3. Docker
```bash
docker compose up -d --build     # http://localhost:8812
docker compose down
```
This builds a non-root nginx image that serves only the runtime files, with the CSP and security headers from [SECURITY.md](../SECURITY.md) (check: `curl -I http://localhost:8812/index.html`). The image holds a copy of the files, so after every change run `docker compose up -d --build` again. To run a second copy next to it, skip compose and pick a free host port: `docker build -t tunic-dev . && docker run --rm -d -p 8821:8080 tunic-dev`. If you add a runtime file, add it to the `COPY` line in the `Dockerfile`.

## 4. The bridge from source
The bridge itself needs nothing installed: `python tools/live_bridge.py` (see [Live update in RetroArch](RetroArch.md), [Ship of Harkinian](Ship-of-Harkinian.md) and [Twitch chat](Twitch-chat.md)). The tray app needs two packages; use a virtual environment:
```bash
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
python -m pip install -r app/requirements.txt
python app/bridge_app.py              # or --no-tray
```
On Debian/Ubuntu the `venv` step may need `sudo apt install python3-venv` first. Settings page, ports and building the executable: [app/README.md](../app/README.md). The tool and the app both use port 8814, so run one at a time. Testing against a real game: see the RetroArch notes in [AGENTS.md](../AGENTS.md).

## 5. Run the tests as CI does
GitHub Actions ([`tests.yml`](../.github/workflows/tests.yml)) runs them on every pull request; the top of the workflow says where new tests go. From the repo root:
```bash
python -m unittest discover -p "test_*.py"
python -m unittest discover -s . -p "test_*.py"   # the Bridge app workflow's form; same tests
node tools/test_cosmetics.cjs
node app/ui/test_logic.cjs
node tools/test_picker_link.cjs
node tools/test_chat.cjs
node tools/test_pj64_script.cjs
```
Both workflows ([`tests.yml`](../.github/workflows/tests.yml), [`bridge-app.yml`](../.github/workflows/bridge-app.yml)) run these. New Python tests go in a `test_*.py` file under `tests/`, `tools/` or `bridge/`, and every folder on the way needs an `__init__.py` (unittest skips it silently otherwise); import from the repo root and use only the standard library. A new Node test needs a `node <file>` line in the `node` job of `tests.yml`; the header comment of that file says the same.

## 6. Working on the 3D models
Each model exists twice: as a `.glb` file and as a base64 constant in `app3d.js` (`CHILD_GLB_B64` / `ADULT_GLB_B64`, and the `_3DS_` and `_REMAKE_` ones). They must stay in sync. After changing a `.glb`, run
```bash
node tools/sync_b64.cjs
```
which rewrites all six constants from the files (no change if they already match). Commit both. The other scripts in `tools/` (`convert_3ds.cjs`, `bake_textures.cjs`, the `fix_*` ones) say in their header comment when to run `sync_b64.cjs`.

`TUNIC_MATS` (and `TUNIC_MATS_3DS`, `TUNIC_MATS_REMAKE`) in `app3d.js` list exactly which materials the picker tints: tunic and hat only. Hair, collar, belt, boots and skin keep their colors, so don't add them.

## Screenshots and GIFs
The pictures in `docs/images/` are made by [`tools/capture_docs_media.cjs`](../tools/capture_docs_media.cjs), which drives the picker and the bridge app's page in a headless Chromium with made-up bridge answers (no game or Twitch account). It needs Playwright and ffmpeg; the header of the file says how to run it. Re-run it after a visible change to either page.

`live-game.gif` (the picker above a running game) is made by [`tools/capture_live_gif.cjs`](../tools/capture_live_gif.cjs) from a real game, so you need your own ROM. On Linux or WSLg: start RetroArch with Mupen64Plus-Next as an X11 window (`env -u WAYLAND_DISPLAY`, `video_context_driver = "x"`) and Network Commands on, stand where Link is clearly visible, start the bridge and the server, then run `node tools/capture_live_gif.cjs`. It drives the picker and records both windows in one ffmpeg pass; it also needs `xwininfo`. The header of the file lists the options, such as `CROP` for the part of the game window to keep. To only re-encode an existing recording (no game, browser or Playwright, just ffmpeg): `ENCODE_ONLY=1 OUT_MP4=/path/to/live-game.mp4 node tools/capture_live_gif.cjs`.

## 7. Security checks before you push
The same checks CI runs, through Docker, from the repo root:
```bash
# secrets (CI: secrets.yml)
docker run --rm -v "$PWD":/src:ro trufflesecurity/trufflehog:latest git file:///src --results=verified,unknown --exclude-paths=/src/.github/trufflehog-exclude.txt --fail --no-update
# workflow files (CI: security.yml)
docker run --rm -v "$PWD":/src -w /src ghcr.io/zizmorcore/zizmor --no-progress .github/workflows
# Dockerfile
docker run --rm -i hadolint/hadolint < Dockerfile
# config and misconfiguration
docker run --rm -v "$PWD":/src -w /src aquasec/trivy config --severity HIGH,CRITICAL --exit-code 1 --skip-dirs vendor --skip-files app3d.js .
```
Each exits 0 when clean. The `trufflehog` line needs a normal clone (it cannot read a git worktree). CI also scans the built image with Trivy when the `Dockerfile` or `docker/` change. CodeQL (Python and JavaScript) runs only in CI.

## 8. Pull requests

See [AGENTS.md](../AGENTS.md) for the full branching flow. In short:

- `main` changes only through a reviewed pull request.
- Each worktree works on its own branch off `main`.
- Task branches merge into their worktree branch.
- When a feature is done, open one PR from the worktree branch to `main`.
- Branch off `main` and open the pull request into `main`. It accepts only a pull request with these checks green: `python`, `node`, both Bridge app builds, CodeQL `analyze (python)` and `analyze (javascript-typescript)`, `trufflehog`, `zizmor`, `hadolint` and `trivy`. No force-pushes. Run them yourself first: [tests](#5-run-the-tests-as-ci-does), [security checks](#7-security-checks-before-you-push).
