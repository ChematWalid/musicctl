//! The look: every colour, distance, width and text size has its name here.
//!
//! Colours and the sizes of body text, headings, controls and corners are the fields of CPUI's
//! [`Theme`], read with `ui.theme()`. The rest are the constants below, in logical pixels.
//!
//! The greys are neutral, so that the covers bring the colour. The accent is that of the cover that
//! plays: [`light`] and [`dark`] take its colour and make it readable.

use cpui::{Color, FontKind, FontSet, FontSpec, FontStack, Theme};

use crate::colour::{Lab, Palette, readable};

/// Least contrast of text (WCAG 2.2 AA).
pub const READABLE: f32 = 4.5;
/// The same for text of 24 pixels and more.
pub const READABLE_LARGE: f32 = 3.0;
/// How strongly the accent tints a selected row; CPUI's tables have the same.
const SELECTED: f32 = 0.14;
/// How strongly CPUI tints a badge with the colour of its text.
const TINTED: f32 = 0.14;
/// The accent when nothing plays and for grey covers: a petrol blue.
const HOUSE: Color = Color::hex(0x17657d);

/// Titles. Narrow, as on the spine of a sleeve, so that long ones fit.
pub const DISPLAY: FontKind = FontKind::Custom(0);

/// Archivo for Latin letters (`assets/fonts`), the desktop's own fonts for all others.
///
/// Without a font for Arabic, the first one with such letters would be taken, whatever it looks like.
pub fn fonts() -> FontSet {
    let mut fonts = FontSet::default();
    let text = FontSpec::Bytes(include_bytes!("../assets/fonts/Text.ttf"));
    fonts.ui = vec![text, FontSpec::Name("Noto Sans Arabic".into())];
    let display = FontSpec::Bytes(include_bytes!("../assets/fonts/Display.ttf"));
    fonts.add(FontStack::proportional(vec![display]));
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

/// Colours and control sizes on a light desktop.
pub fn light(tint: Tint) -> Theme {
    let theme = Theme {
        background: Color::hex(0xfafafa),
        foreground: Color::hex(0x1a1a1a),
        surface: Color::hex(0xffffff),
        muted: Color::hex(0xebebeb),
        muted_foreground: Color::hex(0x5c5c5c),
        border: Color::hex(0xdedede),
        border_strong: Color::hex(0xbdbdbd),
        secondary: Color::hex(0xe4e4e4),
        secondary_foreground: Color::hex(0x1a1a1a),
        tooltip: Color::hex(0x2a2a2a),
        tooltip_foreground: Color::hex(0xfafafa),
        ..sizes(Theme::light())
    };
    accented(theme, tint)
}

/// Colours and control sizes on a dark desktop.
pub fn dark(tint: Tint) -> Theme {
    let theme = Theme {
        background: Color::hex(0x222222),
        foreground: Color::hex(0xf0f0f0),
        surface: Color::hex(0x2b2b2b),
        muted: Color::hex(0x353535),
        muted_foreground: Color::hex(0xb0b0b0),
        border: Color::hex(0x3a3a3a),
        border_strong: Color::hex(0x565656),
        secondary: Color::hex(0x3d3d3d),
        secondary_foreground: Color::hex(0xf0f0f0),
        tooltip: Color::hex(0xececec),
        tooltip_foreground: Color::hex(0x1a1a1a),
        ..sizes(Theme::dark())
    };
    accented(theme, tint)
}

fn sizes(theme: Theme) -> Theme {
    Theme { font_size_title: 26.0, row_height: 32.0, motion: 0.14, ..theme }
}

/// What lies around the page: the sidebar and the player bar.
pub fn shelf(theme: &Theme) -> Color {
    if theme.is_dark() { Color::hex(0x191919) } else { Color::hex(0xf0f0f0) }
}

/// `theme` with the accent of `tint`, as vivid as it can be while text in it, and on it, is
/// readable on every background of the window.
///
/// A selected row is tinted by the accent itself.
fn accented(theme: Theme, tint: Tint) -> Theme {
    let plain = [theme.background, theme.surface, theme.muted, shelf(&theme)];
    let accent = fitted(&theme, tint.accent, &plain);
    let selected = plain[..2].iter().map(|back| back.mix(accent, SELECTED));
    let backs: Vec<_> = plain.into_iter().chain(selected).collect();
    let theme = with_accent(theme, fitted(&theme, tint.accent, &backs));
    with_danger(theme, &plain)
}

/// Makes the colour of errors readable on `plain`, and on the badges that it tints itself: those change with it, so
/// that it is fitted a few times.
fn with_danger(theme: Theme, plain: &[Color]) -> Theme {
    let dark = theme.is_dark();
    let red = Lab::of(theme.danger);
    let danger = (0..3).fold(theme.danger, |danger, _| {
        let backs: Vec<_> = plain.iter().flat_map(|&back| [back, back.mix(danger, TINTED)]).collect();
        readable(red, &backs, READABLE + 0.1, dark)
    });
    let lab = Lab::of(danger);
    let step = |by: f32| Lab { l: lab.l + if dark { by } else { -by }, ..lab }.color();
    Theme { danger, danger_hover: step(0.04), danger_active: step(0.08), ..theme }
}

/// `accent` at a lightness where it looks like a colour, then readable on all of `backs`.
///
/// The accent is a little more readable than it must be, as a lighter one also lightens the rows that it
/// tints.
fn fitted(theme: &Theme, accent: Lab, backs: &[Color]) -> Color {
    let dark = theme.is_dark();
    let (low, high) = if dark { (0.7, 0.86) } else { (0.45, 0.6) };
    let lab = Lab::lch(accent.l.clamp(low, high), (accent.chroma() * 1.25).clamp(0.11, 0.2), accent.hue());
    readable(lab, backs, READABLE + 0.1, dark)
}

/// Sets `accent`, its states, and the text on it.
///
/// It steps away from the text on it, so that this stays readable.
fn with_accent(theme: Theme, accent: Color) -> Theme {
    let dark = theme.is_dark();
    let on = if dark { Color::hex(0x101010) } else { Color::hex(0xffffff) };
    let lab = Lab::of(accent);
    let step = |by: f32| Lab { l: lab.l + if dark { by } else { -by }, ..lab }.color();
    Theme {
        accent,
        accent_hover: step(0.04),
        accent_active: step(0.08),
        accent_foreground: on,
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

/// Those of `theme` with the hues of `tint`.
pub fn stage(theme: Theme, tint: Tint) -> Stage {
    let dark = theme.is_dark();
    let (lights, most) = if dark { ([0.36, 0.25], [0.075, 0.05]) } else { ([0.87, 0.94], [0.065, 0.035]) };
    let [top, bottom] =
        [0, 1].map(|i| Lab::lch(lights[i], tint.stage.chroma().min(most[i]), tint.stage.hue()).color());
    let backs = [top, top.mix(bottom, 0.5), bottom];
    let ink = |l: f32, least: f32| readable(Lab { l, ..Lab::of(top) }, &backs, least, dark);
    let foreground = ink(if dark { 0.97 } else { 0.2 }, 7.0);
    let theme = Theme {
        background: top.mix(bottom, 0.5),
        foreground,
        muted_foreground: ink(if dark { 0.74 } else { 0.5 }, READABLE),
        muted: foreground.alpha(0.1),
        border: foreground.alpha(0.16),
        border_strong: foreground.alpha(0.3),
        ..theme
    };
    let theme = with_accent(theme, fitted(&theme, tint.accent, &backs));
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

/// `width` of what has words in it, with the text size of the system.
pub fn grown(theme: &Theme, width: f32) -> f32 {
    width * theme.text_scale
}

/// The height of a row with a cover and two lines of words.
pub fn track_row(theme: &Theme) -> f32 {
    size::TRACK_ROW.max(size::TWO_LINES * theme.text_scale)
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
}

/// Text sizes besides those of the [`Theme`].
pub mod text {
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
    /// The sidebar at first, and how narrow and wide it can be made.
    pub const SIDEBAR: f32 = 232.0;
    pub const SIDEBAR_MIN: f32 = 180.0;
    pub const SIDEBAR_MAX: f32 = 360.0;
    /// Made narrower than this, it becomes a rail.
    pub const SIDEBAR_SNAP: f32 = 140.0;
    /// The sidebar with icons only, and the narrowest window where it can be more than that.
    pub const RAIL: f32 = 64.0;
    pub const SIDEBAR_FROM: f32 = 1000.0;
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
    /// A line of text and a small one below it.
    pub const TWO_LINES: f32 = 38.0;
    /// What a table of CPUI needs besides its rows. With less it scrolls by itself, and takes the wheel.
    pub const TABLE_FRAME: f32 = 3.0;
    /// Least height and width of what is clicked, around controls that look smaller.
    pub const HIT: f32 = 40.0;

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
    /// Forms: their lines would be too long to read across a wide window.
    pub const FORM: f32 = 640.0;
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
    /// Longest message and command result before they scroll.
    pub const PROBLEM_MAX: f32 = 160.0;
    pub const RESULT_MAX: f32 = 120.0;
    /// The list of earlier versions.
    pub const VERSIONS_MAX: f32 = 360.0;
    /// What a dialog has above and below its fields, also an error, and what stays free around it.
    pub const AROUND_FIELDS: f32 = 250.0;
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::colour::contrast;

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

    fn assert_readable(what: &str, text: Color, back: Color, tint: Tint) {
        let found = contrast(text, back);
        assert!(found >= READABLE, "{what}: {found} for {text:?} on {back:?}, {tint:?}");
    }

    fn check(tint: Tint) {
        for theme in [light(tint), dark(tint)] {
            let t = &theme;
            let rows = [t.background, t.surface].map(|back| back.mix(t.accent, SELECTED));
            for back in [t.background, t.surface, t.muted, shelf(t)].into_iter().chain(rows) {
                assert_readable("accent", t.accent, back, tint);
                assert_readable("text", t.foreground, back, tint);
                assert_readable("quiet text", t.muted_foreground, back, tint);
                assert!(contrast(t.ring, back) >= READABLE_LARGE && t.ring.a == 1.0, "focus ring, {tint:?}");
            }
            for back in [t.background, t.surface, t.muted, shelf(t)] {
                assert_readable("an error", t.danger, back, tint);
                assert_readable("a badge", t.danger, back.mix(t.danger, TINTED), tint);
            }
            for danger in [t.danger, t.danger_hover, t.danger_active] {
                assert_readable("text on a red button", t.danger_foreground, danger, tint);
            }
            let stage = stage(theme, tint);
            for t in [t, &stage.theme] {
                for accent in [t.accent, t.accent_hover, t.accent_active] {
                    assert_readable("text on the accent", t.accent_foreground, accent, tint);
                }
            }
            let t = &stage.theme;
            for back in stage.colours {
                for text in [t.accent, t.foreground, t.muted_foreground] {
                    assert_readable("Now playing", text, back, tint);
                }
                assert!(contrast(stage.unsung, back) >= READABLE_LARGE, "{tint:?}");
            }
        }
    }

    #[test]
    fn every_cover_gives_readable_colours() {
        let tints = tints();
        tints.iter().for_each(|&tint| check(tint));
        for (i, &from) in tints.iter().enumerate().step_by(7) {
            let to = tints[(i * 31 + 200) % tints.len()];
            [0.2, 0.5, 0.8].iter().for_each(|&t| check(from.mix(to, t)));
        }
    }
}
