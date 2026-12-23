-- Runs inside mpv: begins at the second where the list is to go on, and keeps in MUSICCTL_LAST_PLAYED
-- the playlist, which song plays and how far it is. MUSICCTL_PLACE is the list to begin with, in the
-- same form (see last_played.py).
--
-- What mpv's playlist does not say is in the property user-data/musicctl, which queue.py changes: the ids
-- in the original order, the songs that the user added, the shuffle mode and where the list came from.
-- user-data/musicctl-version changes with every change of the playlist, of that or of its repetition.
local mp = require "mp"
local utils = require "mp.utils"

local WINDOWS = package.config:sub(1, 1) == "\\"
local NAME = WINDOWS and "([^/\\]*)%.[^./\\]*$" or "([^/]*)%.[^./]*$"

local target = os.getenv("MUSICCTL_LAST_PLAYED")
local source = io.open(os.getenv("MUSICCTL_PLACE") or "", "r")
local place = source and utils.parse_json(source:read("*a"))
if source then source:close() end
if not (target and place) then return end

-- mpv has given the songs ids of its own.
local ids, durations = {}, {}
for i, song in ipairs(place.songs) do
    ids[song.id] = mp.get_property_number("playlist/" .. (i - 1) .. "/id")
    durations[song.path] = song.duration
end
local modes = { order = {}, added = {}, shuffle = place.shuffle, source = place.source }
for _, id in ipairs(place.order) do table.insert(modes.order, ids[id]) end
for id, where in pairs(place.added) do modes.added[tostring(ids[tonumber(id)])] = where end
mp.set_property_native("user-data/musicctl", modes)

-- On Windows a file cannot be replaced, nor deleted or renamed in the moment in which musicctl or a virus
-- scanner reads it.
local function replace(unfinished)
    local deadline = mp.get_time() + 1
    while not os.rename(unfinished, target) do
        if not WINDOWS or mp.get_time() > deadline then return false end
        os.remove(target)
    end
    return true
end

local songs, position = 0, 0
local function save(at, seconds)
    local saved = mp.get_property_native("user-data/musicctl") or modes
    saved.songs, saved.position, saved.seconds = {}, at, seconds
    for i, entry in ipairs(mp.get_property_native("playlist") or {}) do
        local label = entry.title or entry.filename:match(NAME) or entry.filename
        local duration = durations[entry.filename] or 0
        saved.songs[i] = { id = entry.id, path = entry.filename, label = label, duration = duration }
    end
    if #saved.songs == 0 then return end
    local text = utils.format_json(saved)
    local unfinished = target .. ".mpv.tmp"
    local file = text and io.open(unfinished, "w")
    local written = file and file:write(text)
    if file then written = file:close() and written end
    if not (written and replace(unfinished)) then
        mp.msg.warn("Where the music stopped is not saved: cannot write " .. target)
    end
end

local function save_now()
    position = mp.get_property_number("playlist-pos", -1) + 1
    songs = mp.get_property_number("playlist-count", 0)
    local duration = mp.get_property_number("duration")
    if duration then durations[mp.get_property("path", "")] = math.floor(duration + 0.5) end
    if position > 0 then save(position, mp.get_property_number("time-pos", 0)) end
end

local start = place.seconds
mp.add_hook("on_load", 50, function()
    if start > 0 then mp.set_property("file-local-options/start", tostring(start)) end
    start = 0
end)
mp.register_event("file-loaded", save_now)
mp.add_hook("on_unload", 50, save_now)
mp.observe_property("pause", "bool", function(_, paused)
    if paused then save_now() end
end)
mp.register_event("end-file", function(event)
    -- After the last song the list begins again; if mpv repeats it, the next file is saved anyway.
    -- The properties are those of the next moment by now.
    if event.reason == "eof" and position == songs then save(1, 0) end
end)

-- Different from that of the player before.
local version = utils.getpid() * 100000
local function changed()
    version = version + 1
    mp.set_property_native("user-data/musicctl-version", version)
    save_now()
end
local soon = mp.add_timeout(0.1, changed)
local function wait() -- one change of the order is many moves
    soon:kill()
    soon:resume()
end
mp.observe_property("playlist", "none", wait)
mp.observe_property("loop-playlist", "none", wait) -- it decides what comes after the last song
mp.observe_property("user-data/musicctl", "none", wait)
