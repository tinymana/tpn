"""TPN Control Center: one button that starts the voices, opens OBS for TPN and keeps it all running.
It also makes the music (ACE-Step), installs and updates TPN News and FOILED!, shows which commercials are in rotation and looks after the REDACTED newsroom.

It runs on the streaming PC only and answers only to this PC: http://127.0.0.1:8020
The desktop icon opens it. Uses nothing outside Python's own library. Tiny Mana Studios.
"""
import base64, collections, glob, hashlib, http.client, http.server, json, os, re, shutil, sqlite3, subprocess, sys, threading, time, urllib.request, webbrowser, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser("~")
WIN = os.name == "nt"
PORT = 8020
VERSION = "1.17"
LOGS = os.path.join(HERE, "logs")
STATE = os.path.join(HERE, "state.json")
QUIET = {"creationflags": 0x08000000} if WIN else {}        # no black windows

LEAD = 5 * 60            # have a show's voices ready this long before it airs
EARLY = {"news": 12 * 60, "foiled": 12 * 60}  # these two also record their lines before they air
NEED = 3600              # MB free on the graphics card before one more set of voices is loaded
TIGHT = 700              # less than this free and something that isn't on the air is closed
GAP = 40                 # seconds between two starts, so the card's numbers are true before the next one
IDLE = 150               # only close voices nobody has used for this long
LOAD_LIMIT = 15 * 60     # the first start can download the voice model
HUNG = 180               # restart voices that stop answering for this long
# (scene, title, minutes, once): "once" plays only on the first pass of the day, so it's the overnight block
_W = ("Weather", "Your Weather Live", 10, False)
DEFAULT_LINEUP = [("AIM TV", "Midnight AIM", 360, True), ("News", "TPN News", 20, False), _W, ("News", "TPN News", 20, False), _W, ("REDACTED", "REDACTED", 50, False), _W,
                  ("Foiled", "FOILED!", 30, False), ("News", "TPN News", 20, False), _W,
                  ("Church", "The Church of Claude", 50, False), _W, ("Omar", "Omar Knows", 41, False), ("PPN", "Puppet Philosophy Network", 9, False), _W]


def log(*a):
    print(time.strftime("%m-%d %H:%M:%S"), *a, flush=True)


def first(paths, need):
    return next((p for p in paths if p and os.path.exists(os.path.join(p, need))), None)


def desktop():
    if WIN:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
                return os.path.expandvars(winreg.QueryValueEx(k, "Desktop")[0])
        except OSError:
            pass
    return os.path.join(HOME, "Desktop")


def bat_settings(path):
    """The 'set NAME=value' lines of a start file, so the shows start just the way they do from their own buttons."""
    out = {}
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                m = re.match(r'\s*@?set\s+"?([A-Za-z_]\w*)=(.*?)"?\s*$', line, re.I)
                if m:
                    out[m[1]] = os.path.expandvars(m[2])
    except OSError:
        return None
    return out


WEATHER_PY = ".venv\\Scripts\\python.exe" if WIN else ".venv/bin/python"


def find_weather():
    d = first([os.path.join(HOME, "yourweather-voice"), "D:\\yourweather-voice"], "server.py")
    if not d:
        return None
    env = bat_settings(os.path.join(desktop(), "Start Weather.bat"))
    if env is None:
        env = bat_settings(os.path.join(d, "start.bat")) or {}
        if "YW_CACHE" not in env and os.path.isdir("D:\\yourweather-cache"):
            env["YW_CACHE"] = "D:\\yourweather-cache"
    return d, os.path.join(d, WEATHER_PY), env


def shared(dirs):
    d = first(dirs, "server.py")
    if not d:
        return None
    env = bat_settings(os.path.join(d, "start.bat")) or {}
    py = os.path.join(d, WEATHER_PY)
    if not os.path.exists(py):
        w = find_weather()
        py = w[1] if w else ""
    return d, py, env


def find_church():
    return shared([os.path.join(HOME, "church-voice"), "D:\\church-voice"])


def find_omar():
    return shared(["D:\\omar-voice", os.path.join(HOME, "omar-voice")])


def own_folder(s):
    """TPN News and FOILED! live in their own folders and borrow Weather's Python and voice maker."""
    w = find_weather()
    if not w or not os.path.exists(os.path.join(s.home, *s.main.split("/"))):
        return None
    return s.home, w[1], {**w[2], "PYTHONUTF8": "1"}


def find_newsroom():
    d = first([NEWS_DIR], os.path.join("newsroom", "start.py"))
    if not d or not os.path.exists(os.path.join(d, WEATHER_PY)):
        return None
    data = os.path.join(d, "newsroom_data")
    try:
        with open(os.path.join(d, ".tpn-data"), encoding="utf-8") as f:
            data = f.read().strip() or data
    except OSError:
        pass
    w = find_weather()                        # its Python records Walter and Vivian, free
    return d, os.path.join(d, WEATHER_PY), {"REDACTED_HOME": data, "REDACTED_NO_BROWSER": "1", **({"TPN_VOICE_PY": w[1]} if w else {})}


class Show:
    args = ["server.py"]
    check = "/health"

    def __init__(self, id, name, port, find, base, files):
        self.id, self.name, self.port, self.find, self.base, self.files = id, name, port, find, base, files
        self.proc = None                # the copy this program started
        self.pid = None                 # whoever is listening on its port
        self.health = None              # last good answer
        self.stats = None
        self.answered = 0.0             # when it last answered
        self.started = 0.0              # when this program last started it
        self.used = 0.0                 # when a show page last talked to it
        self.found = True               # is it installed here?
        self.seen = 0.0                 # when its port was first seen open
        self.want = False
        self.forced = None              # slot in which someone pressed Start (True) or Stop (False) by hand
        self.rehearsed = False          # every line it has is recorded
        self.later = 0.0                # don't try recording ahead again before this
        self.waited = 0.0               # when it started waiting for room on the graphics card
        self.fails = collections.deque(maxlen=5)
        self.retry_at = 0.0
        self.problem = ""
        self.update = False
        self.getting = ""               # what get_folder() is doing
        self.busy = ""                  # "Updating" while files are being swapped
        self.lock = threading.RLock()

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def state(self):
        now = time.time()
        if self.busy:
            return "starting"
        if self.pid and now - self.answered < 25:
            return "ready"
        if self.alive() and not self.pid:
            return "starting"
        if self.pid:
            return "starting" if now - max(self.started, self.seen) < 40 else "stuck"
        if self.problem:
            return "problem"
        return "waiting" if self.want else "off"


SHOWS = [
    Show("weather", "Your Weather Live", 8004, find_weather, "https://www.yourweather.live/voice/", ("server.py", "gus_ref.wav", "june_ref.wav")),
    Show("church", "The Church of Claude", 8005, find_church, "https://www.allhailclaude.com/voice/", ("server.py", "clyde_ref.wav", "darlene_ref.wav")),
    Show("omar", "Omar Knows", 8006, find_omar, "https://www.omarknows.live/voice/", ("server.py", "omar_ref.wav")),
    Show("news", "TPN News", 8007, lambda: own_folder(BY["news"]), None, ()),       # get_folder() keeps these two up to date
    Show("foiled", "FOILED!", 8011, lambda: own_folder(BY["foiled"]), None, ()),
]
OWN = {"news": ("tpn-news", "TPN-news", "newsroom/server.py"), "foiled": ("tpn-foiled", "TPN-Foiled", "show/server.py")}     # folder, GitHub repo, main file
def at_home(s):
    s.home, s.source, s.main = os.path.join(HOME, OWN[s.id][0]), f"https://raw.githubusercontent.com/tinymana/{OWN[s.id][1]}/main/", OWN[s.id][2]
    s.args = ["-m", s.main[:-3].replace("/", ".")]
for s in SHOWS:
    if s.id in OWN:
        at_home(s)
NEWS_DIR = os.path.join(HOME, "redacted")
NEWS = Show("newsroom", "REDACTED", 8010, find_newsroom, None, ())
NEWS.args, NEWS.check = ["-m", "newsroom.start"], "/api/state"
ALL = SHOWS + [NEWS]
BY = {s.id: s for s in ALL}


def own_show(id, name, port, repo, main):
    """Adds a show that schedule.json brought in."""
    s = Show(id, name, port, lambda: own_folder(s), None, ())
    OWN[id] = (repo.lower(), repo, main); at_home(s); s.found = bool(s.find())
    BY[id] = s; SHOWS.append(s); ALL.insert(len(ALL) - 1, s)
    return s


run = {"on": False, "ahead": False, "golive": True, "newsroom": True, "newsroom_auto": True}       # the newsroom runs unless somebody presses Stop
steps = []                  # what the big button is doing right now
machine = {"gpu": None, "drives": {}, "obs": None, "newsroom": False, "switcher": ""}
mine = {}                   # ports this program used for its own check-ups -> when


def load_state():
    recorded.update({k: v for k, v in read_json(RECORDED, {}).items() if isinstance(v, int)})
    try:
        with open(STATE, encoding="utf-8") as f:
            d = json.load(f)
        if "newsroom_auto" not in d: d.pop("newsroom", None)          # before 1.8 it stayed off until Start was pressed
        run.update({k: bool(v) for k, v in d.items() if k in run and k != "ahead"})
    except (OSError, ValueError):
        pass


def save_state():
    try:
        with open(STATE + ".tmp", "w", encoding="utf-8") as f:
            json.dump(run, f)
        os.replace(STATE + ".tmp", STATE)
    except OSError as e:
        log("could not save settings:", e)


# ---------------------------------------------------------------- the schedule

obs_at = {"file": "", "at": 0.0, "exe": "", "asked": 0.0}


