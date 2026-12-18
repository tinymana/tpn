"""The day's schedule. schedule.json in the tinymana/tpn project is the one place it's kept: the website reads it, and this
PC picks up changes within about ten minutes and hands them to the OBS script, so nothing is pasted by hand.
A show marked "ready" takes over its own hours. Until then, its stand-in plays. Part of the TPN Control Center (control.py)."""
import hashlib, json, os, re, time

core = None                 # control.py puts itself here
HOME = "https://raw.githubusercontent.com/tinymana/tpn/main/"
now = {"plan": None, "text": "", "switched_on": 0.0}


def at(t):
    h, m = map(int, re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", t).groups())
    return h * 60 + m


def check(d):
    """Raises unless the whole day makes sense, so a typing mistake online can never reach the stream."""
    shows, day = d["shows"], d["day"]
    for scene, s in shows.items():
        if not re.fullmatch(r"[A-Za-z0-9 ]{1,30}", scene) or not isinstance(s["title"], str) or re.search(r"[|\r\n]", s["title"]): raise ValueError(f"show {scene!r}")
        if "repo" in s and not (re.fullmatch(r"TPN-[\w-]+", s["repo"]) and re.fullmatch(r"(?:\w+/)+\w+\.py", s["main"]) and 8012 <= s["port"] <= 8099 and s["port"] != 8020 and re.fullmatch(r"[\w/.-]*(\?[\w=&-]*)?", s.get("page", "")) and " " not in scene): raise ValueError(f"where {scene!r} lives")
    times = [at(x[0]) for x in day]
    if not times or times[0] or times != sorted(set(times)): raise ValueError("the times")
    for x, end in zip(day, times[1:] + [1440]):
        if x[1] not in shows: raise ValueError(f"{x[1]!r} isn't a show")
        for name, _ in stand_in(x, 1):
            if not shows[name]["ready"]: raise ValueError(f"the stand-in at {x[0]} isn't ready either")
        if not shows[x[1]]["ready"] and not stand_in(x, 1): raise ValueError(f"nothing can play at {x[0]}")
    for date, swap in d.get("once", {}).items():
        time.strptime(date, "%Y-%m-%d")
        if any(x not in shows or not shows[x]["ready"] for x in swap.values()): raise ValueError(f"the change for {date}")
    return d


def for_day(d, t):
    """A change for one date only: "once": {"2026-12-19": {"AIM TV": "Guide"}}. It's handed over 15 minutes before midnight, so it's there when the day starts."""
    swap = d.get("once", {}).get(time.strftime("%Y-%m-%d", time.localtime(t + 900)))
    return {**d, "day": [[x[0], swap.get(x[1], x[1]), *x[2:]] for x in d["day"]]} if swap else d


def stand_in(x, mins):
    return [(y, mins) if isinstance(y, str) else (y[0], y[1]) for y in (x[2] if len(x) > 2 else [])]


def build(d, can=lambda scene: True):
    """The day as [(scene, title, minutes)]. can() says whether this PC has the show."""
    out, times = [], [at(x[0]) for x in d["day"]] + [1440]
    for i, x in enumerate(d["day"]):
        left = times[i + 1] - times[i]
        ok = d["shows"][x[1]]["ready"] and can(x[1])
        for scene, mins in ([(x[1], left)] if ok or not stand_in(x, left) else stand_in(x, left) + [(stand_in(x, left)[-1][0], left)]):
            mins = min(mins, left)
            if mins <= 0: break
            if out and out[-1][0] == scene: out[-1][2] += mins
            else: out.append([scene, d["shows"][scene]["title"], mins])
            left -= mins
    return [tuple(x) for x in out]


def can(scene):
    s = core.BY.get(scene.lower())
    if s is None or s.id not in core.OWN: return True
    if not s.find(): return False
    n = core.recorded.get(s.id)                                    # not known yet: give it the benefit of the doubt
    return n is None or n >= core.ENOUGH or core.slots()[0][0] == s.id


def next_times(t):
    """When each show is next due, in the full schedule, whether or not its stand-in has the place for now: {show id: time}."""
    if not now["plan"]: return {}
    d = time.localtime(t); start = time.mktime((d.tm_year, d.tm_mon, d.tm_mday, 0, 0, 0, 0, 0, -1)); out = {}
    for day in (0, 86400):
        at = start + day
        for scene, _, mins in build(now["plan"]):
            if at + mins * 60 > t: out.setdefault(scene.lower(), at)
            at += mins * 60
    return out


def page(scene):
    s = now["plan"]["shows"][scene]
    if scene == "Guide": return PAGES[scene]          # the schedule on the air, for the break in the middle of the day (guide.html)
    if scene == "REDACTED":            # straight from this PC while the newsroom runs, so new scenes air at once. Otherwise the public website
        n = core.NEWS; return "http://127.0.0.1:8010/broadcast/?obs" if n.pid and time.time() - n.answered < 60 else "https://www.watchredacted.com/broadcast/?obs"
    return f"http://127.0.0.1:{s['port']}/{s.get('page', 'studio/?obs')}" if "repo" in s else ""


def lineup():
    """What OBS is following, for control.py: None when OBS uses its own Lineup box."""
    path, _ = core.switcher_path()
    if not now["plan"] or not now["text"] or not path or not wanted(): return None
    if core.machine["obs"] == "tpn" and not following(path): return None
    return [(a, b, c, False) for a, b, c in build(now["plan"], can)]


PAGES = {"AIM TV": "http://127.0.0.1:8020/aimtv/show/", "News": "http://127.0.0.1:8007/studio/?obs", "Foiled": "http://127.0.0.1:8011/studio/?obs", "Guide": "http://127.0.0.1:8020/guide.html"}        # tpn_switcher.lua has the same ones
seen = {"at": 0.0, "list": []}


def addresses():
    """Every show's address for OBS, and whether OBS has a scene for it yet. OBS writes its scenes down when they change, so this only ever reads that file."""
    if time.time() - seen["at"] < 15 or not now["plan"]: return seen["list"]
    d = core.read_json(core.obs_file(), {}); urls, scenes, out = {}, {}, []
    try:
        for x in d.get("sources", []):
            if x.get("id") == "browser_source": urls[x["name"]] = str(x["settings"].get("url", ""))
            elif x.get("id") == "scene": scenes[x["name"]] = [i.get("name") for i in x["settings"].get("items", [])]
    except (KeyError, TypeError, AttributeError): pass
    said = script_says(); gone = said["missing"].split(", ") if "missing" in said else None        # the script knows better than the file, which OBS only writes now and then
    for scene, s in now["plan"]["shows"].items():
        if not s["ready"]: continue
        mine = next((urls[n] for n in scenes.get(scene, []) if urls.get(n)), ""); url = (page(scene) if "repo" in s or scene == "REDACTED" else PAGES.get(scene)) or mine
        out.append({"scene": scene, "title": s["title"], "url": url, "has": scene not in gone if gone is not None else scene in scenes if scenes else None})
    seen.update(at=time.time(), list=out); return out


def script_says():
    """What the script last saw in OBS (switcher.txt, every 15 seconds while OBS is open). Empty when it's old or not there."""
    path, _ = core.switcher_path()
    if not path: return {}
    f = os.path.join(os.path.dirname(path), "switcher.txt")
    try:
        if time.time() - os.path.getmtime(f) > 60: return {}
        with open(f, encoding="utf-8") as x: return dict(l.rstrip("\n").split("=", 1) for l in x if "=" in l)
    except (OSError, ValueError): return {}


def obs_say():
    """What, if anything, OBS needs from a person, in plain words: {"title", "steps", "bad"}. None when there's nothing to say."""
    if core.machine["obs"] != "tpn": return None
    path, _ = core.switcher_path(); here = os.path.join(core.HERE, "tpn_switcher.lua")
    if not path: return {"bad": True, "title": "OBS TPN doesn't have the switcher script", "steps": ["In OBS TPN, open Tools > Scripts.", f"Click + and choose {here}", "Wait a minute. The scenes make themselves."]}
    said = script_says()
    if core.machine["switcher"] == "failed": return {"bad": True, "title": "The new switcher script couldn't be saved", "steps": [f"Copy {here} over {path}", "In OBS TPN, open Tools > Scripts, click tpn_switcher.lua, then click the round arrow under the list."]}
    updates_itself = tuple(map(int, said.get("version", "0").split("."))) >= (1, 12)
    if core.machine["switcher"] == "reload" and not (said and script_is_current(path)) and not updates_itself: return {"bad": True, "title": "OBS is still running the old switcher script", "steps": ["In OBS TPN, open Tools > Scripts.", "Click tpn_switcher.lua in the list.", "Click the round arrow under the list. The new shows and their scenes come in by themselves."]}
    if said.get("trouble") == "true": return {"bad": True, "title": "The Please Stand By screen is on the air", "steps": ["To bring the shows back, untick Technical difficulties in OBS TPN, under Tools > Scripts. If you clicked the Stand By scene instead, click any other scene."]}
    if said.get("test") == "true": return {"bad": True, "title": "Test run is on", "steps": ["In OBS TPN, open Tools > Scripts and untick Test run. Until then every show lasts 1 minute."]}
    if not wanted(): return {"bad": True, "title": "OBS isn't following the TPN schedule", "steps": ["In OBS TPN, open Tools > Scripts, click tpn_switcher.lua and tick Follow the TPN schedule."]}
    if said.get("hold") == "true": return {"bad": False, "title": "Hold is on, so the show won't change", "steps": ["To let the schedule run again, open Tools > Scripts in OBS TPN and untick Hold."]}
    if said.get("missing"): return {"bad": False, "title": "OBS is making scenes", "steps": [f"Still to come: {said['missing']}. They're made one at a time, a few seconds apart."]}
    return None


def wanted():
    """Follow the TPN schedule, in the script's settings. It's on unless someone turned it off."""
    said = script_says().get("follow")
    if said: return said == "true"
    d = core.read_json(core.obs_file(), {})
    try: return next((t.get("settings", {}).get("follow", True) for t in d["modules"]["scripts-tool"] if "tpn_switcher" in t.get("path", "")), True) is not False
    except (KeyError, TypeError, AttributeError): return True


def following(path):
    """The script signs schedule-on.txt every half minute while it follows the schedule."""
    try: return time.time() - os.path.getmtime(os.path.join(os.path.dirname(path), "schedule-on.txt")) < 120
    except OSError: return False


def script_is_current(path):
    """Whether the script OBS is running is the newest one. Copying the file isn't enough: OBS has to load it again."""
    mine = re.compile(r'local SCRIPT = "([\d.]+)"')
    try:
        with open(os.path.join(core.HERE, "tpn_switcher.lua"), encoding="utf-8") as f: new = mine.search(f.read())[1]
        with open(os.path.join(os.path.dirname(path), "schedule-on.txt")) as f: return f.read().strip() == new
    except (OSError, TypeError): return False


def new_shows(d):
    """A show with its own project can arrive from schedule.json alone, with no new Control Center."""
    for scene, s in d["shows"].items():
        id = scene.lower()
        if not s["ready"] or "repo" not in s or id in core.BY: continue
        x = core.own_show(id, s["title"], s["port"], s["repo"], s["main"])
        core.EARLY[id] = 12 * 60
        core.log("new show:", id); core.note(f"{s['title']} is joining the lineup.")
        core.background(core.check_up, x); core.background(core.get_folder, x)


def hand_over():
    """Writes the day beside the OBS script."""
    path, _ = core.switcher_path()
    if not path or not now["plan"]: return
    text = "".join(f"{a} | {b} | {c}" + (f" | page={page(a)}" if page(a) else "") + "\n" for a, b, c in build(now["plan"], can))
    to = os.path.join(os.path.dirname(path), "schedule.txt")
    try:
        with open(to, encoding="utf-8") as f: old = f.read()
    except OSError: old = ""
    if text != old:
        with open(to + ".new", "w", encoding="utf-8", newline="\n") as f: f.write(text)
        os.replace(to + ".new", to); core.log("schedule: new day written")
    now["text"] = text


def keep():
    """Runs all the time: gets a changed schedule, and swaps a new show in once this PC has it."""
    mine, tried = os.path.join(core.HERE, "schedule.json"), 0.0
    while True:
        if time.time() - tried > 600:
            tried = time.time()
            for name, good in (("schedule.json", check), ("themes.json", lambda d: [(t["scene"], t["name"], t["lyrics"], t["style"], float(t["seconds"])) for t in d if re.fullmatch(r"[\w-]+", t["id"]) or 1 / 0])):
                try:
                    raw = core.fetch(HOME + ("" if name == "schedule.json" else "control/") + name); good(json.loads(raw))
                    to = os.path.join(core.HERE, name)
                    if core.sha(to) != hashlib.sha1(raw).hexdigest():
                        with open(to + ".new", "wb") as f: f.write(raw)
                        os.replace(to + ".new", to); core.log("new", name)
                except Exception as e: core.log(name + ":", repr(e)[:200])
        try:
            d = check(core.read_json(mine, {}))
            now["plan"] = for_day(d, time.time()); new_shows(d); hand_over()
        except Exception as e: core.log("schedule:", repr(e)[:200])
        time.sleep(15)


def look():
    """Called by look_at_pc: whether OBS still needs its script loaded again."""
    path, _ = core.switcher_path()
    if core.machine["obs"] != "tpn": now["switched_on"] = 0.0; return
    now["switched_on"] = now["switched_on"] or time.time()
    if path and core.machine["switcher"] != "failed" and wanted() and time.time() - now["switched_on"] > 90:
        core.machine["switcher"] = "" if following(path) and script_is_current(path) else "reload"
