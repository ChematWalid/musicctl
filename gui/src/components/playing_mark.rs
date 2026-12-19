//! The sign on the cover of the track that is in the player.

use cpui::{Rect, Ui};

use crate::theme::{COVER_SCRIM, ON_SCRIM};

/// Covers a cover `side` wide: bars while it plays, two strokes while it is paused.
pub fn playing_mark(ui: &mut Ui<'_>, side: f32, playing: bool) {
    let bars: &[f32] = if playing { &[0.5, 1.0, 0.7] } else { &[0.8, 0.8] };
    ui.canvas(side, side).pointer_events_none().paint(|p| {
        p.rect(Rect::new(0.0, 0.0, side, side), COVER_SCRIM);
        let (width, gap, tall) = (3.0, if playing { 2.0 } else { 4.0 }, (side * 0.4).round());
        let count = bars.len() as f32;
        let left = ((side - count * width - (count - 1.0) * gap) / 2.0).round();
        for (i, bar) in bars.iter().enumerate() {
            let height = (tall * bar).round();
            // Bars stand on a line, the strokes are centred.
            let top = if playing { (side + tall) / 2.0 - height } else { (side - height) / 2.0 };
            p.rounded(Rect::new(left + i as f32 * (width + gap), top, width, height), 1.0, ON_SCRIM);
        }
    });
}
