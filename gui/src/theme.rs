//! The look: every colour, distance, width and text size has its name here.
//!
//! Colours and the sizes of body text, headings, controls and corners are the fields of CPUI's
//! [`Theme`], read with `ui.theme()`. The rest are the constants below, in logical pixels.
//!
//! What a theme can change comes from its [`Look`], and [`themed`] is the only place that makes a [`Theme`] from one.
//! The accent may be that of the cover that plays, which is made readable here.

use std::cell::Cell;

use cpui::{Color, Font, FontKind, FontSet, FontSpec, FontStack, Theme, Ui};

use crate::colour::{Lab, Palette, contrast, readable};
use crate::fonts::Fonts;
use crate::look::{Accent, Look, Side};

/// Least contrast of text (WCAG 2.2 AA).
pub const READABLE: f32 = 4.5;
/// The same for text of 24 pixels and more.
pub const READABLE_LARGE: f32 = 3.0;
/// How strongly the accent tints a selected row; CPUI's tables have the same.
pub const SELECTED: f32 = 0.14;
/// The accent when nothing plays and for grey covers: a petrol blue.
const HOUSE: Color = Color::hex(0x17657d);

/// Titles. Narrow, as on the spine of a sleeve, so that long ones fit.
pub const DISPLAY: FontKind = FontKind::Custom(0);

/// Archivo for Latin letters (`assets/fonts`), the desktop's own fonts for all others.
///
/// Without a font for Arabic, the first one with such letters would be taken, whatever it looks like.
///
/// Those of the user come first, and these have the letters that they lack.
pub fn fonts(own: &Fonts) -> FontSet {
    let first = |name: &str| (!name.is_empty()).then(|| FontSpec::Name(name.to_owned()));
    let mut fonts = FontSet::default();
    let text = FontSpec::Bytes(include_bytes!("../assets/fonts/Text.ttf"));
    fonts.ui =
        first(&own.font).into_iter().chain([text, FontSpec::Name("Noto Sans Arabic".into())]).collect();
    let display = FontSpec::Bytes(include_bytes!("../assets/fonts/Display.ttf"));
    fonts.add(FontStack::proportional(first(&own.title_font).into_iter().chain([display]).collect()));
    fonts
}

/// A chapter of the year as a picture file.
pub mod picture {
    pub const SIZE: (f32, f32) = (1200.0, 750.0);
    /// The height for the chapter, without the line below it.
    pub const ROOM: f32 = 640.0;
    /// Its pixels for each of those.
    pub const SCALE: f32 = 1.5;
}

/// The colours that the window takes from a cover.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Tint {
    accent: Lab,
    /// That of the Now playing screen: only its hue and chroma count.
    stage: Lab,
}

impl Default for Tint {
    fn default() -> Self {
        Tint { accent: Lab::of(HOUSE), stage: Lab { l: 0.0, a: 0.0, b: 0.0 } }
    }
}

impl From<Palette> for Tint {
    fn from(palette: Palette) -> Self {
        match palette.accent {
            Some(accent) => Tint { accent, stage: palette.tone },
            None => Tint::default(),
        }
    }
}

impl Tint {
    /// `t` of the way (0 to 1) to `other`.
    pub fn mix(self, other: Tint, t: f32) -> Tint {
        Tint { accent: self.accent.mix(other.accent, t), stage: self.stage.mix(other.stage, t) }
    }
}

/// `#1a2b3c` as a colour.
pub fn colour(text: &str) -> Option<Color> {
    let digits = text.strip_prefix('#').filter(|digits| digits.len() == 6)?;
    u32::from_str_radix(digits, 16).ok().map(Color::hex)
}

/// The same the other way round.
pub fn written(colour: Color) -> String {
    let [r, g, b] = [colour.r, colour.g, colour.b].map(|part| (part * 255.0).round() as u8);
    format!("#{r:02x}{g:02x}{b:02x}")
}

/// What the GUI wears on a light and on a dark desktop. On one that is `still`, nothing moves.
pub fn themes(look: &Look, tint: Tint, still: bool) -> [Theme; 2] {
    Side::BOTH.map(|side| {
        let theme = themed(look, look.worn(side), tint);
        if still { Theme { motion: 0.0, ..theme } } else { theme }
    })
}

/// The colours and sizes of one side of `look`, where a cover with the colours `tint` plays.
pub fn themed(look: &Look, side: Side, tint: Tint) -> Theme {
    let own = |name: &str| look.colour(side, name);
    let (background, text) = (own("background"), own("text"));
    let base =
        if (Theme { background, ..Theme::light() }).is_dark() { Theme::dark() } else { Theme::light() };
    let theme = Theme {
        background,
        foreground: text,
        surface: own("surface"),
        muted: own("muted"),
        muted_foreground: own("quiet_text"),
        border: own("border"),
        border_strong: own("strong_border"),
        secondary: own("button"),
        secondary_foreground: text,
        success: own("success"),
        warning: own("warning"),
        tooltip: own("hint"),
        tooltip_foreground: own("hint_text"),
        ..sized(base, look)
    };
    let plain = [theme.background, theme.surface, theme.muted, own("shelf")];
    let theme = with_accent(theme, accented(&theme, look.accent(side), tint, &plain));
    let on_rows = |text: Color| on_own_rows(&theme, text, look.accent(side), &plain);
    let (foreground, muted_foreground) = (on_rows(theme.foreground), on_rows(theme.muted_foreground));
    let theme = Theme { foreground, muted_foreground, ..theme };
    with_danger(theme, own("error"))
}

