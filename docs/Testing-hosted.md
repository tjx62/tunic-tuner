# Testing the hosted picker

The picker can be published as a static site on GitHub Pages (`https://tjx62.github.io/tunic-tuner/`). Its Live panel then calls the [Tunic Bridge app](Live-update.md) on `http://127.0.0.1:8814` on the same computer. This page shows how to build that site, and how to test it locally **without publishing**.

## Build and publish
- `python tools/build_pages.py` builds the site into `_site/` (only `index.html`, the JS files and `vendor/`; the models are embedded in `app3d.js`). It prints file sizes and fails on a remote (CDN) URL, a missing file, or a file over 20 MiB / site over 40 MiB.
- The `pages` workflow ([`.github/workflows/pages.yml`](../.github/workflows/pages.yml)) runs that build on pull requests. It deploys only when the maintainer starts it by hand: **Actions → pages → Run workflow**. (One-time: Settings → Pages → Source: GitHub Actions.)

## Local https test page
```bash
python3 tools/serve_https.py            # Windows: python tools\serve_https.py
```
It builds the site, makes a self-signed certificate in `.pages-test/` (needs the `openssl` command; Git for Windows has one) and serves `https://tunic.test:8443/index.html?mode=3d`. It prints the exact commands below, filled in. Pick another port with `--port`.

**Origin to give the bridge as an extra allowed origin: `https://tunic.test:8443`** (without a path, no trailing slash). Start the bridge with that origin, then use the Live panel's default address `http://127.0.0.1:8814`.

`tunic.test` is used on purpose: the bridge already accepts any `127.0.0.1` / `localhost` origin, so a page on `https://127.0.0.1:8443` would not test the allow-list.

Each browser needs two things: make the name `tunic.test` point to your own computer, and make the browser treat that page as a **public** website (otherwise the page and the bridge are both "local" and no permission prompt appears).

### Chrome / Edge
Close all Chrome/Edge windows, or use the fresh profile folder in the command (recommended). Windows (cmd; use `\` instead of `^` on Linux/WSL):
```
chrome --user-data-dir=%TEMP%\tunic-hosted-chrome ^
  --host-resolver-rules="MAP tunic.test 127.0.0.1" ^
  --ip-address-space-overrides=127.0.0.1:8443=public ^
  --ignore-certificate-errors-spki-list=<hash printed by the script> ^
  https://tunic.test:8443/index.html?mode=3d
```
- `--ip-address-space-overrides=<ip>:<port>=public` makes Chromium classify that server as public (values: `public`, `local`, `loopback`; comma-separated list). Chrome 145+ then asks "Apps on device" (loopback-network permission) when the Live panel first contacts the bridge. Allow it. If you deny it, the request fails with a CORS-looking `TypeError`; reset it under the lock icon → Site settings.
- The `spki` flag trusts only our test certificate, so no warning page.
- Edge: same flags with `msedge`.

### Firefox (153+)
Use a throwaway profile (`firefox -no-remote -P`), then in `about:config`:

| Preference | Value |
|---|---|
| `network.dns.localDomains` | `tunic.test` |
| `network.lna.address_space.public.override` | `127.0.0.1:8443` |

Open the test page, accept the certificate warning once. Firefox asks to "access other apps and services on this device" on the first Live request. (`network.lna.enabled = false` turns the check off entirely; do not use it for this test, it hides what players will see.)

### Safari
Not testable: Safari blocks `http://127.0.0.1` from an https page as mixed content (WebKit bug 171934) before any request leaves. Hosted + Live does not work there. Safari users should run the picker locally ([Getting started](Getting-started.md), `Start.bat` or Docker).

## What to check
1. The 3D picker loads at the test address (both models, tint changes).
2. Live panel: the browser shows the local-access prompt, and after allowing it the bridge connects.
3. Without the extra origin set on the bridge, the bridge answers 403 `origin not allowed` (the test of the allow-list).
4. Deny the prompt: the Live panel shows its error instead of hanging.
