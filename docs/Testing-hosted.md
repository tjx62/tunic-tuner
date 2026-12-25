# Testing the hosted picker

The picker can be published as a static site on GitHub Pages (`https://tunic-tuner.github.io/tunic-tuner/`). Its Live panel then calls the [Tunic Bridge app](Live-update.md) on `http://127.0.0.1:8814` on the same computer. This page shows how to build that site, and how to test it locally **without publishing**.

## Build and publish
- `python tools/build_pages.py` builds the site into `_site/` (only `index.html`, the JS files and `vendor/`; the models are embedded in `app3d.js`). It prints file sizes and fails on a remote (CDN) URL, a missing file, or a file over 20 MiB / site over 40 MiB.
- The `pages` workflow ([`.github/workflows/pages.yml`](../.github/workflows/pages.yml)) runs that build on pull requests. It deploys only when the maintainer starts it by hand: **Actions → pages → Run workflow**. (One-time: Settings → Pages → Source: GitHub Actions.)

## Automated browser test
`tests/e2e/hosted_picker.py` runs most of the checklist below in headless Chromium, on every push and pull request ([`.github/workflows/e2e.yml`](../.github/workflows/e2e.yml)). No game is needed: a real bridge process talks to a fake RetroArch and a fake Ship of Harkinian.

```bash
pip install -r tests/e2e/requirements.txt          # pinned Playwright; a venv is best
python -m playwright install chromium --no-shell
python tests/e2e/hosted_picker.py -v               # needs the openssl command
```

It builds the site, serves it at `https://tunic.test:<free port>` as a **public** page and checks that:
- the picker loads (both 3D views), with no console errors and no request to another computer;
- ticking **Live** connects, and a color typed in the page reaches the bridge and both fake games;
- without the local network permission the Live panel says to allow this site to reach apps on this device, and the bridge gets nothing;
- a page on an origin the bridge was not told about gets `403` and cannot read it, even with the permission.

The permission is answered **before** the first request with Playwright's `context.grant_permissions(['local-network-access'])`, so Chromium's permission check stays on (it is not switched off with `--disable-features`). Without the grant, headless Chromium refuses the request, which stands in for a player pressing **Block**.

