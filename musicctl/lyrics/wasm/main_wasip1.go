package main

import (
	"encoding/json"
	"fmt"
	"math"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"unicode"
	"unicode/utf8"

	cliamp "example.org/guest/sdk"
)

const (
	esc          = "\x1b"
	reset        = esc + "[0m"
	bold         = esc + "[1m"
	instrumental = "♪  ♪  ♪"
	lastLineMS   = 4000
	maxLineMS    = 10000
)

var palette256 = map[string]int{
	"accent": 183,
	"text":   189,
	"sub":    146,
	"dim":    103,
	"faint":  60,
}

var paletteRGB = map[string][3]int{
	"accent": {203, 166, 247},
	"text":   {205, 214, 244},
	"sub":    {166, 173, 200},
	"dim":    {127, 132, 156},
	"faint":  {88, 91, 112},
}

type wordToken struct {
	ms   int
	text string
}

type lyricLine struct {
	ms    int
	stop  int
	text  string
	words []wordToken
}

var state struct {
	path      string
	lines     []lyricLine
	estimated bool
	truecolor bool
	offsetMS  int
	rtlMode   string
	cfgLoaded bool
}

func main() {}

func init() {
	cliamp.Handle = handle
	cliamp.Render = render
}

func loadConfig() {
	var cfg map[string]any
	if err := cliamp.Call("config", nil, &cfg); err != nil {
		state.rtlMode = detectRTL("")
		state.cfgLoaded = true
		return
	}
	if v, ok := cfg["truecolor"]; ok {
		switch tv := v.(type) {
		case bool:
			state.truecolor = tv
		case string:
			state.truecolor = strings.EqualFold(tv, "true")
		}
	}
	if v, ok := cfg["offset"]; ok {
		switch ov := v.(type) {
		case float64:
			state.offsetMS = int(ov)
		case string:
			if n, err := strconv.Atoi(strings.TrimSpace(ov)); err == nil {
				state.offsetMS = n
			}
		}
	}
	if v, ok := cfg["rtl"]; ok {
		switch rv := v.(type) {
		case bool:
			if !rv {
				state.rtlMode = "off"
			}
		case string:
			state.rtlMode = detectRTL(rv)
		}
	}
	if state.rtlMode == "" {
		state.rtlMode = detectRTL("")
	}
	state.cfgLoaded = true
}

func detectRTL(val string) string {
	switch strings.ToLower(strings.TrimSpace(val)) {
	case "false", "off":
		return "off"
	case "kitty":
		return "kitty"
	}
	return "visual" // cliamp gives plugins no environment, so $TERM cannot be checked here
}

func handle(method string, params json.RawMessage) (any, error) {
	if !state.cfgLoaded {
		loadConfig()
	}
	switch method {
	case "app.start":
		var tr struct {
			Path string `json:"path"`
		}
		if err := cliamp.Call("track.get", nil, &tr); err == nil && tr.Path != "" {
			loadLyrics(tr.Path)
		}
	case "track.change":
		var tr struct {
			Path string `json:"path"`
		}
		if err := json.Unmarshal(params, &tr); err == nil && tr.Path != "" {
			loadLyrics(tr.Path)
		}
	case "playback.state":
		var st struct {
			Track struct {
				Path string `json:"path"`
			} `json:"track"`
		}
		if err := json.Unmarshal(params, &st); err == nil && st.Track.Path != "" && st.Track.Path != state.path {
			loadLyrics(st.Track.Path)
		}
	}
	return nil, nil
}

func colorCode(name string) string {
	if state.truecolor {
		c := paletteRGB[name]
		return fmt.Sprintf("%s[38;2;%d;%d;%dm", esc, c[0], c[1], c[2])
	}
	return fmt.Sprintf("%s[38;5;%dm", esc, palette256[name])
}

// ── UTF-8 helpers ────────────────────────────────────────────────────────────

func ulen(s string) int {
	return utf8.RuneCountInString(s)
}

func usub(s string, first, last int) string {
	if first > last || last < 1 {
		return ""
	}
	runes := []rune(s)
	n := len(runes)
	if first < 1 {
		first = 1
	}
	if last > n {
		last = n
	}
	if first > n {
		return ""
	}
	return string(runes[first-1 : last])
}

func fit(s string, width int) string {
	if width <= 0 {
		return ""
	}
	if ulen(s) <= width {
		return s
	}
	return usub(s, 1, max(1, width-1)) + "…"
}