/// The present look, for tests.
#[cfg(test)]
pub fn light(tint: Tint) -> Theme {
    themed(&Look::default(), Side::Light, tint)
}

#[cfg(test)]
pub fn dark(tint: Tint) -> Theme {
    themed(&Look::default(), Side::Dark, tint)
}

/// `theme` with the shape, the text and the motion of `look`. Rows and controls are never too low for the text.
fn sized(theme: Theme, look: &Look) -> Theme {
    let text = look.number("text_size");
    let height = |key: &str, around: f32| even(look.number(key).max(text + around));
    let control = height("control_height", size::AROUND_CONTROL);
    let motion = match look.word("motion").as_str() {
        "none" => 0.0,
        "less" => motion::LESS,
        _ => motion::USUAL,
    };
    Theme {
        row_height: height("row_height", size::AROUND_ROW),
        control_height: control,
        control_height_sm: even(control * 0.75),
        control_height_lg: even(control * 1.25),
        motion,
        ..Theme { font_size_title: 26.0, ..theme }.with_font_size(text).with_radius(look.number("corners"))
    }
}

/// Text in the middle of an even height is on whole pixels.
fn even(height: f32) -> f32 {
    (height / 2.0).round() * 2.0
}

/// The side of `look` that `theme` was made from.
fn side_of(look: &Look, theme: &Theme) -> Side {
    let same = |side: &Side| {
        let own = |name: &str| look.colour(*side, name);
        (own("background"), own("surface"), own("muted")) == (theme.background, theme.surface, theme.muted)
    };
    let guess = if theme.is_dark() { Side::Dark } else { Side::Light };
    look.worn(Side::BOTH.into_iter().find(same).unwrap_or(guess))
}

/// What lies around the page: the sidebar and the player bar.
pub fn shelf(look: &Look, theme: &Theme) -> Color {
    look.colour(side_of(look, theme), "shelf")
}

/// How often the accent is fitted again at most, as a lighter one also lightens the rows that it tints.
const FITTINGS: usize = 4;

/// The accent on the backgrounds `plain`, the first two of which also have selected rows. That of a cover is as vivid
/// as it can be while text in it, and on it, is readable on every one of them.
///
/// A selected row is tinted by the accent itself.
fn accented(theme: &Theme, accent: Accent, tint: Tint, plain: &[Color]) -> Color {
    let fit = |backs: &[Color]| match accent {
        Accent::OfCover => fitted(theme, tint.accent, backs),
        Accent::Exact(colour) => colour,
        Accent::Fitted(colour) => readable_accent(colour, backs, theme.is_dark()),
    };
    let with_rows = |colour: Color| {
        let selected = plain[..2].iter().map(|back| back.mix(colour, SELECTED));
        plain.iter().copied().chain(selected).collect::<Vec<_>>()
    };
    let mut found = fit(&with_rows(fit(plain)));
    for _ in 0..FITTINGS {
        let backs = with_rows(found);
        if backs.iter().all(|&back| contrast(found, back) >= READABLE) {
            break;
        }
        found = fit(&backs);
    }
    found
}

/// The `text`. Where the user has an accent for all themes, selected rows have another tint than the theme expects.
fn on_own_rows(theme: &Theme, text: Color, accent: Accent, plain: &[Color]) -> Color {
    let reads = plain.iter().all(|&back| contrast(text, back) >= READABLE);
    if !(reads && matches!(accent, Accent::Fitted(_))) {
        return text;
    }
    let rows: Vec<_> = plain[..2].iter().map(|back| back.mix(theme.accent, SELECTED)).collect();
    readable(Lab::of(text), &rows, READABLE, theme.is_dark())
}

/// Sets the colour of errors, its states, and the text on it.
fn with_danger(theme: Theme, danger: Color) -> Theme {
    let (danger_foreground, [danger_hover, danger_active]) = states(danger, Theme::dark().danger_foreground);
    Theme { danger, danger_hover, danger_active, danger_foreground, ..theme }
}

/// The text on `colour`, white or the `dark` one, and its states: they step away from that text, so that it stays
/// readable.
fn states(colour: Color, dark: Color) -> (Color, [Color; 2]) {
    let white = Color::hex(0xffffff);
    let text = if contrast(white, colour) >= contrast(dark, colour) { white } else { dark };
    let lab = Lab::of(colour);
    let step = |by: f32| Lab { l: lab.l + if text == white { -by } else { by }, ..lab }.color();
    (text, [step(0.04), step(0.08)])
}

