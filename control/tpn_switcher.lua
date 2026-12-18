--[[
  TPN SWITCHER - The Puppet Network
  Changes OBS scenes on the clock, with an "Up Next" screen in between.
  Commercials play from a folder of videos, right before the Up Next screen.
  Tiny Mana Studios

  Add it in OBS: Tools > Scripts > + > tpn_switcher.lua

  The lineup starts at midnight and repeats until the day is full, so a show
  airs at the same times every day. If OBS restarts, the right show comes back.
]]
local obs = obslua
local SCRIPT = "1.12"      -- raise this with every change here, so the Control Center knows which one OBS is running

-- settings (edited in the Scripts window)
local shows, block, bumper, bumper_secs, preload_secs, hold = {}, 120, "", 10, 6, false
local test_mode = false
local follow, followed = true, ""     -- the schedule the TPN Control Center keeps in schedule.txt
local heard = false                   -- whether that file has been found

-- what is happening now
local slot_ends = 0       -- when the show on air is due to finish
local line = 0            -- which line of the lineup is on (a show can be on several)
local bump                -- { show=, key=, ends= } while the Up Next screen is up
local preloaded           -- { source= } scene warming up off air
local want_skip = false
local STANDBY = "Stand By"
local trouble = false      -- the Technical difficulties box
local standing = false     -- whether the Please Stand By screen is up, by the box or by someone clicking its scene
local resuming = false     -- the box was just unticked, so the show that's due comes back at once
local jingle = 0           -- which jingle played last; jingle-1.mp3, jingle-2.mp3 and so on take turns
local warned = {}
local release_preload, print_schedule      -- further down. Local, so a new version of this script never mixes with the one before

-- commercials: any videos in this folder take turns between shows
local AD_SCENE, AD_SOURCE = "Commercials", "TPN Commercial"
local AD_LONGEST = 180     -- seconds; a longer video is cut off here so the schedule holds
local ads_on, ad_dir = true, ""
local ad                   -- { show=, gives_up=, started= } while a commercial is on
local last_ad              -- file name of the one that played last
local ads_ready            -- when the Commercials scene was found or made

local DEFAULT = "AIM TV | Midnight AIM | 360 | once\nNews | TPN News | 20\nWeather | Your Weather Live | 10\nNews | TPN News | 20\nWeather | Your Weather Live | 10\nREDACTED | REDACTED | 50\nWeather | Your Weather Live | 10\nFoiled | FOILED! | 30\nNews | TPN News | 20\nWeather | Your Weather Live | 10\nChurch | The Church of Claude | 50\nWeather | Your Weather Live | 10\nOmar | Omar Knows | 41\nPPN | Puppet Philosophy Network | 9\nWeather | Your Weather Live | 10"

local function say(s) obs.script_log(obs.LOG_INFO, s) end
local function warn_once(s) if not warned[s] then warned[s] = true; obs.script_log(obs.LOG_WARNING, s) end end
local function trim(s) return (s:gsub("^%s+", ""):gsub("%s+$", "")) end

---------------------------------------------------------------- the schedule