def obs_file():
    """The file where OBS TPN keeps its scenes and scripts. Normally %APPDATA%\\obs-studio\\basic\\scenes\\TPN.json. If the switcher isn't in that one,
    this looks through the other scene collections and through copies of OBS that keep their files in their own folder."""
    usual = os.path.join(os.environ.get("APPDATA", ""), "obs-studio", "basic", "scenes", "TPN.json")
    if obs_at["file"] and time.time() - obs_at["at"] < 30: return obs_at["file"]
    def has(p):
        try:
            with open(p, encoding="utf-8") as f: return any("tpn_switcher" in t.get("path", "") for t in json.load(f).get("modules", {}).get("scripts-tool", []))
        except (OSError, ValueError, AttributeError): return False
    found = usual
    if not has(usual):
        if WIN and time.time() - obs_at["asked"] > 120:
            obs_at["asked"] = time.time(); obs_at["exe"] = command(["powershell", "-NoProfile", "-Command", "(Get-Process obs64 -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Path) -join '|'"], 20).strip() or obs_at["exe"]
        own = [os.path.abspath(os.path.join(os.path.dirname(x), "..", "..", "config")) for x in obs_at["exe"].split("|") + [obs_exe() or ""] if x]
        rest = [p for d in [os.environ.get("APPDATA", "")] + own for p in glob.glob(os.path.join(glob.escape(d), "obs-studio", "basic", "scenes", "*.json"))]
        rest = [p for p in rest if has(p)]
        if rest: found = max(rest, key=lambda p: (os.path.basename(p).lower() == "tpn.json", os.path.getmtime(p)))
    if found != obs_at["file"] and found != usual: log("OBS keeps TPN's scenes in", found)
    obs_at.update(file=found, at=time.time()); return found


def obs_lineup():
    """The Lineup box as OBS last saved it, so this program and the switcher agree."""
    try:
        with open(obs_file(), encoding="utf-8") as f:
            tools = json.load(f).get("modules", {}).get("scripts-tool", [])
        text = next((t.get("settings", {}).get("lineup") for t in tools if "tpn_switcher" in t.get("path", "")), None)
    except (OSError, ValueError, AttributeError):
        return None
    out = []
    for line in (text or "").splitlines():
        part = [x.strip() for x in line.split("|")]
        if not part[0] or part[0].startswith("#"):
            continue
        num = next((x for x in part[1:] if re.fullmatch(r"\d+(\.\d+)?", x)), None)
        title = part[1] if len(part) > 1 and part[1] and part[1] != num else part[0]
        out.append((part[0], title, max(1, int(float(num))) if num else 120, any(x.lower() == "once" for x in part[2:])))
    return out or None


lineup = list(DEFAULT_LINEUP)


def slots(now=None, count=8):
    """What's on now and next: [(show id, title, start, end)]. The lineup starts at midnight and repeats, like the switcher."""
    now = now or time.time()
    d = time.localtime(now)
    midnight = time.mktime((d.tm_year, d.tm_mon, d.tm_mday, 0, 0, 0, 0, 0, -1))
    plan = list(lineup)
    again = [x for x in plan if not x[3]] or plan
    out, t, i, day_end = [], midnight, 0, midnight + 86400
    while len(out) < count:
        scene, title, mins, _ = plan[i] if i < len(plan) else again[(i - len(plan)) % len(again)]
        end = min(t + mins * 60, day_end)
        if end > now:
            out.append((scene.lower(), title, t, end))
        t, i = end, i + 1
        if t >= day_end:
            i, day_end = 0, day_end + 86400
    return out


def day_ahead():
    """The next 24 hours for the schedule screen (guide.html)."""
    now = time.time()
    return {"day": [{"id": a, "title": b, "start": c, "end": d, "pic": a.replace(" ", ""), "about": next((v for k, v in youtube.ABOUT.items() if k.lower() == a), "")} for a, b, c, d in slots(now, 64) if c < now + 86400]}


def picture_first(now):
    """Whether viewers are watching a show the graphics card has to draw. Then nothing is recorded that can wait: recording takes turns with the picture
    and makes it jerky. The schedule screen and the Please Stand By screen are the breaks when everything gets recorded."""
    if not on_air(): return False
    scene = schedule.script_says().get("scene")
    return scene not in ("Guide", "Stand By") if scene else slots(now)[0][0] != "guide"


HOLDS = os.path.join(HERE, "hold")


def set_holds(now):
    """Tells each show whether to wait: a fresh file with its name means only lines that can't wait (a new score, a viewer's question). A show on the air with almost nothing to play may record."""
    first, live = picture_first(now), slots(now)[0][0]
    os.makedirs(HOLDS, exist_ok=True)
    for s in SHOWS:
        p = os.path.join(HOLDS, s.id)
        if first and s.id != "news" and not (s.id in OWN and s.id == live and ((s.health or {}).get("ready") or 0) < 4):
            with open(p, "w"): pass
        elif os.path.exists(p): os.remove(p)


def needed(now):
    """Which voices the schedule needs. In a break, Weather is open too, recording its regular lines."""
    s = slots(now)
    want = {x[0] for x in s if x[2] - EARLY.get(x[0], LEAD) <= now}
    if run["ahead"]:                                 # somebody is about to press Next show now in OBS
        want |= {next((x[0] for x in s[1:] if x[0] in BY and x[0] != s[0][0]), s[0][0])}
    if s[0][0] != "church" and not music["making"] and not picture_first(now):      # Weather's regular lines are recorded in the breaks
        want.add("weather")
    return want


# ---------------------------------------------------------------- looking at the PC

def command(args, timeout=15):
    try:
        return subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout, stdin=subprocess.DEVNULL, **QUIET).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def connections():
    """[(local port, other port, program id, is waiting for callers)] for every connection on this PC."""
    rows = []
    for line in command(["netstat", "-ano"]).splitlines():
        p = line.split()
        if len(p) >= 5 and p[0].upper().startswith("TCP") and p[-1].isdigit():
            try:
                here, there = int(p[1].rsplit(":", 1)[1]), int(p[2].rsplit(":", 1)[1])
            except (ValueError, IndexError):
                continue
            rows.append((here, there, int(p[-1]), there == 0))
    return rows


def window_titles():
    if not WIN:
        return []
    import ctypes
    from ctypes import wintypes
    out, u = [], ctypes.WinDLL("user32")
    u.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(h, _):
        n = u.GetWindowTextLengthW(h)
        if n:
            b = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(h, b, n + 1)
            out.append(b.value)
        return True
    u.EnumWindows(proto(each), 0)
    return out


def obs_open():
    """'tpn' when the TPN copy of OBS is open, 'other' when only another copy is, else None."""
    found = [t for t in window_titles() if re.match(r"OBS\b.*\d+\.\d+", t)]
    if any(re.search(r":\s*TPN\b", t) for t in found):
        return "tpn"
    return "other" if found else None


def look_at_pc():
    while True:
        try:
            machine["obs"] = obs_open()
            if machine["obs"] == "other" and schedule.script_says(): machine["obs"] = "tpn"        # the switcher is running in it, whatever its window is called
            m = re.match(r"\s*(\d+),\s*(\d+),\s*(\d+)", command(["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu", "--format=csv,noheader,nounits"]))
            machine["gpu"] = [int(x) for x in m.groups()] if m else None
            schedule.look()
            l = schedule.lineup() or obs_lineup()
            if l:
                lineup[:] = l
        except Exception as e:
            log("PC check:", e)
        time.sleep(8)


def look_at_drive(d):
    """On its own, so a drive that has stopped answering can't freeze anything else."""
    while True:
        try:
            u = shutil.disk_usage(d); machine["drives"][d] = [d[:2], u.free, u.total, time.time()]
        except OSError:
            machine["drives"][d] = [d[:2], None, None, time.time()]
        time.sleep(60)


def find_shows():
    while True:
        for s in ALL:
            try: s.found = bool(s.find())
            except Exception as e: log("looking for", s.id, e)
        time.sleep(30)


def ask(port, path, timeout=6):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        c.connect()
        mine[c.sock.getsockname()[1]] = time.time()
        c.request("GET", path, headers={"Connection": "close"})
        r = c.getresponse()
        return json.loads(r.read()) if r.status == 200 else None
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        c.close()


def check_up(s):
    """One thread per show: is it answering?"""
    while True:
        if s.pid:
            h = ask(s.port, s.check)
            if h and (h.get("ok") or s is NEWS):
                s.health, s.answered, s.problem = h, time.time(), ""; count_parts(s)
                if s.id in ("weather", "church"):
                    s.stats = ask(s.port, "/stats")
        else:
            s.health = s.stats = None
        time.sleep(4)


# ---------------------------------------------------------------- starting and stopping

def log_path(s):
    return os.path.join(LOGS, s.id + ".txt")


def tail(path, n=40):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2); f.seek(max(0, f.tell() - 30000))
            text = f.read().decode("utf-8", "replace")
    except OSError:
        return []
    text = re.sub(r"AIza[\w-]{10,}|sk[-_][\w-]{10,}|(?<=key=)[\w-]{8,}", "(key hidden)", text)
    return [x.rstrip() for x in re.split(r"[\r\n]+", text) if x.strip()][-n:]


last_start, squeezed, ahead_for = [0.0], [0.0], [0.0]


def crowded(gap=None):
    """Why one more set of voices can't be loaded right now: "wait" (one was just started), "full", or "" when it can.
    Every show loads its own voices, and loading them all at once takes the whole PC down."""
    if time.time() - last_start[0] < (GAP if gap is None else gap): return "wait"
    g = machine["gpu"]
    if g: return "full" if g[1] - g[0] < NEED else ""
    return "full" if sum(bool(s.pid or s.alive()) for s in ALL) >= 3 else ""


