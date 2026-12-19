//! The volume of the player.

use cpui::{IconName, Ui};

use crate::theme::size;

/// Returns the volume to set, once the user lets go of the slider. `None`: the player has none.
pub fn volume(ui: &mut Ui<'_>, volume: Option<f64>, narrow: bool) -> Option<f64> {
    let dragged = ui.local("volume", || None::<f64>);
    let mut shown = dragged.or(volume).unwrap_or(100.0);
    let icon = match shown {
        0.0 => IconName::VolumeOff,
        v if v < 50.0 => IconName::Volume,
        _ => IconName::VolumeHigh,
    };
    ui.icon(icon);
    let slider = ui
        .slider(&mut shown, 0.0..=100.0)
        .step(1.0)
        .aria_label("Volume")
        .w(if narrow { size::VOLUME_NARROW } else { size::VOLUME })
        .min_h(size::HIT)
        .disabled(volume.is_none())
        .response();
    super::released(ui, "volume", dragged, shown, &slider)
}
