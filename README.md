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