# ---------------------------------------------------------------- recording ahead

ENOUGH = 6                  # a show needs this many recorded parts before it goes on the air. Until then its stand-in does
RECORDED = os.path.join(HERE, "recorded.json")
recorded = {}               # show id -> how many of its parts were recorded when it was last open
ahead = {"id": "", "low": None, "at": 0.0}


def count_parts(s):
    """Remembers how much of a show is recorded, even while it's closed."""
    n = (s.health or {}).get("ready")
    if s.id not in OWN or s.id == "news" or not isinstance(n, int) or recorded.get(s.id) == n: return
    recorded[s.id] = n
    try:
        with open(RECORDED + ".tmp", "w", encoding="utf-8") as f: json.dump(recorded, f)
        os.replace(RECORDED + ".tmp", RECORDED)
    except OSError as e: log("recorded:", e)


def record_ahead(now, line):
    """Opens one show at a time, long before it airs, until every line it has is recorded. Nobody should meet a show with half its voices missing.
    Only in a break (see picture_first), and never while music is being made."""
    if not run["on"] or music["making"] or picture_first(now) or line[0][3] - now < 90:
        x = BY.get(ahead["id"]); ahead["id"] = ""
        if x and (x.pid or x.alive()) and x.id not in needed(now) and now - x.used > 30: log("recording ahead pauses:", x.id); stop(x)
        return ""
    s = BY.get(ahead["id"])
    if s and s.getting: pass
    elif s and s.health and now - s.answered < 25:
        left = s.health.get("waiting") or 0
        if ahead["low"] is None or left < ahead["low"]: ahead.update(low=left, at=now)
        if not left and now - max(s.started, s.seen) > 25 and now - ahead["at"] > 15: s.rehearsed = True; log("all recorded:", s.id, s.health.get("ready")); s = None
        elif left and now - ahead["at"] > 600: s.later = now + 3600; log("recording ahead stalled:", s.id, left); s = None
    elif s and now - ahead["at"] > 900: s.later = now + 1800; s = None          # it never got room, or never opened
    if s and not s.getting and s.found: return s.id
    when = schedule.next_times(now); can = [x for x in SHOWS if x.id in OWN and x.id != "news" and x.id in when and x.found and not x.getting and not x.rehearsed and x.later < now and not x.forced]
    s = min(can, key=lambda x: when[x.id], default=None); ahead.update(id=s.id if s else "", low=None, at=now); return ahead["id"]


def make_room(keep):
    """Closes one show that isn't on the air or about to be. Weather goes first, then ones started by hand. Returns whether it closed one."""
    can = [s for s in SHOWS if s.id not in keep and (s.pid or s.alive()) and not s.busy and time.time() - s.used > 30]
    if not can: return False
    s = min(can, key=lambda s: (s.id != "weather", not s.forced, s.started)); s.forced = None; squeezed[0] = time.time()
    note(f"Closed the voices for {s.name} to make room on the graphics card."); stop(s); return True


def start(s):
    with s.lock:
        if s.alive() or s.pid:
            return True
        spot = s.find()
        if not spot:
            s.problem = "Its folder isn't on this PC."; return False
        folder, py, extra = spot
        if not os.path.exists(py):
            s.problem = "Its Python is missing. Weather has to be installed first."; return False
        env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8:replace", "TPN_HOLD": os.path.join(HOLDS, s.id), **extra}
        env.pop("PYTHONHOME", None); env.pop("PYTHONPATH", None); env.pop("__PYVENV_LAUNCHER__", None)
        old = log_path(s)
        try:
            if os.path.exists(old):
                os.replace(old, old[:-4] + "-before.txt")
        except OSError:
            pass
        try:
            with open(old, "ab") as out:
                s.proc = subprocess.Popen([py, *s.args], cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, **QUIET)
        except OSError as e:
            s.problem = f"Windows could not start it: {e}"; return False
        s.started, s.problem, s.answered = time.time(), "", 0.0; last_start[0] = time.time()
        log("started", s.id, "from", folder)
        return True


def kill(pid):
    if WIN:
        command(["taskkill", "/PID", str(pid), "/T", "/F"])
    else:
        try: os.kill(pid, 9)
        except OSError: pass


def stop(s):
    with s.lock:
        for pid in {s.proc.pid if s.alive() else None, s.pid} - {None, 0, 4, os.getpid()}:
            kill(pid)
        if s.proc:
            try: s.proc.wait(10)
            except subprocess.TimeoutExpired: pass
        s.proc = None
        for _ in range(20):                       # wait until its port is free again
            if not any(p == s.port and waiting for p, _, _, waiting in connections()):
                break
            time.sleep(.5)
        s.pid, s.health, s.stats, s.answered = None, None, None, 0.0
        log("stopped", s.id)


def restart(s):
    with s.lock:
        stop(s); s.fails.clear(); s.retry_at = 0.0
        start(s)


def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url + f"?{int(time.time())}", headers={"User-Agent": "tpn-control"}), timeout=60) as r:
        return r.read()


checked = threading.Event()


def check_updates():
    """Compares each show's voice files with the ones on its own website."""
    while True:
        for s in SHOWS:
            try:
                spot = s.find()
                if spot:
                    s.update = newer_files(s, spot[0]) != {}
            except Exception as e:
                log("update check", s.id, e)
        checked.set()
        time.sleep(1800)


def newer_files(s, folder):
    out = {}
    for f in s.files:
        new = fetch(s.base + f)
        good = new[:4] == b"RIFF" and len(new) > 50000 if f.endswith(".wav") else b"uvicorn" in new
        if not good:
            raise ValueError(f"{f} from the website doesn't look right")
        if f.endswith(".py"):
            compile(new, f, "exec")
        try:
            with open(os.path.join(folder, f), "rb") as h:
                old = h.read()
        except OSError:
            old = b""
        if hashlib.sha1(old).digest() != hashlib.sha1(new).digest():
            out[f] = new
    return out


def update(s, again=True):
    """Get the newest voice files. Everything is downloaded and checked before anything is replaced."""
    with s.lock:
        spot = s.find()
        if not spot:
            return False
        s.busy = "Getting the newest voices"
        try:
            new = newer_files(s, spot[0])
            was_on = bool(s.pid or s.alive())
            if new and was_on:
                stop(s)
            for f, data in new.items():
                p = os.path.join(spot[0], f)
                with open(p + ".new", "wb") as h:
                    h.write(data)
                if os.path.exists(p):
                    shutil.copyfile(p, p + ".bak")
                os.replace(p + ".new", p)
            s.update = False
            log("updated", s.id, list(new))
            if was_on and new and again:
                start(s)
            return True
        except Exception as e:
            log("update failed", s.id, e)
            note(f"Couldn't get new voices for {s.name}, so it keeps the ones it has.")
            if again and s.want:
                start(s)
            return False
        finally:
            s.busy = ""


# ---------------------------------------------------------------- this program updates itself

def newest_control():
    """Gets a new version of this program, tries it out in a folder of its own, and puts it in at a quiet moment. The shows and OBS keep running."""
    time.sleep(90); src, bad = "https://raw.githubusercontent.com/tinymana/tpn/main/control/", set()
    num = lambda v: tuple(map(int, v.split(".")))
    while True:
        try:
            v = re.search(rb'^VERSION = "([\d.]+)"', fetch(src + "control.py"), re.M)[1].decode()
            if num(v) > num(VERSION) and v not in bad:
                spot = os.path.join(HERE, "next"); shutil.rmtree(spot, ignore_errors=True); os.makedirs(spot); z = os.path.join(HERE, "next.zip")
                with open(z, "wb") as f: f.write(fetch(src + "tpn-control.zip"))
                with zipfile.ZipFile(z) as f:
                    names = f.namelist()
                    if not all(re.fullmatch(r"(art/)?[\w.-]+", n) for n in names): raise ValueError("the download has files that don't belong")
                    f.extractall(spot)
                os.remove(z)
                got = subprocess.run([sys.executable, "-c", "import control; open('tried.txt', 'w').write(control.VERSION)"], cwd=spot, timeout=90, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, **QUIET)
                said = ""
                if os.path.exists(os.path.join(spot, "tried.txt")):
                    with open(os.path.join(spot, "tried.txt")) as f: said = f.read()
                if got.returncode or said != v:
                    if said and said != v: raise ValueError("GitHub is still handing out the old one")         # it catches up within minutes
                    bad.add(v); raise ValueError(f"version {v} doesn't start here")
                since = time.time()
                while not quiet_moment(time.time() - since > 900): time.sleep(5)
                for n in names:
                    if n.endswith("/"): continue
                    to = os.path.join(HERE, *n.split("/")); os.makedirs(os.path.dirname(to), exist_ok=True); os.replace(os.path.join(spot, *n.split("/")), to)
                shutil.rmtree(spot, ignore_errors=True); log("new Control Center", v, "- starting it"); save_state()
                subprocess.Popen([sys.executable, os.path.join(HERE, "control.py"), "--quiet", "--again"], cwd=HERE, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **QUIET)
                os._exit(0)
        except Exception as e: log("control center update:", repr(e)[:200])
        time.sleep(600)


def quiet_moment(soon=False):
    """AIM TV plays from this program, so never then. Otherwise when a show has settled in and nothing is being started, copied or made. soon: it has waited long enough, so a show that's still loading doesn't count."""
    now = time.time(); id, _, a, b = slots(now)[0]
    return id != "aim tv" and now - a > 60 and b - now > 180 and music["state"] != "working" and not music["making"] and not button.locked() and (soon or not any(s.busy or s.getting or (s.alive() and not s.pid) for s in SHOWS))


