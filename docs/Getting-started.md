# Getting started

The picker is a static web page. It needs a local web server because it loads ES modules (three.js) for the 3D models; opening `index.html` straight from disk won't work.

- **Windows:** double-click `Start.bat`. It serves the folder on port 8812 and opens <http://localhost:8812/index.html>.
- **Python:** `python -m http.server 8813` from the repo folder, then open <http://localhost:8813/index.html>.
- **Docker:** `docker compose up -d` (stop with `docker compose down`), or `docker build -t tunic-picker . && docker run -d -p 8812:8080 tunic-picker`, then open `http://localhost:8812/index.html`. To move it: `docker save tunic-picker | gzip > tunic-picker.tar.gz` on one machine and `docker load < tunic-picker.tar.gz` on another, or push the image to a registry.

The Docker container and `Start.bat` both use port 8812, so run one of them at a time.

Next: [Using the picker](Using-the-picker.md), or [Live update](Live-update.md) to send colors to a running game with the [Tunic Bridge app](../app/README.md).
