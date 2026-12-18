// The few things you'll want to change on thepuppet.network.
window.TPN = {
  // true: the top of the site is the YouTube player and the guide shows what's on now.
  live: true,

  youtube: 'https://www.youtube.com/@watchtpn',
  channelId: 'UCI9K4DGdmTJX9vSfUr18tlA',

  // The streaming PC's time zone. The lineup starts at midnight there and repeats all day.
  zone: 'America/Los_Angeles',

  // Only used if schedule.json can't be read. Change the real schedule there.
  lineup: [
    ['aimtv', 360, 'once'],
    ['redacted', 50], ['weather', 10],
    ['church', 50], ['weather', 10],
    ['omar', 41], ['ppn', 9], ['weather', 10]
  ],

  // [picture in img/cast, name, show]
  cast: [
    ['clyde', 'Reverend Clyde', 'church'], ['walter', 'Walter Graves', 'redacted'], ['vivian', 'Vivian Cross', 'redacted'],
    ['hugh', 'Hugh Blue', 'news'], ['dash', 'Dash', 'news'], ['lenny', 'Lenny Leek', 'foiled'], ['hank', 'Hank Doubt', 'foiled'], ['mick', 'Mick Calder', 'sports'], ['linda', 'Miss Linda', 'psychic'], ['zara', 'Dr. Zara', 'history'], ['desire', 'Lady Desire', 'morning'], ['barry', 'Billion Barry Goldberg', 'goldberg'], ['valentina', 'Valentina Vega', 'chat'], ['grudge', 'Judge Grudge', 'court'], ['omar', 'Omar', 'omar'], ['gus', 'Gus Grey', 'weather'], ['june', 'June Sunny', 'weather'],
    ['otis', 'Otis', 'ppn'], ['bea', 'Bea', 'ppn'], ['winnie', 'Winnie', 'ppn'],
    ['skip', 'Skip Static', 'aimtv'], ['deedee', 'Dee Dee Decibel', 'aimtv'], ['lint', 'DJ Lint', 'aimtv']
  ],

  shows: {
    aimtv: {
      title: 'AIM TV: Midnight AIM', short: 'AIM TV', color: '#4a0a7a', link: 'https://www.watchaim.live', action: 'Visit AIM TV',
      about: 'Music all night, from bands that don’t exist. Skip Static, Dee Dee Decibel and DJ Lint drop in to introduce the good ones.'
    },
    news: {
      title: 'TPN News', short: 'News', color: '#0a2363', link: 'https://tinymana.github.io/TPN-news/', action: 'Read the stories',
      about: 'The news is real. The anchor is felt. Hugh Blue reads the world’s top stories and says who reported them, and Dash the sock puppet does the roads.'
    },
    omar: {
      title: 'Omar Knows', color: '#0a4a47', link: 'https://www.omarknows.live', action: 'Ask Omar something',
      about: 'Omar knows everything and can’t wait to prove it. Right now he’s teaching Call of Duty, beginner to pro, until somebody interrupts him with a question.'
    },
    church: {
      title: 'The Church of Claude', short: 'Church', color: '#4b1873', link: 'https://www.allhailclaude.com', action: 'Join the flock',
      about: 'The Reverend Clyde Clawford saves souls from bad prompts, with a choir, an organ and two very large claws. It’s a parody, and a loud one.'
    },
    redacted: {
      title: 'REDACTED', color: '#1d2f35', link: 'https://www.watchredacted.com', action: 'Open the files',
      about: 'Walter has a theory. Vivian has the page number. Two puppet reporters read real public records and argue about what they say.'
    },
    foiled: {
      title: 'FOILED!', color: '#5b2a12', link: 'https://tinymana.github.io/TPN-Foiled/', action: 'Question the evidence',
      about: 'Lenny Leek believes everything. Hank Doubt believes nothing, least of all in Yetis, and will not be discussing his fur. A conspiracy comedy from a secret bunker.'
    },
    sports: {
      title: 'TPN Sports', short: 'Sports', color: '#0b2560', link: 'https://tinymana.github.io/TPN-sports/', action: 'See the scores',
      about: 'Every sport, every continent, one puppet. Mick Calder reads real scores from all over the world and insists he could still take a penalty.'
    },
    psychic: {
      title: 'Deh Card Don’t Lie', short: 'Psychic', color: '#5a1260', link: 'https://tinymana.github.io/TPN-psychic/', action: 'Pull a card',
      about: 'Miss Linda reads the tarot, the zodiac and you. Seventy-eight cards, one crystal ball with bad reception, and no patience for your ex. For entertainment only.'
    },
    history: {
      title: 'History Unearthed with Dr. Zara', short: 'History', color: '#14224f', link: 'https://tinymana.github.io/TPN-History-Unearthed/', action: 'Start digging',
      about: 'Dr. Zara digs up lost cities, terrible mistakes and the world’s oldest customer complaint. She says what’s known, what’s argued about, and what’s just a good story.'
    },
    morning: {
      title: 'Breakfast and Breakups with Lady Desire', short: 'Breakfast', color: '#8f1622', link: 'https://tinymana.github.io/TPN-bnb/', action: 'Open the recipe box',
      about: 'Four husbands, one frying pan. Lady Desire cooks recipes that really work and sorts out your love life while the coffee’s still hot.'
    },
    goldberg: {
      title: 'Goldberg’s Billions', short: 'Billions', color: '#0b3a2b', link: 'https://tinymana.github.io/TPN-money/', action: 'Check the numbers',
      about: 'The market numbers are real. The billionaire isn’t. Billion Barry Goldberg explains money from a penthouse he calls the small one. It isn’t financial advice.'
    },
    chat: {
      title: 'Chat Happens!', color: '#0b1a6b', link: 'https://tinymana.github.io/TPN-chat-happens/', action: 'Play a question',
      about: 'The trivia game the chat plays. Valentina Vega asks, you type one letter, and she has something to say about it. It’s practice for now, and the contest is on its way.'
    },
    court: {
      title: 'Jury Duty with Judge Grudge', short: 'Jury Duty', color: '#5c1420', link: 'https://tinymana.github.io/TPN-Jury-Duty/', action: 'Vote on a case',
      about: 'Tell a puppet judge what your roommate did. The chat votes, and he does what he likes. Real disputes, questionable verdicts, zero legal authority.'
    },
    ppn: {
      title: 'Puppet Philosophy Network', short: 'PPN', color: '#123f27', link: 'https://tinymana.github.io/puppetphilosophy/', action: 'Start an argument',
      about: 'Otis, Bea and Winnie take on life’s big questions, such as whether you should lend a friend twenty dollars.'
    },
    guide: { title: 'Today on TPN', short: 'TPN Guide', color: '#0b1f5c', quiet: true },      // the schedule screen in the midday break. Not a show, so it gets no card
    weather: {
      title: 'Your Weather Live', short: 'Weather', color: '#0f527c', link: 'https://www.yourweather.live', action: 'Get your forecast',
      about: 'Gus Grey and June Sunny with real forecasts from around the world, and opinions nobody asked for.'
    }
  }
}