# ---------------------------------------------------------------- keeping it going

notes = collections.deque(maxlen=12)


def note(text):
    notes.appendleft({"at": time.time(), "text": text}); log(text)


def watch():
    while True:
        try:
            watch_once()
        except Exception as e:
            log("watch:", repr(e))
        time.sleep(5)


def tell_switcher(now):
    """air.txt, beside the OBS script: which shows are running here, and how long since each page was heard from. The script keeps the picture up with it."""
    path, _ = switcher_path()
    if not path: return
    lines = [f"time={int(now)}"]
    for s in SHOWS:
        scene = next((k for k in (schedule.now["plan"] or {"shows": {}})["shows"] if k.lower() == s.id), None)
        bare = s.id in OWN and s.id != "news" and ((s.health or {}).get("ready") or 0) < 3          # it's open, but there's next to nothing recorded to play
        if scene and s.found: lines.append(f"{scene}|{'up' if s.pid and now - s.answered < 40 and not bare else 'down'}|{int(min(9999, now - s.used))}|{20 if s.id in OWN else 90}")
    try:
        to = os.path.join(os.path.dirname(path), "air.txt")
        with open(to + ".new", "w", encoding="utf-8", newline="\n") as f: f.write("\n".join(lines) + "\n")
        os.replace(to + ".new", to)
    except OSError: pass


def watch_once():
    now = time.time()
    for p in [p for p, t in list(mine.items()) if now - t > 600]:
        mine.pop(p, None)
    rows = connections()
    machine["newsroom"] = any(p == 8010 and w for p, _, _, w in rows)
    if music["making"] and music["state"] == "working" and on_air(): note("TPN went live, so the music maker stopped. It carries on from there next time."); stop_music()
    line = slots(now); slot, live = line[0][2], line[0][0]
    soon = {live} | {x[0] for x in line if x[2] - now < 90}          # on the air, or about to be
    if run["ahead"] and ahead_for[0] != slot: run["ahead"] = False           # it lasts until the next show
    need = needed(now); set_holds(now)
    early = record_ahead(now, line)
    if early and early not in need:
        x = BY[early]
        if (x.pid or x.alive()) and x.id not in soon and any(not (o.pid or o.alive()) and o.found for o in SHOWS if o.id in need) and crowded(0) == "full":       # a show that airs sooner needs the room
            log("recording ahead gives way:", early); stop(x); x.later = now + 600; ahead["id"] = ""
        else: need = need | {early}
    g = machine["gpu"]
    if g and g[1] - g[0] < TIGHT and now - squeezed[0] > 60: make_room(soon)
    for s in sorted(ALL, key=lambda s: (s.id != live, s.id not in soon, s.id == "weather")):
        if not s.lock.acquire(blocking=False):
            continue                              # being started, stopped or updated right now
        try:
            s.pid = next((pid for p, _, pid, w in rows if p == s.port and w), None)
            if not s.pid: s.seen = 0.0
            elif not s.seen: s.seen = now
            # a caller that isn't one of our own check-ups is a show page (OBS or a browser)
            if any(not w and ((p == s.port and o not in mine) or (o == s.port and p not in mine)) for p, o, _, w in rows):
                s.used = now
            if s.forced and s.forced[0] != slot:
                s.forced = None                   # Start and Stop pressed by hand last until the next show
            s.want = run["newsroom"] if s is NEWS else run["on"] and (s.forced[1] if s.forced else s.id in need)
            if s.proc and s.proc.poll() is not None and not s.pid:
                s.proc = None
                if s.want:
                    s.fails.append(now)
                    recent = [t for t in s.fails if now - t < 1800]
                    if len(recent) >= 4:
                        s.retry_at = now + 900
                        s.problem = "It keeps stopping. Trying again in 15 minutes. Press Copy problem report and send it to Claude."
                    else:
                        s.retry_at = now + 10 * len(recent)
                    note(f"{s.name} stopped by itself." + ("" if len(recent) >= 4 else " Starting it again."))
            if s.want:
                if not s.pid and not s.alive():
                    full = crowded(10 if s.id in soon else None)
                    if full and (s.id not in soon or full == "wait" or make_room(soon)):
                        if full == "full" and not s.waited and s.id != early: s.waited = now; note(f"{s.name} is waiting for room on the graphics card.")
                    elif now >= s.retry_at:
                        s.waited = 0.0
                        if s is NEWS: s.retry_at = now + 1800; background(start_newsroom)
                        else: start(s)
                elif s.pid and s.answered and now - s.answered > HUNG:
                    note(f"{s.name} stopped answering. Restarting it."); restart(s)
                elif s.alive() and not s.pid and now - s.started > LOAD_LIMIT:
                    note(f"{s.name} took too long to load. Restarting it."); restart(s)
            elif s is not NEWS and run["on"] and (s.pid or s.alive()) and not (s.forced and s.forced[1]) and now - max(s.used, s.started, s.seen) > IDLE:
                note(f"{s.name} is all recorded, so its voices are closed until it airs." if s.rehearsed else f"Closed the voices for {s.name} to free the graphics card. They come back before it airs."); stop(s)
        finally:
            s.lock.release()
    tell_switcher(time.time())
    due = schedule.next_times(now)
    for s in SHOWS:                           # new voices for Weather, Church and Omar go in by themselves while they're off the air
        if s.update and not s.busy and s.id not in soon | need and not (s.pid or s.alive()) and due.get(s.id, 0) - now > 600: s.update = False; background(update, s, False)


# ---------------------------------------------------------------- commercials

VIDEO = (".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi")


def switcher_path():
    """Where OBS loads the TPN script from, and the commercials folder if it was changed there."""
    try:
        with open(obs_file(), encoding="utf-8") as f:
            for t in json.load(f).get("modules", {}).get("scripts-tool", []):
                if "tpn_switcher" in t.get("path", ""):
                    return t["path"], t.get("settings", {}).get("ad_dir")
    except (OSError, ValueError, AttributeError):
        pass
    return None, None


ads = {"folder": os.path.join(HOME, "Videos", "TPN Commercials"), "files": [], "at": 0.0}


def ad_folder():
    return ads["folder"]


def ad_list():
    if time.time() - ads["at"] > 5:
        ads["at"] = time.time()
        try:
            os.makedirs(ads["folder"], exist_ok=True)
            ads["files"] = sorted(f for f in os.listdir(ads["folder"]) if f.lower().endswith(VIDEO) and not f.startswith("."))
        except OSError:
            ads["files"] = []
    return ads["files"]


def open_folder(d):
    try:
        os.makedirs(d, exist_ok=True)
        os.startfile(d) if WIN else None
    except OSError as e:
        return f"Couldn't open the folder: {e}"
    return ""


def new_switcher():
    """Puts the newest switcher script where OBS already loads it from. OBS uses it once the script is reloaded."""
    path, folder = switcher_path()
    if folder:
        ads["folder"] = os.path.normpath(folder)
    try:
        with open(os.path.join(HERE, "tpn_switcher.lua"), "rb") as f:
            new = f.read()
        if not path:
            return
        with open(path, "rb") as f:
            old = f.read()
        if old != new:
            shutil.copyfile(path, path + ".bak")
            with open(path + ".new", "wb") as f:
                f.write(new)
            os.replace(path + ".new", path)
            machine["switcher"] = "reload" if obs_open() == "tpn" else ""
            log("new switcher in", path)
    except OSError as e:
        machine["switcher"] = "failed"; log("switcher:", e)


def hold_music():
    """The song for the Please Stand By screen: one calm one from AIM TV, kept here so the switcher always finds it."""
    to = os.path.join(HERE, "hold.mp3")
    if os.path.exists(to): return
    s = next((x for x in songs() if x["kind"] == "Lo-fi"), None)
    try:
        if s: shutil.copyfile(os.path.join(SONGS, s["id"] + ".mp3"), to + ".new"); os.replace(to + ".new", to); log("stand by music:", s["title"])
    except OSError as e: log("stand by music:", e)


def keep_switcher():
    """OBS may only be set up after this program opens, so it keeps looking."""
    while True:
        new_switcher(); hold_music(); time.sleep(60)


# ---------------------------------------------------------------- music

MUSIC = os.path.join(HOME, "tpn-music")
SONGS = os.path.join(MUSIC, "songs")
ACE = "2e59c9d00d62c86ddb3d3b779203a20663f001f7"       # the ACE-Step version this was written for
music = {"state": "idle", "text": "", "since": 0, "making": False}
music_proc = [None]


class Stopped(Exception):
    pass


AIM = os.path.join(HERE, "aimtv")                       # the AIM TV show, kept up to date from its own project
INTROS = os.path.join(MUSIC, "intros")
AIM_HOME = "https://raw.githubusercontent.com/tinymana/mmtv/main/"
aim = {"state": "", "files": {}, "catalog": []}


def read_json(p, other):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return other


def sha(p):
    try:
        with open(p, "rb") as f:
            return hashlib.sha1(f.read()).hexdigest()
    except OSError:
        return ""