// ── Parsing ──────────────────────────────────────────────────────────────────

var (
	reEnhancedLine = regexp.MustCompile(`^\[(\d+):(\d+\.?\d*)\](.*)$`)
	reEnhancedWord = regexp.MustCompile(`<(\d+):(\d+\.?\d*)>([^<]*)`)
	reLrcTag       = regexp.MustCompile(`\[(\d+):(\d+\.?\d*)\]`)
	reVowelRun     = regexp.MustCompile(`[aeiouy]+`)
)

func toMS(minStr, secStr string) int {
	m, _ := strconv.Atoi(minStr)
	s, _ := strconv.ParseFloat(secStr, 64)
	return int(math.Floor((float64(m)*60.0+s)*1000.0 + 0.5))
}

func syllables(word string) float64 {
	lower := strings.ToLower(word)
	n := float64(len(reVowelRun.FindAllStringIndex(lower, -1)))
	for _, r := range word {
		if r >= 0x80 {
			n += 0.5
		}
	}
	if n < 1 {
		return 1
	}
	return n
}

func lineText(words []wordToken) string {
	var b strings.Builder
	for _, w := range words {
		b.WriteString(w.text)
	}
	return strings.TrimSpace(b.String())
}

func parseEnhanced(text string) []lyricLine {
	var lines []lyricLine
	for _, raw := range strings.Split(text, "\n") {
		raw = strings.TrimRight(raw, "\r")
		m := reEnhancedLine.FindStringSubmatch(raw)
		if m == nil || !strings.Contains(m[3], "<") {
			continue
		}
		matches := reEnhancedWord.FindAllStringSubmatch(m[3], -1)
		if len(matches) == 0 {
			continue
		}
		words := make([]wordToken, 0, len(matches))
		for _, wm := range matches {
			words = append(words, wordToken{ms: toMS(wm[1], wm[2]), text: wm[3]})
		}
		lines = append(lines, lyricLine{
			ms:    toMS(m[1], m[2]),
			words: words,
		})
	}
	sort.SliceStable(lines, func(i, j int) bool { return lines[i].ms < lines[j].ms })
	for i := range lines {
		if i+1 < len(lines) {
			lines[i].stop = lines[i+1].ms
		} else {
			w := lines[i].words
			lines[i].stop = w[len(w)-1].ms + 1000
		}
		lines[i].text = lineText(lines[i].words)
	}
	return lines
}

func parseLRC(text string) []lyricLine {
	var lines []lyricLine
	for _, raw := range strings.Split(text, "\n") {
		raw = strings.TrimRight(raw, "\r")
		tags := reLrcTag.FindAllStringSubmatch(raw, -1)
		if len(tags) == 0 {
			continue
		}
		body := strings.TrimSpace(reLrcTag.ReplaceAllString(raw, ""))
		for _, t := range tags {
			lines = append(lines, lyricLine{ms: toMS(t[1], t[2]), text: body})
		}
	}
	sort.SliceStable(lines, func(i, j int) bool { return lines[i].ms < lines[j].ms })
	return lines
}

func estimate(lines []lyricLine) []lyricLine {
	for i := range lines {
		stop := lines[i].ms + lastLineMS
		if i+1 < len(lines) {
			stop = lines[i+1].ms
		}
		if stop > lines[i].ms+maxLineMS {
			stop = lines[i].ms + maxLineMS
		}
		lines[i].stop = stop

		tokens := strings.Fields(lines[i].text)
		if len(tokens) == 0 {
			continue
		}
		weights := make([]float64, len(tokens))
		total := 0.0
		for k, tok := range tokens {
			w := syllables(tok)
			weights[k] = w
			total += w
		}
		lines[i].words = make([]wordToken, len(tokens))
		acc := 0.0
		span := float64(stop - lines[i].ms)
		for k, tok := range tokens {
			lines[i].words[k] = wordToken{
				ms:   lines[i].ms + int(math.Floor(span*acc/total)),
				text: tok,
			}
			acc += weights[k]
		}
	}
	return lines
}

func readFile(path string) string {
	var exists bool
	if err := cliamp.Call("fs.exists", map[string]string{"path": path}, &exists); err != nil || !exists {
		return ""
	}
	var content string
	if err := cliamp.Call("fs.read", map[string]string{"path": path}, &content); err != nil {
		return ""
	}
	return content
}

