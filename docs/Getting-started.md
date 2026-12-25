# Getting started

The picker is a static web page. The easiest way is the hosted copy. With no internet, or if you prefer local, the Tunic Bridge app can open it for you. Developers can also serve the folder themselves (opening `index.html` straight from disk won't work: it loads ES modules for the 3D models).

- **Hosted:** open <https://tunic-tuner.github.io/tunic-tuner/>. Nothing to install. Colors and the 3D models work in every browser; for [Live update](Live-update.md) see [Browsers and the hosted picker](#browsers-and-the-hosted-picker) below.

- **No internet, or you prefer local: the Tunic Bridge app.** Download the [Tunic Bridge app](../app/README.md), start it and choose **Open picker** (a button on its settings page, or an item in its tray menu). Your browser opens <http://127.0.0.1:8814/picker/index.html?mode=3d>, a copy of the picker that is inside the app and served by it. It needs no Python and no Docker and no internet, and Live works in every browser, Safari included, because the page and the bridge are on the same address. The page is the same one the hosted site serves; it is read-only. (If you changed the app's port, the address uses that port.)

For developers, on your own computer (this needs a local web server, because the page loads ES modules):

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
| Safari | No prompt. Live says the bridge is not reachable, and stays that way: Safari treats `http://127.0.0.1` as unsafe content on an https page and blocks it. | Use the app's own picker (Tunic Bridge app → **Open picker**), or `Start.bat`, Docker or Python (above): they can reach the bridge in Safari. |

The Bridge app has to be running first, otherwise there is nothing to allow. On Windows it comes as `TunicBridge-windows.zip`: unzip it, start `TunicBridge.exe`; if Windows says it's a virus, see [Windows says it's a virus](../app/README.md#windows-says-its-a-virus). More about the bridge: [Live update](Live-update.md). Maintainers testing this: [Testing the hosted picker](Testing-hosted.md).

Next: [Using the picker](Using-the-picker.md), or [Live update](Live-update.md) to send colors to a running game with the [Tunic Bridge app](../app/README.md).
