-- musicctl lyrics: a cliamp visualizer showing synced lyrics, word by word.
--
-- Reads "<track>.words.lrc" (word timing, written by `musicctl lyrics fix`) or falls back
-- to "<track>.lrc" with word timing estimated by syllables. Press `v` in cliamp until
-- "Lyrics" appears (`V` for fullscreen). Optional config:
--   [plugins.lyrics]
--   offset = 0        # milliseconds added to the playback position
--   truecolor = true  # Catppuccin hex colours instead of the 256-colour palette
--   rtl = "kitty"     # Arabic handling: "visual" (Alacritty), "kitty", or false (Konsole/WezTerm bidi);
--                     # auto-detected from $TERM when unset

local p = plugin.register({
    name = "lyrics",
    type = "visualizer",
    version = "1.0.0",
    description = "Synced lyrics, word by word (musicctl)",
})

local ESC = string.char(27)
local RESET = ESC .. "[0m"
local BOLD = ESC .. "[1m"
local PALETTE_256 = { accent = 183, text = 189, sub = 146, dim = 103, faint = 60 }
local PALETTE_RGB = {
    accent = { 203, 166, 247 }, text = { 205, 214, 244 }, sub = { 166, 173, 200 },
    dim = { 127, 132, 156 }, faint = { 88, 91, 112 },
}
local INSTRUMENTAL = "♪  ♪  ♪"
local LAST_LINE_MS, MAX_LINE_MS = 4000, 10000

local state = { path = nil, lines = {}, estimated = false }

-- ── colours ──────────────────────────────────────────────────────────────────
local function color(name)
    if p:config("truecolor") == true or p:config("truecolor") == "true" then
        local c = PALETTE_RGB[name]
        return string.format("%s[38;2;%d;%d;%dm", ESC, c[1], c[2], c[3])
    end
    return string.format("%s[38;5;%dm", ESC, PALETTE_256[name])
end

-- ── UTF-8 helpers (Lua 5.1 has no utf8 library) ─────────────────────────────
local function ulen(s)
    local _, count = s:gsub("[^\128-\191]", "")
    return count
end