func loadLyrics(path string) {
	var lines []lyricLine
	estimated := false
	if path != "" {
		base := path
		if dot := strings.LastIndex(path, "."); dot > strings.LastIndex(path, "/") {
			base = path[:dot]
		}
		if words := readFile(base + ".words.lrc"); words != "" {
			lines = parseEnhanced(words)
		}
		if len(lines) == 0 {
			if lrc := readFile(base + ".lrc"); lrc != "" {
				lines = estimate(parseLRC(lrc))
				estimated = true
			}
		}
	}
	state.lines = lines
	state.estimated = estimated
	state.path = path
}

// ── Arabic shaping & RTL layout ──────────────────────────────────────────────

var forms = map[rune][4]rune{
	0x0621: {0xFE80, 0, 0, 0},
	0x0622: {0xFE81, 0xFE82, 0, 0},
	0x0623: {0xFE83, 0xFE84, 0, 0},
	0x0624: {0xFE85, 0xFE86, 0, 0},
	0x0625: {0xFE87, 0xFE88, 0, 0},
	0x0626: {0xFE89, 0xFE8A, 0xFE8B, 0xFE8C},
	0x0627: {0xFE8D, 0xFE8E, 0, 0},
	0x0628: {0xFE8F, 0xFE90, 0xFE91, 0xFE92},
	0x0629: {0xFE93, 0xFE94, 0, 0},
	0x062A: {0xFE95, 0xFE96, 0xFE97, 0xFE98},
	0x062B: {0xFE99, 0xFE9A, 0xFE9B, 0xFE9C},
	0x062C: {0xFE9D, 0xFE9E, 0xFE9F, 0xFEA0},
	0x062D: {0xFEA1, 0xFEA2, 0xFEA3, 0xFEA4},
	0x062E: {0xFEA5, 0xFEA6, 0xFEA7, 0xFEA8},
	0x062F: {0xFEA9, 0xFEAA, 0, 0},
	0x0630: {0xFEAB, 0xFEAC, 0, 0},
	0x0631: {0xFEAD, 0xFEAE, 0, 0},
	0x0632: {0xFEAF, 0xFEB0, 0, 0},
	0x0633: {0xFEB1, 0xFEB2, 0xFEB3, 0xFEB4},
	0x0634: {0xFEB5, 0xFEB6, 0xFEB7, 0xFEB8},
	0x0635: {0xFEB9, 0xFEBA, 0xFEBB, 0xFEBC},
	0x0636: {0xFEBD, 0xFEBE, 0xFEBF, 0xFEC0},
	0x0637: {0xFEC1, 0xFEC2, 0xFEC3, 0xFEC4},
	0x0638: {0xFEC5, 0xFEC6, 0xFEC7, 0xFEC8},
	0x0639: {0xFEC9, 0xFECA, 0xFECB, 0xFECC},
	0x063A: {0xFECD, 0xFECE, 0xFECF, 0xFED0},
	0x0641: {0xFED1, 0xFED2, 0xFED3, 0xFED4},
	0x0642: {0xFED5, 0xFED6, 0xFED7, 0xFED8},
	0x0643: {0xFED9, 0xFEDA, 0xFEDB, 0xFEDC},
	0x0644: {0xFEDD, 0xFEDE, 0xFEDF, 0xFEE0},
	0x0645: {0xFEE1, 0xFEE2, 0xFEE3, 0xFEE4},
	0x0646: {0xFEE5, 0xFEE6, 0xFEE7, 0xFEE8},
	0x0647: {0xFEE9, 0xFEEA, 0xFEEB, 0xFEEC},
	0x0648: {0xFEED, 0xFEEE, 0, 0},
	0x0649: {0xFEEF, 0xFEF0, 0, 0},
	0x064A: {0xFEF1, 0xFEF2, 0xFEF3, 0xFEF4},
	0x067E: {0xFB56, 0xFB57, 0xFB58, 0xFB59},
	0x0686: {0xFB7A, 0xFB7B, 0xFB7C, 0xFB7D},
	0x0698: {0xFB8A, 0xFB8B, 0, 0},
	0x06A9: {0xFB8E, 0xFB8F, 0xFB90, 0xFB91},
	0x06AF: {0xFB92, 0xFB93, 0xFB94, 0xFB95},
	0x06CC: {0xFBFC, 0xFBFD, 0xFBFE, 0xFBFF},
	0x06A4: {0xFB6A, 0xFB6B, 0xFB6C, 0xFB6D},
	0x06AD: {0xFBD3, 0xFBD4, 0xFBD5, 0xFBD6},
	0x0640: {0x0640, 0x0640, 0x0640, 0x0640},
}