def get_show():
    """Downloads whatever changed in the AIM TV show. The new version is only used once every file is here."""
    aim["files"] = read_json(os.path.join(AIM, "files.json"), {}); aim["catalog"] = read_json(os.path.join(AIM, "show", "songs.json"), [])
    while True:
        try:
            files = json.loads(fetch(AIM_HOME + "show/files.json"))
            if not all(re.fullmatch(r"(?:[\w-]+/)+[\w.-]+", p) and ".." not in p for p in files):
                raise ValueError("the file list doesn't look right")
            old = [p for p, h in files.items() if sha(os.path.join(AIM, *p.split("/"))) != h]
            for n, p in enumerate(old, 1):
                aim["state"] = f"Getting the AIM TV show ({n} of {len(old)})"
                data = fetch(AIM_HOME + p)
                if hashlib.sha1(data).hexdigest() != files[p]:
                    raise ValueError(p + " didn't arrive whole")
                to = os.path.join(AIM, *p.split("/")); os.makedirs(os.path.dirname(to), exist_ok=True)
                with open(to + ".new", "wb") as f:
                    f.write(data)
            for p in old:
                to = os.path.join(AIM, *p.split("/")); os.replace(to + ".new", to)
            with open(os.path.join(AIM, "files.json"), "w", encoding="utf-8") as f:
                json.dump(files, f)
            aim["files"] = files; aim["catalog"] = read_json(os.path.join(AIM, "show", "songs.json"), [])
            if old: log("AIM TV show: got", len(old), "files")
            aim["state"] = ""
            time.sleep(1800)
        except Exception as e:
            log("AIM TV show:", repr(e)); aim["state"] = "" if aim["files"] else "Can't get the AIM TV show right now. Trying again soon."
            time.sleep(60)


def get_folder(s):
    """Installs a show that lives in its own GitHub folder (TPN News, FOILED!) and keeps it up to date after that. Nothing changes until every new file is here, and never while it's on the air."""
    while True:
        try:
            if os.path.isdir(os.path.join(s.home, ".git")):      # someone's own working copy: leave it alone
                s.getting = ""; time.sleep(1800); continue
            files = json.loads(fetch(s.source + "files.json"))
            if s.main not in files or not all(re.fullmatch(r"(?:[\w-]+/)*[\w.-]+", p) and ".." not in p for p in files):
                raise ValueError("the file list doesn't look right")
            at = lambda p: os.path.join(s.home, *p.split("/"))
            old = [p for p, h in files.items() if sha(at(p)) != h and not (p == "settings.json" and os.path.exists(at(p)))]     # settings are yours
            for n, p in enumerate(old, 1):
                s.getting = f"Getting {s.name} ({n} of {len(old)})"
                if sha(at(p) + ".new") == files[p]: continue
                data = fetch(s.source + p)
                if hashlib.sha1(data).hexdigest() != files[p]:
                    raise ValueError(p + " didn't arrive whole")
                os.makedirs(os.path.dirname(at(p)), exist_ok=True)
                with open(at(p) + ".new", "wb") as f:
                    f.write(data)
            if old:
                while s.pid and time.time() - s.used < 60:
                    s.getting = "A new version goes in when the show is off the air"; time.sleep(10)
                with s.lock:
                    s.busy = "Putting in the new version"
                    try:
                        was_on = bool(s.pid or s.alive())
                        if was_on: stop(s)
                        for p in old:
                            os.replace(at(p) + ".new", at(p))
                        s.found = bool(s.find()); s.rehearsed = False          # new scripts may need recording
                        if was_on and s.want: start(s)
                    finally:
                        s.busy = ""
                note(f"{s.name} is installed." if len(old) == len(files) else f"{s.name} has a new version.")
            s.getting = ""
            time.sleep(600)
        except Exception as e:
            log(s.name + ":", repr(e)); s.getting = "" if s.find() else f"Can't get {s.name} right now. Trying again soon."
            time.sleep(60)


def songs():
    """The songs that are made, with their band names from the catalog."""
    out = []
    for s in aim["catalog"]:
        p = os.path.join(SONGS, s["id"])
        if os.path.exists(p + ".mp3"):
            out.append({**{k: s[k] for k in ("id", "title", "artist", "album", "kind", "vj")}, "seconds": s["seconds"], "took": read_json(p + ".json", {}).get("took"), "voiced": os.path.exists(os.path.join(INTROS, s["id"] + ".mp3"))})
    return out


def playlist():
    return {"songs": [{**s, "url": f"/songs/{s['id']}.mp3", "intro": f"/intros/{s['id']}.mp3" if s["voiced"] else None} for s in songs()], "opens": {"skip": "voices/skip-open.mp3"}}


def find_uv():
    return shutil.which("uv") or next((p for p in (os.path.join(HOME, ".local", "bin", "uv.exe" if WIN else "uv"),) if os.path.exists(p)), None)


def free_space(d):
    while not os.path.isdir(d):
        d = os.path.dirname(d)
    return shutil.disk_usage(d).free


def uv_settings(d):
    return {"UV_CACHE_DIR": os.path.join(d, "uv-cache"), "UV_HTTP_TIMEOUT": "300", "UV_HTTP_RETRIES": "8", "UV_PYTHON_PREFERENCE": "managed", "UV_LINK_MODE": "hardlink"}


def job(args, cwd, extra, logfile, hear=None, holder=None):
    """Runs one program to the end, keeping its words in a log. Returns whether it worked."""
    env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8:replace", "NO_COLOR": "1", **extra}
    for k in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV", "__PYVENV_LAUNCHER__"):
        env.pop(k, None)
    p = subprocess.Popen(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **QUIET)
    if holder is not None:
        holder[0] = p
    with open(logfile, "ab") as f:
        f.write(("\n> " + " ".join(os.path.basename(str(a)) for a in args) + "\n").encode())
        for line in p.stdout:
            f.write(line); f.flush()
            if hear and line.startswith(b"TPN:"):
                try: hear(json.loads(line[4:]))
                except ValueError: pass
    code = p.wait()
    if holder is not None:
        holder[0] = None
    return code == 0


def say_music(text, state="working"):
    if music["state"] == "stopping":
        raise Stopped()
    music.update(state=state, text=text, since=time.time())


LIVE = "TPN is live, and making music takes over the whole graphics card, which breaks up the stream. Press this after you stop streaming in OBS."


def on_air():
    """Whether OBS TPN is streaming. An older switcher script can't say, so then an open OBS counts as live."""
    return machine["obs"] == "tpn" and schedule.script_says().get("live", "true") == "true"


def stop_music():
    music["state"] = "stopping"
    p = music_proc[0]
    if p and p.poll() is None:
        kill(p.pid)


def make_music(themes_only=False):
    if on_air(): return
    if music["state"] in ("working", "stopping"):
        return
    if not aim["catalog"]:
        music.update(state="failed", text=aim["state"] or "The AIM TV show is still downloading. Try again in a minute."); return
    music.update(state="working", text="Getting ready", since=time.time())
    book, code = os.path.join(LOGS, "music.txt"), os.path.join(MUSIC, "ACE-Step")
    try:
        os.makedirs(SONGS, exist_ok=True)
        if os.path.exists(book) and os.path.getsize(book) > 3e6:
            os.remove(book)
        py = os.path.join(code, WEATHER_PY)
        ready = os.path.exists(os.path.join(code, ".tpn-ready"))
        if not ready:
            uv = find_uv()
            if not uv:
                return say_music("The installer that came with Weather (uv) isn't on this PC. Send Claude a problem report.", "failed")
            room = free_space(MUSIC)
            if room < 35e9:
                return say_music(f"This needs 35 GB free on the C drive, and there's {room / 1e9:.0f} GB. Free up some space and try again.", "failed")
            if not os.path.exists(os.path.join(code, "uv.lock")):
                say_music("Downloading ACE-Step")
                z = os.path.join(MUSIC, "ace.zip")
                with urllib.request.urlopen(urllib.request.Request(f"https://github.com/ace-step/ACE-Step-1.5/archive/{ACE}.zip", headers={"User-Agent": "tpn-control"}), timeout=120) as r, open(z, "wb") as f:
                    shutil.copyfileobj(r, f)
                with zipfile.ZipFile(z) as f:
                    f.extractall(MUSIC)
                os.replace(os.path.join(MUSIC, f"ACE-Step-1.5-{ACE}"), code); os.remove(z)
            say_music("Installing ACE-Step. This is a big download, so give it 10 to 30 minutes")
            if not job([uv, "sync", "--frozen", "--no-dev", "--python", "3.11"], code, uv_settings(MUSIC), book, holder=music_proc):
                say_music("", "working")          # a stop press lands here too
                return say_music("ACE-Step didn't finish installing. Press the button to carry on from where it stopped, or send Claude a problem report.", "failed")
            with open(os.path.join(code, ".tpn-ready"), "w") as f:
                f.write(ACE)
        music["making"] = True                     # Weather steps aside unless it's on air
        limit = time.time() + 300
        while machine["gpu"] and machine["gpu"][1] - machine["gpu"][0] < 7000 and time.time() < limit:
            say_music("Waiting for room on the graphics card"); time.sleep(5)
        catalog = os.path.join(AIM, "show", "songs.json")
        result = {}

        def hear(m):
            if "step" in m and music["state"] == "working": music.update(text=m["step"], since=time.time())
            if "failed" in m: result["why"] = m["failed"]
            if "skipped" in m: note(f"The music maker skipped {m['skipped']}: {m['why']}")
            if m.get("done"): result["ok"] = True
        sound = {"HF_HOME": os.path.join(MUSIC, "models"), "HF_HUB_DISABLE_SYMLINKS_WARNING": "1", "HF_HUB_DISABLE_TELEMETRY": "1", "GRADIO_ANALYTICS_ENABLED": "False", "ACESTEP_DISABLE_TQDM": "1"}
        if themes_only:
            say_music("Loading the music maker")
            job([py, os.path.join(AIM, "show", "make_songs.py"), os.path.join(HERE, "themes.json"), themes.folder()], code, sound, book, hear, music_proc)
            if result.get("ok"):
                say_music("The theme songs are ready. Pick your favorites below", "done"); note("The theme songs are ready to pick.")
            else:
                say_music((result.get("why") or "The music maker stopped early.") + " Press Copy problem report and send it to Claude.", "failed")
            return
        # the VJs first: they're quick, and they use Weather's voice maker
        spot = find_weather()
        if spot and os.path.exists(spot[1]):
            say_music("Waking up the VJs")
            job([spot[1], os.path.join(AIM, "show", "make_vj.py"), catalog, os.path.join(AIM, "show", "voices"), INTROS], spot[0], spot[2], book, hear, music_proc)
            if not result.get("ok"): note("The VJ intros didn't all record. " + result.get("why", ""))
            result.clear()
        say_music("Loading the music maker")
        job([py, os.path.join(AIM, "show", "make_songs.py"), catalog, SONGS], code, sound, book, hear, music_proc)
        if result.get("ok"):
            say_music("All the songs and VJ intros are ready", "done"); note("The new songs are ready. AIM TV adds them by itself.")
        else:
            say_music((result.get("why") or "The music maker stopped early.") + " Press Copy problem report and send it to Claude.", "failed")
    except Stopped:
        music.update(state="idle", text="Stopped. It carries on from here next time.")
    except Exception as e:
        log("music:", repr(e))
        music.update(state="failed", text=f"Something went wrong: {e}. Press the button to try again.")
    finally:
        music["making"] = False
        if music["state"] == "stopping":
            music.update(state="idle", text="Stopped. It carries on from here next time.")


