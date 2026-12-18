# The Puppet Network

The website for TPN: https://www.thepuppet.network

Plain HTML, CSS and JavaScript on GitHub Pages. Nothing to build: push to `main` and it updates in a minute or two.

## What you'll change

Everything is in `config.js`.

- **Going live:** change `live: false` to `live: true`. The top picture becomes the YouTube player and the guide shows what's on now.
- **The schedule:** it's all in `schedule.json`. See [The schedule](#the-schedule).
- **A new show:** add it to `shows`, put a 1100 x 620 picture in `img/` with the same name (`news.webp`), then mark it ready in `schedule.json`.
- **Leaving a show out:** set `"ready": false` in `schedule.json`. Its stand-ins play, and its card and cast disappear.

## The schedule

`schedule.json` is the only place the schedule is kept. The website reads it, and the Control Center on the streaming PC picks up changes within about ten minutes and hands them to the OBS script. Nobody pastes a lineup into OBS any more, and `DEFAULT_LINEUP` (control.py), `DEFAULT` (tpn_switcher.lua) and `lineup` (config.js) are only spares: don't edit them for schedule changes.

- `day`: `["start time", "OBS scene name", [stand-ins]]`, Pacific time. Each entry runs until the next one starts.
- `shows`: the scene name, title and whether it's `ready`. While it isn't, the stand-ins fill its time.

The plan is to refresh it every three months.

### When a new show is finished

1. Push the show's own repo with a `files.json`, like TPN-news and TPN-Foiled.
2. Describe it in `config.js` (`shows` and `cast`) and add its pictures to `img/` and `img/cast/`.
3. In `schedule.json`, give it `"repo"`, `"main"`, `"port"` (8012 to 8099, not 8020) and `"page"`, like `Psychic`, and set `"ready": true`.

That's all. The PC installs it, starts its server 12 minutes ahead, makes its OBS scene and puts it in its hours. There's no need to change control.py, page.html or the OBS script.

`guide.js` works out what's on.

## Control Center (`control/`)

A one-button start page for the streaming PC. Install or update it in PowerShell:

    irm https://www.thepuppet.network/control/install.ps1 | iex

`control.py` runs on the PC at http://127.0.0.1:8020 and serves `page.html`. It starts the Weather, Church and Omar voice servers when the schedule needs them, restarts them if they stop, and opens OBS with the TPN profile. It follows `schedule.json`. After any change, run `control/build.sh` and push.

