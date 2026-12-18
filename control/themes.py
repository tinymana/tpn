"""Theme songs for the shows: three versions of each, made by ACE-Step on this PC. The one you pick plays on the
Up Next screen before that show. Part of the TPN Control Center (control.py), which loads this file."""
import glob, json, os, re, shutil, time

core = None                 # control.py puts itself here
slug = lambda scene: re.sub(r"[^a-z0-9]", "", scene.lower())


def folder(): return os.path.join(core.MUSIC, "themes")
def catalog(): return core.read_json(os.path.join(core.HERE, "themes.json"), [])
def picks(): return core.read_json(os.path.join(folder(), "picks.json"), {})
def made(t): return os.path.exists(os.path.join(folder(), t["id"] + ".mp3"))


def save_picks(p):
    os.makedirs(folder(), exist_ok=True); to = os.path.join(folder(), "picks.json")
    with open(to + ".new", "w", encoding="utf-8") as f:
        json.dump(p, f)
    os.replace(to + ".new", to)


def picture():
    chosen, shows = picks(), {}
    for t in catalog():
        s = shows.setdefault(t["scene"], {"scene": t["scene"], "name": t["name"], "pick": chosen.get(t["scene"]), "takes": []})
        if made(t):
            p = os.path.join(folder(), t["id"] + ".mp3")
            s["takes"].append({"id": t["id"], "at": int(os.path.getmtime(p))})
    return {"shows": list(shows.values()), "left": sum(not made(t) for t in catalog())}


def act(body):
    what, scene = body.get("do"), body.get("scene")
    if what in ("themes", "theme_again") and core.on_air(): return core.LIVE
    if what == "themes":
        core.background(core.make_music, True)
    elif what == "theme_pick":
        t = next((t for t in catalog() if t["id"] == body.get("id") and made(t)), None)
        if not t: return "That version isn't here any more."
        p = picks()
        if p.get(t["scene"]) == t["id"]: p.pop(t["scene"])      # press it again to go back to the network jingle
        else: p[t["scene"]] = t["id"]
        save_picks(p); return place()
    elif what == "theme_again":
        if core.music["state"] in ("working", "stopping"): return "The music maker is busy. Try again when it's done."
        keep = picks().get(scene)
        for t in catalog():
            if t["scene"] == scene and t["id"] != keep:
                for end in (".mp3", ".json"):
                    try: os.remove(os.path.join(folder(), t["id"] + end))
                    except OSError: pass
        core.background(core.make_music, True)
    else: return "I don't know that button."
    return ""


def place():
    """Puts the picked themes beside the switcher script, with a list it can read: scene | file | seconds."""
    path, _ = core.switcher_path()
    if not path: return ""
    to = os.path.join(os.path.dirname(path), "themes"); lines = []
    try:
        os.makedirs(to, exist_ok=True)
        for t in catalog():
            if picks().get(t["scene"]) == t["id"] and made(t):
                src, name = os.path.join(folder(), t["id"] + ".mp3"), slug(t["scene"]) + f"-{int(os.path.getmtime(os.path.join(folder(), t['id'] + '.mp3')))}.mp3"
                if not os.path.exists(os.path.join(to, name)):
                    shutil.copyfile(src, os.path.join(to, name + ".new")); os.replace(os.path.join(to, name + ".new"), os.path.join(to, name))
                secs = core.read_json(os.path.join(folder(), t["id"] + ".json"), {}).get("seconds") or t["seconds"]
                lines.append(f"{t['scene']}|{name}|{secs}")
        with open(os.path.join(to, "list.txt.new"), "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(lines) + "\n")
        os.replace(os.path.join(to, "list.txt.new"), os.path.join(to, "list.txt"))
        # the Up Next screen that knows how to play them
        with open(os.path.join(core.HERE, "up-next.html"), "rb") as f: new = f.read()
        page = os.path.join(os.path.dirname(path), "up-next.html")
        old = open(page, "rb").read() if os.path.exists(page) else b""
        if old != new:
            if old: shutil.copyfile(page, page + ".bak")
            with open(page + ".new", "wb") as f: f.write(new)
            os.replace(page + ".new", page)
        keep = {x.split("|")[1] for x in lines}
        for f in glob.glob(os.path.join(to, "*.mp3")):
            if os.path.basename(f) not in keep and time.time() - os.path.getmtime(f) > 60:
                try: os.remove(f)
                except OSError: pass
    except OSError as e:
        core.log("themes:", e); return f"Couldn't put the theme in your TPN folder: {e}"
    return ""
