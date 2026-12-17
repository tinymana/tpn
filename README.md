# The Puppet Network

The website for TPN: https://www.thepuppet.network

Plain HTML, CSS and JavaScript on GitHub Pages. Nothing to build: push to `main` and it updates in a minute or two.

## What you'll change

Everything is in `config.js`.

- **Going live:** change `live: false` to `live: true`. The top picture becomes the YouTube player and the guide shows what's on now.
- **The lineup:** same shows, order and minutes as the Lineup box in the OBS switcher. Change both together.
- **A new show:** add it to `shows`, put a 1100 x 620 picture in `img/` with the same name (`news.webp`), then add it to `lineup`.
- **Leaving a show out:** take it out of `lineup`. Its card and cast disappear too.

`guide.js` works out what's on. It follows the same rules as the switcher: the lineup starts at midnight on the streaming PC and repeats.

## Control Center (`control/`)

A one-button start page for the streaming PC. Install or update it in PowerShell:

    irm https://www.thepuppet.network/control/install.ps1 | iex

`control.py` runs on the PC at http://127.0.0.1:8020 and serves `page.html`. It starts the Weather, Church and Omar voice servers when the schedule needs them, restarts them if they stop, and opens OBS with the TPN profile. It reads the lineup from OBS. After any change, run `control/build.sh` and push.

It also:
- plays commercials: any videos in `Videos\TPN Commercials` take turns between shows (`tpn_switcher.lua` does the switching)
- runs AIM TV's overnight show at http://127.0.0.1:8020/aimtv/show/. The show, its song catalog and the scripts that make the songs and VJ intros come from [tinymana/mmtv](https://github.com/tinymana/mmtv) (`show/`) and update by themselves
- sets up and runs the REDACTED newsroom from the C drive
- installs TPN News from [tinymana/TPN-news](https://github.com/tinymana/TPN-news), keeps it up to date, and runs it at http://127.0.0.1:8007/studio/?obs
- does the same for FOILED! from [tinymana/TPN-Foiled](https://github.com/tinymana/TPN-Foiled), at http://127.0.0.1:8011/studio/?obs (its producer's desk is http://127.0.0.1:8011/)
- makes a theme song for each show (`themes.json`, `themes.py`) and plays the one that's been picked on the Up Next screen. A theme is matched to its show by the OBS scene name
- keeps the sports scores key (`scores.py`)

### Adding a show

Scene names the theme songs already expect: `Sports` (TPN Sports), `History` (History Unearthed), `Psychic` (Deh Card Don't Lie, port 8012), `Goldberg` (Goldberg's Billions). Use these in the lineup, or change `scene` in `themes.json` to match.

**Sports scores key:** the person pastes their TheSportsDB key (the $9 plan) into the Control Center. It's saved on the PC in `%USERPROFILE%\tpn-control\keys.json` as `{"sportsdb": "..."}`. Read it from there; never ask for it in chat, log it or put it in a repo. v1 takes the key in the address; v2 (live scores) takes it in the `X-API-KEY` header. Don't show team logos or game footage.