var lamAlef = map[rune][2]rune{
	0x0622: {0xFEF5, 0xFEF6},
	0x0623: {0xFEF7, 0xFEF8},
	0x0625: {0xFEF9, 0xFEFA},
	0x0627: {0xFEFB, 0xFEFC},
}

var mirrorMap = map[rune]rune{
	'(': ')', ')': '(', '[': ']', ']': '[', '{': '}', '}': '{',
	'<': '>', '>': '<', 0xAB: 0xBB, 0xBB: 0xAB, 0x2039: 0x203A, 0x203A: 0x2039,
}

func mirrorRune(cp rune) rune {
	if m, ok := mirrorMap[cp]; ok {
		return m
	}
	return cp
}

func isMark(cp rune) bool {
	return (cp >= 0x064B && cp <= 0x065F) || cp == 0x0670
}

func isDigitCP(cp rune) bool {
	return (cp >= '0' && cp <= '9') || (cp >= 0x0660 && cp <= 0x0669) || (cp >= 0x06F0 && cp <= 0x06F9)
}

func isRTLCP(cp rune) bool {
	return ((cp >= 0x0590 && cp <= 0x08FF) || (cp >= 0xFB1D && cp <= 0xFEFC)) &&
		!isDigitCP(cp) && cp != 0x060C && cp != 0x066B && cp != 0x066C
}

func joinsNext(cp rune) bool {
	f, ok := forms[cp]
	return ok && f[2] != 0
}

func stripMarks(cps []rune) []rune {
	out := make([]rune, 0, len(cps))
	for _, cp := range cps {
		if !isMark(cp) {
			out = append(out, cp)
		}
	}
	return out
}

func neighbour(cps []rune, i, step int) (rune, bool) {
	j := i + step
	for j >= 0 && j < len(cps) && isMark(cps[j]) {
		j += step
	}
	if j >= 0 && j < len(cps) {
		return cps[j], true
	}
	return 0, false
}

func shape(cps []rune) []rune {
	out := make([]rune, 0, len(cps))
	i := 0
	for i < len(cps) {
		cp := cps[i]
		prev, hasPrev := neighbour(cps, i, -1)
		nxt, hasNxt := neighbour(cps, i, 1)
		afterJoin := hasPrev && joinsNext(prev)
		var next4 rune
		if i+4 < len(cps) {
			next4 = cps[i+4]
		}
		_, hasNext4Form := forms[next4]
		if i+3 < len(cps) && cp == 0x0627 && cps[i+1] == 0x0644 && cps[i+2] == 0x0644 && cps[i+3] == 0x0647 &&
			!hasNext4Form && !afterJoin {
			out = append(out, 0xFDF2)
			i += 4
			continue
		}
		if cp == 0x0644 && hasNxt {
			if la, ok := lamAlef[nxt]; ok {
				if afterJoin {
					out = append(out, la[1])
				} else {
					out = append(out, la[0])
				}
				j := i + 1
				for j < len(cps) && isMark(cps[j]) {
					out = append(out, cps[j])
					j++
				}
				i = j + 1
				continue
			}
		}
		if f, ok := forms[cp]; ok {
			nxtForm, nxtOk := forms[nxt]
			beforeJoin := hasNxt && nxtOk && nxtForm[1] != 0 && joinsNext(cp)
			var form rune
			if afterJoin && beforeJoin && f[3] != 0 {
				form = f[3]
			} else if afterJoin && f[1] != 0 {
				form = f[1]
			} else if beforeJoin && f[2] != 0 {
				form = f[2]
			} else {
				form = f[0]
			}
			out = append(out, form)
		} else {
			out = append(out, cp)
		}
		i++
	}
	return out
}

func direction(s string) string {
	for _, cp := range s {
		if isRTLCP(cp) && !isMark(cp) {
			return "rtl"
		}
		if (cp >= 'A' && cp <= 'Z') || (cp >= 'a' && cp <= 'z') || (cp >= 0xC0 && cp < 0x0590 && unicode.IsLetter(cp)) {
			return "ltr"
		}
	}
	return ""
}

func hasRTL(s string) bool {
	for _, cp := range s {
		if isRTLCP(cp) && !isMark(cp) {
			return true
		}
	}
	return false
}

