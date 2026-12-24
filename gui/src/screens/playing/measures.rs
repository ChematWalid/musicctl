//! How large the parts of the page about the song that plays are.

use crate::theme::{size, space, text};

/// How large the parts of the stage are.
pub struct Measures {
    /// The cover is beside its names, not above them.
    pub beside: bool,
    /// Of the cover.
    pub side: f32,
    /// Width of the names, and the lines of the title.
    pub names: f32,
    pub lines: u32,
    /// Size of the lyrics.
    pub lyric: f32,
}

impl Measures {
    /// `width` is that of the page, and `height` that of the window.
    ///
    /// Below the cover are the names, and what comes next. In a low window, what would be below the cover is
    /// beside it when no lyrics are there. `scale` is the text size of the system.
    pub fn of((width, height): (f32, f32), scale: f32, wordless: bool, has_next: bool) -> Measures {
        let height = height - size::PLAYER_BAR;
        let (names, after) = (
            if height < size::ROOMY_FROM { size::STAGE_NAMES_LOW } else { size::STAGE_NAMES },
            size::STAGE_NEXT,
        );
        let words = scale * (names + if has_next { after } else { 0.0 });
        let room = height - 2.0 * space::WIDE - words;
        let beside = wordless && height < size::ROOMY_FROM;
        let room = if beside { height - 2.0 * space::WIDE } else { room };
        let side = room.min(width * size::STAGE_SHARE).clamp(size::COVER_STAGE_MIN, size::COVER_STAGE);
        let side = (side / size::COVER_STAGE_STEP).floor() * size::COVER_STAGE_STEP;
        let least = (size::STAGE_NAMES_WIDE * scale).min(width * size::STAGE_SHARE);
        let names = if beside { width - side - 3.0 * space::WIDE } else { side.max(least) };
        Measures {
            beside,
            side,
            names: names.min(size::COVER_STAGE),
            lines: if beside || side >= size::STAGE_TWO_LINES_FROM { 2 } else { 1 },
            lyric: if width - side < size::LYRIC_FROM { text::LYRIC_NARROW } else { text::LYRIC },
        }
    }
}
