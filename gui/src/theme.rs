//! Names for distances and widths, in logical pixels.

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
}

/// Widths and heights.
pub mod size {
    pub const PLAYER_BAR: f32 = 60.0;

    /// A window narrower than this gets the narrow player bar.
    pub const PLAYER_BAR_FROM: f32 = 1000.0;
    pub const NOW_PLAYING: f32 = 240.0;
    pub const NOW_PLAYING_NARROW: f32 = 150.0;
    pub const VOLUME: f32 = 100.0;
    pub const VOLUME_NARROW: f32 = 60.0;
    pub const JOB_PROGRESS: f32 = 120.0;

    /// Longest message and command result before they scroll.
    pub const PROBLEM_MAX: f32 = 160.0;
}
