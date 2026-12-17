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
if (typeof module !== 'undefined') module.exports = { programAt, programs }