/// The lightness at which an accent looks like a colour.
fn vivid(l: f32, dark: bool) -> f32 {
    let (low, high) = if dark { (0.7, 0.86) } else { (0.45, 0.6) };
    l.clamp(low, high)
}

/// How well an accent can be read at least: a little better than it must be, as a lighter one also lightens the rows
/// that it tints. Tarab counts on that too.
const ACCENT_READS: f32 = 4.6;

/// The accent of a cover as vivid as a sign needs it, then readable on all of `backs`.
fn fitted(theme: &Theme, accent: Lab, backs: &[Color]) -> Color {
    let dark = theme.is_dark();
    let chroma = (accent.chroma() * 1.25).clamp(0.11, 0.2);
    readable(Lab::lch(vivid(accent.l, dark), chroma, accent.hue()), backs, ACCENT_READS, dark)
}

/// The colour `own` of the user, lighter or darker where that is needed on `backs`.
fn readable_accent(own: Color, backs: &[Color], dark: bool) -> Color {
    let lab = Lab::of(own);
    readable(Lab { l: vivid(lab.l, dark), ..lab }, backs, ACCENT_READS, dark)
}

/// Sets `accent`, its states, and the text on it.
fn with_accent(theme: Theme, accent: Color) -> Theme {
    let soft = Color::hex(0x101010);
    let ink = if contrast(soft, accent) >= READABLE { soft } else { Color::hex(0) };
    let (accent_foreground, [accent_hover, accent_active]) = states(accent, ink);
    Theme {
        accent,
        accent_hover,
        accent_active,
        accent_foreground,
        ring: accent,
        selection: accent.alpha(theme.selection.a),
        ..theme
    }
}

/// The colours of the Now playing screen.
pub struct Stage {
    /// For what is on it.
    pub theme: Theme,
    /// The background, in the hues of the cover, from top to bottom.
    pub colours: [Color; 2],
    /// Lines of lyrics that are not sung now. They are large, so that less contrast is enough.
    pub unsung: Color,
}

/// Those of `theme`, which `look` made, with the hues of `tint` if it wants them.
pub fn stage(look: &Look, theme: Theme, tint: Tint) -> Stage {
    if !look.stage_of_cover() {
        return Stage { colours: [theme.background; 2], unsung: theme.muted_foreground, theme };
    }
    let accent = look.accent(side_of(look, &theme));
    let dark = theme.is_dark();
    let (lights, most) = if dark { ([0.36, 0.25], [0.075, 0.05]) } else { ([0.87, 0.94], [0.065, 0.035]) };
    let [top, bottom] =
        [0, 1].map(|i| Lab::lch(lights[i], tint.stage.chroma().min(most[i]), tint.stage.hue()).color());
    let background = top.mix(bottom, 0.5);
    let backs = [top, background, bottom];
    let ink = |l: f32, least: f32| readable(Lab { l, ..Lab::of(top) }, &backs, least, dark);
    let foreground = ink(if dark { 0.97 } else { 0.2 }, 7.0);
    let theme = Theme {
        background,
        foreground,
        muted_foreground: ink(if dark { 0.74 } else { 0.5 }, READABLE),
        muted: background.mix(foreground, 0.1),
        border: foreground.alpha(0.16),
        border_strong: foreground.alpha(0.3),
        ..theme
    };
    let accent = match accent {
        Accent::OfCover | Accent::Exact(_) => fitted(&theme, tint.accent, &backs),
        Accent::Fitted(own) => readable_accent(own, &backs, dark),
    };
    let theme = with_accent(theme, accent);
    let unsung = ink(0.6, READABLE_LARGE);
    Stage { theme, colours: [top, bottom], unsung }
}

/// The plain sleeve of a track without a cover: paper, and the ink of what is printed on it.
pub fn sleeve(theme: &Theme, hue: f32) -> (Color, Color) {
    let (paper, ink) = if theme.is_dark() { (0.42, 0.56) } else { (0.82, 0.68) };
    (Lab::lch(paper, 0.035, hue).color(), Lab::lch(ink, 0.06, hue).color())
}

/// The light around the cover of what plays.
pub fn glow(theme: &Theme) -> Color {
    theme.accent.alpha(if theme.is_dark() { 0.45 } else { 0.3 })
}

/// The edge of a cover, which keeps a white one from melting into a white page.
pub fn cover_edge(theme: &Theme) -> Color {
    if theme.is_dark() { Color::hex(0xffffff).alpha(0.1) } else { Color::hex(0).alpha(0.1) }
}

/// How much larger text is than usual, by the theme and by the system.
pub fn growth(theme: &Theme) -> f32 {
    theme.font_size / size::USUAL_TEXT
}

thread_local! {
    /// How much wider words are than in the usual font. Here, as the theme of the toolkit has no place for it.
    static WIDER: Cell<f32> = const { Cell::new(1.0) };
}

/// Notes how wide the font is that the GUI has. For the start of every frame.
pub fn measure_font(ui: &Ui<'_>) {
    let width = ui.font_system().measure(Font::ui(size::USUAL_TEXT), WORDS);
    WIDER.set((width / WORDS_WIDTH).max(1.0));
}

