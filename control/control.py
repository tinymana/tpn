"""TPN Control Center: one button that starts the voices, opens OBS for TPN and keeps it all running.

It runs on the streaming PC only and answers only to this PC: http://127.0.0.1:8020
The desktop icon opens it. Uses nothing outside Python's own library. Tiny Mana Studios.
"""
import collections, hashlib, http.client, http.server, json, os, re, shutil, subprocess, sys, threading, time, urllib.request, webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser("~")
WIN = os.name == "nt"
PORT = 8020
VERSION = "1.0"
LOGS = os.path.join(HERE, "logs")
STATE = os.path.join(HERE, "state.json")
QUIET = {"creationflags": 0x08000000} if WIN else {}        # no black windows

LEAD = 5 * 60            # have a show's voices ready this long before it airs
IDLE = 150               # only close voices nobody has used for this long
LOAD_LIMIT = 15 * 60     # the first start can download the voice model
HUNG = 180               # restart voices that stop answering for this long
DEFAULT_LINEUP = [("REDACTED", "REDACTED", 110), ("Weather", "Your Weather Live", 10), ("Church", "The Church of Claude", 110),
                  ("Weather", "Your Weather Live", 10), ("Omar", "Omar Knows", 101), ("PPN", "Puppet Philosophy Network", 9),
                  ("Weather", "Your Weather Live", 10)]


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


class Show:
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
        self.fails = collections.deque(maxlen=5)
        self.retry_at = 0.0
        self.problem = ""
        self.update = False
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
]
BY = {s.id: s for s in SHOWS}

run = {"on": False, "smart": True, "golive": True}
steps = []                  # what the big button is doing right now
machine = {"gpu": None, "drives": {}, "obs": None, "newsroom": False}
mine = {}                   # ports this program used for its own check-ups -> when


def load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            run.update({k: bool(v) for k, v in json.load(f).items() if k in run})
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

def obs_lineup():
    """The Lineup box as OBS last saved it, so this program and the switcher agree."""
    p = os.path.join(os.environ.get("APPDATA", ""), "obs-studio", "basic", "scenes", "TPN.json")
    try:
        with open(p, encoding="utf-8") as f:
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
        out.append((part[0], title, max(1, int(float(num))) if num else 120))
    return out or None


lineup = list(DEFAULT_LINEUP)


def slots(now=None, count=8):
    """What's on now and next: [(show id, title, start, end)]. The lineup starts at midnight and repeats, like the switcher."""
    now = now or time.time()
    d = time.localtime(now)
    midnight = time.mktime((d.tm_year, d.tm_mon, d.tm_mday, 0, 0, 0, 0, 0, -1))
    out, t, i, day_end = [], midnight, 0, midnight + 86400
    while len(out) < count:
        scene, title, mins = lineup[i % len(lineup)]
        end = min(t + mins * 60, day_end)
        if end > now:
            out.append((scene.lower(), title, t, end))
        t, i = end, i + 1
        if t >= day_end:
            i, day_end = 0, day_end + 86400
    return out


def needed(now):
    """Which voices the schedule needs. Weather also stays on (recording its regular lines) except while Church is preaching."""
    s = slots(now)
    want = {x[0] for x in s if x[2] - LEAD <= now}
    if s[0][0] != "church":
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
            m = re.match(r"\s*(\d+),\s*(\d+),\s*(\d+)", command(["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu", "--format=csv,noheader,nounits"]))
            machine["gpu"] = [int(x) for x in m.groups()] if m else None
            l = obs_lineup()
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
        for s in SHOWS:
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
            h = ask(s.port, "/health")
            if h and h.get("ok"):
                s.health, s.answered, s.problem = h, time.time(), ""
                if s.id != "omar":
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
        env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8:replace", **extra}
        env.pop("PYTHONHOME", None); env.pop("PYTHONPATH", None); env.pop("__PYVENV_LAUNCHER__", None)
        old = log_path(s)
        try:
            if os.path.exists(old):
                os.replace(old, old[:-4] + "-before.txt")
        except OSError:
            pass
        try:
            with open(old, "ab") as out:
                s.proc = subprocess.Popen([py, "server.py"], cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, **QUIET)
        except OSError as e:
            s.problem = f"Windows could not start it: {e}"; return False
        s.started, s.problem, s.answered = time.time(), "", 0.0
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


