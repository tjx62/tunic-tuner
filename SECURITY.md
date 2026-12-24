# Security

## Reporting a vulnerability

Use GitHub's private vulnerability reporting: on `tunic-tuner/tunic-tuner`, open the **Security** tab and choose **Report a vulnerability**. Please don't open a public issue for a security problem.

## Local servers and their threat model

Tunic Tuner has no cloud service. Everything that listens is on your own machine. The picker page (`index.html`) is static; it is served by nginx in Docker (host port 8812), `python -m http.server`, or opened from another local port. It talks to the **bridge**, which writes tunic colours into the game.

| Listener | Default address | Code |
|---|---|---|
| Bridge HTTP API (`tools/live_bridge.py`) | `127.0.0.1:8814` (`--bind` can change it) | `tools/live_bridge.py:67`, `bridge/http_api.py` |
| Desktop app (`app/`): the same API plus a settings page and the read-only picker under `/picker/` | `127.0.0.1:8814` (loopback only, fixed) | `app/server.py:12`, `:215` |
| Sail (Ship of Harkinian connects here) | `127.0.0.1:43384` TCP | `bridge/outputs.py`, `class Sail` |
| Project64 script connects here (the bridge only sends it colours) | `127.0.0.1:8815` TCP | `bridge/outputs.py`, `class Pj64` |
| RetroArch network commands (the bridge is the client) | `127.0.0.1:55355` UDP | `bridge/outputs.py`, `class RetroArch` |
| Azahar RPC server (the bridge is the client) | Azahar itself listens on **all interfaces**, UDP `45987`, no password; off by default | `bridge/outputs.py`, `class Azahar` |

Docker's `8812` only serves the static page. It holds no secret and has no write API.

### Picker files served by the app (`/picker/`, `app/picker_site.py`)

So that a player with only the app can open the picker offline, `GET /picker/...` serves the picker's static files, read-only: the files in `tools/build_pages.py` (`FILES`, `DIRS`: `index.html`, the picker's `.js` and `.css`, `vendor/`). The `.glb` models are inside `app3d.js`, so no model file is served. These are public files, the same ones the hosted site has; no setting, token or log is among them.