local function read_lineup(text)
  local list = {}
  for line in (text .. "\n"):gmatch("(.-)\r?\n") do
    line = trim(line)
    if line ~= "" and line:sub(1, 1) ~= "#" then
      local part = {}
      for v in (line .. "|"):gmatch("(.-)|") do part[#part + 1] = trim(v) end
      local title, mins = part[2], tonumber(part[3])
      if #part == 2 and tonumber(title) then title, mins = nil, tonumber(title) end
      if title == nil or title == "" then title = part[1] end
      list[#list + 1] = { scene = part[1], title = title, mins = mins and math.max(1, math.floor(mins)), once = (part[4] or ""):lower() == "once",
        page = (part[4] or ""):match("^page=(http://127%.0%.0%.1:%d+/%S*)$") or (part[4] or ""):match("^page=(https://www%.watchredacted%.com/%S*)$") }
    end
  end
  return list
end

-- The Control Center writes the day beside this script. A change starts after the show that's on now.
-- Signing schedule-on.txt tells it that OBS is really following along.
local function follow_schedule()
  if not follow or test_mode then return end
  local f = io.open(script_path() .. "schedule.txt", "r")
  heard = f ~= nil
  if not f then return end
  local text = f:read("*a")
  f:close()
  if text ~= followed then
    local list = read_lineup(text)
    if #list == 0 then return end
    shows, followed, warned = list, text, {}
    obs.script_log(obs.LOG_INFO, "Following the TPN schedule")
  end
  local s = io.open(script_path() .. "schedule-on.txt", "w")
  if s then s:write(SCRIPT); s:close() end
end

-- The slot that contains time t: which show, its start and end, and its name
-- for votes, like "2026-12-16 14:00". The lineup starts over at midnight.
-- Lines marked "once" play on the first pass of the day only (the overnight block).
local function line_after(i, again)
  local repeats = false
  for _, s in ipairs(shows) do if not s.once then repeats = true end end
  repeat
    i = i + 1
    if i > #shows then i, again = 1, true end
  until not (again and repeats and shows[i].once)
  return i, again
end

local function slot_at(t)
  local d = os.date("*t", t)
  local secs = d.hour * 3600 + d.min * 60 + d.sec
  local start, i, again = 0, 1, false
  while true do
    local len = (test_mode and 1 or shows[i].mins or block) * 60
    if secs < start + len then
      local key = string.format("%04d-%02d-%02d %02d:%02d", d.year, d.month, d.day, math.floor(start / 3600), math.floor(start / 60) % 60)
      return shows[i], t - secs + start, t - secs + math.min(start + len, 86400), key, i
    end
    start = start + len
    i, again = line_after(i, again)
  end
end

local function find_show(name)
  name = trim(name or ""):lower()
  if name == "" then return nil end
  for n, s in ipairs(shows) do
    if s.scene:lower() == name or s.title:lower() == name then return s, n end
  end
end

-- Viewer votes. vote.txt sits beside this script and holds two lines:
--   the winning scene name
--   the start of the slot it won, like 2026-12-16 14:00
-- It only counts for that one slot, so an old vote can never replay.
local function voted_show(key)
  local f = io.open(script_path() .. "vote.txt", "r")
  if not f then return nil end
  local name, when = f:read("*l"), f:read("*l")
  f:close()
  if name and when and trim(when) == key then return find_show(name) end
end

---------------------------------------------------------------- OBS helpers

local function scene_exists(name)
  if name == "" then return false end
  local src = obs.obs_get_source_by_name(name)
  if src == nil then return false end
  local ok = obs.obs_scene_from_source(src) ~= nil
  obs.obs_source_release(src)
  return ok
end

-- Every show on the network and its page, so a missing scene can be made even before the show's first time on the air.
-- A page named in schedule.txt wins over these.
local PAGES = {
  { "Weather", "http://127.0.0.1:8004/studio/#autostart" },
  { "Church", "http://127.0.0.1:8005/sermon/#autostart" },
  { "Omar", "http://127.0.0.1:8006/" },
  { "PPN", "https://tinymana.github.io/puppetphilosophy/stream/" },
  { "REDACTED", "http://127.0.0.1:8010/broadcast/?obs" },
  { "News", "http://127.0.0.1:8007/studio/?obs" },
  { "Foiled", "http://127.0.0.1:8011/studio/?obs" },
  { "Psychic", "http://127.0.0.1:8012/studio/?obs" },
  { "Sports", "http://127.0.0.1:8013/studio/?obs" },
  { "History", "http://127.0.0.1:8014/studio/?obs" },
  { "Morning", "http://127.0.0.1:8015/studio/?obs" },
  { "Goldberg", "http://127.0.0.1:8016/studio/?obs" },
  { "Chat", "http://127.0.0.1:8017/studio/?obs" },
  { "Court", "http://127.0.0.1:8018/studio/?obs" },
  { "AIM TV", "http://127.0.0.1:8020/aimtv/show/" },
}

-- The shows in the lineup, then, while the TPN schedule is followed, the rest of the network. Each scene once: { scene=, page= }
local function every_show()
  local list, have = {}, {}
  local known = {}
  for _, p in ipairs(PAGES) do known[p[1]] = p[2] end
  for _, s in ipairs(shows) do
    if not have[s.scene] then have[s.scene] = true; list[#list + 1] = { scene = s.scene, page = s.page or known[s.scene] } end
  end
  if follow then
    for _, p in ipairs(PAGES) do
      if not have[p[1]] then have[p[1]] = true; list[#list + 1] = { scene = p[1], page = p[2] } end
    end
  end
  return list
end

local function missing_scenes()
  local out = {}
  for _, s in ipairs(every_show()) do if not scene_exists(s.scene) then out[#out + 1] = s.scene end end
  return out
end

-- what viewers see right now, even if someone changed the scene by hand
local function current_scene()
  local src = obs.obs_frontend_get_current_scene()
  if src == nil then return "" end
  local name = obs.obs_source_get_name(src)
  obs.obs_source_release(src)
  return name
end

local function go_to(name)
  local src = obs.obs_get_source_by_name(name)
  if src == nil then return false end
  obs.obs_frontend_set_current_scene(src)
  obs.obs_source_release(src)
  return true
end

-- Start loading the next show's page while the Up Next screen is still on air,
-- so viewers never see it load. Off-air scenes make no sound on the stream.
local function preload(name)
  if preloaded then return end
  local src = obs.obs_get_source_by_name(name)
  if src == nil then return end
  obs.obs_source_inc_showing(src)
  preloaded = { source = src }
end

local function end_preload()
  if not preloaded then return end
  obs.obs_source_dec_showing(preloaded.source)
  obs.obs_source_release(preloaded.source)
  preloaded = nil
end

local function js(s) return '"' .. s:gsub('[%c]', ' '):gsub('\\', '\\\\'):gsub('"', '\\"'):gsub('<', '\\u003c') .. '"' end

-- jingle-1.mp3 one time, jingle-2.mp3 the next. Add jingle-3.mp3 and it joins in.
local function next_jingle()
  local f = io.open(script_path() .. "jingle-" .. (jingle + 1) .. ".mp3", "rb")
  if f then f:close(); jingle = jingle + 1 else jingle = 1 end
  return jingle
end

-- Tells up-next.html what is next. A vote that lands later still wins its block.
-- The theme picked for a show in the TPN Control Center: file and length. Weather airs so often that
-- every other time it gets the network jingle instead.
local weather_turn = false
local function theme_for(show)
  if show.scene == "Weather" then
    weather_turn = not weather_turn
    if not weather_turn then return nil end
  end
  local f = io.open(script_path() .. "themes/list.txt", "r")
  if not f then return nil end
  for line in f:lines() do
    local scene, file, secs = line:match("^(.-)|([%w%-]+%.mp3)|([%d%.]+)")
    if scene == show.scene then
      f:close()
      local there = io.open(script_path() .. "themes/" .. file, "rb")
      if not there then return nil end
      there:close()
      return file, math.min(25, math.ceil(tonumber(secs) or 0))
    end
  end
  f:close()
end

local function write_bumper(show, ends, theme)
  local f = io.open(script_path() .. "now.js", "w")
  if not f then return warn_once("Could not write now.js beside the script. Move the TPN folder somewhere you can save files, like Documents.") end
  local later, t = {}, slot_ends
  for _ = 1, 3 do
    local s, starts, stops, key = slot_at(t)
    s = voted_show(key) or s
    later[#later + 1] = string.format("{title:%s,at:%d}", js(s.title), starts * 1000)
    t = stops
  end
  f:write(string.format("window.TPN={next:%s,starts:%d,jingle:%d,theme:%s,later:[%s]};\n", js(show.title), ends * 1000, theme and jingle or next_jingle(), theme and js("themes/" .. theme) or "null", table.concat(later, ",")))
  f:close()
end

---------------------------------------------------------------- commercials

local VIDEO = { mp4 = true, mov = true, mkv = true, webm = true, m4v = true, avi = true }

local function ad_files()
  local list = {}
  if ad_dir == "" then return list end
  local d = obs.os_opendir(ad_dir)
  if d == nil then return list end
  local e = obs.os_readdir(d)
  while e do
    local ext = e.d_name:match("%.(%w+)$")
    if not e.directory and ext and VIDEO[ext:lower()] and e.d_name:sub(1, 1) ~= "." then list[#list + 1] = e.d_name end
    e = obs.os_readdir(d)
  end
  obs.os_closedir(d)
  table.sort(list)
  return list
end

-- the one after the last one played, so they all take turns
local function next_ad()
  local list = ad_files()
  if #list == 0 then return nil end
  if last_ad == nil then return list[os.time() % #list + 1] end
  for _, f in ipairs(list) do if f > last_ad then return f end end
  return list[1]
end

-- Makes the Commercials scene, with the video filling the screen.
-- Never in the same tick as a switch to it: OBS locks up if a script adds a scene and jumps to it at once.
local function ad_source()
  local src = obs.obs_get_source_by_name(AD_SOURCE)
  if src == nil then
    src = obs.obs_source_create("ffmpeg_source", AD_SOURCE, nil, nil)
    if src == nil then return nil end
  end
  local held = obs.obs_get_source_by_name(AD_SCENE)
  local scene = held and obs.obs_scene_from_source(held)
  local made
  if held == nil then made = obs.obs_scene_create(AD_SCENE); scene = made end
  if scene and obs.obs_scene_find_source(scene, AD_SOURCE) == nil then
    local item = obs.obs_scene_add(scene, src)
    local info, size = obs.obs_video_info(), obs.vec2()
    obs.obs_get_video_info(info)
    size.x, size.y = info.base_width, info.base_height
    obs.obs_sceneitem_set_bounds_type(item, obs.OBS_BOUNDS_SCALE_INNER)
    obs.obs_sceneitem_set_bounds(item, size)
  end
  if made then obs.obs_scene_release(made) end
  if held then obs.obs_source_release(held) end
  return src
end

local function get_ads_ready(now)
  if not ads_on or (ads_ready and scene_exists(AD_SCENE)) or #ad_files() == 0 then return end
  local src = ad_source()
  if src then obs.obs_source_release(src); ads_ready = now end
end

-- Shows this script can set up by itself: a scene with the show's page in it, made the first time it's needed.
local function name_taken(name)
  local src = obs.obs_get_source_by_name(name)
  if src == nil then return false end
  obs.obs_source_release(src)
  return true
end

-- The Please Stand By screen: a plain picture and a song that loops. No web page, so it works even when the Control Center,
-- the shows or the graphics card don't. Both files live in the Control Center's folder. Returns true when it has just made the scene.
local function make_standby()
  if scene_exists(STANDBY) then return false end
  local home = ((os.getenv("USERPROFILE") or os.getenv("HOME") or ""):gsub("\\", "/")) .. "/tpn-control/"
  local f = io.open(home .. "art/stand-by.png", "rb")
  if not f then return false end
  f:close()
  local made = obs.obs_scene_create(STANDBY)
  if made == nil then return false end
  local s = obs.obs_data_create()
  obs.obs_data_set_string(s, "file", home .. "art/stand-by.png")
  local pic = obs.obs_source_create("image_source", "Stand By picture", s, nil)
  obs.obs_data_release(s)
  if pic then
    local item = obs.obs_scene_add(made, pic)
    local info, size = obs.obs_video_info(), obs.vec2()
    obs.obs_get_video_info(info)
    size.x, size.y = info.base_width, info.base_height
    obs.obs_sceneitem_set_bounds_type(item, obs.OBS_BOUNDS_SCALE_INNER)
    obs.obs_sceneitem_set_bounds(item, size)
    obs.obs_source_release(pic)
  end
  s = obs.obs_data_create()
  obs.obs_data_set_bool(s, "is_local_file", true)
  obs.obs_data_set_string(s, "local_file", home .. "hold.mp3")
  obs.obs_data_set_bool(s, "looping", true)
  obs.obs_data_set_bool(s, "restart_on_activate", true)
  obs.obs_data_set_bool(s, "close_when_inactive", true)
  local song = obs.obs_source_create("ffmpeg_source", "Stand By music", s, nil)
  obs.obs_data_release(s)
  if song then obs.obs_source_set_volume(song, 0.5); obs.obs_scene_add(made, song); obs.obs_source_release(song) end
  obs.obs_scene_release(made)
  say("Made the Stand By scene")
  return true
end

local function make_missing_scene()
  if make_standby() then return true end
  for _, s in ipairs(every_show()) do
    local url = s.page
    if url and not scene_exists(s.scene) and name_taken(s.scene) then
      warn_once('Something in OBS is already called "' .. s.scene .. '" but it isn\'t a scene. Rename it, and the ' .. s.scene .. " scene makes itself.")
    elseif url and not scene_exists(s.scene) then
      local o = obs.obs_data_create()
      obs.obs_data_set_string(o, "url", url)
      obs.obs_data_set_int(o, "width", 1920)
      obs.obs_data_set_int(o, "height", 1080)
      obs.obs_data_set_bool(o, "reroute_audio", true)      -- Control audio via OBS
      obs.obs_data_set_bool(o, "shutdown", true)           -- Shutdown source when not visible
      local src = obs.obs_source_create("browser_source", s.scene .. " page", o, nil)
      obs.obs_data_release(o)
      if src == nil then return true end
      local scene = obs.obs_scene_create(s.scene)
      if scene then
        obs.obs_scene_add(scene, src)
        obs.obs_scene_release(scene)
        say("Made the " .. s.scene .. " scene")
      end
      obs.obs_source_release(src)
      return true
    end
  end
  return false
end

-- REDACTED plays from this PC while its newsroom is running, so new scenes air at once, and from its website when it isn't.
-- The address in its scene is changed only while the scene is off the air.
local function right_page()
  for _, s in ipairs(shows) do
    if s.scene == "REDACTED" and s.page and s.scene ~= current_scene() and not preloaded and scene_exists(s.scene) then
      local src = obs.obs_get_source_by_name(s.scene)
      local items = obs.obs_scene_enum_items(obs.obs_scene_from_source(src))
      for _, item in ipairs(items or {}) do
        local x = obs.obs_sceneitem_get_source(item)
        if obs.obs_source_get_unversioned_id(x) == "browser_source" then
          local set = obs.obs_source_get_settings(x)
          local url = obs.obs_data_get_string(set, "url") or ""
          if url ~= s.page and (url:find("watchredacted.com/broadcast", 1, true) or url:find("127.0.0.1:8010/broadcast", 1, true) or url:find("localhost:8010/broadcast", 1, true)) then
            obs.obs_data_set_string(set, "url", s.page)
            obs.obs_source_update(x, set)
            say("REDACTED plays from " .. (s.page:find("127.0.0.1", 1, true) and "this PC" or "its website"))
          end
          obs.obs_data_release(set)
        end
      end
      if items then obs.sceneitem_list_release(items) end
      obs.obs_source_release(src)
      return
    end
  end
end

---------------------------------------------------------------- never a black screen
-- The Control Center writes air.txt every few seconds: which shows are running on this PC, and how long since each one's page was heard from.
-- OBS never tries a page again once it has failed to load, so that's done here. If a show isn't there at all, another one fills in until it is.

local air, air_at = {}, 0
local since, on_scene = 0, ""          -- when the scene on the air came on
local refreshed, tries = 0, 0
local rescued                          -- { scene=, filler=, back= } the show that's being filled in for
local FILLERS = { "Weather", "PPN", "REDACTED", "AIM TV", STANDBY }

local function read_air(now)
  if now - air_at < 4 then return end
  air_at = now; air = {}
  local f = io.open(script_path() .. "air.txt", "r")
  if not f then return end
  local at = tonumber((f:read("*l") or ""):match("^time=(%d+)")) or 0
  if math.abs(now - at) < 40 then
    for line in f:lines() do
      local scene, state, quiet, patience = line:match("^(.-)|(%a+)|(%d+)|(%d+)")
      if scene then air[scene] = { up = state == "up", quiet = tonumber(quiet), patience = tonumber(patience) } end
    end
  end
  f:close()
end

local function is_down(scene) return air[scene] ~= nil and not air[scene].up end

local function refresh_page(scene)
  local src = obs.obs_get_source_by_name(scene)
  if src == nil then return end
  local items = obs.obs_scene_enum_items(obs.obs_scene_from_source(src))
  for _, item in ipairs(items or {}) do
    local x = obs.obs_sceneitem_get_source(item)
    if obs.obs_source_get_unversioned_id(x) == "browser_source" then
      local props = obs.obs_source_properties(x)
      local b = props and obs.obs_properties_get(props, "refreshnocache")
      if b then obs.obs_property_button_clicked(b, x) end
      if props then obs.obs_properties_destroy(props) end
    end
  end
  if items then obs.sceneitem_list_release(items) end
  obs.obs_source_release(src)
end

local function filler_for(scene)
  for _, s in ipairs(FILLERS) do if s ~= scene and scene_exists(s) and not is_down(s) then return s end end
end

local function fill_in(scene, now)
  local other = filler_for(scene)
  if not other then return false end
  rescued = { scene = scene, filler = other, ends = slot_ends }
  go_to(other)
  say(scene .. " isn't running, so " .. other .. " is filling in")
  return true
end

-- Returns true when it has just done something, so nothing else happens in the same second.
local function keep_picture(now)
  local here = current_scene()
  if here ~= on_scene then on_scene, since, tries, refreshed = here, now, 0, 0 end
  if rescued then
    if here ~= rescued.filler or now >= rescued.ends then rescued = nil return false end       -- changed by hand, or the next show is due
    local a = air[rescued.scene]
    if rescued.back then
      if a and a.up and a.quiet < 10 and now >= rescued.back then                              -- its page is there and talking
        local scene = rescued.scene
        rescued = nil
        go_to(scene)
        obs.timer_add(release_preload, 3000)
        say("Back to " .. scene)
        return true
      elseif now > rescued.back + 45 then end_preload(); rescued.back, rescued.again = nil, now + 30 end
    elseif a and a.up and rescued.ends - now > 60 and now >= (rescued.again or 0) then
      refresh_page(rescued.scene); preload(rescued.scene); rescued.back = now + 12
    end
    return false
  end
  local a = air[here]
  if not a then return false end
  if not a.up then
    if now - since > 8 then return fill_in(here, now) end
  elseif now - since > a.patience and a.quiet > a.patience and now - refreshed > 30 then
    if tries >= 2 then return fill_in(here, now) end
    tries, refreshed = tries + 1, now
    refresh_page(here)
    say("Reloaded the page for " .. here)
    return true
  end
  return false
end

local function start_ad(show, now)
  if not ads_on or not ads_ready or now < ads_ready + 3 or not scene_exists(AD_SCENE) then return false end
  local file = next_ad()
  if not file then return false end
  local src = obs.obs_get_source_by_name(AD_SOURCE)
  if src == nil then return false end
  last_ad = file
  local s = obs.obs_data_create()
  obs.obs_data_set_bool(s, "is_local_file", true)
  obs.obs_data_set_string(s, "local_file", ad_dir .. "/" .. file)
  obs.obs_data_set_bool(s, "looping", false)
  obs.obs_data_set_bool(s, "restart_on_activate", true)
  obs.obs_data_set_bool(s, "close_when_inactive", true)
  obs.obs_data_set_bool(s, "clear_on_media_end", false)
  obs.obs_source_update(src, s)
  obs.obs_data_release(s)
  obs.obs_source_release(src)
  ad = { show = show, started = now, gives_up = now + AD_LONGEST }
  go_to(AD_SCENE)
  say("Commercial: " .. file)
  return true
end

-- over when the video ends, when it can't be played, or when it runs too long
local function ad_over(now)
  if now >= ad.gives_up then return true end
  local src = obs.obs_get_source_by_name(AD_SOURCE)
  if src == nil then return true end
  local st = obs.obs_source_media_get_state(src)
  obs.obs_source_release(src)
  if st == obs.OBS_MEDIA_STATE_ENDED then return now > ad.started end
  if st == obs.OBS_MEDIA_STATE_PLAYING or st == obs.OBS_MEDIA_STATE_PAUSED then return false end
  if now - ad.started < 6 then return false end      -- still opening
  warn_once('Could not play "' .. tostring(last_ad) .. '". Save it as an MP4 and put it back in the folder.')
  return true
end

-- For the Control Center: what this script sees in OBS right now.
local function tell()
  local f = io.open(script_path() .. "switcher.txt", "w")
  if not f then return end
  f:write(string.format("version=%s\nfollow=%s\nheard=%s\nhold=%s\ntest=%s\nlive=%s\ntrouble=%s\nscene=%s\nmissing=%s\n", SCRIPT, tostring(follow), tostring(heard), tostring(hold), tostring(test_mode), tostring(obs.obs_frontend_streaming_active()), tostring(trouble or standing), current_scene(), table.concat(missing_scenes(), ", ")))
  f:close()
end

---------------------------------------------------------------- technical difficulties
-- Ticking the box puts the Please Stand By screen up and stops the clock. Unticking it brings back whatever is due.
-- Clicking the Stand By scene in OBS does the same, until another scene is clicked. Returns true while the screen is up.
local function stand_by(now)
  local here = current_scene()
  if here ~= STANDBY then resuming = resuming and slot_ends == 0 end
  if trouble then
    resuming = false
    if not standing then
      if scene_exists(STANDBY) then
        standing, ad, bump, rescued, want_skip = true, nil, nil, nil, false
        end_preload()
        go_to(STANDBY)
        say("Technical difficulties: the Please Stand By screen is up")
      elseif not make_standby() then
        warn_once("The Please Stand By picture isn't here. Update the TPN Control Center to get it.")
        return false
      end
    end
    return true
  end
  if here == STANDBY and not rescued and not resuming then
    if not standing then standing, ad, bump, want_skip = true, nil, nil, false; end_preload(); say("The Please Stand By screen is up") end
    return true
  end
  if standing then
    standing = false
    if not resuming and #shows > 0 then local _, _, stops = slot_at(now); slot_ends = stops end      -- another scene was clicked: leave it on until the next show
  end
  return false
end

---------------------------------------------------------------- the clock

local function start_show(show, now)
  if scene_exists(bumper) and bumper_secs > 0 and bumper ~= show.scene then
    local theme, length = theme_for(show)
    bump = { show = show, ends = now + math.max(bumper_secs, length or 0) }
    write_bumper(show, bump.ends, theme)
    end_preload()
    go_to(bumper)
    say("Up next: " .. show.title)
  else
    bump = nil
    go_to(show.scene)
    say("On air: " .. show.title)
  end
end

local function tick()
  local now = os.time()
  if now % 30 == 0 or now >= slot_ends then follow_schedule() end
  if now % 15 == 0 then tell() end
  read_air(now)
  if now % 20 == 10 and TPN.newer(now) then return end
  if stand_by(now) then return end
  if not ad and not bump and slot_ends > 0 and not want_skip and keep_picture(now) then return end
  if #shows == 0 then return end

  -- one new scene at a time, and never in the same second as a change of scene
  if now % 3 == 0 and not ad and not bump and not want_skip and slot_ends > 0 and (hold or slot_ends - now > 5) and make_missing_scene() then return end

  if ad then
    if current_scene() ~= AD_SCENE then ad = nil return end     -- someone changed the scene by hand
    if want_skip or ad_over(now) then
      local show = ad.show
      want_skip, ad = false, nil
      start_show(show, now)
    end
    return
  end

  if bump then
    if now >= bump.ends - preload_secs then preload(bump.show.scene) end
    if now >= bump.ends then
      local show = bump.show
      bump = nil
      if is_down(show.scene) and fill_in(show.scene, now) then obs.timer_add(release_preload, 3000) return end
      go_to(show.scene)
      say("On air: " .. show.title)
      obs.timer_add(release_preload, 3000)
    end
    return
  end

  local show
  if want_skip then
    -- play the next show for what is left of this slot
    want_skip = false
    local here = current_scene()
    for _ = 1, #shows do
      line = line % #shows + 1
      show = shows[line]
      if show.scene ~= here then break end
    end
  elseif now < slot_ends then
    if now % 10 == 0 and slot_ends - now > 5 then right_page() get_ads_ready(now) end
    return
  else
    if hold and not resuming then return end
    local s, _, _, key, n = slot_at(now)
    line = n
    show = voted_show(key) or s
  end

  if not scene_exists(show.scene) then
    -- try the rest of the lineup rather than going dark
    warn_once('No scene named "' .. show.scene .. '". Scene names must match the lineup exactly.')
    show = nil
    for k = 1, #shows - 1 do
      local s = shows[(line - 1 + k) % #shows + 1]
      if scene_exists(s.scene) then show = s; break end
    end
    if not show then return end          -- OBS may still be starting up
  end

  local _, _, stops = slot_at(now)
  local opening = slot_ends == 0       -- OBS just started: go straight to the show
  slot_ends = stops
  if show.scene == current_scene() then say("Staying on " .. show.title) return end
  if not opening and start_ad(show, now) then return end
  start_show(show, now)
end

function release_preload()
  obs.remove_current_callback()
  if not bump and not rescued then end_preload() end
end

---------------------------------------------------------------- the Scripts window

function script_description()
  return [[<h2>TPN Switcher</h2>
<p>Changes shows on the clock, with the Up Next screen in between.</p>
<p>It follows the TPN schedule by itself and makes a scene for every show. To run your own list for a while, untick <b>Follow the TPN schedule</b>.</p>]]
end

local function html(s) return (s:gsub("&", "&amp;"):gsub("<", "&lt;"):gsub(">", "&gt;")) end

-- what's going on, in plain words, for the top of the window
local function status()
  local out = { "<b>TPN Switcher " .. SCRIPT .. "</b>" }
  if test_mode then out[#out + 1] = "<b>Test run is on:</b> every show lasts 1 minute, and the TPN schedule is ignored."
  elseif not follow then out[#out + 1] = "Running your own list from the Lineup box."
  elseif heard then out[#out + 1] = "Following the TPN schedule."
  else out[#out + 1] = "<b>The TPN schedule isn't here yet.</b> Open the TPN Control Center and leave it running. Until then, your own list plays." end
  if trouble or standing then out[#out + 1] = "<b>The Please Stand By screen is on the air.</b> Untick Technical difficulties to bring the shows back." end
  if hold then out[#out + 1] = "<b>Hold is on,</b> so the show won't change." end
  local gone = missing_scenes()
  if #gone == 0 then out[#out + 1] = "Every show has its scene."
  else out[#out + 1] = "<b>Scenes still to make:</b> " .. html(table.concat(gone, ", ")) .. ". They're made one at a time, a few seconds apart." end
  return table.concat(out, "<br>")
end

local function today()
  if #shows == 0 then return "The lineup is empty." end
  local d, now = os.date("*t"), os.time()
  local t = os.time({ year = d.year, month = d.month, day = d.day, hour = 0 })
  local lines, day = {}, d.day
  while os.date("*t", t).day == day and #lines < 60 do
    local s, _, stops, key = slot_at(t)
    s = voted_show(key) or s
    local l = os.date("%I:%M %p", t):gsub("^0", "") .. "&nbsp;&nbsp;" .. html(s.title) .. (scene_exists(s.scene) and "" or " <i>(no scene yet)</i>")
    lines[#lines + 1] = (now >= t and now < stops) and "<b>" .. l .. " (now)</b>" or l
    t = stops
  end
  return "<b>Today</b><br>" .. table.concat(lines, "<br>")
end

function script_properties()
  local p = obs.obs_properties_create()
  follow_schedule()
  local info = obs.OBS_TEXT_INFO
  if info then obs.obs_properties_add_text(p, "say", status(), info) end
  obs.obs_properties_add_button(p, "look", "Check again", function(all)
    follow_schedule()
    obs.obs_property_set_description(obs.obs_properties_get(all, "say"), status())
    obs.obs_property_set_description(obs.obs_properties_get(all, "day"), today())
    return true
  end)
  obs.obs_properties_add_bool(p, "trouble", "Technical difficulties: show the Please Stand By screen")
  local f = obs.obs_properties_add_bool(p, "follow", "Follow the TPN schedule")
  if info then obs.obs_properties_add_text(p, "day", today(), info) end
  local own = obs.obs_properties_add_text(p, "lineup", "Your own list", obs.OBS_TEXT_MULTILINE)
  obs.obs_property_set_long_description(own, "One show per line, in order from midnight: Scene name | Title viewers see | Minutes. The list repeats to fill the day. Add | once to a line to play it only at the start of the day.")
  obs.obs_property_set_visible(own, not follow)
  obs.obs_property_set_modified_callback(f, function(all, _, set)
    local on = obs.obs_data_get_bool(set, "follow")
    if on ~= follow then script_update(set) end
    obs.obs_property_set_visible(obs.obs_properties_get(all, "lineup"), not on)
    obs.obs_property_set_description(obs.obs_properties_get(all, "say"), status())
    obs.obs_property_set_description(obs.obs_properties_get(all, "day"), today())
    return true
  end)
  obs.obs_properties_add_int(p, "block", "Minutes, if a line has none", 1, 1440, 1)
  obs.obs_properties_add_text(p, "bumper", "Up Next scene", obs.OBS_TEXT_DEFAULT)
  obs.obs_properties_add_int(p, "bumper_secs", "Up Next seconds", 0, 120, 1)
  obs.obs_properties_add_int(p, "preload_secs", "Load next show early (seconds)", 0, 60, 1)
  obs.obs_properties_add_bool(p, "ads", "Play a commercial between shows")
  obs.obs_properties_add_path(p, "ad_dir", "Commercials folder", obs.OBS_PATH_DIRECTORY, nil, nil)
  obs.obs_properties_add_bool(p, "hold", "Hold: stay on this show")
  obs.obs_properties_add_bool(p, "test", "Test run: every show lasts 1 minute")
  obs.obs_properties_add_button(p, "skip", "Next show now", function() want_skip = true; return false end)
  obs.obs_properties_add_button(p, "list", "Print today's schedule in the Script Log", function() print_schedule(); return false end)
  return p
end

function script_defaults(s)
  obs.obs_data_set_default_bool(s, "follow", true)
  obs.obs_data_set_default_string(s, "lineup", DEFAULT)
  obs.obs_data_set_default_int(s, "block", 120)
  obs.obs_data_set_default_string(s, "bumper", "Up Next")
  obs.obs_data_set_default_int(s, "bumper_secs", 10)
  obs.obs_data_set_default_int(s, "preload_secs", 6)
  obs.obs_data_set_default_bool(s, "ads", true)
  obs.obs_data_set_default_string(s, "ad_dir", ((os.getenv("USERPROFILE") or os.getenv("HOME") or ""):gsub("\\", "/")) .. "/Videos/TPN Commercials")
  obs.obs_data_set_default_bool(s, "trouble", false)
  obs.obs_data_set_default_bool(s, "hold", false)
  obs.obs_data_set_default_bool(s, "test", false)
end

function script_update(s)
  local t = obs.obs_data_get_bool(s, "test")
  if t ~= test_mode then test_mode = t; slot_ends = 0 end
  local b = obs.obs_data_get_bool(s, "trouble")
  if trouble and not b then standing, resuming, slot_ends = false, true, 0 end
  trouble = b
  shows = read_lineup(obs.obs_data_get_string(s, "lineup"))
  follow, followed = obs.obs_data_get_bool(s, "follow"), ""
  block = math.max(1, obs.obs_data_get_int(s, "block"))
  bumper = trim(obs.obs_data_get_string(s, "bumper"))
  bumper_secs = obs.obs_data_get_int(s, "bumper_secs")
  preload_secs = math.min(obs.obs_data_get_int(s, "preload_secs"), bumper_secs)
  ads_on = obs.obs_data_get_bool(s, "ads")
  ad_dir = trim(obs.obs_data_get_string(s, "ad_dir")):gsub("[/\\]+$", "")
  hold = obs.obs_data_get_bool(s, "hold")
  warned = {}
  follow_schedule()
end

function print_schedule()
  if #shows == 0 then return say("The lineup is empty.") end
  local d = os.date("*t")
  local t = os.time({ year = d.year, month = d.month, day = d.day, hour = 0 })
  local lines, day = {}, d.day
  while os.date("*t", t).day == day and #lines < 60 do
    local s, _, stops, key = slot_at(t)
    local v = voted_show(key)
    lines[#lines + 1] = os.date("%I:%M %p", t):gsub("^0", "") .. "  " .. (v and v.title .. "  (viewer vote)" or s.title)
    t = stops
  end
  say("Today on TPN\n" .. table.concat(lines, "\n"))
end

---------------------------------------------------------------- new versions of this script
-- The Control Center saves a new version over this file. OBS would only use it after a click on the round arrow, so the script
-- loads it by itself, a while before a change of show. OBS keeps calling the same few functions, and those pass it on to the newest version.
local first = TPN == nil or TPN.unloaded
TPN = first and { tried = "" } or TPN
TPN.description, TPN.properties, TPN.defaults, TPN.update = script_description, script_properties, script_defaults, script_update
TPN.version, TPN.end_preload = SCRIPT, end_preload
TPN.skip = function() want_skip = true end
TPN.calm = function(now) return slot_ends - now > 30 and not ad and not bump and not rescued and not standing and not trouble and not resuming and not preloaded and not want_skip end
TPN.keep = function() return { slot_ends = slot_ends, line = line, last_ad = last_ad, jingle = jingle, ads_ready = ads_ready, weather_turn = weather_turn } end
TPN.resume = function(k) slot_ends, line, last_ad, jingle, ads_ready, weather_turn = k.slot_ends or 0, k.line or 0, k.last_ad, k.jingle or 0, k.ads_ready, k.weather_turn or false end
TPN.beat = tick                       -- the clock of the version that's running

function TPN.newer(now)
  if not TPN.calm(now) then return false end
  local path = script_path() .. "tpn_switcher.lua"
  local f = io.open(path, "r")
  if not f then return false end
  local text = f:read("*a")
  f:close()
  local v = text:match('\nlocal SCRIPT = "([%d.]+)"')
  if not v or v == TPN.version or text == TPN.tried or not text:find("return TPN%s*$") then return false end
  TPN.tried = text
  local old, kept = {}, TPN.keep()
  for k, x in pairs(TPN) do if k ~= "before" and k ~= "tried" and k ~= "json" then old[k] = x end end
  local chunk, why = loadfile(path)
  local ok = chunk ~= nil
  if ok then ok, why = pcall(function() chunk(); TPN.settings(TPN.update); TPN.resume(kept) end) end
  if not ok then
    for k, x in pairs(old) do TPN[k] = x end
    obs.script_log(obs.LOG_WARNING, "The new version " .. v .. " didn't load, so this one carries on: " .. tostring(why))
    return false
  end
  TPN.before = old
  say("Now running version " .. v)
  return true
end

if first then
  local function fresh(s) TPN.json = obs.obs_data_get_json(s) end
  function TPN.settings(f)            -- the settings as OBS last gave them, for a version that has just been loaded
    local s = obs.obs_data_create_from_json(TPN.json or "{}")
    TPN.defaults(s); f(s); obs.obs_data_release(s)
  end
  local hotkey = obs.OBS_INVALID_HOTKEY_ID
  function script_description() return TPN.description() end
  function script_properties() return TPN.properties() end
  function script_defaults(s) TPN.defaults(s) end
  function script_update(s) fresh(s); TPN.update(s) end
  function script_load(s)
    fresh(s)
    hotkey = obs.obs_hotkey_register_frontend("tpn_next_show", "TPN: next show now", function(pressed) if pressed then TPN.skip() end end)
    local a = obs.obs_data_get_array(s, "tpn_next_show")
    obs.obs_hotkey_load(hotkey, a)
    obs.obs_data_array_release(a)
    local bad = 0
    obs.timer_add(function()
      local ok, why = pcall(TPN.beat)
      if ok then bad = 0 return end
      bad = bad + 1
      if bad < 4 then obs.script_log(obs.LOG_WARNING, "Something went wrong: " .. tostring(why)) end
      if bad == 3 and TPN.before then                                  -- a new version that doesn't work: back to the one that did
        local old, kept = TPN.before, TPN.keep()
        for k, x in pairs(old) do TPN[k] = x end
        TPN.before = nil
        pcall(TPN.resume, kept)
        obs.script_log(obs.LOG_WARNING, "Back to version " .. TPN.version)
      end
    end, 1000)
  end
  function script_save(s)
    local a = obs.obs_hotkey_save(hotkey)
    obs.obs_data_set_array(s, "tpn_next_show", a)
    obs.obs_data_array_release(a)
  end
  function script_unload() TPN.end_preload(); TPN.unloaded = true end
end
return TPN