/// Letters as often as English has them, and how wide they are in the usual font at the usual size.
const WORDS: &str = "What is played now, and the songs that come after it in the list of today";
const WORDS_WIDTH: f32 = 426.4;

/// How much more width words take than usual, by the text size and the font.
pub fn spread(theme: &Theme) -> f32 {
    growth(theme) * WIDER.get()
}

/// `width` of what has words in it, with the text size of the theme and the system, and the font.
pub fn grown(theme: &Theme, width: f32) -> f32 {
    width * spread(theme)
}

/// `height` of lines of words, with the text size of the theme and the system.
pub fn grown_by_text(theme: &Theme, height: f32) -> f32 {
    height * growth(theme)
}

/// The height of a row with a cover and two lines of words: as much higher or lower than usual as other rows are.
pub fn track_row(theme: &Theme) -> f32 {
    let rows = theme.with_text_scale(1.0).row_height / size::USUAL_ROW;
    even(size::TRACK_ROW * rows).max(size::TWO_LINES * growth(theme)).max(size::COVER_ROW + space::SNUG)
}

/// The height that the buttons of the player take above the seek bar: more where the theme or large text makes them
/// larger than usual.
pub fn transport(theme: &Theme) -> f32 {
    theme.control_height_lg.clamp(size::HIT, size::PLAYER_BAR - size::SEEK_ROW)
}

/// Whether what moves all the time is wanted.
pub fn is_lively(theme: &Theme) -> bool {
    theme.motion > motion::LESS
}

/// The radius of the corners of a cover `side` wide. Small, as card is cut: a sleeve is no button.
pub fn cover_radius(side: f32) -> f32 {
    (side / 24.0).clamp(3.0, 8.0)
}

/// What darkens a cover under a control, and that control.
pub const COVER_SCRIM: Color = Color::hex(0x000000).alpha(0.55);
pub const ON_SCRIM: Color = Color::hex(0xffffff);

/// Gaps between things, and the padding around them.
pub mod space {
    /// Two lines of one thing, such as a name and what it is for.
    pub const HAIR: f32 = 2.0;
    pub const TIGHT: f32 = 4.0;
    /// Items of a plain list, lines of lyrics.
    pub const SNUG: f32 = 6.0;
    /// Buttons beside each other.
    pub const SMALL: f32 = 8.0;
    /// Cards below each other, and the padding in a row with a border.
    pub const MEDIUM: f32 = 12.0;
    /// The groups on a screen.
    pub const LARGE: f32 = 16.0;
    /// The edge of a screen.
    pub const PAGE: f32 = 20.0;
    /// Above the first and below the last line of lyrics.
    pub const WIDE: f32 = 40.0;
}

/// Times in seconds. All are skipped where the desktop asks for less motion.
pub mod motion {
    /// The changes of controls, usually and in a theme with less motion.
    pub const USUAL: f32 = 0.14;
    pub const LESS: f32 = 0.07;
    /// One breath of the glow around what plays: how long, how weak it gets, and how often it is drawn.
    pub const BREATH: f32 = 2.4;
    pub const BREATH_LOW: f32 = 0.7;
    pub const BREATH_STEP: f32 = 1.0 / 8.0;
    /// The sidebar becomes a rail, or the other way round.
    pub const SIDEBAR: f32 = 0.18;
    /// How long the pointer rests on an icon until its name is there.
    pub const NAME: f32 = 0.3;
    /// The change to the colours of another cover.
    pub const TINT: f32 = 0.9;
    /// A chapter of the year that comes.
    pub const CHAPTER: f32 = 0.35;
    /// A heart that fills.
    pub const LIKE: f32 = 0.15;
    /// How long the pointer rests on another item before the menu beside it goes away.
    pub const SUBMENU: f32 = 0.3;
    /// How long songs are held over something until it opens.
    pub const HOLD: f32 = 0.6;
    /// How fast a list scrolls at its very edge while something is dragged, in pixels a second, and the longest time
    /// between two frames that counts.
    pub const DRAG_SCROLL: f32 = 900.0;
    pub const SCROLL_STEP: f32 = 0.05;
}

/// Text sizes besides those of the [`Theme`].
pub mod text {
    /// The letters on the picture of a theme.
    pub const PREVIEW: f32 = 14.0;
    /// The name of a playlist, and of the track on the Now playing screen.
    pub const DISPLAY: f32 = 40.0;
    pub const DISPLAY_SMALL: f32 = 28.0;
    /// The one number of a chapter of the year, also in a low window.
    pub const NUMBER: f32 = 96.0;
    pub const NUMBER_LOW: f32 = 56.0;
    /// A sentence of the statistics.
    pub const FINDING: f32 = 34.0;
    /// The name of the list to go on with.
    pub const SUBTITLE: f32 = 18.0;
    pub const LYRIC: f32 = 28.0;
    pub const LYRIC_NARROW: f32 = 24.0;
    /// The most letters of an item in a menu, which does not cut them by itself.
    pub const MENU_LETTERS: usize = 40;
}

