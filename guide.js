// Works out what's on, using the same rules as the OBS switcher: the lineup starts at
// midnight on the streaming PC, repeats until the day is full, and starts over at midnight.
function secondsIntoDay(ms, zone) {
  const p = new Intl.DateTimeFormat('en-US', { timeZone: zone, hourCycle: 'h23', hour: 'numeric', minute: 'numeric', second: 'numeric' }).formatToParts(ms)
  const n = t => +p.find(x => x.type === t).value
  return n('hour') * 3600 + n('minute') * 60 + n('second')
}
// The program that is on at a moment: { show, start, end } in milliseconds
function programAt(ms, cfg) {
  ms = Math.floor(ms / 1000) * 1000
  const day = secondsIntoDay(ms, cfg.zone)
  const all = cfg.lineup, again = all.filter(x => !x[2]).length ? all.filter(x => !x[2]) : all      // "once" lines play on the first pass of the day only
  for (let i = 0, t = 0; ; i++) {
    const [show, mins] = i < all.length ? all[i] : again[(i - all.length) % again.length], next = t + mins * 60
    if (day < next) return { show, start: ms - (day - t) * 1000, end: ms + (Math.min(next, 86400) - day) * 1000 }
    t = next
  }
}
function programs(from, hours, cfg) {
  const list = [], stop = from + hours * 36e5
  for (let t = from; t < stop; t = list.at(-1).end) list.push(programAt(t, cfg))
  return list
}
// The day from schedule.json as a lineup. A show that isn't ready, or that config.js doesn't describe yet, leaves its time to its stand-in.
const showId = scene => scene.toLowerCase().replace(/[^a-z0-9]/g, '')
function dayPlan(d, cfg) {
  const at = t => +t.slice(0, 2) * 60 + +t.slice(3), out = [], can = s => d.shows[s].ready && cfg.shows[showId(s)]
  d.day.forEach(([t, scene, stand], i) => {
    let left = (d.day[i + 1] ? at(d.day[i + 1][0]) : 1440) - at(t)
    const list = can(scene) || !stand ? [[scene, left]] : stand.map(x => typeof x == 'string' ? [x, left] : x)
    for (const [s, m] of [...list, [list.at(-1)[0], left]]) {
      const n = Math.min(m, left), id = showId(s)
      if (n <= 0) break
      if (out.length && out.at(-1)[0] === id) out.at(-1)[1] += n; else out.push([id, n])
      left -= n
    }
  })
  if (!out.length || out.some(([id, n]) => !cfg.shows[id] || !(n > 0)) || out.reduce((a, x) => a + x[1], 0) !== 1440) throw Error('schedule.json')
  return out
}
if (typeof module !== 'undefined') module.exports = { programAt, programs, dayPlan }
