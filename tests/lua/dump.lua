-- Dump the lines the cliamp plugin loads for a track, as it would display them (parity tests).
-- usage: luajit dump.lua <plugin.lua> <track>  -> "N<TAB>display text" per line, or NONE
local plugin_path, track = ...
plugin = { register = function(spec) spec.config = function() return nil end; return spec end }
cliamp = { fs = {
    exists = function(path) local f = io.open(path, "r"); if f then f:close() return true end return false end,
    read = function(path) local f = assert(io.open(path, "r")); local s = f:read("*a"); f:close(); return s end },
  track = { path = function() return track end }, player = { position = function() return 0 end } }
local p = dofile(plugin_path)
p._test.load(track)
local st = p._test.state
if #st.lines == 0 then print("NONE") return end
for i, line in ipairs(st.lines) do io.write(i, "\t", p._test.display(line.text), "\n") end
