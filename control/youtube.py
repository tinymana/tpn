"""The title and description to paste into YouTube when TPN goes live. The lineup in it comes from schedule.json, so it's right every time. Part of the TPN Control Center."""
import time
core = None                 # control.py puts itself here
TITLES = ["LIVE 24/7: Puppet News, Weather, Sports & Comedy | The Puppet Network", "The Puppet Network LIVE | A whole TV channel run by puppets, 24/7", "24/7 Puppet TV: real news, real weather, very felt hosts | TPN Live",
          "LIVE: Puppets read the news, the weather and your fortune | The Puppet Network", "All puppets. All day. All live. | The Puppet Network 24/7"]
ABOUT = {"Morning": "Lady Desire cooks breakfast and sorts out your love life", "News": "Hugh Blue with the world's real headlines, and Dash on the roads", "Weather": "Gus and June with real forecasts from around the world", "Goldberg": "Billion Barry and the day's real market numbers", "Sports": "Mick Calder with scores from every continent",
         "Church": "Reverend Clyde Clawford saves souls, loudly", "History": "Dr. Zara digs up the past", "Omar": "Omar knows everything. Ask him in the chat", "PPN": "Otis, Bea and Winnie argue about life", "Psychic": "Miss Linda reads the tarot", "REDACTED": "Walter and Vivian read real public records", "Foiled": "Lenny Leek and Hank Doubt, from a secret bunker", "AIM TV": "Music all night from bands that don't exist", "Chat": "The trivia game the chat plays. Win the month and you become a puppet", "Court": "A puppet judge hears your petty disputes and the chat votes. Comedy, not legal advice"}
TAGS = "puppets, puppet show, live tv, 24/7 live stream, comedy, news, weather, sports, history, tarot, cooking show, conspiracy comedy, The Puppet Network, TPN"


def clock(m): return f"{(m // 60 + 11) % 12 + 1}{':%02d' % (m % 60) if m % 60 else ''} {'AM' if m < 720 else 'PM'}"


def paste(day):
    """day: [(scene, title, minutes)], the way schedule.build() gives it."""
    when, at = {}, 0
    for scene, title, mins in day: when.setdefault(scene, [title, []])[1].append(at); at += mins
    L = ["The Puppet Network is a whole TV channel with nobody human on it. News, weather, sports, history, cooking, music and some very bad advice, all day and all night.", "", "WHAT'S ON (Pacific Time, every day)"]
    for scene, (title, T) in sorted(when.items(), key=lambda x: x[1][1][0]):
        if scene == "Weather": continue
        L.append(f"{' and '.join(clock(t) for t in T)}: {title}" + (f"{'' if title[-1] in '.!?' else '.'} {ABOUT[scene]}" if scene in ABOUT else ""))
    if "Weather" in when: L.append(f"Ten minutes before every hour, all day: {when['Weather'][0]}. {ABOUT['Weather']}")
    L += ["", "JOIN IN", "Say hello in the chat. When Omar's on, ask him anything."] + (["When Chat Happens! is on, type A, B, C or D to play. The month's winner gets their own puppet."] if "Chat" in when else []) + (["When Jury Duty's on, type !case and what happened, or !guilty and !innocent to vote. Leave names out of it."] if "Court" in when else []) + ["Full guide and all the shows: https://www.thepuppet.network", "",
          "GOOD TO KNOW", "The hosts are puppets, and their scripts and voices are made with AI. News, weather, scores and market numbers come from real sources. The opinions are the puppets' own, and they aren't advice. Tarot, conspiracy and church segments are comedy.", "",
          "CREDITS", "Weather data by Open-Meteo.com (CC BY 4.0) and the National Weather Service. Some news summaries and history material adapted from Wikipedia (CC BY-SA 4.0: https://creativecommons.org/licenses/by-sa/4.0/). Currency rates from the European Central Bank.", "A Tiny Mana Studios production.", "", "#puppets #livetv #comedy"]
    return "\n".join(L)


def picture():
    day = core.schedule.build(core.schedule.now["plan"], core.schedule.can) if core.schedule.now["plan"] else []
    return {"titles": TITLES, "first": time.localtime().tm_yday % len(TITLES), "text": paste(day) if day else "", "tags": TAGS}
