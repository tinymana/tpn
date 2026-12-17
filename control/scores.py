"""The sports scores key (TheSportsDB). It's kept in keys.json on this PC, never shown again, never logged and never
sent anywhere but TheSportsDB. Part of the TPN Control Center (control.py), which loads this file."""
import json, os, re, time, urllib.error, urllib.request

core = None                 # control.py puts itself here
V1, V2 = "https://www.thesportsdb.com/api/v1/json/", "https://www.thesportsdb.com/api/v2/json/"
look = {"state": "", "text": "", "lines": [], "at": 0}
DONE = {"FT", "AET", "PEN", "AOT", "AP", "AW", "WO", "MATCH FINISHED", "FINISHED", "FINAL"}


class Refused(Exception):
    pass


def keys(): return core.read_json(os.path.join(core.HERE, "keys.json"), {})
def picture(): return {"has": bool(keys().get("sportsdb")), **look}


def save(key):
    k, p = keys(), os.path.join(core.HERE, "keys.json")
    if key: k["sportsdb"] = key
    else: k.pop("sportsdb", None)
    with open(p + ".new", "w", encoding="utf-8") as f:
        json.dump(k, f)
    os.replace(p + ".new", p)


def get(url, headers=None):
    """The list of events in an answer. Errors are reworded, because the address has the key in it."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "tpn-control", **(headers or {})}), timeout=40) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        raise Refused(e.code) from None
    except OSError:
        raise Refused(0) from None
    try: d = json.loads(raw or b"{}")
    except ValueError: raise Refused(1) from None
    if not isinstance(d, dict): return []
    return next((v for v in d.values() if isinstance(v, list)), [])


def live(key):
    why = None
    for name in ("X-API-KEY", "X_API_KEY"):        # their own instructions spell it both ways
        try: return get(V2 + "livescore/all", {name: key})
        except Refused as e: why = e
    raise why


def line(e):
    return f"{e.get('strLeague') or e.get('strSport')}: {e.get('strHomeTeam')} {e.get('intHomeScore')}, {e.get('strAwayTeam')} {e.get('intAwayScore')}"


def check():
    key = keys().get("sportsdb")
    if not key or look["state"] == "checking": return
    look.update(state="checking", text="Checking the key with TheSportsDB", lines=[])
    try:
        day = lambda n: time.strftime("%Y-%m-%d", time.localtime(time.time() + n * 86400))
        past, today = get(f"{V1}{key}/eventsday.php?d={day(-1)}"), get(f"{V1}{key}/eventsday.php?d={day(0)}")
        scored = [e for e in past if e.get("strHomeTeam") and e.get("strAwayTeam") and e.get("intHomeScore") not in (None, "") and e.get("intAwayScore") not in (None, "")]
        try: now = len([e for e in live(key) if str(e.get("strStatus") or "").upper() not in DONE | {"NS", "NOT STARTED"}])
        except Refused as e: now = None; core.log("scores: live scores answered", e)
        sample, seen = [], set()
        for e in scored:                            # one from each league, so it's easy to see how much of the world it covers
            if e.get("strLeague") not in seen: seen.add(e.get("strLeague")); sample.append(line(e))
        some = lambda n, one, many: f"{n} {one if n == 1 else many}"
        text = f"{some(len(scored), 'result', 'results')} yesterday from {some(len(seen), 'league', 'leagues')}, {some(len(today), 'game', 'games')} on today"
        if len(past) <= 3 and now is None: look.update(state="free", text="That works like the free key: 3 games a day and no live scores. Copy the paid key from your TheSportsDB profile and paste it here.")
        elif now is None: look.update(state="nolive", text=text + ". Live scores didn't answer, though. If you only just paid, check again in a few minutes.")
        else: look.update(state="ok", text=f"The key works: {text}, and {some(now, 'game', 'games')} being played right now.")
        look["lines"] = sample[:6]
        core.log("scores:", look["state"], len(past), len(today), now)
    except Refused as e:
        c = e.args[0]; core.log("scores: answered", c)
        look.update(state="bad", text="Couldn't reach TheSportsDB. Check the internet and try again." if c == 0 else "TheSportsDB is busy. Wait a minute and check again." if c == 429 or c >= 500 else
                    "TheSportsDB didn't accept that key. Copy it again from your profile on thesportsdb.com, with no spaces.")
    except Exception as e:
        core.log("scores:", type(e).__name__); look.update(state="bad", text="That didn't work. Press Copy problem report and send it to Claude.")
    look["at"] = time.time()


def act(body):
    what = body.get("do")
    if what == "scores_key":
        key = str(body.get("key") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", key): return "That doesn't look like a key. Copy it again from your TheSportsDB profile."
        if look["state"] == "checking": return "Still checking the last one."
        save(key); core.background(check)
    elif what == "scores_check": core.background(check)
    elif what == "scores_forget": save(""); look.update(state="", text="", lines=[])
    else: return "I don't know that button."
    return ""