- **Fixed table, no file paths.** The files are listed once at start (from the repo, or from the exe's bundle). A request is looked up in that table by exact name after one URL-decode; it is never joined to a directory. So `..`, `%2e%2e`, `%2f`, an absolute path, a backslash, a NUL, a double-encoded name, a directory (`/picker/vendor/`) and any file not in the list (`README.md`, `app/server.py`, `.git/config`, the `.glb` files) get 404.
- **Same `Host` check as the settings page:** a request whose `Host` is not `127.0.0.1:<port>` or `localhost:<port>` gets 403 (DNS rebinding). Only `GET`; `POST`, `PUT` and `DELETE` on it do nothing.
- **Same CSP as the hosted site** (`build_pages.csp`, as a `<meta>` tag in the page and as a header, plus `frame-ancestors 'none'`), no `unsafe-inline`; `connect-src` names the app's own address. Files are sent with `X-Content-Type-Options: nosniff` and the right type (`.js` as `text/javascript`).
- **No Twitch routes were added.** The page is on the app's own loopback address, so the app's existing loopback rules apply to it unchanged.

Tests: `app/test_picker_site.py` (traversal cases, every listed file served byte for byte, content types, foreign `Host` refused, Live routes from the served page) and `app/smoke_test.py` against the built exe.

### Settings server (`app/server.py`)

`GET/POST /settings`, `/log`, `/update` and the settings page files are for the app's own page only. `_own_request()` (`app/server.py:66`) requires:

- a `Host` of `127.0.0.1:<port>` or `localhost:<port>`. This stops **DNS rebinding**: a foreign name pointed at 127.0.0.1 sends its own name in `Host`.
- an `Origin`, if present, equal to one of those same hosts. This stops **CSRF** and other localhost ports: the picker on `localhost:8813` is refused.

Settings changes are also limited to JSON, 4 KiB, validated values (`app/server.py:122-133`). The worst a caller could do here is change ports, the RetroArch or Azahar address or start-with-OS, so the settings check is strict.

Checked: a `Host: evil.example` request and a request with `Origin: http://localhost:9999` both get 403 on `/settings`; the right host with no Origin gets 200. `app/test_server.py` (`test_only_the_apps_own_page_may_use_settings`, `test_log_is_for_the_apps_own_page_only`) covers the same.

### Bridge API (`bridge/http_api.py`)

CORS allows any `http(s)://localhost|127.0.0.1|[::1]` on **any port** (`ORIGIN`, line 18), because the picker can be served from any port. Other origins get 403 before anything runs. Every route also checks the **`Host` header** (below). There is no credential.

**Host check (DNS rebinding).** Every route, including `OPTIONS`, answers only when `Host` is `127.0.0.1`, `localhost` or `[::1]`, with or without a port (`HOST`). Anything else, or no `Host`, gets 403 before any route runs, with no CORS headers. A rebound page (a foreign name pointed at 127.0.0.1) sends its own name in `Host`, so it can no longer read `/state`, `/twitch/status` and the rest (`tests/test_hosted_origin.py`, `HostHeader`). The desktop app serves this same handler and passes through it (`app/test_server*.py`).

**Visible changes.** When a request changes the chat rules (`PUT /chat/config`), starts or cancels a Twitch sign-in, signs out, or connects or disconnects Twitch, the bridge prints one line to its console (the app: its log) with what changed and the request's `Origin`, e.g. `Bridge: chat rules saved, tips_enabled: false -> true (turned on), tips_min: 5 -> 1 (lowered) (from http://localhost:8812)`. A line shows setting names and values only, never a token.

#### Hosted picker origin (`https://tunic-tuner.github.io`)

Players may open the picker from GitHub Pages and use Live against the bridge on their own computer. The bridge therefore also accepts an **explicit allowlist** of page origins, matched exactly (scheme + host + port, no wildcard, never `*`):

- the loopback origins above;
- `https://tunic-tuner.github.io` (`HOSTED_ORIGIN`), always, for colours only (see below);
- extra origins from `--allow-origin ORIGIN` (repeatable, on `tools/live_bridge.py` and the app) or `TUNIC_BRIDGE_ORIGINS` (comma separated), for testing. They must be `https://host[:port]` (or loopback); a wildcard, path, or `http://` on a non-loopback host is refused at start-up. They are not a saved setting, so no page can widen the list.

Everything else, including lookalikes (`https://tjx62.github.io` (the old origin), `https://tunic-tuner.github.io.evil.com`, `http://tunic-tuner.github.io`, `https://evil.github.io`, `Origin: null`), gets 403 on every route and on `OPTIONS` (`tests/test_hosted_origin.py`). Preflights from allowed origins also carry `Access-Control-Allow-Private-Network: true`.

**Twitch and chat routes are for loopback pages only.** `/twitch/*` and `/chat/*` (GET, POST, PUT and their preflights) refuse every non-loopback `Origin` with 403: the hosted origin and any `--allow-origin` / `TUNIC_BRIDGE_ORIGINS` extra included. Only `/status`, `/state`, `/colors` and `/restore` answer them. So a compromised hosted page cannot read chat usernames, change the chat rules, sign out or connect Twitch. The picker's Twitch panel, when loaded from a non-loopback origin, makes no such calls and says the panel works from the local picker (`Start.bat` or Docker).

**What the hosted origin can do:** change tunic colours and read the game status (the table below), nothing else. **No token passes through the page**: Twitch and StreamElements tokens stay in the bridge app, and no endpoint returns or accepts one. The app's own settings page and the StreamElements token routes still require the app's own `Host` and `Origin`, so the hosted origin cannot reach them.

**Trust moves to the origin, and an origin has no path.** The hosted picker lives at `https://tunic-tuner.github.io/tunic-tuner/`, but the bridge trusts `https://tunic-tuner.github.io`: a browser origin is scheme + host + port and carries no path, so every GitHub Pages site under one account or org shares it. The picker first ran on `https://tjx62.github.io`, which is shared with the maintainer's other Pages sites; it moved to the `tunic-tuner` org so that only this project's site has that origin, and the bridge no longer trusts the old one (it gets 403 like any foreign origin). Whoever can publish to a Pages site on the trusted origin (a compromised GitHub account or Pages deployment) has the reach of a hostile localhost page (risk 1), limited for this origin to colours and game status. **Keep this the only GitHub Pages site in the `tunic-tuner` org, or every other site there gets the same reach.** Keep the org's accounts on two-factor sign-in and the Pages source to reviewed code.

**Browser side.** Chrome and Edge (Local Network Access, "Apps on device") and Firefox ask the user before a public https page may call `127.0.0.1`; if refused, the fetch fails and the picker says what to allow. Safari blocks `http://127.0.0.1` from https pages as mixed content, so Live from the hosted page does not work there: use the local picker (`Start.bat`, Docker). These prompts are a second gate, not a replacement for the origin allowlist.

| Endpoint | What it can do |
|---|---|
| `GET /status`, `/state` | Whether the game is connected; last colours sent |
| `POST /colors`, `/restore` | Write tunic colours into RetroArch, SoH, Project64 or Ocarina of Time 3D in Azahar (only `#rrggbb` values, 4 KiB; `parse_body`) |
| `GET /twitch/status` (loopback pages only) | Signed-in name, channel, errors. **No token** (`bridge/twitch_service.py:148`) |
| `POST /twitch/login` (loopback pages only) | Starts the Twitch device sign-in; returns a code that the *user* must approve on twitch.tv |
| `POST /twitch/logout` (loopback pages only) | Deletes the saved Twitch token and disconnects chat, channel points, bits and tips |
| `POST /twitch/connect`, `/disconnect` (loopback pages only) | Start/stop reading chat and, if turned on, channel point redemptions, bits cheers and StreamElements tips |
| `GET/PUT /chat/config` (loopback pages only) | Read or replace the `!tunic` chat rules (cooldowns, who may use it, blocked colours, `enabled`, which channel point rewards count, whether bits cheers count and from how many bits, whether tips count and from what amount) |
| `GET /chat/recent` (loopback pages only) | Recent chat commands, reward redemptions, bits cheers and tips, with usernames (for tips, the name the tipper typed), what they typed, the bits cheered and the tip amounts |

The Twitch routes are the CLI's; the desktop app serves them too, under the same loopback-only and `Host` rules, and `/picker/` adds none. No endpoint returns or accepts a Twitch or StreamElements token.

**Protects against:** a web page on a normal site (`https://evil.example`) cannot read or change anything through a browser: reads and writes both carry or imply an `Origin` and are refused (`tests/test_twitch_http.py::test_other_sites_are_refused_before_anything_happens`). Preflights from foreign origins get 403. Loopback-only binding keeps other machines out.

**Residual risks (all verified with curl against a running bridge):**

1. **Any page served from another localhost port can call the whole API.** `Origin: http://localhost:9999` gets `POST /colors` 200 with a matching `Access-Control-Allow-Origin`. This is the price of letting the picker run on any port. A malicious or compromised dev server, local web app or container-published page you open in the same browser is enough.
2. **Any local process can call it with no credential**, as `curl` does. It needs no browser at all.
3. **DNS rebinding: closed.** It used to read `/twitch/status`, `/chat/config`, `/chat/recent` and `/state`, because a rebound page's own `GET` carries no `Origin`. The `Host` check now answers 403 to `Host: evil.example` on every route before anything runs. (Kept as a number so the list keeps its order.)

**What an attacker with this access can actually do:**

| Goal | Possible? |
|---|---|
| Change tunic colours in the game | **Yes**, the worst effect on gameplay. It's cosmetic and `POST /restore?target=soh` (or `azahar`, `pj64`) undoes it |
| Disrupt the streamer's chat setup (`PUT /chat/config`, `logout`, `connect`/`disconnect`) | **Yes** from a localhost page or local process (not from the hosted origin), and each change prints a line in the bridge's console. E.g. turn chat control off, loosen limits so chat can spam colours, or sign out |
| Start a Twitch sign-in | Yes, but the attacker can't approve it: the user must enter the code on twitch.tv |
| Read the Twitch token | **No** via HTTP. Only a local process that can read the file (below) |
| Replace the Twitch token with the attacker's | **No** via HTTP. `login` only starts the user-approved flow |
| Read or replace the StreamElements token | **No** via HTTP: it is only entered and deleted on the command line |
| Turn tips on or lower the minimum tip (`PUT /chat/config`) | **Yes**; cooldowns can be loosened the same way |
| Reach the settings (ports, autostart) | **No** from the browser or another port; yes for a local process, which can already run programs as you |
| Write other game memory | **No** through the bridge (fixed addresses, colour values only). A local process can talk to RetroArch's UDP port directly with no bridge |

### Where the Twitch token lives

`<config dir>/twitch_token.json`, in `%APPDATA%\tunic-picker-bridge` or `~/.config/tunic-picker-bridge` (`bridge/twitch_auth.py:47-67`, `--config-dir`). `write_private_json` creates the folder `0700` and the file `0600` and replaces it atomically; I checked both modes. On Windows those modes mean little: the file relies on your user profile's default permissions. The token is a public-client token with `chat:read chat:edit channel:read:redemptions bits:read` only: read and send chat, read channel point redemptions and bits (no secret, 30-day refresh; the file also holds your account name, numeric id and those scopes), never logged or returned by any route (`test_sign_in_connect_logout_without_leaking_tokens`). A process running as you can read it; that is the same trust boundary as your other files.

### Where the StreamElements token lives

Only if you save one for tips: `<config dir>/streamelements_token.json`, written by the same `write_private_json` (`0700` folder, `0600` file; the same caveat on Windows). It is typed at a hidden prompt (`--streamelements-login`) and deleted with `--streamelements-logout`. No bridge or CLI HTTP route accepts, returns or deletes it; status only says `has_token`. The Tunic Bridge app's settings page has two routes of its own (`POST`/`DELETE /streamelements/token`, app's own page only, same check as `/settings`) that save and delete it, and never return it. It is sent only to `astro.streamelements.com` over TLS, and errors never include it or the server's reply text (`tests/test_tips.py`). StreamElements doesn't document what an overlay token or JWT may do, so treat it as a password to that account and reset it there if it leaks. Tip messages come from strangers: they are only ever parsed as a colour command, and the tipper's name never grants mod rights.