def watch_once():
    now = time.time()
    for p in [p for p, t in list(mine.items()) if now - t > 600]:
        mine.pop(p, None)
    rows = connections()
    machine["newsroom"] = any(p == 8010 and w for p, _, _, w in rows)
    slot = slots(now)[0][2]
    need = needed(now) if run["smart"] else {s.id for s in SHOWS}
    for s in SHOWS:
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
            s.want = run["on"] and (s.forced[1] if s.forced else s.id in need)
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
                    if now >= s.retry_at:
                        start(s)
                elif s.pid and s.answered and now - s.answered > HUNG:
                    note(f"{s.name} stopped answering. Restarting it."); restart(s)
                elif s.alive() and not s.pid and now - s.started > LOAD_LIMIT:
                    note(f"{s.name} took too long to load. Restarting it."); restart(s)
            elif run["on"] and (s.pid or s.alive()) and not (s.forced and s.forced[1]) and now - max(s.used, s.started, s.seen) > IDLE:
                note(f"Closed the voices for {s.name} to free the graphics card. They come back before it airs."); stop(s)
        finally:
            s.lock.release()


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
    for s in SHOWS:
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
    elif what in ("smart", "golive"): run[what] = bool(body.get("on")); save_state()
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
    for s in SHOWS:
        st = s.state()
        out.append({"id": s.id, "name": s.name, "state": st, "problem": s.problem, "busy": s.busy, "update": s.update, "mine": s.alive(),
                    "in_use": now - s.used < 20, "since": s.started if s.alive() else 0, "health": s.health, "stats": s.stats,
                    "found": s.found, "last": (tail(log_path(s), 1) or [""])[0] if st in ("starting", "problem") else ""})
    return {"version": VERSION, "now": now, "run": run, "starting": button.locked(), "steps": steps, "shows": out, "notes": list(notes)[:5], **machine, "drives": [[n, f if now - at < 150 else None, t] for n, f, t, at in list(machine["drives"].values())],
            "slots": [{"id": a, "title": b, "start": c, "end": d} for a, b, c, d in slots(now)]}


def report():
    p = picture()
    lines = [f"TPN Control Center {VERSION} report, {time.strftime('%Y-%m-%d %H:%M')}", f"on={run} obs={p['obs']} gpu={p['gpu']} drives={p['drives']} newsroom={p['newsroom']}",
             "now: " + p["slots"][0]["title"], ""]
    for s in SHOWS:
        spot = s.find()
        lines += [f"== {s.id}: {s.state()} pid={s.pid} folder={spot and spot[0]} python_ok={bool(spot and os.path.exists(spot[1]))} {s.problem}", f"   health={s.health} stats={s.stats}"]
        lines += ["   " + x[:220] for x in tail(log_path(s), 25)]
    lines += ["", "== before the last restart"]
    for s in SHOWS:
        lines += [f"   {s.id}: {x[:220]}" for x in tail(log_path(s)[:-4] + "-before.txt", 8)]
    lines += ["", "== control center"] + ["   " + x[:220] for x in tail(os.path.join(LOGS, "control.txt"), 30)]
    return "\n".join(lines).replace(HOME, "~")


# ---------------------------------------------------------------- the page

TYPES = {".html": "text/html; charset=utf-8", ".webp": "image/webp", ".png": "image/png", ".woff2": "font/woff2", ".ico": "image/x-icon"}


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
        if path == "/api/report": return self.send(200, report(), "text/plain; charset=utf-8")
        name = "page.html" if path == "/" else path.lstrip("/")
        if not re.fullmatch(r"(art/)?[\w-]+\.\w+", name) or os.path.splitext(name)[1] not in TYPES:
            return self.send(404, {"error": "not found"})
        try:
            with open(os.path.join(HERE, *name.split("/")), "rb") as f:
                self.send(200, f.read(), TYPES[os.path.splitext(name)[1]])
        except OSError:
            self.send(404, {"error": "not found"})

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
    try:
        server = Server(("127.0.0.1", PORT), Page)
    except OSError:                       # it's already running, so just show it
        webbrowser.open(url); return
    out = open(os.path.join(LOGS, "control.txt"), "w", encoding="utf-8", errors="replace", buffering=1)
    sys.stdout = sys.stderr = out
    log("TPN Control Center", VERSION, sys.version)
    load_state()
    background(server.serve_forever)
    rows = connections()
    machine["obs"] = obs_open()
    if run["on"] and machine["obs"] != "tpn" and not any(w and p in (8004, 8005, 8006) for p, _, _, w in rows):
        run["on"] = False                 # the PC was restarted: wait for the button
    for s in SHOWS:
        background(check_up, s)
    for d in ("C:\\", "D:\\") if WIN else ("/",):
        background(look_at_drive, d)
    background(find_shows); background(look_at_pc); background(watch); background(check_updates)
    if "--quiet" not in sys.argv:
        webbrowser.open(url)
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
