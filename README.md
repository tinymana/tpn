# The Puppet Network

The website for TPN: https://www.thepuppetnetwork.com

Plain HTML, CSS and JavaScript on GitHub Pages. Nothing to build: push to `main` and it updates in a minute or two.

## What you'll change

Everything is in `config.js`.

- **Going live:** change `live: false` to `live: true`. The top picture becomes the YouTube player and the guide shows what's on now.
- **The lineup:** same shows, order and minutes as the Lineup box in the OBS switcher. Change both together.
- **A new show:** add it to `shows`, put a 1100 x 620 picture in `img/` with the same name (`news.webp`), then add it to `lineup`.
- **Leaving a show out:** take it out of `lineup`. Its card and cast disappear too.

`guide.js` works out what's on. It follows the same rules as the switcher: the lineup starts at midnight on the streaming PC and repeats.