func visualWord(word string) string {
	if !hasRTL(word) {
		return word
	}
	cps := shape(stripMarks([]rune(word)))
	type run struct {
		ltr bool
		cps []rune
	}
	var runs []run
	for _, cp := range cps {
		ltr := isDigitCP(cp) || isLatin(cp)
		if len(runs) > 0 && runs[len(runs)-1].ltr == ltr {
			runs[len(runs)-1].cps = append(runs[len(runs)-1].cps, cp)
		} else {
			runs = append(runs, run{ltr: ltr, cps: []rune{cp}})
		}
	}
	var out strings.Builder
	for r := len(runs) - 1; r >= 0; r-- {
		rn := runs[r]
		if rn.ltr {
			for _, cp := range rn.cps {
				out.WriteRune(cp)
			}
		} else {
			for k := len(rn.cps) - 1; k >= 0; k-- {
				out.WriteRune(mirrorRune(rn.cps[k]))
			}
		}
	}
	return out.String()
}

func mirroredNeutral(word string) string {
	cps := []rune(word)
	var out strings.Builder
	for k := len(cps) - 1; k >= 0; k-- {
		out.WriteRune(mirrorRune(cps[k]))
	}
	return out.String()
}

func isLatin(cp rune) bool {
	return (cp >= 'A' && cp <= 'Z') || (cp >= 'a' && cp <= 'z') || (cp >= 0xC0 && cp <= 0x24F)
}

// kittyWord is one word of a right-to-left run for kitty: its parts in drawing order, Arabic
// letters in reading order (kitty flips them, with the Arabic comma, question mark and digits).
func kittyWord(word string) string {
	out, last := "", ""
	end := 0 // bytes of the first part of out, which the next character of the same kind joins
	for _, cp := range stripMarks([]rune(word)) {
		kind := "neutral"
		if (cp >= 0x0590 && cp <= 0x08FF) || (cp >= 0xFB1D && cp <= 0xFDFF) || (cp >= 0xFE70 && cp <= 0xFEFC) {
			kind = "rtl"
		} else if isDigitCP(cp) || isLatin(cp) {
			kind = "ltr"
		} else {
			cp = mirrorRune(cp)
		}
		if kind == "neutral" || kind != last {
			end = 0
		}
		out = out[:end] + string(cp) + out[end:]
		end += utf8.RuneLen(cp)
		last = kind
	}
	return out
}

type orderedToken struct {
	index int
	text  string
	rtl   bool
}

func visualOrder(words []string, mode string) []orderedToken {
	base := direction(strings.Join(words, " "))
	if base == "" {
		base = "ltr"
	}
	type run struct {
		dir string
		idx []int
	}
	var runs []run
	for idx, w := range words {
		dir := direction(w)
		if dir == "" {
			if len(runs) > 0 {
				dir = runs[len(runs)-1].dir
			} else {
				dir = base
			}
		}
		if len(runs) > 0 && runs[len(runs)-1].dir == dir {
			runs[len(runs)-1].idx = append(runs[len(runs)-1].idx, idx)
		} else {
			runs = append(runs, run{dir: dir, idx: []int{idx}})
		}
	}
	out := make([]orderedToken, 0, len(words))
	for r := range runs {
		rn := runs[r]
		if base == "rtl" {
			rn = runs[len(runs)-1-r]
		}
		first, last, step := 0, len(rn.idx)-1, 1
		if rn.dir == "rtl" {
			first, last, step = len(rn.idx)-1, 0, -1
		}
		for k := first; ; k += step {
			wIdx := rn.idx[k]
			text := words[wIdx]
			rtl := rn.dir == "rtl"
			switch {
			case mode == "kitty" && rtl:
				text = kittyWord(text)
			case mode == "kitty":
			case rtl && direction(text) == "":
				text = mirroredNeutral(text)
			default:
				text = visualWord(text)
			}
			out = append(out, orderedToken{index: wIdx, text: text, rtl: rtl})
			if k == last {
				break
			}
		}
	}
	return out
}

func display(text string) string {
	mode := state.rtlMode
	if mode == "off" || !hasRTL(text) {
		return text
	}
	words := strings.Fields(text)
	ordered := visualOrder(words, mode)
	parts := make([]string, len(ordered))
	for i, t := range ordered {
		parts[i] = t.text
	}
	return strings.Join(parts, " ")
}

// ── Rendering ────────────────────────────────────────────────────────────────

func currentIndex(lines []lyricLine, ms int) int {
	idx := -1
	for i, line := range lines {
		if line.ms <= ms {
			idx = i
		} else {
			break
		}
	}
	return idx
}

