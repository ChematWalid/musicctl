//! The look: every colour, distance, width and text size has its name here.
//!
//! Colours and the sizes of body text, headings, controls and corners are the fields of CPUI's
//! [`Theme`], read with `ui.theme()`. The rest are the constants below, in logical pixels.

use cpui::Theme;

/// Colours and control sizes on a light desktop.
pub fn light() -> Theme {
    Theme::light()
}

/// Colours and control sizes on a dark desktop.
pub fn dark() -> Theme {
    Theme::dark()
}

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
    /// The edge of a screen, and the groups on it.
    pub const LARGE: f32 = 16.0;
    /// Above the first and below the last line of lyrics.
    pub const WIDE: f32 = 40.0;
}

/// Text sizes besides those of the [`Theme`].
pub mod text {
    pub const LYRIC: f32 = 18.0;
    /// The line that is sung now.
    pub const LYRIC_SUNG: f32 = 24.0;
}

/// Widths and heights.
pub mod size {
    /// The window at first, and at its smallest.
    pub const WINDOW: (f32, f32) = (1200.0, 760.0);
    pub const WINDOW_MIN: (f32, f32) = (900.0, 480.0);
    pub const SIDEBAR: f32 = 220.0;
    pub const PLAYER_BAR: f32 = 60.0;

    /// A window narrower than this shows track details only on request.
    pub const DETAILS_FROM: f32 = 1100.0;
    pub const DETAILS: f32 = 320.0;
    pub const DETAILS_NARROW: f32 = 260.0;

    /// A window narrower than this gets the narrow player bar.
    pub const PLAYER_BAR_FROM: f32 = 1000.0;
    pub const NOW_PLAYING: f32 = 240.0;
    pub const NOW_PLAYING_NARROW: f32 = 150.0;
    pub const VOLUME: f32 = 100.0;
    pub const VOLUME_NARROW: f32 = 60.0;
    pub const JOB_PROGRESS: f32 = 120.0;

    /// Columns of tables.
    pub const COLUMN_GRIP: f32 = 24.0;
    pub const COLUMN_INDEX: f32 = 44.0;
    pub const COLUMN_LENGTH: f32 = 80.0;
    pub const COLUMN_NAME: f32 = 90.0;
    pub const COLUMN_NUMBER: f32 = 110.0;
    pub const COLUMN_TIME: f32 = 150.0;

    /// Inputs, by what goes into them.
    pub const INPUT_COUNT: f32 = 110.0;
    pub const INPUT_NUMBER: f32 = 120.0;
    pub const INPUT_WORD: f32 = 160.0;
    pub const INPUT_KIND: f32 = 180.0;
    pub const INPUT_SERVICE: f32 = 200.0;
    pub const INPUT_CHOICE: f32 = 260.0;
    pub const INPUT_SEED: f32 = 280.0;
    pub const INPUT_NAMES: f32 = 300.0;
    pub const INPUT_CODE: f32 = 320.0;
    /// Forms: their lines would be too long to read across a wide window.
    pub const FORM: f32 = 640.0;
    pub const FORM_SHORT: f32 = 560.0;

    pub const STAT_TILE: f32 = 170.0;
    /// The line between rows where dragged ones would go.
    pub const DROP_LINE: f32 = 2.0;
    /// Longest message and command result before they scroll.
    pub const PROBLEM_MAX: f32 = 160.0;
    pub const RESULT_MAX: f32 = 120.0;
}