local function usub(s, first, last)
    local out, n = {}, 0
    for ch in s:gmatch("[%z\1-\127\194-\244][\128-\191]*") do
        n = n + 1
        if n > last then break end
        if n >= first then out[#out + 1] = ch end
    end
    return table.concat(out)
end

local function fit(s, width)
    if ulen(s) <= width then return s end
    return usub(s, 1, math.max(1, width - 1)) .. "…"
end

-- ── parsing ─────────────────────────────────────────────────────────────────
local function to_ms(min, sec)
    return math.floor((tonumber(min) * 60 + tonumber(sec)) * 1000 + 0.5)
end

local function syllables(word)
    local n = 0
    for _ in word:lower():gmatch("[aeiouy]+") do n = n + 1 end
    for _ in word:gmatch("[\194-\244][\128-\191]*") do n = n + 0.5 end
    return math.max(1, n)
end

local function line_text(words)
    local parts = {}
    for i, w in ipairs(words) do parts[i] = w.text end
    return (table.concat(parts):gsub("^%s+", ""):gsub("%s+$", ""))
end

local function parse_enhanced(text)
    local lines = {}
    for raw in text:gmatch("[^\n]+") do
        local min, sec, body = raw:match("^%[(%d+):(%d+%.?%d*)%](.*)$")
        if min and body:find("<") then
            local words = {}
            for wm, ws, wt in body:gmatch("<(%d+):(%d+%.?%d*)>([^<]*)") do
                words[#words + 1] = { ms = to_ms(wm, ws), text = wt }
            end
            if #words > 0 then lines[#lines + 1] = { ms = to_ms(min, sec), words = words } end
        end
    end
    table.sort(lines, function(a, b) return a.ms < b.ms end)
    for i, line in ipairs(lines) do
        local nxt = lines[i + 1]
        line.stop = nxt and nxt.ms or (line.words[#line.words].ms + 1000)
        line.text = line_text(line.words)
    end
    return lines
end

local function parse_lrc(text)
    local lines = {}
    for raw in text:gmatch("[^\n]+") do
        local body = raw:gsub("%[%d+:%d+%.?%d*%]", "")
        for min, sec in raw:gmatch("%[(%d+):(%d+%.?%d*)%]") do
            lines[#lines + 1] = { ms = to_ms(min, sec), text = (body:gsub("^%s+", ""):gsub("%s+$", "")) }
        end
    end
    table.sort(lines, function(a, b) return a.ms < b.ms end)
    return lines
end

-- Split each line's time across its words by syllable count.
local function estimate(lines)
    for i, line in ipairs(lines) do
        local nxt = lines[i + 1]
        line.stop = math.min(nxt and nxt.ms or (line.ms + LAST_LINE_MS), line.ms + MAX_LINE_MS)
        local tokens, weights, total = {}, {}, 0
        for token in line.text:gmatch("%S+%s*") do
            tokens[#tokens + 1] = token
            weights[#weights + 1] = syllables(token)
            total = total + weights[#weights]
        end
        line.words = {}
        local acc = 0
        for k, token in ipairs(tokens) do
            line.words[k] = { ms = line.ms + math.floor((line.stop - line.ms) * acc / total), text = token }
            acc = acc + weights[k]
        end
    end
    return lines
end

local function read(path)
    if not cliamp.fs.exists(path) then return nil end
    local ok, content = pcall(cliamp.fs.read, path)
    if ok and type(content) == "string" and #content > 0 then return content end
    return nil
end

-- Results are stored only once fully parsed: if cliamp cuts a slow frame short (10 ms
-- budget, e.g. a cold disk read), the next frame simply retries instead of keeping nothing.
local function load(path)
    local lines, estimated = {}, false
    if path and path ~= "" then
        local base = path:gsub("%.[^./]+$", "")
        local words = read(base .. ".words.lrc")
        if words then lines = parse_enhanced(words) end
        if #lines == 0 then
            local lrc = read(base .. ".lrc")
            if lrc then
                lines = estimate(parse_lrc(lrc))
                estimated = true
            end
        end
    end
    state.lines, state.estimated, state.path = lines, estimated, path
end


-- ── Arabic shaping & right-to-left layout ───────────────────────────────────
-- Terminals like Alacritty neither join Arabic letters nor lay text out right to left,
-- so words are shaped into presentation forms and lines are ordered visually here.
-- Mode (visual / kitty / off) follows the terminal: see rtl_mode().

-- base letter -> { isolated, final, initial, medial } (no initial/medial: joins only to the right)
local FORMS = {
    [0x0621] = { 0xFE80 }, [0x0622] = { 0xFE81, 0xFE82 }, [0x0623] = { 0xFE83, 0xFE84 },
    [0x0624] = { 0xFE85, 0xFE86 }, [0x0625] = { 0xFE87, 0xFE88 }, [0x0626] = { 0xFE89, 0xFE8A, 0xFE8B, 0xFE8C },
    [0x0627] = { 0xFE8D, 0xFE8E }, [0x0628] = { 0xFE8F, 0xFE90, 0xFE91, 0xFE92 }, [0x0629] = { 0xFE93, 0xFE94 },
    [0x062A] = { 0xFE95, 0xFE96, 0xFE97, 0xFE98 }, [0x062B] = { 0xFE99, 0xFE9A, 0xFE9B, 0xFE9C },
    [0x062C] = { 0xFE9D, 0xFE9E, 0xFE9F, 0xFEA0 }, [0x062D] = { 0xFEA1, 0xFEA2, 0xFEA3, 0xFEA4 },
    [0x062E] = { 0xFEA5, 0xFEA6, 0xFEA7, 0xFEA8 }, [0x062F] = { 0xFEA9, 0xFEAA }, [0x0630] = { 0xFEAB, 0xFEAC },
    [0x0631] = { 0xFEAD, 0xFEAE }, [0x0632] = { 0xFEAF, 0xFEB0 }, [0x0633] = { 0xFEB1, 0xFEB2, 0xFEB3, 0xFEB4 },
    [0x0634] = { 0xFEB5, 0xFEB6, 0xFEB7, 0xFEB8 }, [0x0635] = { 0xFEB9, 0xFEBA, 0xFEBB, 0xFEBC },
    [0x0636] = { 0xFEBD, 0xFEBE, 0xFEBF, 0xFEC0 }, [0x0637] = { 0xFEC1, 0xFEC2, 0xFEC3, 0xFEC4 },
    [0x0638] = { 0xFEC5, 0xFEC6, 0xFEC7, 0xFEC8 }, [0x0639] = { 0xFEC9, 0xFECA, 0xFECB, 0xFECC },
    [0x063A] = { 0xFECD, 0xFECE, 0xFECF, 0xFED0 }, [0x0641] = { 0xFED1, 0xFED2, 0xFED3, 0xFED4 },
    [0x0642] = { 0xFED5, 0xFED6, 0xFED7, 0xFED8 }, [0x0643] = { 0xFED9, 0xFEDA, 0xFEDB, 0xFEDC },
    [0x0644] = { 0xFEDD, 0xFEDE, 0xFEDF, 0xFEE0 }, [0x0645] = { 0xFEE1, 0xFEE2, 0xFEE3, 0xFEE4 },
    [0x0646] = { 0xFEE5, 0xFEE6, 0xFEE7, 0xFEE8 }, [0x0647] = { 0xFEE9, 0xFEEA, 0xFEEB, 0xFEEC },
    [0x0648] = { 0xFEED, 0xFEEE }, [0x0649] = { 0xFEEF, 0xFEF0 }, [0x064A] = { 0xFEF1, 0xFEF2, 0xFEF3, 0xFEF4 },
    [0x067E] = { 0xFB56, 0xFB57, 0xFB58, 0xFB59 }, [0x0686] = { 0xFB7A, 0xFB7B, 0xFB7C, 0xFB7D },
    [0x0698] = { 0xFB8A, 0xFB8B }, [0x06A9] = { 0xFB8E, 0xFB8F, 0xFB90, 0xFB91 },
    [0x06AF] = { 0xFB92, 0xFB93, 0xFB94, 0xFB95 }, [0x06CC] = { 0xFBFC, 0xFBFD, 0xFBFE, 0xFBFF },
    [0x06A4] = { 0xFB6A, 0xFB6B, 0xFB6C, 0xFB6D }, [0x06AD] = { 0xFBD3, 0xFBD4, 0xFBD5, 0xFBD6 },
    [0x0640] = { 0x0640, 0x0640, 0x0640, 0x0640 },
}
-- lam + alef variant -> { isolated, final }
local LAM_ALEF = { [0x0622] = { 0xFEF5, 0xFEF6 }, [0x0623] = { 0xFEF7, 0xFEF8 },
                   [0x0625] = { 0xFEF9, 0xFEFA }, [0x0627] = { 0xFEFB, 0xFEFC } }

-- Bidi mirroring: paired punctuation flips when a right-to-left run is drawn reversed.
local MIRROR = { [0x28] = 0x29, [0x29] = 0x28, [0x5B] = 0x5D, [0x5D] = 0x5B, [0x7B] = 0x7D, [0x7D] = 0x7B,
                 [0x3C] = 0x3E, [0x3E] = 0x3C, [0xAB] = 0xBB, [0xBB] = 0xAB, [0x2039] = 0x203A, [0x203A] = 0x2039 }
local function mirror(cp) return MIRROR[cp] or cp end

local function is_mark(cp) return (cp >= 0x064B and cp <= 0x065F) or cp == 0x0670 end
local function is_digit_cp(cp) return (cp >= 0x30 and cp <= 0x39) or (cp >= 0x0660 and cp <= 0x0669) or (cp >= 0x06F0 and cp <= 0x06F9) end
local function is_rtl_cp(cp)
    -- Arabic comma and number separators are punctuation, not right-to-left letters
    return ((cp >= 0x0590 and cp <= 0x08FF) or (cp >= 0xFB1D and cp <= 0xFEFC)) and not is_digit_cp(cp)
        and cp ~= 0x060C and cp ~= 0x066B and cp ~= 0x066C
end
local function joins_next(cp) local f = FORMS[cp]; return f ~= nil and f[3] ~= nil end

local function decode(s)
    local cps = {}
    for ch in s:gmatch("[%z\1-\127\194-\244][\128-\191]*") do
        local b1, n = ch:byte(1), #ch
        local cp = b1
        if n == 2 then cp = (b1 % 0x20) * 0x40 + ch:byte(2) % 0x40
        elseif n == 3 then cp = (b1 % 0x10) * 0x1000 + (ch:byte(2) % 0x40) * 0x40 + ch:byte(3) % 0x40
        elseif n == 4 then cp = (b1 % 0x08) * 0x40000 + (ch:byte(2) % 0x40) * 0x1000 + (ch:byte(3) % 0x40) * 0x40 + ch:byte(4) % 0x40 end
        cps[#cps + 1] = cp
    end
    return cps
end

local function encode(cp)
    if cp < 0x80 then return string.char(cp) end
    if cp < 0x800 then return string.char(0xC0 + math.floor(cp / 0x40), 0x80 + cp % 0x40) end
    if cp < 0x10000 then
        return string.char(0xE0 + math.floor(cp / 0x1000), 0x80 + math.floor(cp / 0x40) % 0x40, 0x80 + cp % 0x40)
    end
    return string.char(0xF0 + math.floor(cp / 0x40000), 0x80 + math.floor(cp / 0x1000) % 0x40,
        0x80 + math.floor(cp / 0x40) % 0x40, 0x80 + cp % 0x40)
end

-- Vowel marks are dropped (as musicctl's Python side does): once a line is reversed for a
-- terminal without bidi, combining marks would attach to the wrong letter.
local function strip_marks(cps)
    local out = {}
    for _, cp in ipairs(cps) do if not is_mark(cp) then out[#out + 1] = cp end end
    return out
end

local function neighbour(cps, i, step)
    local j = i + step
    while cps[j] and is_mark(cps[j]) do j = j + step end
    return cps[j]
end

-- Contextual forms and lam-alef ligatures for one word (logical order in, logical order out).
local function shape(cps)
    local out, i = {}, 1
    while i <= #cps do
        local cp = cps[i]
        local prev, nxt = neighbour(cps, i, -1), neighbour(cps, i, 1)
        local after_join = prev ~= nil and joins_next(prev)
        if cp == 0x0627 and cps[i + 1] == 0x0644 and cps[i + 2] == 0x0644 and cps[i + 3] == 0x0647
            and FORMS[cps[i + 4] or 0] == nil and not after_join then
            out[#out + 1] = 0xFDF2  -- word-final "الله" as its ligature, like arabic_reshaper
            i = i + 4
        elseif cp == 0x0644 and nxt and LAM_ALEF[nxt] then
            out[#out + 1] = LAM_ALEF[nxt][after_join and 2 or 1]
            local j = i + 1
            while is_mark(cps[j] or 0) do out[#out + 1] = cps[j]; j = j + 1 end
            i = j + 1
        else
            local f = FORMS[cp]
            if f then
                -- joins forward only if the next letter accepts a join from the right (hamza never does)
                local before_join = nxt ~= nil and FORMS[nxt] ~= nil and FORMS[nxt][2] ~= nil and joins_next(cp)
                local form = (after_join and before_join and f[4]) or (after_join and f[2]) or (before_join and f[3]) or f[1]
                out[#out + 1] = form
            else
                out[#out + 1] = cp
            end
            i = i + 1
        end
    end
    return out
end

local function direction(s)
    for _, cp in ipairs(decode(s)) do
        if is_rtl_cp(cp) and not is_mark(cp) then return "rtl" end
        if (cp >= 0x41 and cp <= 0x5A) or (cp >= 0x61 and cp <= 0x7A) or (cp >= 0xC0 and cp < 0x0590) then return "ltr" end
    end
    return nil
end

-- One word in drawing order: shaped, Arabic reversed, digit/Latin runs kept left-to-right.
local function has_rtl(s)
    for _, cp in ipairs(decode(s)) do
        if is_rtl_cp(cp) and not is_mark(cp) then return true end
    end
    return false
end

local function visual_word(word)
    if not has_rtl(word) then return word end
    local cps, runs = shape(strip_marks(decode(word))), {}
    for _, cp in ipairs(cps) do
        local ltr = is_digit_cp(cp) or (cp >= 0x41 and cp <= 0x5A) or (cp >= 0x61 and cp <= 0x7A) or (cp >= 0xC0 and cp <= 0x24F)
        local last = runs[#runs]
        if last and last.ltr == ltr then last[#last + 1] = cp else runs[#runs + 1] = { ltr = ltr, cp } end
    end
    local out = {}
    for r = #runs, 1, -1 do
        local run = runs[r]
        if run.ltr then
            for k = 1, #run do out[#out + 1] = encode(run[k]) end
        else
            for k = #run, 1, -1 do out[#out + 1] = encode(mirror(run[k])) end
        end
    end
    return table.concat(out)
end

-- A punctuation-only token inside a right-to-left run: reversed and mirrored.
local function mirrored_neutral(word)
    local cps, out = decode(word), {}
    for k = #cps, 1, -1 do out[#out + 1] = encode(mirror(cps[k])) end
    return table.concat(out)
end

-- One word of a right-to-left run for kitty: its parts in drawing order, Arabic letters in
-- reading order (kitty flips them, with the Arabic comma, question mark and digits).
local function kitty_word(word)
    local runs = {}
    for _, cp in ipairs(strip_marks(decode(word))) do
        local kind = "neutral"
        if (cp >= 0x0590 and cp <= 0x08FF) or (cp >= 0xFB1D and cp <= 0xFDFF) or (cp >= 0xFE70 and cp <= 0xFEFC) then
            kind = "rtl"
        elseif is_digit_cp(cp) or (cp >= 0x41 and cp <= 0x5A) or (cp >= 0x61 and cp <= 0x7A) or (cp >= 0xC0 and cp <= 0x24F) then
            kind = "ltr"
        end
        local last = runs[#runs]
        if last and kind ~= "neutral" and last.kind == kind then
            last.text = last.text .. encode(cp)
        else
            runs[#runs + 1] = { kind = kind, text = encode(kind == "neutral" and mirror(cp) or cp) }
        end
    end
    local out = {}
    for r = #runs, 1, -1 do out[#out + 1] = runs[r].text end
    return table.concat(out)
end

-- How the terminal treats Arabic decides how much we do ourselves:
--   "visual" (Alacritty...): no shaping/bidi at all -> shape, reverse and reorder everything here.
--   "kitty":  joins and flips the Arabic letters of each word, nothing else -> we order the
--             words, and the punctuation and digits attached to them.
--   "off":    full bidi (Konsole, WezTerm with bidi) -> pass text through.
-- Auto-detected from $TERM; override with [plugins.lyrics] rtl = "visual" | "kitty" | false.
local function rtl_mode()
    local v = p:config("rtl")
    if v == false or v == "false" or v == "off" then return "off" end
    if v == "visual" or v == "kitty" then return v end
    local getenv = os and os.getenv
    if getenv and getenv("TERM") == "xterm-kitty" then return "kitty" end
    return "visual"
end

-- Words of a line in drawing order for `mode`: { index, text, rtl } (rtl = fill from the right).
local function visual_order(words, mode)
    local base = direction(table.concat(words, " ")) or "ltr"
    local runs = {}
    for idx, word in ipairs(words) do
        local last = runs[#runs]
        local dir = direction(word) or (last and last.dir) or base  -- digits/punctuation continue their run
        if last and last.dir == dir then last[#last + 1] = idx else runs[#runs + 1] = { dir = dir, idx } end
    end
    local order, out = {}, {}
    for r = 1, #runs do order[r] = runs[base == "rtl" and (#runs - r + 1) or r] end
    for _, run in ipairs(order) do
        local first, last, step = 1, #run, 1
        if run.dir == "rtl" then first, last, step = #run, 1, -1 end
        for k = first, last, step do
            local word = words[run[k]]
            if mode == "kitty" then
                local rtl = run.dir == "rtl"
                out[#out + 1] = { index = run[k], text = rtl and kitty_word(word) or word, rtl = rtl }
            else
                local text = (run.dir == "rtl" and direction(word) == nil) and mirrored_neutral(word) or visual_word(word)
                out[#out + 1] = { index = run[k], text = text, rtl = run.dir == "rtl" }
            end
        end
    end
    return out
end

local function display(text)
    local mode = rtl_mode()
    if mode == "off" or not has_rtl(text) then return text end
    local words = {}
    for w in text:gmatch("%S+") do words[#words + 1] = w end
    local parts = {}
    for i, t in ipairs(visual_order(words, mode)) do parts[i] = t.text end
    return table.concat(parts, " ")
end

-- ── rendering ───────────────────────────────────────────────────────────────
local function current_index(lines, ms)
    local idx = 0
    for i, line in ipairs(lines) do
        if line.ms <= ms then idx = i else break end
    end
    return idx
end

local function centered(text, cols, style)
    text = fit(text, cols - 2)
    local pad = math.max(0, math.floor((cols - ulen(text)) / 2))
    return string.rep(" ", pad) .. style .. text .. RESET
end

local function karaoke(line, ms, cols)
    local shown = display(line.text)
    if line.text == "" then return centered(INSTRUMENTAL, cols, BOLD .. color("accent")) end
    if ulen(shown) > cols - 2 then return centered(shown, cols, BOLD .. color("accent")) end
    local words = {}
    for i, w in ipairs(line.words) do words[i] = (w.text:gsub("^%s+", ""):gsub("%s+$", "")) end
    local tokens
    local mode = rtl_mode()
    if mode ~= "off" and has_rtl(line.text) then
        tokens = visual_order(words, mode)
    else
        tokens = {}
        for i, w in ipairs(words) do tokens[i] = { index = i, text = w, rtl = false } end
    end
    local width = #tokens - 1
    for _, t in ipairs(tokens) do width = width + ulen(t.text) end
    local out = { string.rep(" ", math.max(0, math.floor((cols - width) / 2))), BOLD }
    for n, t in ipairs(tokens) do
        local word = line.words[t.index]
        local nxt = line.words[t.index + 1]
        local stop = nxt and nxt.ms or line.stop
        local len = ulen(t.text)
        if ms >= stop then
            out[#out + 1] = color("accent") .. t.text
        elseif ms >= word.ms then
            local split = math.floor(len * (ms - word.ms) / math.max(1, stop - word.ms) + 0.5)
            if t.rtl then
                out[#out + 1] = color("text") .. usub(t.text, 1, len - split) .. color("accent") .. usub(t.text, len - split + 1, len)
            else
                out[#out + 1] = color("accent") .. usub(t.text, 1, split) .. color("text") .. usub(t.text, split + 1, len)
            end
        else
            out[#out + 1] = color("text") .. t.text
        end
        if n < #tokens then out[#out + 1] = " " end
    end
    out[#out + 1] = RESET
    return table.concat(out)
end

local function context_style(distance)
    if distance < 0 then return color(distance == -1 and "dim" or "faint") end
    return color(distance == 1 and "sub" or "dim")
end

function p:render(bands, frame, rows, cols)
    local path = cliamp.track.path()
    if path ~= state.path then load(path) end
    local out = {}
    if #state.lines == 0 then
        for r = 1, rows do out[r] = "" end
        out[math.max(1, math.floor(rows / 2))] = centered("No synced lyrics — run: musicctl lyrics fix", cols, color("dim"))
        return table.concat(out, "\n")
    end
    local ms = math.floor(cliamp.player.position() * 1000) + (tonumber(p:config("offset")) or 0)
    local idx = current_index(state.lines, ms)
    local middle = math.floor((rows + 1) / 2)
    for r = 1, rows do
        local i = idx + (r - middle)
        local line = state.lines[i]
        if r == middle and idx > 0 then
            out[r] = karaoke(state.lines[idx], ms, cols)
        elseif r == middle and idx == 0 then
            out[r] = centered("·  ·  ·", cols, color("dim"))
        elseif line then
            out[r] = centered(line.text ~= "" and display(line.text) or INSTRUMENTAL, cols, context_style(r - middle))
        else
            out[r] = ""
        end
    end
    if state.estimated and rows > 4 then
        out[rows] = centered("(word timing estimated)", cols, color("faint"))
    end
    return table.concat(out, "\n")
end

-- Internals exposed for musicctl's tests (tests/lua/harness.lua); unused by cliamp.
p._test = { load = load, state = state, display = display }

return p
