//! The volume of the player, and its mute button.

use std::time::Duration;

use cpui::{IconName, Ui};

use super::PlayerEvent;
use crate::nav::{Command, with_key};
use crate::state::client::Playback;
use crate::theme::{size, space};

/// What one notch of the wheel changes.
const STEP: f64 = 5.0;
/// The same for each pixel that a touchpad scrolls.
const PER_PIXEL: f64 = 0.2;
/// The wheel has stopped when nothing came for this long. Then the volume is set, once.
const REST: Duration = Duration::from_millis(150);

pub fn volume(ui: &mut Ui<'_>, now: &Playback, narrow: bool) -> Option<PlayerEvent> {
    // Without a player it is the one that the next song will have.
    let enabled = now.player.is_some() && now.volume.is_some();
    let turned = ui.local("wheel", || None::<(f64, Duration)>);
    let mut event = None;
    let row = ui.row().gap(space::TIGHT).items_center();
    let (shown, area) = row.children_with_response(|ui| {
        let dragged = ui.local("volume", || None::<f64>);
        let mut shown = dragged.or(turned.map(|(volume, _)| volume)).or(now.volume).unwrap_or(100.0);
        if mute(ui, now, shown) {
            event = Some(PlayerEvent::Mute(now.muted != Some(true)));
        }
        let slider = ui
            .slider(&mut shown, 0.0..=100.0)
            .step(1.0)
            .aria_label("Volume")
            .w(if narrow { size::VOLUME_NARROW } else { size::VOLUME })
            .min_h(size::HIT)
            .disabled(!enabled)
            .response();
        event =
            super::released(ui, "volume", dragged, shown, &slider).map(PlayerEvent::Volume).or(event.take());
        shown
    });

    let turned = wheel(ui, enabled && area.hovered(), shown).or(turned);
    let rested = turned.filter(|(_, at)| ui.elapsed().saturating_sub(*at) >= REST);
    if turned.is_some() && rested.is_none() {
        ui.request_repaint_after(REST);
    }
    ui.local_mut("wheel", || None, |kept| *kept = turned.filter(|_| rested.is_none()));
    rested.map(|(volume, _)| PlayerEvent::Volume(volume.round())).or(event)
}

/// Where the wheel turns `volume` to in this frame, and when that is.
fn wheel(ui: &Ui<'_>, over: bool, volume: f64) -> Option<(f64, Duration)> {
    let input = ui.input();
    let scroll = f64::from(input.scroll);
    if !over || scroll == 0.0 {
        return None;
    }
    let by = if input.scroll_notches { STEP * scroll.signum() } else { PER_PIXEL * scroll };
    Some(((volume - by).clamp(0.0, 100.0), ui.elapsed()))
}

/// The speaker. Returns whether it was clicked.
fn mute(ui: &mut Ui<'_>, now: &Playback, volume: f64) -> bool {
    let muted = now.muted == Some(true);
    let icon = match volume {
        _ if muted => IconName::VolumeOff,
        0.0 => IconName::VolumeOff,
        v if v < 50.0 => IconName::Volume,
        _ => IconName::VolumeHigh,
    };
    let name = if muted { "Unmute" } else { "Mute" };
    let tip = match &now.player {
        Some(player) if now.muted.is_none() => format!("{player} cannot be muted from here"),
        Some(_) => with_key(name, Command::Mute),
        None => "Nothing is playing".to_owned(),
    };
    let able = now.player.is_some() && now.muted.is_some();
    super::button(ui, icon, name, &tip, able)
}
