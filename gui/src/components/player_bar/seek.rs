//! The position in the track.

use cpui::Ui;

use crate::state::client::Playback;
use crate::text::clock;

/// Taller than it looks, so that it is easily hit; more would reach into the buttons above.
const SEEK_HIT: f32 = 24.0;

/// Returns the second to go to, once the user lets go of the slider.
pub fn seek(ui: &mut Ui<'_>, now: &Playback, position: Option<f64>) -> Option<f64> {
    let dragged = ui.local("seek", || None::<f64>);
    let duration = now.duration.filter(|&d| d > 0.0);
    let mut shown = dragged.or(position).unwrap_or_default();
    let time = |known: Option<f64>| known.map_or("–:––".into(), clock);
    ui.text(time(position.map(|_| shown))).muted().text_sm().tabular_nums(true);
    let spoken = clock(shown);
    let slider = ui
        .slider(&mut shown, 0.0..=duration.unwrap_or(1.0))
        .step(1.0)
        .aria_label("Position")
        .aria_value(spoken)
        .w_fill()
        .min_h(SEEK_HIT)
        .disabled(position.is_none() || duration.is_none() || now.can_seek == Some(false))
        .response();
    ui.text(time(duration)).muted().text_sm().tabular_nums(true);
    super::released(ui, "seek", dragged, shown, &slider)
}
