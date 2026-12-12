# AGENTS.md

## Branching flow (required)
- `main` changes only through a pull request the person reviews and merges. Never push to `main`, never merge into it, never target it with a task.
- Each worktree/space has its own branch off `main`, named after the worktree (worktree `tunic-picker-feature-new-3d-models` -> branch `feature/new-3d-models`). If it doesn't exist yet, create it from `origin/main` and push it.
- Every task branches off the space's branch and merges back into it automatically once checks pass.
- Assistants: pass `--base <space branch>` on every `herdr-task add`. Don't rely on the default Base branch: in a worktree space it can resolve to `main`. Check that `herdr-task show <id>` shows that base before the task starts.
- When a feature or fix is fully done, the space's Assistant opens exactly one pull request from the space branch to `main` for the person to review: `gh pr create -B main -H <space branch> --fill`. Never merge or approve it. Later task merges into the space branch update that same PR.
- Keep the space branch current by merging `origin/main` into it. No force-push, and no rebase of a pushed space branch.

## Project notes
- Run the app: `python -m http.server 8813` from the repo root (or `Start.bat` on Windows), then open `http://localhost:8813/index.html?mode=3d`. Add `&focus=child` or `&focus=adult` to frame one model. A server is required (ES modules).
- In WSL there is no `python` command, only `python3`: run tests with `python3 -m unittest discover` (and the server with `python3 -m http.server`).
- The models are embedded twice and must stay in sync: the files `object_link_*.glb` and the `CHILD_GLB_B64` / `ADULT_GLB_B64` constants in `app3d.js`. Change both together.
- `TUNIC_MATS` in `app3d.js` lists exactly which materials the picker tints (tunic + hat only). Hair, collar, belt, boots and skin keep their colors; don't add them.
- Documentation lives in `docs/` (one page per topic, linked from `docs/Home.md` and `docs/_Sidebar.md`) and is copied to the GitHub Wiki on merge to `main`; never edit the Wiki directly. Keep `README.md` short: a feature gets a line or a table row there and its details in a `docs/` page, updated in the same PR as the code. Link sibling pages as `Page.md` and repo files as `../path`.
- Save screenshots in your worktree (untracked) or your scratchpad, nowhere else. Don't commit them.
- Emulator testing: RetroArch + Mupen64Plus-Next runs in WSL via WSLg; force X11 (`env -u WAYLAND_DISPLAY`, `video_context_driver = "x"`). Setup scripts are in the TP-35 proof artifact. The core's memory is word-swapped: the N64 byte at `a` is at `a ^ 3` in READ/WRITE_CORE_MEMORY. If port 8813 is taken, serve on another port.
- Docker here is Docker Engine inside WSL Ubuntu; Windows programs can reach container ports published on 127.0.0.1.
- OoT3D (3DS) testing: Azahar 2127.1 runs in WSL from `~/tp83` (`run.sh`). Its RPC server (UDP 45987) reads/writes memory, presses buttons and takes screenshots. The recolor recipe, the scripts and the RPC quirks (writes to VRAM at `0x1F000000` are silently ignored) are in the TP-83 proof artifact `tp-83-experiment-live-tu-a8f1`. Addresses there are for the EUROPE build.
- JS tests are only `tools/test_*.cjs` and `app/ui/test_*.cjs`; the other `tools/*.cjs` are scripts that rewrite the models and `app3d.js`, so don't run them all.