/// Widths and heights.
pub mod size {
    /// The window at first, and at its smallest.
    pub const WINDOW: (f32, f32) = (1200.0, 760.0);
    pub const WINDOW_MIN: (f32, f32) = (900.0, 480.0);
    /// Room for the title bar and the borders, which the system does not tell: those of Windows are the largest.
    pub const WINDOW_FRAME: (f32, f32) = (16.0, 40.0);
    /// The same without a title bar.
    pub const WINDOW_BORDERS: (f32, f32) = (16.0, 8.0);
    /// Minimize, maximize and close, as Windows 11 has them.
    pub const WINDOW_BUTTON: (f32, f32) = (46.0, 32.0);
    /// What the space at the edge of a page leaves of their height.
    pub const BELOW_BUTTONS: f32 = WINDOW_BUTTON.1 - super::space::PAGE;
    /// The sidebar at first, and how narrow and wide it can be made.
    pub const SIDEBAR: f32 = 232.0;
    pub const SIDEBAR_MIN: f32 = 180.0;
    pub const SIDEBAR_MAX: f32 = 360.0;
    /// What an entry of a group has beside its name.
    pub const NAV_AROUND: f32 = 80.0;
    /// Made narrower than this, it becomes a rail.
    pub const SIDEBAR_SNAP: f32 = 140.0;
    /// The sidebar with icons only, and the narrowest window where it can be more than that.
    pub const RAIL: f32 = 64.0;
    pub const SIDEBAR_FROM: f32 = 1000.0;
    /// The height of the logo in the sidebar, and what is beside it there.
    pub const LOGO: f32 = 28.0;
    pub const LOGO_AROUND: f32 = 64.0;
    /// Its edge, by which it is made wider, and how far an arrow key moves that.
    pub const EDGE: f32 = 6.0;
    pub const EDGE_STEP: f32 = 16.0;
    /// The bar beside the icon of the open page in the rail.
    pub const BAR_OPEN: f32 = 3.0;
    /// A page in it, and its icon.
    pub const NAV_ROW: f32 = 36.0;
    pub const NAV_ICON: f32 = 16.0;
    /// Says that something failed.
    pub const DOT: f32 = 8.0;
    pub const PLAYER_BAR: f32 = 84.0;
    /// The song in it, and a line of small text that can be pressed.
    pub const PLAYER_TRACK: f32 = 72.0;
    pub const LINE: f32 = 18.0;
    /// A window lower than this scrolls its whole sidebar, and has smaller headers.
    pub const ROOMY_FROM: f32 = 620.0;

    /// Covers, by where they are.
    pub const COVER_SMALL: f32 = 24.0;
    /// How far the glow around what plays reaches.
    pub const GLOW: f32 = 18.0;
    pub const COVER_SIDEBAR: f32 = 32.0;
    pub const COVER_ROW: f32 = 40.0;
    pub const COVER_PLAYER: f32 = 60.0;
    pub const COVER_SHELF: f32 = 148.0;
    pub const COVER_CARD: f32 = 136.0;
    pub const COVER_HEADER: f32 = 132.0;
    pub const COVER_HEADER_LOW: f32 = 72.0;
    /// Above the albums and favourite songs of an artist, and one of the albums.
    pub const HEADING: f32 = 28.0;
    pub const ALBUM_CARD: f32 = 208.0;
    /// The largest on the Now playing screen.
    pub const COVER_STAGE: f32 = 460.0;
    pub const COVER_STAGE_MIN: f32 = 120.0;
    /// It grows in steps: each size is read from the file again.
    pub const COVER_STAGE_STEP: f32 = 20.0;
    /// The names below a small cover have at least this.
    pub const STAGE_NAMES_WIDE: f32 = 160.0;
    /// The part of the width that it takes at most beside the lyrics.
    pub const STAGE_SHARE: f32 = 0.4;
    /// Room below it for the names, also in a low window, and for what comes next.
    pub const STAGE_NAMES: f32 = 150.0;
    pub const STAGE_NAMES_LOW: f32 = 88.0;
    /// The line about the song that comes next.
    pub const STAGE_NEXT_ROW: f32 = COVER_ROW;
    pub const STAGE_NEXT: f32 = 64.0;
    /// Below a cover smaller than this the title has one line.
    pub const STAGE_TWO_LINES_FROM: f32 = 300.0;
    /// Lyrics with less room than this are smaller.
    pub const LYRIC_FROM: f32 = 560.0;
    /// The choice of what is beside that cover, with the gap above it.
    pub const STAGE_CHOICE: f32 = 56.0;
    /// The line around what has the keyboard, as CPUI draws it.
    pub const RING: f32 = 3.0;
    /// A playlist among others, with the space around it, and about the height of a line of them.
    pub const CARD: f32 = COVER_CARD + 2.0 * super::space::SMALL;
    pub const CARD_LINE: f32 = 220.0;
    /// The title, artist and note of a song below its cover: the same height with fewer words.
    pub const CARD_WORDS: f32 = 62.0;
    pub const SIDEBAR_ROW: f32 = 40.0;
    pub const TRACK_ROW: f32 = 56.0;
    /// A line in a font, and one below it in letters that many fonts lack.
    pub const FONT_SAMPLE: (f32, f32) = (340.0, 64.0);
    /// The least width of the card of a theme, the picture on it, and the line below.
    pub const THEME_CARD: f32 = 220.0;
    pub const THEME_PREVIEW: f32 = 120.0;
    pub const THEME_WORDS: f32 = 52.0;
    /// Of a square with a colour.
    pub const SAMPLE: f32 = 16.0;
    /// The text and the rows that the sizes here are made for.
    pub const USUAL_TEXT: f32 = 14.0;
    pub const USUAL_ROW: f32 = 32.0;
    /// What a row and a control have above and below their text at least.
    pub const AROUND_ROW: f32 = 10.0;
    pub const AROUND_CONTROL: f32 = 14.0;
    /// A line of text and a small one below it.
    pub const TWO_LINES: f32 = 38.0;
    /// What a table of CPUI needs besides its rows. With less it scrolls by itself, and takes the wheel.
    pub const TABLE_FRAME: f32 = 3.0;
    /// Least height and width of what is clicked, around controls that look smaller.
    pub const HIT: f32 = 40.0;

