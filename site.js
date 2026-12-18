(async () => {
  const cfg = window.TPN, $ = id => document.getElementById(id)
  const el = (tag, text, cls) => { const e = document.createElement(tag); if (text) e.textContent = text; if (cls) e.className = cls; return e }
  const clock = ms => new Date(ms).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }).replace(':00', '')
  const picture = (id, alt) => { const i = el('img'); i.src = 'img/' + id + '.webp'; i.alt = alt; i.width = 1100; i.height = 620; i.loading = 'lazy'; return i }

  // what airs when: the same file the streaming PC follows. The lineup in config.js is only the spare
  try { cfg.lineup = dayPlan(await (await fetch('schedule.json', { cache: 'no-cache' })).json(), cfg) } catch (e) { console.warn(e) }

  // the guide. `off` is true when YouTube says we aren't live (live.js finds out)
  let off = false, tick
  const drawGuide = () => {
    const now = Date.now()
    $('rail').firstElementChild.replaceChildren(...programs(now, 24, cfg).map((p, i) => {
      const s = cfg.shows[p.show], mins = Math.round((p.end - p.start) / 6e4), long = mins >= 45
      const li = el('li', '', (long ? 'long' : '') + (cfg.live && !off && !i ? ' on' : '')), box = el('div'), t = el('time', clock(p.start))
      li.style.setProperty('--m', mins); li.style.setProperty('--c', s.color)
      t.dateTime = new Date(p.start).toISOString()
      if (long) li.append(picture(p.show, ''))
      if (cfg.live && !off && !i && long) li.append(el('span', 'On now', 'now'))
      box.append(t, el('b', long ? s.title : s.short || s.title)); li.append(box)
      return li
    }))
    clearTimeout(tick); tick = setTimeout(drawGuide, Math.max(1000, programAt(now, cfg).end - now + 500))
    if (cfg.live) {
      const on = programAt(now, cfg), next = programAt(on.end, cfg)
      $('status').textContent = off ? 'We’re off the air right now. This is our usual day.' : `On now: ${cfg.shows[on.show].title}. Next at ${clock(next.start)}: ${cfg.shows[next.show].title}.`
    }
  }
  const zone = new Intl.DateTimeFormat([], { timeZoneName: 'short' }).formatToParts().find(p => p.type === 'timeZoneName').value
  $('zone').textContent = cfg.live ? `Times are yours (${zone}).` : `Here's how each day will run once we're on the air. Times are yours (${zone}).`
  if (cfg.live) $('gh').textContent = "What's on"
  drawGuide()
  addEventListener('onair', e => { off = !e.detail; drawGuide() })
  const slide = d => $('rail').scrollBy({ left: d * $('rail').clientWidth * .7, behavior: matchMedia('(prefers-reduced-motion:reduce)').matches ? 'auto' : 'smooth' })
  $('back').onclick = () => slide(-1); $('fwd').onclick = () => slide(1)

  // the shows, with their air times over the next day
  const day = programs(Date.now(), 24, cfg), often = {}
  for (const p of day) (often[p.show] ??= []).push(p.start)
  $('cards').append(...Object.entries(cfg.shows).filter(([id, s]) => often[id] && !s.quiet).map(([id, s]) => {
    const a = el('article'), d = el('div'), go = el('a', s.action), at = [...new Map(often[id].map(t => [clock(t), new Date(t).getHours() * 60 + new Date(t).getMinutes()]))].sort((x, y) => x[1] - y[1]).map(x => x[0])
    a.style.setProperty('--c', s.color); go.href = s.link
    d.append(el('h3', s.title), el('p', s.about), el('p', at.length > 6 ? 'Between every show' : 'Daily at ' + new Intl.ListFormat('en').format(at), 'when'), go)
    a.append(picture(id, `${s.title}, the puppets on their set`), d)
    return a
  }))

  // the cast
  document.querySelector('#cast ul').append(...cfg.cast.filter(c => often[c[2]]).map(([id, name, show]) => {
    const li = el('li'), s = cfg.shows[show], a = el('a'), i = picture('cast/' + id, '')
    a.href = s.link; i.width = 440; i.height = 550; a.style.setProperty('--c', s.color)
    a.append(i, el('b', name), el('span', s.short || s.title)); li.append(a); return li
  }))

  // YouTube
  for (const a of document.querySelectorAll('[data-yt]')) a.href = cfg.youtube + '?sub_confirmation=1'
  for (const a of document.querySelectorAll('[data-ch]')) a.href = cfg.youtube
  if (cfg.live) {
    const f = el('iframe'); f.src = `https://www.youtube.com/embed/live_stream?channel=${cfg.channelId}&autoplay=1&mute=1`
    f.title = 'The Puppet Network, live'; f.allow = 'autoplay; encrypted-media; picture-in-picture'; f.allowFullscreen = true; f.referrerPolicy = 'strict-origin-when-cross-origin'
    $('screen').replaceChildren(f)
  }

  // the jingle
  const a = $('a'), b = $('jingle'), set = on => { b.setAttribute('aria-pressed', on); b.textContent = on ? 'Stop' : 'Hear the jingle' }
  b.onclick = () => { if (a.paused) { a.currentTime = 0; a.play().then(() => set(true), () => set(false)) } else { a.pause(); set(false) } }
  a.onended = () => set(false)
})()
