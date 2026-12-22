-- Runs inside mpv: begins at the second where the list is to go on, and keeps in MUSICCTL_LAST_PLAYED
-- which song plays and how far it is. MUSICCTL_PLACE is the file with the list (see last_played.py).
local mp = require "mp"
local utils = require "mp.utils"

local target = os.getenv("MUSICCTL_LAST_PLAYED")
local source = io.open(os.getenv("MUSICCTL_PLACE") or "", "r")
local place = source and utils.parse_json(source:read("*a"))
if source then source:close() end
if not (target and place) then return end

local function save(position, seconds)
    place.position, place.seconds = position, seconds
    local text = utils.format_json(place)
    local unfinished = target .. ".mpv.tmp"
    local file = text and io.open(unfinished, "w")
    local written = file and file:write(text)
    if file then written = file:close() and written end
    if not (written and os.rename(unfinished, target)) then
        mp.msg.warn("Where the music stopped is not saved: cannot write " .. target)
    end
end

-- shortcut: the position counts in the list as it was given, right until something reorders mpv's
-- playlist while it plays. Then save the list from mpv's `playlist` property too.
local songs = 0
local function save_now()
    local index = mp.get_property_number("playlist-pos", -1)
    songs = mp.get_property_number("playlist-count", 0)
    if index >= 0 then save(index + 1, mp.get_property_number("time-pos", 0)) end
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
    if event.reason == "eof" and place.position == songs then save(1, 0) end
end)