    /// Least height of a link in a line of text.
    pub const HIT_LINE: f32 = 24.0;

    /// A window narrower than this has narrow track details.
    pub const DETAILS_FROM: f32 = 1100.0;
    pub const DETAILS: f32 = 320.0;
    pub const DETAILS_NARROW: f32 = 260.0;

    /// A window narrower than this gets the narrow player bar.
    pub const PLAYER_BAR_FROM: f32 = 1000.0;
    /// What is on each side of the transport, which is therefore in the middle of the window.
    pub const PLAYER_SIDE: f32 = 320.0;
    pub const PLAYER_SIDES_NARROW: (f32, f32) = (296.0, 176.0);
    /// Longest seek bar.
    pub const SEEK: f32 = 560.0;
    pub const SEEK_ROW: f32 = 24.0;
    /// It can be pressed this far above and below that too: down to the edge of the window.
    pub const SEEK_REACH: f32 = 10.0;
    pub const VOLUME: f32 = 110.0;
    pub const VOLUME_NARROW: f32 = 72.0;
    /// The dot below the icon of a mode that is on, the letter beside it, and how far both are from the
    /// edge of the button.
    pub const MODE_INSET: f32 = 3.0;
    pub const MODE_DOT: f32 = 4.0;
    pub const MODE_MARK: f32 = 10.0;

    /// Columns of tables.
    /// The heart of a liked song.
    pub const HEART: f32 = 18.0;
    pub const COLUMN_GRIP: f32 = 24.0;
    /// With room for a pin before the number.
    pub const COLUMN_INDEX: f32 = 56.0;
    pub const COLUMN_LENGTH: f32 = 80.0;
    pub const COLUMN_ACTION: f32 = 40.0;
    /// One button, and the three of a suggestion, with the space that a cell has at its sides.
    pub const COLUMN_BUTTON: f32 = 64.0;
    pub const COLUMN_SUGGESTION: f32 = 144.0;
    pub const COLUMN_SONGS: f32 = 72.0;
    pub const COLUMN_TIME: f32 = 116.0;
    pub const COLUMN_ADDED: f32 = 120.0;
    pub const COLUMN_PLAYS: f32 = 72.0;
    /// For the longest order: nothing moves when another one is chosen.
    pub const SORT_BUTTON: f32 = 176.0;
    /// How far the pointer moves until a press is meant as a drag.
    pub const DRAG_FROM: f32 = 8.0;
    pub const PIN: f32 = 14.0;
    /// Which columns a list has, by the width of the window without the details.
    pub const CREATED_FROM: f32 = 1300.0;
    pub const ADDED_FROM: f32 = 1100.0;
    pub const ALBUM_FROM: f32 = 950.0;
    pub const COLUMNS_FROM: f32 = 800.0;