### Still by hand
The test cannot see a permission prompt, so before a release check:
1. **Chrome / Edge:** the real prompt appears, and after clicking **Allow** once Live connects ([checklist](#test-checklist-maintainer)).
2. **Firefox:** the same prompt and result.
3. **Safari:** the Live panel says to use the local picker (the test runs Chromium only).
4. **A real game:** colors change on screen.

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

## Test checklist (maintainer)
The [automated test](#automated-browser-test) covers the Chromium side of this except the prompt itself.

To test a self-hosted picker address: in the Bridge app's settings, set **Picker address** to the test site (for example `https://tunic.test:8443/index.html`), save, and open it with **Open picker**; Live must work with no restart, and `curl -i http://127.0.0.1:8814/chat/config -H "Origin: https://tunic.test:8443"` must still answer `403`. **Use the hosted picker** puts the default back, and the test origin gets `403` again.

Players' view of this is in [Getting started](Getting-started.md#browsers-and-the-hosted-picker); this is how to verify it.

### 1. Local simulated-public test (each browser)
1. Start the bridge with the test origin: `python3 tools/live_bridge.py --allow-origin https://tunic.test:8443` (or the Tunic Bridge app with that extra origin).
2. Start `python3 tools/serve_https.py` and open the page in the browser as printed above (Chrome/Edge flags, Firefox prefs).
3. Pick the game, tick **Live**.
4. Look for, per browser:

| Browser | Expected |
| --- | --- |
| Chrome / Edge 145+ | Prompt "access other apps and services on this device". After **Allow**: Live says "Waiting for SoH" / "RetroArch connected" etc. (the bridge answered). After **Block**: the Live panel says "Bridge not reachable. ... allow this site to reach apps on this device ...". |
| Firefox 153+ | The same kind of prompt; same results. |
| Safari | No prompt; "Bridge not reachable ... Safari can't do this from the hosted page: use the local picker." Nothing reaches the bridge (its log stays empty). |

5. With a game running: drag the color wheel; the tunic changes in the game (colors apply), and the picker follows colors that chat sets.
6. A page on **another** origin is refused: without `--allow-origin` for it, `curl -i http://127.0.0.1:8814/status -H "Origin: https://other.example"` answers `403`, and a page on that origin cannot read the bridge.
7. The **Twitch chat** panel (tick Live) does not work from the hosted page, by design: the bridge refuses `/twitch/*` and `/chat/*` to any page that is not on this computer. The panel shows one line instead: it works from the local picker (`Start.bat` or Docker, `http://localhost:8812`). `curl -i http://127.0.0.1:8814/chat/config -H "Origin: https://tunic-tuner.github.io"` answers `403`. The same goes for a wrong `Host` (`-H "Host: evil.example"`).
8. Reset the permission (lock icon → Site settings → Apps on device) between runs to see the prompt again.

### 2. Optional: a real Pages deploy
1. One-time, in the `tunic-tuner/tunic-tuner` repo: **Settings → Pages → Source: GitHub Actions**. Then **Actions → pages → Run workflow** once (from `main`; the deploy job only runs there) to publish the site.
2. The checklist URL is `https://tunic-tuner.github.io/tunic-tuner/index.html?mode=3d`. Open it in each browser, with the Bridge app running (no extra origin needed: the hosted origin is built in). Repeat steps 3-6 above.
3. A run on another branch builds the site and stops. To try a branch for real, use the local https test server instead.
4. Remember the deploy is public; run it only when you want the site live.

## What to check (summary)
0. The hosted page can change colors and read the game status; the Twitch panel says to use the local picker.
1. The 3D picker loads at the test address (both models, tint changes).
2. Live panel: the browser shows the local-access prompt, and after allowing it the bridge connects.
3. Without the extra origin set on the bridge, the bridge answers 403 `origin not allowed` (the test of the allow-list).
4. Deny the prompt: the Live panel shows its error instead of hanging. (In a visible Chrome the page may show "Connecting..." until you answer the prompt.)

## Result of the first run (Dec 2026, WSL, Chrome for Testing 159)
- Chrome with `--ip-address-space-overrides=127.0.0.1:8443=public`, `--host-resolver-rules`, the spki flag: the picker loaded at `https://tunic.test:8443`. Ticking **Live** stayed on "Connecting..." with a connection open to the bridge, which fits a permission prompt waiting for an answer (WSLg showed no browser window to capture, so the prompt itself was not seen).
- Headless Chrome (cannot show a prompt): `fetch` to the bridge failed at once with `TypeError: Failed to fetch`, the documented result of a denied or missing permission.
- With the permission check off (`--disable-features=LocalNetworkAccessChecks`) on the same page: `/status` and `POST /colors` returned 200, and the picker's Live panel read "Waiting for SoH" (the bridge answered; no game was running). So the origin allow-list and CORS are right and the permission is the only gate.
- Preflight from `https://tunic.test:8443` returned `Access-Control-Allow-Origin` for that origin and `Access-Control-Allow-Private-Network: true`; another origin got `403`.
- Not done here: seeing the prompt, clicking Allow, a game receiving colors, Firefox, Safari. Do these in the checklist above. Granting via DevTools (`Browser.setPermission`) did not release the pending request, so answer the prompt by hand.

## Page hardening (CSP)

GitHub Pages cannot send headers, so `tools/build_pages.py` writes a `<meta http-equiv="Content-Security-Policy">` and `<meta name="referrer" content="no-referrer">` into every HTML page of `_site/`, and its check fails if a page lacks them.

- **Policy:** `default-src 'self'`; scripts and styles only from the site's own files. There is **no `'unsafe-inline'`**: the inline scripts and the inline stylesheet of `index.html` were moved to `picker.js`, `export_ui.js`, `live_ui.js`, `apply_ui.js` and `picker.css`. `connect-src` is `'self'`, `blob:` (the 3D loader reads its textures from blob URLs) and the bridge at `http://127.0.0.1:8814` / `http://localhost:8814`. There is no `frame-ancestors` (a meta tag ignores it).
- **Consequence:** the hosted page can only reach a bridge on the default port 8814. A bridge on another port needs the local picker (served by `Start.bat`, Docker or `python3 -m http.server`, which have no meta policy). `python3 tools/build_pages.py --bridge-port N` adds a port to a test build.
- **Outside text is only text:** chat, bridge replies, Twitch names and URL parameters are shown with `textContent` / DOM calls. `node tools/test_no_html_sinks.cjs` fails if `innerHTML`, `insertAdjacentHTML`, `outerHTML` or `document.write` appear in the picker JS, and `node tools/test_chat_dom.cjs` pushes a `<img onerror>` / `<script>` username and message through the chat panel and checks they show literally and create no element.
- **Browser check:** `tests/e2e/hosted_picker.py` checks the served page has the meta tags and that no CSP violation shows in the console while the picker loads and Live talks to the bridge.

## Deploy safety
The workflows pin every Action to a commit SHA, give each job only the permissions it needs, and deploy Pages only from `main`. These repo settings cannot be set from the repo; the maintainer sets them by hand:
1. **Environment `github-pages`** (Settings → Environments): add a required reviewer, and limit deployment branches to `main`.
2. **Branch protection or a ruleset on `main`** (Settings → Rules): require a pull request, block force-pushes, block deletion.
3. **2FA or a passkey** on the account, and on any organization that owns the repo.
4. **Optional:** Settings → Actions → General → allow only actions from GitHub, verified creators, or pinned SHAs.