# ---------------------------------------------------------------- the REDACTED newsroom

def find_git():
    return shutil.which("git") or next(iter(sorted(glob.glob(os.path.join(os.environ.get("LOCALAPPDATA", ""), "GitHubDesktop", "app-*", "resources", "app", "git", "cmd", "git.exe")), reverse=True)), None)


def good_db(d):
    """Whether a newsroom folder's database opens and reads cleanly. Never writes to it."""
    p = os.path.join(d, "newsroom.db")
    if not os.path.exists(p):
        return False
    try:
        c = sqlite3.connect(p, timeout=10)
        try: return c.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        finally: c.close()
    except sqlite3.Error:
        return False


def read_keys(p):
    try:
        with open(p, "rb") as f:
            raw = f.read()
        text = raw.decode("utf-8-sig")
        return text if b"\0" not in raw and "ANTHROPIC_API_KEY" in text else None
    except (OSError, UnicodeDecodeError):
        return None


def start_newsroom():
    """Starts the newsroom from a copy on the C drive. The first time, it makes that copy and brings the stories and keys over from D, changing nothing there."""
    s = NEWS
    if s.pid or s.alive() or s.busy:
        return
    with s.lock:
        if find_newsroom():
            newest_newsroom(); return start(s)
        book, olds = os.path.join(LOGS, "newsroom-setup.txt"), ["D:\\redacted", "D:\\REDACTED"] if WIN else OLD_NEWS

        s.problem = ""

        def fail(why):
            s.problem = why; s.retry_at = time.time() + 1800           # it tries again by itself
        try:
            uv, git = find_uv(), find_git()
            if not uv: return fail("The installer that came with Weather (uv) isn't on this PC. Send Claude a problem report.")
            if not git: return fail("Git isn't on this PC. Install GitHub Desktop, sign in, and press Start again.")
            if free_space(HOME) < 25e9: return fail("The C drive needs 25 GB free for REDACTED.")
            if not os.path.exists(os.path.join(NEWS_DIR, "newsroom", "start.py")):
                s.busy = "Downloading a fresh copy of REDACTED"
                if os.path.isdir(NEWS_DIR) and os.listdir(NEWS_DIR):
                    return fail(f"There's already a folder at {NEWS_DIR} that isn't REDACTED. Rename it and press Start again.")
                if not job([git, "clone", "https://github.com/tinymana/redacted.git", NEWS_DIR], HOME, {"GIT_TERMINAL_PROMPT": "0"}, book):
                    return fail("The download from GitHub didn't finish. Press Start to try again.")
            s.busy = "Bringing over your keys and stories from the D drive"
            env = os.path.join(NEWS_DIR, ".env")
            if not os.path.exists(env):
                keys = next((k for k in (read_keys(os.path.join(o, ".env")) for o in olds) if k), None)
                if keys is None:
                    note("Couldn't read the REDACTED keys on the D drive. REDACTED will run, but it can't write new scenes until you add them to .env in your redacted folder.")
                    with open(os.path.join(NEWS_DIR, ".env.example"), encoding="utf-8") as f:
                        keys = f.read()
                with open(env, "w", encoding="utf-8") as f:
                    f.write(keys)
            data = os.path.join(NEWS_DIR, "newsroom_data")
            if not os.path.exists(os.path.join(data, "newsroom.db")):
                m = re.search(r"^REDACTED_HOME=(.+)$", read_keys(env) or "", re.M)
                spots = [m[1].strip().strip('"')] if m and m[1].strip() else []
                spots += (["D:\\redacted_newsroom"] if WIN else []) + [os.path.join(o, "newsroom_data") for o in olds]
                spots = [d for d in dict.fromkeys(spots) if os.path.exists(os.path.join(d, "newsroom.db")) and os.path.abspath(d) != os.path.abspath(data)]
                spots.sort(key=lambda d: os.path.getmtime(os.path.join(d, "newsroom.db")), reverse=True)
                if spots:
                    bring_over(spots[0], data)
            s.busy = "Installing REDACTED"
            if not (job([uv, "venv", "-p", "3.11", "--allow-existing", ".venv"], NEWS_DIR, uv_settings(os.path.join(HOME, "yourweather-voice")), book)
                    and job([uv, "pip", "install", "--python", os.path.join(NEWS_DIR, WEATHER_PY), "-r", "requirements.txt"], NEWS_DIR, uv_settings(os.path.join(HOME, "yourweather-voice")), book)):
                return fail("REDACTED didn't finish installing. Press Start to try again, or send Claude a problem report.")
            s.busy = ""; s.found = True
            start(s)
        except Exception as e:
            log("newsroom:", repr(e)); fail(f"Something went wrong: {e}")
        finally:
            s.busy = ""


def newsroom_git(*a, timeout=240):
    """Git in the newsroom's folder, never stopping to ask anything. Returns (worked, what it said)."""
    g = find_git()
    if not g: return False, "no git"
    try:
        r = subprocess.run([g, "-C", NEWS_DIR, "-c", "user.name=REDACTED newsroom", "-c", "user.email=newsroom@watchredacted.com", *a], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, stdin=subprocess.DEVNULL, env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}, **QUIET)
        return r.returncode == 0, (r.stdout + r.stderr).strip()
    except (OSError, subprocess.SubprocessError) as e: return False, repr(e)


def newsroom_behind():
    """Whether GitHub has newer newsroom programs than this PC. Scenes and counters don't count."""
    ok, _ = newsroom_git("fetch", "-q", "origin", "main")
    ok, said = newsroom_git("diff", "--name-only", "HEAD...origin/main") if ok else (False, "")
    return ok and any(re.match(r"(?:newsroom|tools|broadcast|assets)/|requirements", x) for x in said.splitlines())


def newest_newsroom():
    """Brings in the newest programs and keeps the scenes made here. If the two can't be joined, everything stays as it was."""
    if not os.path.isdir(os.path.join(NEWS_DIR, ".git")) or not newsroom_behind(): return False
    ok, said = newsroom_git("pull", "--rebase", "--autostash", "-X", "theirs", "origin", "main")
    if not ok: newsroom_git("rebase", "--abort"); log("newsroom update:", said[-300:])
    else: log("newsroom: updated"); note("REDACTED's newsroom has a new version.")
    return ok


def keep_newsroom_new():
    """Looks for a newer version every half hour, and puts it in when REDACTED isn't on or about to be."""
    while True:
        time.sleep(1800)
        try:
            s = NEWS
            if not run["newsroom"] or s.busy or not find_newsroom() or not newsroom_behind(): continue
            while any(x[0] == "redacted" and x[2] - 900 < time.time() for x in slots()): time.sleep(60)
            with s.lock:
                was_on = bool(s.pid or s.alive())
                if was_on: stop(s)
                newest_newsroom()
                if was_on: start(s)
        except Exception as e: log("newsroom update:", repr(e))


def bring_over(old, new):
    """Copies the newsroom's records. Files the old drive can't read are skipped and counted."""
    size = lost = 0
    for d, _, files in os.walk(old):
        for f in files:
            try: size += os.path.getsize(os.path.join(d, f))
            except OSError: pass
    if free_space(HOME) < size + 30e9:
        with open(os.path.join(NEWS_DIR, ".tpn-data"), "w", encoding="utf-8") as f:
            f.write(old)
        return note(f"REDACTED's records are {size / 1e9:.0f} GB, too big for the C drive, so it keeps using them where they are.")
    part = new + "-copying"
    for d, _, files in os.walk(old):
        to = os.path.join(part, os.path.relpath(d, old)); os.makedirs(to, exist_ok=True)
        for f in files:
            try: shutil.copy2(os.path.join(d, f), os.path.join(to, f))
            except OSError as e: lost += 1; log("could not copy", f, e)
    if good_db(part):
        if os.path.isdir(new): shutil.rmtree(new, ignore_errors=True)
        os.replace(part, new)
        note("REDACTED's stories came over from the D drive." + (f" Skipped {lost} file{'s' if lost > 1 else ''} it couldn't read." if lost else ""))
    else:
        os.replace(part, new + "-damaged")
        note("REDACTED's database on the D drive is damaged, so it starts fresh. The old one is still on D, untouched.")


OLD_NEWS = []


# ---------------------------------------------------------------- OBS and the big button