    /// Inputs, by what goes into them.
    pub const INPUT_COUNT: f32 = 110.0;
    pub const INPUT_NUMBER: f32 = 120.0;
    pub const INPUT_SHORT: f32 = 180.0;
    pub const INPUT_WORD: f32 = 160.0;
    pub const INPUT_KIND: f32 = 180.0;
    pub const INPUT_SERVICE: f32 = 200.0;
    pub const INPUT_FILTER: f32 = 220.0;
    pub const FILTER_MENU: f32 = 300.0;
    /// A menu that the keyboard opened, and the field in one with many items.
    pub const MENU: f32 = 220.0;
    pub const MENU_SHADOW: f32 = 16.0;
    /// What is written beside dragged songs.
    pub const DRAG_LABEL: f32 = 260.0;
    pub const MENU_FIELD: f32 = 220.0;
    pub const INPUT_CHOICE: f32 = 260.0;
    pub const INPUT_SEED: f32 = 280.0;
    pub const INPUT_NAMES: f32 = 300.0;
    pub const INPUT_CODE: f32 = 320.0;
    /// The groups of Settings beside their page, and the least that leaves for it.
    pub const SETTING_GROUPS: f32 = 190.0;
    pub const SETTINGS_FROM: f32 = 340.0;
    /// Forms: their lines would be too long to read across a wide window.
    pub const FORM: f32 = 640.0;
    /// The most of what the editor of a theme takes, and the least of a field in it, without and with a slider.
    pub const EDITOR: f32 = 1080.0;
    pub const FIELD: f32 = 280.0;
    pub const FIELD_WIDE: f32 = 500.0;
    pub const FORM_SHORT: f32 = 560.0;

    /// How wide the window would be with the sidebar as it is at first, around a page that is `page` wide.
    /// Which columns a list has goes by that.
    pub fn window(page: f32) -> f32 {
        page + SIDEBAR
    }

    /// The cover of a chapter of the year, its text, and the room for what is above and below.
    pub const COVER_YEAR: f32 = 340.0;
    pub const YEAR_COVER_PART: f32 = 0.28;
    pub const YEAR_WORDS: f32 = 620.0;
    pub const YEAR_AROUND: f32 = 190.0;
    /// A window narrower than this has the year in fewer columns.
    pub const YEAR_WIDE_FROM: f32 = 1100.0;
    /// A chapter in the line below, and how far a new one moves into its place.
    pub const CHAPTER_DOT: f32 = 8.0;
    pub const CHAPTER_HIT: f32 = 32.0;
    pub const CHAPTER_WAY: f32 = 48.0;
    /// The bars of a chart, and the widest of them.
    pub const CHART: f32 = 120.0;
    pub const CHART_LOW: f32 = 64.0;
    /// The bars of a ranking.
    pub const BAR: f32 = 4.0;
    /// The line between rows where dragged ones would go.
    pub const DROP_LINE: f32 = 2.0;
    /// How near the edge of a list something dragged scrolls it.
    pub const DRAG_EDGE: f32 = 56.0;
    /// Longest message and command result before they scroll.
    pub const PROBLEM_MAX: f32 = 160.0;
    pub const RESULT_MAX: f32 = 120.0;
    /// The list of earlier versions.
    pub const VERSIONS_MAX: f32 = 360.0;
    /// The notes of a release: their least height, how far an arrow key moves them, and how far a point is below another.
    pub const NOTES_MIN: f32 = 96.0;
    pub const NOTES_LINE: f32 = 40.0;
    pub const NOTES_STEP: f32 = 18.0;
    /// What the dialog about a new version has above and below them, what a hint there needs, and what stays free around
    /// the dialog.
    pub const AROUND_NOTES: f32 = 170.0;
    pub const NOTES_HINT: f32 = 70.0;
    /// The title that unfolds them.
    pub const NOTES_FOLD: f32 = 44.0;
    pub const AROUND_DIALOG: f32 = 56.0;
    /// The same for a dialog that measures all but its title, the height of that, and the least of a text with lyrics.
    pub const AROUND_FORM: f32 = 96.0;
    pub const FORM_TITLE: f32 = 28.0;
    pub const LYRICS_MIN: f32 = 76.0;
    /// What a dialog has above and below its fields, also an error, and what stays free around it.
    pub const AROUND_FIELDS: f32 = 250.0;
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::colour::contrast;
    use crate::look::Values;

    /// Accents of many covers: all hues, from black to white, from grey to neon.
    fn tints() -> Vec<Tint> {
        let mut tints = vec![Tint::default()];
        for l in [0.0, 0.2, 0.4, 0.6, 0.8, 1.0] {
            for c in [0.0, 0.04, 0.12, 0.3] {
                for hue in 0..24 {
                    let accent = Lab::lch(l, c, hue as f32 / 24.0 * std::f32::consts::TAU);
                    let tone = Lab { l: 1.0 - l, a: -accent.a, b: accent.b };
                    tints.push(Tint::from(Palette { accent: Some(accent), tone }));
                }
            }
        }
        tints
    }

    /// Tarab works with colours of 8 bits, also where they are mixed.
    const ROUNDED: f32 = 0.02;

    fn assert_readable(what: &str, text: Color, back: Color, tint: Tint) {
        let found = contrast(text, back);
        assert!(found >= READABLE - ROUNDED, "{what}: {found} for {text:?} on {back:?}, {tint:?}");
    }

