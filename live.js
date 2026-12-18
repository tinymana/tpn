// Puts a picture over the YouTube player on our sites whenever the channel isn't live, instead of YouTube's "This video is unavailable" box.
// Used by every site with a live player:
//   <script src="https://www.thepuppet.network/live.js" data-off="site/hero.webp" data-at="50% 30%" defer></script>
// The picture only goes up when YouTube itself says there's nothing to play. If YouTube doesn't answer, the player is left alone.
(() => {
  const me = document.currentScript, pic = me.dataset.off, at = me.dataset.at || '50% 50%', words = me.dataset.say || 'Off the air right now'
  const AGAIN = 180e3, PATIENCE = 8e3, PLAYER = 'iframe[src*="/embed/live_stream?channel="]'
  if (!pic) return

  const style = document.createElement('style')
  style.textContent = `.offair{position:absolute;z-index:2;overflow:hidden;background:#000;color:#fff;margin:0;padding:0}
.offair[hidden]{display:none}
.offair img{position:absolute;inset:0;width:100%;height:100%;max-width:none;max-height:none;min-height:0;margin:0;border:0;border-radius:0;object-fit:cover}
.offair p{position:absolute;left:0;bottom:0;margin:0;max-width:100%;box-sizing:border-box;padding:10px 16px;background:rgba(0,0,0,.86);color:#fff;font-size:17px;line-height:1.4;text-align:left;text-shadow:none}
.offair.small p{padding:3px 10px;font-size:13.5px}
.offair p a{color:#fff;text-decoration:underline;text-underline-offset:3px;display:inline-block;padding:4px 0}
.offair p a:focus-visible{outline:3px solid #fff;outline-offset:2px}`
  document.head.append(style)

  function watch(frame) {
    const box = frame.parentElement, channel = new URL(frame.src).searchParams.get('channel')
    let state = '', asked = 0, ask, giveUp, again
    const cover = document.createElement('div'), img = new Image(), p = document.createElement('p'), a = document.createElement('a')
    cover.className = 'offair'; cover.hidden = true; img.alt = ''; img.style.objectPosition = at
    a.href = 'https://www.youtube.com/channel/' + channel; a.textContent = 'See our YouTube channel'
    p.append(words + '. ', a); p.setAttribute('role', 'status'); cover.append(img, p)
    if (getComputedStyle(box).position === 'static') box.style.position = 'relative'
    const fit = () => { cover.style.left = frame.offsetLeft + 'px'; cover.style.top = frame.offsetTop + 'px'; cover.style.width = frame.offsetWidth + 'px'; cover.style.height = frame.offsetHeight + 'px'; cover.classList.toggle('small', frame.offsetWidth < 480) }
    const size = new ResizeObserver(fit); size.observe(box)

    // YouTube only talks to a page that says it's listening
    const address = new URL(frame.src); address.searchParams.set('enablejsapi', '1'); address.searchParams.set('origin', location.origin)
    function load() {
      const next = frame.cloneNode(); next.src = address.href          // a new frame, so checking again doesn't fill up the Back button
      frame.replaceWith(next); frame = next; frame.style.visibility = state === 'off' ? 'hidden' : ''; fit()
      const mine = frame
      clearInterval(ask); clearTimeout(giveUp); asked = 0
      ask = setInterval(() => { if (++asked > 30) clearInterval(ask); else mine.contentWindow?.postMessage('{"event":"listening","id":"tpn","channel":"widget"}', new URL(address).origin) }, 250)
      giveUp = setTimeout(() => { if (state === 'off') later() }, PATIENCE)
    }
    const later = (ms = AGAIN) => { clearTimeout(again); again = setTimeout(() => document.hidden ? document.addEventListener('visibilitychange', load, { once: true }) : load(), ms) }
    function set(to) {
      if (state !== to) {
        state = to; cover.hidden = to !== 'off'; frame.style.visibility = to === 'off' ? 'hidden' : ''
        if (to === 'off') { img.src ||= pic; cover.isConnected || box.append(cover); fit() }
        dispatchEvent(new CustomEvent('onair', { detail: to === 'live' }))
      }
      clearInterval(ask); clearTimeout(giveUp); clearTimeout(again)
      if (to === 'off') later()
    }
    addEventListener('message', e => {
      if (e.source !== frame.contentWindow || e.origin !== address.origin) return
      let m; try { m = JSON.parse(e.data) } catch { return }
      const v = m?.info?.videoData
      if (m?.event === 'onError') { if ([100, 101, 150].includes(+m.info)) set('off') }
      else if (v?.video_id && v.video_id !== 'live_stream' && !v.errorCode) { set('live'); if (m.info.playerState === 0) later(30e3) }   // 0 = the stream has finished
      else if (m?.info?.playerState === 0) later(30e3)
    })
    load()
  }
  const find = () => { const f = document.querySelector(PLAYER); if (f) { wait.disconnect(); watch(f) } return f }
  const wait = new MutationObserver(find)          // some pages add their player a moment later
  if (!find()) wait.observe(document.documentElement, { childList: true, subtree: true })
})()