It also:
- plays commercials: any videos in `Videos\TPN Commercials` take turns between shows (`tpn_switcher.lua` does the switching)
- runs AIM TV's overnight show at http://127.0.0.1:8020/aimtv/show/. The show, its song catalog and the scripts that make the songs and VJ intros come from [tinymana/mmtv](https://github.com/tinymana/mmtv) (`show/`) and update by themselves
- sets up and runs the REDACTED newsroom from the C drive, all the time unless you press Stop. It keeps itself up to date, and while it's running OBS plays REDACTED straight from this PC
- installs TPN News from [tinymana/TPN-news](https://github.com/tinymana/TPN-news), keeps it up to date, and runs it at http://127.0.0.1:8007/studio/?obs
- does the same for FOILED! from [tinymana/TPN-Foiled](https://github.com/tinymana/TPN-Foiled), at http://127.0.0.1:8011/studio/?obs (its producer's desk is http://127.0.0.1:8011/)
- and for Deh Card Don't Lie from [tinymana/TPN-psychic](https://github.com/tinymana/TPN-psychic) (scene `Psychic`, port 8012) and TPN Sports from [tinymana/TPN-sports](https://github.com/tinymana/TPN-sports) (scene `Sports`, port 8013), History Unearthed from [tinymana/TPN-History-Unearthed](https://github.com/tinymana/TPN-History-Unearthed) (scene `History`, port 8014), Breakfast and Breakups from [tinymana/TPN-bnb](https://github.com/tinymana/TPN-bnb) (scene `Morning`, port 8015) and Goldberg's Billions from [tinymana/TPN-money](https://github.com/tinymana/TPN-money) (scene `Goldberg`, port 8016) and Chat Happens! from [tinymana/TPN-chat-happens](https://github.com/tinymana/TPN-chat-happens) (scene `Chat`, port 8017) and Jury Duty from [tinymana/TPN-Jury-Duty](https://github.com/tinymana/TPN-Jury-Duty) (scene `Court`, port 8018), once `schedule.json` marks them ready. TPN Sports reads the scores key from `keys.json` by itself
- makes a theme song for each show (`themes.json`, `themes.py`) and plays the one that's been picked on the Up Next screen. A theme is matched to its show by the OBS scene name
- keeps the sports scores key (`scores.py`)

### For show builders

Scene names are in `schedule.json`. Theme songs (`control/themes.json`) are matched to them.

**Sports scores key:** the person pastes their TheSportsDB key (the $9 plan) into the Control Center. It's saved on the PC in `%USERPROFILE%\tpn-control\keys.json` as `{"sportsdb": "..."}`. Read it from there; never ask for it in chat, log it or put it in a repo. v1 takes the key in the address; v2 (live scores) takes it in the `X-API-KEY` header. Don't show team logos or game footage.

## The picture when we're off the air

`live.js` covers the YouTube player with a picture of the show whenever YouTube says the channel isn't live, checks again every 3 minutes, and takes the picture away once the stream is back. Every site with a live player loads it from here: this one, TPN-bnb, TPN-History-Unearthed, TPN-sports, TPN-money, Church and yourweatherlive. `data-off` is the picture. If YouTube doesn't answer, the player is left as it is.

YouTube also says "not live" when **Allow embedding** is off in the stream's settings, so keep that on.

## The picture comes first

Recording voices and drawing a show both need the graphics card, and doing both at once makes the picture jerky. So while a show is on the air, the Control Center tells every show to wait (a fresh file in `control/hold`, given to each show as `TPN_HOLD`). Then they only record lines that can't wait, such as a new score or a reply to a viewer. Weather's voices are only loaded for its own ten minutes.

Everything else is recorded in the breaks: while the `Guide` or `Stand By` scene is on, or when OBS isn't streaming. Shows are opened one at a time, soonest first, until every line is recorded. A show with fewer than 6 recorded parts doesn't go on the air. Its stand-in keeps the hour. `recorded.json` on the PC holds the counts.

To change one date only, add `"once": {"2026-12-19": {"AIM TV": "Guide"}}` to `schedule.json`.

## It updates itself

Since 1.16 the Control Center gets its own new versions from GitHub, tries them in a separate folder first, and restarts at a quiet moment. The OBS script (since 1.12) loads its own new versions too, and goes back to the last one if a new one doesn't work. New voices for Weather, Church and Omar go in while they're off the air. **So anything pushed here reaches the PC by itself: raise `VERSION` (and `SCRIPT`), and test first.**

A show that runs out of recorded parts on the air goes round again, longest ago first. It never waits on its title card.

## The midday break

From 12:00 to 12:30 the schedule itself is on the air (`Guide`, "Today on TPN"), so there's a time every day to fix things while the stream stays up. The screen is `control/guide.html`, served by the Control Center. It loads everything at the start, so the Control Center can be restarted while it's showing. To move the break, move the `Guide` line in `schedule.json`. Its scene can also be clicked in OBS at any other time, and the next show comes on when it's due.

## Technical difficulties

Tick **Technical difficulties** in the switcher script's window (1.11) and the `Stand By` scene goes up at once and stays. Untick it and whatever's due comes back. Clicking the `Stand By` scene does the same until another scene is clicked. It's a plain picture and a looping song from the Control Center's folder, so it doesn't need the Control Center, a web page or a working show. It's also the last thing the script falls back on.

Making music takes over the graphics card and breaks up the stream, so those buttons are locked while OBS TPN is streaming, and the music maker stops if the stream starts.

## Never a black screen

Every 5 seconds the Control Center writes `air.txt` beside the OBS script: which shows are running, and how long since each page was heard from. The script (1.10) uses it. If the show on the air isn't running, Weather fills in, or PPN, REDACTED or AIM TV. If it's running but its page has gone quiet, the script reloads the page, twice if needed, and then fills in. It goes back by itself once the show's page answers.
