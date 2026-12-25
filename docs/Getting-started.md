# Getting started

The picker is a static web page. The easiest way is the hosted copy; or run it on your own computer (it then needs a local web server, because it loads ES modules for the 3D models: opening `index.html` straight from disk won't work).

- **Hosted:** open <https://tunic-tuner.github.io/tunic-tuner/>. Nothing to install. Colors and the 3D models work in every browser; for [Live update](Live-update.md) see [Browsers and the hosted picker](#browsers-and-the-hosted-picker) below.

Local options:

- **Windows:** double-click `Start.bat`. It serves the folder on port 8812 and opens <http://localhost:8812/index.html>.
- **Python:** `python -m http.server 8813` from the repo folder, then open <http://localhost:8813/index.html>.
- **Docker:** `docker compose up -d` (stop with `docker compose down`), or `docker build -t tunic-picker . && docker run -d -p 8812:8080 tunic-picker`, then open `http://localhost:8812/index.html`. To move it: `docker save tunic-picker | gzip > tunic-picker.tar.gz` on one machine and `docker load < tunic-picker.tar.gz` on another, or push the image to a registry.

The Docker container and `Start.bat` both use port 8812, so run one of them at a time.

## Browsers and the hosted picker
Live update from the hosted page means a web page on the internet talking to the [Tunic Bridge app](../app/README.md) on your own computer (`http://127.0.0.1:8814`). Browsers protect against that, so the first time you tick **Live** they ask you. The bridge only accepts the hosted picker's address, `https://tunic-tuner.github.io`.

| Browser | What you see | What you do |
| --- | --- | --- |
| Chrome / Edge (145 or newer) | A prompt: this site wants to "access other apps and services on this device" (Site settings: **Apps on device**). | Click **Allow**. If you clicked Block: lock icon in the address bar, Site settings, set **Apps on device** to Allow, reload. Until then Live says the bridge is not reachable. |
| Firefox (153 or newer, desktop) | The same kind of prompt: "access other apps and services on this device". | Click **Allow**. A blocked site can be reset in the address bar's permissions icon. |
| Older Chrome, Edge, Firefox | Usually no prompt; it just works. | Nothing. |
| Safari | No prompt. Live says the bridge is not reachable, and stays that way: Safari treats `http://127.0.0.1` as unsafe content on an https page and blocks it. | Use a local picker: `Start.bat`, Docker or Python (above), which can reach the bridge in Safari. |

**Open picker and your own copy.** The [Bridge app](../app/README.md) does not carry a picker. Its **Open picker** button (settings page and tray menu) opens the **Picker address** setting: the hosted picker by default. To use your own copy, serve the repo (`Start.bat`, Docker, or your own https site) and put its address in **Picker address** (`https://` or `http://localhost:<port>/index.html?mode=3d`); **Use the hosted picker** resets it. The bridge accepts that address's origin at once, no restart (colors and status only; the Twitch panel needs a picker on this computer, `localhost`). The hosted page needs the internet: to play offline, self-host locally with `Start.bat` or Docker.

The Bridge app has to be running first, otherwise there is nothing to allow. On Windows it comes as `TunicBridge-windows.zip`: unzip it, start `TunicBridge.exe`; if Windows says it's a virus, see [Windows says it's a virus](../app/README.md#windows-says-its-a-virus). More about the bridge: [Live update](Live-update.md). Maintainers testing this: [Testing the hosted picker](Testing-hosted.md).

Next: [Using the picker](Using-the-picker.md), or [Live update](Live-update.md) to send colors to a running game with the [Tunic Bridge app](../app/README.md).