func centered(text string, cols int, style string) string {
	text = fit(text, cols-2)
	pad := max(0, (cols-ulen(text))/2)
	return strings.Repeat(" ", pad) + style + text + reset
}

func karaoke(line lyricLine, ms, cols int) string {
	if line.text == "" {
		return centered(instrumental, cols, bold+colorCode("accent"))
	}
	shown := display(line.text)
	if ulen(shown) > cols-2 {
		return centered(shown, cols, bold+colorCode("accent"))
	}
	words := make([]string, len(line.words))
	for i, w := range line.words {
		words[i] = strings.TrimSpace(w.text)
	}
	var tokens []orderedToken
	mode := state.rtlMode
	if mode != "off" && hasRTL(line.text) {
		tokens = visualOrder(words, mode)
	} else {
		tokens = make([]orderedToken, len(words))
		for i, w := range words {
			tokens[i] = orderedToken{index: i, text: w, rtl: false}
		}
	}
	width := max(0, len(tokens)-1)
	for _, t := range tokens {
		width += ulen(t.text)
	}
	var b strings.Builder
	b.WriteString(strings.Repeat(" ", max(0, (cols-width)/2)))
	b.WriteString(bold)
	for n, t := range tokens {
		word := line.words[t.index]
		stop := line.stop
		if t.index+1 < len(line.words) {
			stop = line.words[t.index+1].ms
		}
		length := ulen(t.text)
		if ms >= stop {
			b.WriteString(colorCode("accent"))
			b.WriteString(t.text)
		} else if ms >= word.ms {
			span := max(1, stop-word.ms)
			split := int(math.Floor(float64(length)*float64(ms-word.ms)/float64(span) + 0.5))
			if t.rtl {
				b.WriteString(colorCode("text"))
				b.WriteString(usub(t.text, 1, length-split))
				b.WriteString(colorCode("accent"))
				b.WriteString(usub(t.text, length-split+1, length))
			} else {
				b.WriteString(colorCode("accent"))
				b.WriteString(usub(t.text, 1, split))
				b.WriteString(colorCode("text"))
				b.WriteString(usub(t.text, split+1, length))
			}
		} else {
			b.WriteString(colorCode("text"))
			b.WriteString(t.text)
		}
		if n+1 < len(tokens) {
			b.WriteByte(' ')
		}
	}
	b.WriteString(reset)
	return b.String()
}

func contextStyle(distance int) string {
	if distance < 0 {
		if distance == -1 {
			return colorCode("dim")
		}
		return colorCode("faint")
	}
	if distance == 1 {
		return colorCode("sub")
	}
	return colorCode("dim")
}

func render(f cliamp.Frame) []byte {
	if !state.cfgLoaded {
		loadConfig()
	}
	if state.path == "" {
		var tr struct {
			Path string `json:"path"`
		}
		if err := cliamp.Call("track.get", nil, &tr); err == nil && tr.Path != "" {
			loadLyrics(tr.Path)
		}
	}

	rows, cols := f.Rows, f.Cols
	if rows <= 0 || cols <= 0 {
		return nil
	}

	out := make([]string, rows)
	if len(state.lines) == 0 {
		mid := max(0, rows/2-1)
		out[mid] = centered("No synced lyrics — run: musicctl lyrics fix", cols, colorCode("dim"))
		return []byte(strings.Join(out, "\n"))
	}

	var pl struct {
		Position float64 `json:"position"`
	}
	_ = cliamp.Call("player.get", nil, &pl)
	ms := int(math.Floor(pl.Position*1000.0)) + state.offsetMS
	idx := currentIndex(state.lines, ms)
	middle := (rows - 1) / 2

	for r := 0; r < rows; r++ {
		i := idx + (r - middle)
		if r == middle && idx >= 0 {
			out[r] = karaoke(state.lines[idx], ms, cols)
		} else if r == middle && idx < 0 {
			out[r] = centered("·  ·  ·", cols, colorCode("dim"))
		} else if i >= 0 && i < len(state.lines) {
			line := state.lines[i]
			txt := instrumental
			if line.text != "" {
				txt = display(line.text)
			}
			out[r] = centered(txt, cols, contextStyle(r-middle))
		}
	}
	if state.estimated && rows > 4 {
		out[rows-1] = centered("(word timing estimated)", cols, colorCode("faint"))
	}
	return []byte(strings.Join(out, "\n"))
}
