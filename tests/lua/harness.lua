-- Minimal stand-in for cliamp's plugin API, to run the lyrics visualizer offline.
local fixtures, position, track = ...
local registered
plugin = { register = function(spec) registered = spec; spec.config = function(_, key) return nil end; return spec end }
cliamp = {
    fs = {
        exists = function(path) local f = io.open(path, "r"); if f then f:close() return true end return false end,
        read = function(path) local f = assert(io.open(path, "r")); local s = f:read("*a"); f:close(); return s end,
    },
    track = { path = function() return track end },
    player = { position = function() return position end },
}
local p = dofile(fixtures .. "/../../musicctl/lyrics/cliamp_lyrics.lua")
assert(p.type == "visualizer" and p.name == "lyrics")
local t0 = os.clock()
local frame = p:render({}, 1, 9, 50)
io.write(frame, "\n")
io.stderr:write(string.format("render: %.2f ms\n", (os.clock() - t0) * 1000))