### `tools/live_bridge.py`

It only parses options and starts the bridge above. `--bind 0.0.0.0` (needed when the game runs in WSL or another machine, see [Live update](docs/Live-update.md)) opens the API and Sail to your whole network with no credential: then anyone on the LAN can change colours and chat settings. Only do it on a network you trust.

## Decision: per-install token

**Proposal:** generate a random token on first run (in the config dir, `0600`), require it as a header (e.g. `X-Tunic-Token`) on every non-`OPTIONS` request, hand it to the picker page.

**Cost.** The picker is static and served by nginx or `http.server` with no server-side code, so it can't be given the token. The user would copy it into the page by hand (stored in `localStorage`), once per browser and again whenever it's regenerated. Every route, and `tools/live_bridge.py` users, would need it. It also needs `Access-Control-Allow-Headers` to allow the header, which turns each request into a preflight. Browsers keep `localStorage` per origin, so a page on another port can't read it; the token only helps while the user doesn't paste it elsewhere.

**Benefit.** It would close risks 1 to 3 against web pages and give a basis to protect the Twitch routes. It would not stop a local process, which can read the token file as you.

**Recommendation: don't add the token now.** The worst realistic outcome is changed tunic colours or reset chat settings from a hostile localhost page; no secret is exposed. A manual paste step hurts every user to defend a rare case. Instead, as a small follow-up:

1. ~~Add a `Host` check to the bridge handler~~ Done: it closes risk 3 with no UX cost.
2. Keep the Twitch routes out of the desktop app (already true) and keep the rule that **no endpoint ever returns or accepts a token**. Add a test for it.
3. Revisit the token **if** a route ever exposes secrets, or if the bridge is commonly bound to `0.0.0.0`. Then limit it to the `/twitch/*` and `/chat/*` routes, so colour changes stay frictionless.
