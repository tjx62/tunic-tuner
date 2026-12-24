# Tunic Tuner docs

Tunic Tuner is an Ocarina of Time tunic color picker. Pick a color, see the shade the game will really show, and try it on Young and Adult Link. Then send it live to a running game, or let your Twitch chat choose.

![Tunic Tuner with a purple tunic on Young and Adult Link next to the color wheel](images/hero.png)

These pages live in the repo's [`docs/`](https://github.com/tunic-tuner/tunic-tuner/tree/main/docs) folder and are copied to the GitHub Wiki when they change on `main`. To fix a page, edit it in `docs/` through a pull request: edits made in the Wiki tab are overwritten.

## Use the picker
- [Getting started](Getting-started.md): run the picker with `Start.bat`, Python or Docker
- [Using the picker](Using-the-picker.md): the color controls, the N64 / 3DS / Remake models, the in-game color, URL parameters

## Send colors to a game
- [Live update](Live-update.md): the bridge, the supported emulators, which game gets the color
- [RetroArch (N64)](RetroArch.md): Mupen64Plus-Next, supported N64 and GameCube builds
- [Ship of Harkinian](Ship-of-Harkinian.md): the PC port, over Sail
- [Azahar (3DS)](Azahar.md): Ocarina of Time 3D, with the optional tunic mod
- [Project64](Project64.md): Project64 4.x on Windows, through a script inside the emulator

## Let your stream choose
- [Twitch chat](Twitch-chat.md): sign in, `!tunic` commands, rules and settings, replies
- [Channel points and bits](Channel-points-and-bits.md)
- [Rainbow during a hype train](Hype-train.md)
- [StreamElements tips](StreamElements-tips.md) ([why not Streamlabs](Stream-tips-design.md))

## Work on the code
- [Local development](Local-development.md): prerequisites, running from source, tests, the 3D models, security checks
- [Testing the hosted picker](Testing-hosted.md): build the Pages site, test it over https locally
- [Project layout](Project-layout.md): what each file and folder is
- Branching rules for changes: [AGENTS.md](../AGENTS.md). Security reports and the threat model: [SECURITY.md](../SECURITY.md)