    fn check(look: &Look, tint: Tint) {
        for theme in themes(look, tint, false) {
            let (t, shelf) = (&theme, shelf(look, &theme));
            let rows = [t.background, t.surface].map(|back| back.mix(t.accent, SELECTED));
            for back in [t.background, t.surface, t.muted, shelf].into_iter().chain(rows) {
                assert_readable("accent", t.accent, back, tint);
                assert_readable("text", t.foreground, back, tint);
                assert_readable("quiet text", t.muted_foreground, back, tint);
                assert!(contrast(t.ring, back) >= READABLE_LARGE && t.ring.a == 1.0, "focus ring, {tint:?}");
            }
            for back in [t.background, t.surface, t.muted, shelf] {
                assert_readable("an error", t.danger, back, tint);
            }
            for danger in [t.danger, t.danger_hover, t.danger_active] {
                assert_readable("text on a red button", t.danger_foreground, danger, tint);
            }
            let stage = stage(look, theme, tint);
            for t in [t, &stage.theme] {
                for accent in [t.accent, t.accent_hover, t.accent_active] {
                    assert_readable("text on the accent", t.accent_foreground, accent, tint);
                }
            }
            let t = &stage.theme;
            assert_readable("a song under the pointer", t.foreground, t.muted.alpha(1.0), tint);
            for back in stage.colours {
                for text in [t.accent, t.foreground, t.muted_foreground] {
                    assert_readable("Now playing", text, back, tint);
                }
                let sign = contrast(theme.foreground, back);
                assert!(sign >= READABLE_LARGE, "the buttons of the window: {sign}, {tint:?}");
                assert!(contrast(stage.unsung, back) >= READABLE_LARGE, "{tint:?}");
            }
        }
    }

    /// All ready-made ones as they are drawn, by name.
    fn ready() -> Vec<(String, Look)> {
        let list: serde_json::Value = serde_json::from_str(crate::app::tests::THEMES).unwrap();
        let look = |theme: &serde_json::Value| {
            let name = theme["name"].as_str().unwrap().to_owned();
            let mut values: Values = serde_json::from_value(theme["values"].clone()).unwrap();
            values.extend(serde_json::from_value::<Values>(theme["corrected"].clone()).unwrap());
            (name.clone(), Look { theme: name, values, ..Look::default() })
        };
        list["themes"].as_array().unwrap().iter().map(look).collect()
    }

    /// Black is all that can be read on such a page, though it counts as dark.
    #[test]
    fn a_font_is_compared_with_the_usual_one() {
        let usual = cpui::FontSystem::new(&fonts(&Fonts::default())).unwrap();
        let width = usual.measure(Font::ui(size::USUAL_TEXT), WORDS);
        assert!((width - WORDS_WIDTH).abs() < 0.5, "{width}");
    }

    #[test]
    fn the_accent_of_a_cover_goes_the_way_that_can_be_read() {
        let mut look = Look::default();
        for (key, colour) in [
            ("background", "#ff00ff"),
            ("surface", "#ff00ff"),
            ("muted", "#ff33ff"),
            ("shelf", "#ff33ff"),
            ("text", "#000000"),
            ("quiet_text", "#000000"),
        ] {
            for side in ["light", "dark"] {
                look.values.insert(format!("{side}.{key}"), colour.into());
            }
        }
        for theme in themes(&look, Tint::default(), false) {
            let found = contrast(theme.accent, theme.background);
            assert!(found >= READABLE, "{found}");
        }
    }

    #[test]
    fn every_cover_gives_readable_colours_in_every_theme() {
        let tints = tints();
        for (name, look) in ready() {
            println!("{name}");
            tints.iter().for_each(|&tint| check(&look, tint));
            for (i, &from) in tints.iter().enumerate().step_by(7) {
                let to = tints[(i * 31 + 200) % tints.len()];
                [0.2, 0.5, 0.8].iter().for_each(|&t| check(&look, from.mix(to, t)));
            }
        }
    }

    #[test]
    fn an_accent_that_the_user_chose_is_readable_in_every_theme() {
        for (_, look) in ready() {
            for accent in ["#000000", "#ffffff", "#777777", "#ff0000", "#ffff00", "#0000ff"] {
                check(&Look { accent: accent.into(), ..look.clone() }, Tint::default());
            }
        }
    }

    /// What the present look was before it was a theme.
    #[test]
    fn the_present_look_is_what_it_was() {
        let [light, dark] = [light(Tint::default()), dark(Tint::default())];
        for (theme, accent, hover, danger_hover) in
            [(light, 0x006680, 0x005a71, 0xa0000b), (dark, 0x45b2d6, 0x54bfe3, 0xffafa7)]
        {
            let sizes = (theme.font_size, theme.font_size_sm, theme.font_size_heading, theme.font_size_title);
            assert_eq!(sizes, (14.0, 12.0, 18.0, 26.0));
            let heights = (theme.control_height_sm, theme.control_height, theme.control_height_lg);
            assert_eq!((heights, theme.row_height, theme.motion), ((24.0, 32.0, 40.0), 32.0, 0.14));
            assert_eq!((theme.radius_sm, theme.radius, theme.radius_lg), (4.0, 6.0, 10.0));
            assert_eq!(
                [theme.accent, theme.accent_hover, theme.danger_hover],
                [accent, hover, danger_hover].map(Color::hex)
            );
            assert_eq!(track_row(&theme), size::TRACK_ROW);
        }
    }
}
