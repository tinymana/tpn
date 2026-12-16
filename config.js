// The few things you'll want to change on thepuppetnetwork.com.
window.TPN = {
  // false: the site says the stream is coming soon. Change to true once TPN is live on YouTube.
  live: false,

  youtube: 'https://www.youtube.com/@watchtpn',
  channelId: 'UCI9K4DGdmTJX9vSfUr18tlA',

  // The streaming PC's time zone. The lineup starts at midnight there and repeats all day.
  zone: 'America/Los_Angeles',

  // Same order and minutes as the Lineup box in the OBS switcher. Change both together.
  lineup: [
    ['redacted', 110], ['weather', 10],
    ['church', 110], ['weather', 10],
    ['omar', 101], ['ppn', 9], ['weather', 10]
  ],

  // [picture in img/cast, name, show]
  cast: [
    ['clyde', 'Reverend Clyde', 'church'], ['walter', 'Walter Graves', 'redacted'], ['vivian', 'Vivian Cross', 'redacted'],
    ['omar', 'Omar', 'omar'], ['gus', 'Gus Grey', 'weather'], ['june', 'June Sunny', 'weather'],
    ['otis', 'Otis', 'ppn'], ['bea', 'Bea', 'ppn'], ['winnie', 'Winnie', 'ppn']
  ],

  shows: {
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
    ppn: {
      title: 'Puppet Philosophy Network', short: 'PPN', color: '#123f27', link: 'https://tinymana.github.io/puppetphilosophy/', action: 'Start an argument',
      about: 'Otis, Bea and Winnie take on life’s big questions, such as whether you should lend a friend twenty dollars.'
    },
    weather: {
      title: 'Your Weather Live', short: 'Weather', color: '#0f527c', link: 'https://www.yourweather.live', action: 'Get your forecast',
      about: 'Gus Grey and June Sunny with real forecasts from around the world, and opinions nobody asked for.'
    }
  }
}