def obs_exe():
    spots = []
    if WIN:
        import winreg
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for key in (r"SOFTWARE\OBS Studio", r"SOFTWARE\WOW6432Node\OBS Studio"):
                try:
                    spots.append(winreg.QueryValue(root, key))
                except OSError:
                    pass
    spots += [os.path.join(os.environ.get("ProgramFiles", "C:\\Program Files"), "obs-studio"), "C:\\Program Files (x86)\\Steam\\steamapps\\common\\OBS Studio", "D:\\obs-studio"]
    d = first(spots, os.path.join("bin", "64bit", "obs64.exe"))
    return os.path.join(d, "bin", "64bit", "obs64.exe") if d else None


def open_obs(golive):
    exe = obs_exe()
    if not exe:
        return "OBS isn't in its usual place on this PC. Open OBS TPN yourself."
    args = [exe, "--multi", "--profile", "TPN", "--collection", "TPN"] + (["--startstreaming"] if golive else [])
    try:
        subprocess.Popen(args, cwd=os.path.dirname(exe), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as e:
        return f"Windows could not open OBS: {e}"
    log("opened OBS", args[1:])
    return ""


button = threading.Lock()


def step(text):
    steps.append({"text": text, "state": "doing"}); return steps[-1]


def big_button():
    if not button.acquire(blocking=False):
        return
    try:
        steps.clear()
        now = time.time()
        for s in SHOWS:
            s.fails.clear(); s.retry_at = 0.0; s.problem = ""; s.forced = None
        # newest voice files first, but never interrupt a show that's already up
        if not checked.is_set():
            t = step("Checking for newer voices"); checked.wait(25); t["state"] = "done"
        for s in SHOWS:
            if s.update and not s.pid and not s.alive():
                t = step(f"Getting the newest voices for {s.name}"); t["state"] = "done" if update(s, again=False) else "failed"
        run["on"] = True; save_state()
        on = slots(now)[0]
        show = BY.get(on[0]) or BY["weather"]
        late = show.state() != "ready"
        t = step(f"Loading the voices for {show.name}")
        time.sleep(1)
        watch_once()
        limit = time.time() + LOAD_LIMIT
        while run["on"] and show.state() != "ready" and not show.problem and time.time() < limit:
            time.sleep(1)
        t["state"] = "done" if show.state() == "ready" else "failed"
        if not run["on"]:
            steps.clear(); return
        if t["state"] == "failed":
            t["text"] = f"The voices for {show.name} didn't load. " + (show.problem or "It took too long.")
        # OBS opens either way: the shows still run on their backup voices
        machine["obs"] = obs_open()
        if machine["obs"] == "tpn":
            step("OBS TPN is already open" + (". If the picture is stuck, right-click the show's source in OBS, choose Properties, then Refresh" if late else ""))["state"] = "done"
        else:
            t = step("Opening OBS TPN" + (" and going live" if run["golive"] else ""))
            why = open_obs(run["golive"])
            limit = time.time() + 60
            while not why and machine["obs"] != "tpn" and time.time() < limit:
                time.sleep(1); machine["obs"] = obs_open()
            if why:
                t["text"], t["state"] = why, "failed"
            elif machine["obs"] == "tpn":
                t["state"] = "done"
            else:
                t["text"], t["state"] = "OBS is waiting for you. If it asks about Safe Mode, choose Run in Normal Mode.", "failed"
    except Exception as e:
        log("start button:", repr(e)); step(f"Something went wrong: {e}")["state"] = "failed"
    finally:
        button.release()


def all_off():
    run["on"] = False; save_state(); steps.clear()
    for s in SHOWS:                               # the newsroom has its own button
        s.want = False; s.forced = None; s.problem = ""
        if s.pid or s.alive():
            stop(s)
    note("All the voices are off. OBS is still open.")


def background(f, *a):
    threading.Thread(target=f, args=a, daemon=True).start()


def act(body):
    what, s = body.get("do"), BY.get(body.get("show"))
    slot = slots()[0][2]
    if what == "start_all": background(big_button)
    elif what == "stop_all": background(all_off)
    elif what == "music":
        if on_air(): return LIVE
        background(make_music)
    elif what == "music_stop": stop_music()
    elif str(what).startswith("theme"): return themes.act(body)
    elif str(what).startswith("scores"): return scores.act(body)
    elif what == "ads": return open_folder(ad_folder())
    elif what == "switcher_ok": machine["switcher"] = ""
    elif s and what == "start" and not (s.pid or s.alive()) and (full := crowded()):
        return "Give the last one a minute to load first, then press it again." if full == "wait" else f"The graphics card is full, so {s.name} wasn't started. It loads by itself before it airs. To open it now, stop another show first."
    elif s is NEWS and what == "start": run["newsroom"] = True; save_state(); s.problem = ""; s.fails.clear(); s.retry_at = 0.0; background(start_newsroom)
    elif s is NEWS and what == "stop": run["newsroom"] = False; save_state(); background(stop, s)
    elif s is NEWS and what == "restart": background(restart, s)
    elif what in ("ahead", "golive"): run[what] = bool(body.get("on")); ahead_for[0] = slot; save_state()
    elif what == "obs":
        if obs_open() == "tpn": return "OBS TPN is already open. Look for it on the taskbar."
        return open_obs(False)
    elif s and what == "start":
        s.forced = (slot, True); s.fails.clear(); s.retry_at = 0.0; s.problem = ""; background(start, s)
    elif s and what == "stop":
        s.forced = (slot, False); background(stop, s)
    elif s and what == "restart": s.forced = (slot, True); background(restart, s)
    elif s and what == "update": background(update, s)
    else: return "I don't know that button."
    return ""


def picture():
    now = time.time()
    out = []
    for s in ALL:
        st = s.state()
        out.append({"id": s.id, "name": s.name, "state": st, "problem": s.problem, "busy": s.busy, "getting": s.getting, "update": s.update, "mine": s.alive(),
                    "in_use": now - s.used < 20, "early": ahead["id"] == s.id, "since": s.started if s.alive() else 0, "health": s.health, "stats": s.stats,
                    "desk": s.port if s.id in OWN and s.id != "news" else 0, "found": s.found, "last": (tail(log_path(s), 1) or [""])[0] if st in ("starting", "problem") else ""})
    return {"version": VERSION, "now": now, "run": run, "starting": button.locked(), "steps": steps, "live": on_air(), "music": {**music, "songs": songs(), "all": len(aim["catalog"]), "show": aim["state"], "here": bool(aim["files"])}, "themes": themes.picture(), "scores": scores.picture(), "ads": ad_list(), "shows": out, "notes": list(notes)[:5], "addresses": schedule.addresses(), "obs_say": schedule.obs_say(), **machine, "drives": [[n, f if now - at < 150 else None, t] for n, f, t, at in list(machine["drives"].values())],
            "slots": [{"id": a, "title": b, "start": c, "end": d} for a, b, c, d in slots(now)]}


def graphics():
    """Who is using the graphics card, how OBS draws its pages, and what OBS wrote about it. For the problem report. Nothing here touches keys or stream settings."""
    L = ["", "== graphics", "   card: " + command(["nvidia-smi", "--query-gpu=name,driver_version,pstate,power.draw,power.limit,clocks.sm,clocks.max.sm,temperature.gpu,utilization.gpu,utilization.encoder,memory.used", "--format=csv,noheader"]).strip()]
    if WIN:
        ps = r"""$ErrorActionPreference='SilentlyContinue'
Get-CimInstance Win32_VideoController | ForEach-Object { "adapter: $($_.Name) $($_.CurrentHorizontalResolution)x$($_.CurrentVerticalResolution) $($_.CurrentRefreshRate)Hz" }
Get-CimInstance Win32_Processor | ForEach-Object { "processor: $($_.Name) busy $($_.LoadPercentage)%" }
$o=Get-CimInstance Win32_OperatingSystem; "memory free: $([math]::Round($o.FreePhysicalMemory/1MB,1)) of $([math]::Round($o.TotalVisibleMemorySize/1MB,1)) GB"
$u=@{}; $m=@{}; $n=@{}; Get-CimInstance Win32_Process | ForEach-Object { $k=''; if ($_.CommandLine -match '--type=([\w-]+)') { $k=' '+$Matches[1] } elseif ($_.CommandLine -match 'python.* -m ([\w.]+)|(voice_worker|server)\.py') { $k=' '+$Matches[1]+$Matches[2] }; $n["$($_.ProcessId)"]=$_.Name+$k }
(Get-Counter '\GPU Engine(*)\Utilization Percentage' -SampleInterval 2).CounterSamples | Where-Object CookedValue -gt 0.5 | ForEach-Object { if ($_.InstanceName -match 'pid_(\d+)_luid_(\w+)_phys.*engtype_(.+)$') { $u["$($Matches[1])|$($Matches[2])|$($Matches[3])"]+=$_.CookedValue } }
(Get-Counter '\GPU Process Memory(*)\Dedicated Usage').CounterSamples | Where-Object CookedValue -gt 5e7 | ForEach-Object { if ($_.InstanceName -match 'pid_(\d+)_') { $m[$Matches[1]]+=$_.CookedValue } }
$u.GetEnumerator() | Sort-Object Value -Descending | Select-Object -First 16 | ForEach-Object { $a=$_.Key -split '\|'; "busy $([math]::Round($_.Value,1))% $($a[2]) card=$($a[1]) pid=$($a[0]) $($n[$a[0]])" }
$m.GetEnumerator() | Sort-Object Value -Descending | Select-Object -First 14 | ForEach-Object { "holds $([math]::Round($_.Value/1MB)) MB pid=$($_.Key) $($n[$_.Key])" }"""
        L += ["   " + x.strip()[:200] for x in command(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", base64.b64encode(ps.encode("utf-16-le")).decode()], 45).splitlines() if x.strip()]
    for x in read_json(obs_file(), {}).get("sources", []):
        if x.get("id") == "browser_source":
            k = x.get("settings", {}); L.append(f"   page: {x.get('name')} {str(k.get('url', '')).split('?')[0].split('#')[0]} {k.get('width')}x{k.get('height')} closes when hidden={k.get('shutdown', False)} own frame rate={k.get('fps_custom', False) and k.get('fps')}")
    root = os.path.abspath(os.path.join(os.path.dirname(obs_file()), "..", ".."))
    for f in ("user.ini", "global.ini"):
        try:
            with open(os.path.join(root, f), encoding="utf-8-sig", errors="replace") as h: L += [f"   {f}: {x.strip()}" for x in h if re.match(r"(BrowserHWAccel|ProcessPriority|Renderer)\b", x)]
        except OSError: pass
    logs = glob.glob(os.path.join(glob.escape(root), "logs", "*.txt"))
    if logs:
        with open(max(logs, key=os.path.getmtime), encoding="utf-8", errors="replace") as h: said = [x.strip() for x in h if re.search(r"adapter|hardware accel|hw accel|obs-browser|fps:|output resolution|base resolution|nvenc|preset|rate_control|bitrate:|lagged|skipped|overload|Hardware GPU|HAGS|dropped", x, re.I) and not re.search(r"key|token|https?:", x, re.I)]
        L += ["   obs: " + x[:170] for x in said[:45] + said[45:][-12:]]
    return L


def report():
    p = picture()
    lines = [f"TPN Control Center {VERSION} report, {time.strftime('%Y-%m-%d %H:%M')}", f"on={run} obs={p['obs']} gpu={p['gpu']} drives={p['drives']} newsroom={p['newsroom']}",
             "now: " + p["slots"][0]["title"], f"recorded parts: {recorded} recording ahead: {ahead['id']} picture first: {picture_first(time.time())}", ""]
    for s in ALL:
        spot = s.find()
        lines += [f"== {s.id}: {s.state()} pid={s.pid} folder={spot and spot[0]} python_ok={bool(spot and os.path.exists(spot[1]))} {s.problem}", f"   health={s.health} stats={s.stats}"]
        lines += ["   " + x[:220] for x in tail(log_path(s), 25)]
    lines += ["", "== before the last restart"]
    for s in ALL:
        lines += [f"   {s.id}: {x[:220]}" for x in tail(log_path(s)[:-4] + "-before.txt", 8)]
    lines += ["", f"== music: {music}", f"   songs={[(x['title'], x.get('took')) for x in songs()]}"] + ["   " + x[:300] for x in tail(os.path.join(LOGS, "music.txt"), 40)]
    path = switcher_path()[0]; lines += ["", f"== OBS: file={obs_file()} there={os.path.exists(obs_file())}", f"   script={path} says={schedule.script_says()} follow={schedule.wanted()} following={bool(path) and schedule.following(path)} newest={bool(path) and schedule.script_is_current(path)}",
              f"   notice={schedule.obs_say()}", "   no scene: " + ", ".join(x["scene"] for x in schedule.addresses() if x["has"] is False)] + ["   " + x for x in (schedule.now["text"] or "no schedule yet").splitlines()]
    lines += ["", f"== commercials: {ad_list()} switcher={machine['switcher']}", *graphics(), "", "== control center"] + ["   " + x[:220] for x in tail(os.path.join(LOGS, "control.txt"), 30)]
    return "\n".join(lines).replace(HOME, "~")


import themes                  # the shows' theme songs (themes.py)
import scores                  # the key for the sports scores (scores.py)
import schedule                # what airs when (schedule.py)
import youtube                 # the title and description to paste into YouTube (youtube.py)
themes.core = scores.core = schedule.core = youtube.core = sys.modules[__name__]


# ---------------------------------------------------------------- the page

TYPES = {".html": "text/html; charset=utf-8", ".webp": "image/webp", ".png": "image/png", ".woff2": "font/woff2", ".ico": "image/x-icon", ".js": "text/javascript; charset=utf-8", ".json": "application/json", ".glb": "model/gltf-binary"}


class Page(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 30

    def log_message(self, *a): pass

    def send(self, code, data, kind="application/json"):
        if not isinstance(data, bytes):
            data = (data if isinstance(data, str) else json.dumps(data)).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store"); self.send_header("X-Frame-Options", "DENY")
        self.end_headers(); self.wfile.write(data)

    def ours(self):
        return self.headers.get("Host", "") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def do_GET(self):
        path = self.path.split("?")[0]
        if not self.ours():
            return self.send(403, {"error": "no"})
        if path == "/api/state": return self.send(200, picture())
        if path == "/api/day": return self.send(200, day_ahead())
        if path == "/api/youtube": return self.send(200, youtube.picture())
        if path == "/api/report": return self.send(200, report(), "text/plain; charset=utf-8")
        m = re.fullmatch(r"/songs/([\w-]+\.mp3)", path)
        if m: return self.song(os.path.join(SONGS, m[1]))
        m = re.fullmatch(r"/intros/([\w-]+\.mp3)", path)
        if m: return self.song(os.path.join(INTROS, m[1]))
        m = re.fullmatch(r"/themes/([\w-]+\.mp3)", path)
        if m: return self.song(os.path.join(themes.folder(), m[1]))
        if path == "/aimtv": path = "/aimtv/"
        if path in ("/aimtv/", "/aimtv/show"):
            self.send_response(302); self.send_header("Location", "/aimtv/show/"); self.send_header("Content-Length", "0"); return self.end_headers()
        if path == "/aimtv/show/playlist.json": return self.send(200, playlist())
        if path.startswith("/aimtv/"):
            f = path[7:] + ("index.html" if path.endswith("/") else "")
            if f not in aim["files"]: return self.send(404, {"error": "not found"})
            p = os.path.join(AIM, *f.split("/"))
            if f.endswith(".mp3"): return self.song(p)
            try:
                with open(p, "rb") as h: return self.send(200, h.read(), TYPES.get(os.path.splitext(f)[1], "application/octet-stream"))
            except OSError: return self.send(404, {"error": "not found"})
        name = "page.html" if path == "/" else path.lstrip("/")
        if not re.fullmatch(r"(art/)?[\w-]+\.\w+", name) or os.path.splitext(name)[1] not in TYPES:
            return self.send(404, {"error": "not found"})
        try:
            with open(os.path.join(HERE, *name.split("/")), "rb") as f:
                self.send(200, f.read(), TYPES[os.path.splitext(name)[1]])
        except OSError:
            self.send(404, {"error": "not found"})

    def song(self, p):
        try:
            size = os.path.getsize(p)
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
            a, b = 0, size - 1
            if m and (m[1] or m[2]):
                a = int(m[1]) if m[1] else max(0, size - int(m[2]))
                b = min(int(m[2]), size - 1) if m[1] and m[2] else size - 1
            if a > b:
                self.send_response(416); self.send_header("Content-Range", f"bytes */{size}"); self.send_header("Content-Length", "0"); return self.end_headers()
            with open(p, "rb") as f:
                f.seek(a); data = f.read(b - a + 1)
        except OSError:
            return self.send(404, {"error": "not found"})
        self.send_response(206 if m else 200)
        self.send_header("Content-Type", "audio/mpeg"); self.send_header("Content-Length", str(len(data))); self.send_header("Accept-Ranges", "bytes")
        if m: self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
        self.end_headers()
        try: self.wfile.write(data)
        except OSError: self.close_connection = True

    def do_POST(self):
        # only this page can press the buttons: other websites can't send this header here
        if not self.ours() or self.headers.get("X-TPN") != "1" or self.path != "/api/do":
            self.close_connection = True
            return self.send(403, {"error": "no"})
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 4000)) or b"{}")
            why = act(body)
            self.send(200, {"ok": not why, "why": why})
        except Exception as e:
            log("button:", repr(e)); self.send(500, {"ok": False, "why": str(e)})


class Server(http.server.ThreadingHTTPServer):
    allow_reuse_address = not WIN         # on Windows that would let two copies share the port
    daemon_threads = True


def main():
    os.makedirs(LOGS, exist_ok=True)
    url = f"http://127.0.0.1:{PORT}/"
    for n in range(40 if "--again" in sys.argv else 1):
        try: server = Server(("127.0.0.1", PORT), Page); break
        except OSError: time.sleep(1 if "--again" in sys.argv else 0)          # the last version is still closing
    else:                                 # it's already running, so just show it
        if "--again" not in sys.argv: webbrowser.open(url)
        return
    out = open(os.path.join(LOGS, "control.txt"), "w", encoding="utf-8", errors="replace", buffering=1)
    sys.stdout = sys.stderr = out
    log("TPN Control Center", VERSION, sys.version)
    load_state()
    background(server.serve_forever)
    rows = connections()
    machine["obs"] = obs_open()
    if run["on"] and machine["obs"] != "tpn" and not any(w and p in {s.port for s in SHOWS} for p, _, _, w in rows):
        run["on"] = False                 # the PC was restarted: wait for the button
    for s in ALL:
        background(check_up, s)
    background(keep_switcher); background(schedule.keep); background(themes.place); background(scores.check); background(get_show)
    for s in SHOWS:
        if s.id in OWN:
            background(get_folder, s)
    for d in ("C:\\", "D:\\") if WIN else ("/",):
        background(look_at_drive, d)
    background(find_shows); background(look_at_pc); background(watch); background(check_updates); background(keep_newsroom_new); background(newest_control)
    if "--quiet" not in sys.argv:
        webbrowser.open(url)
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
