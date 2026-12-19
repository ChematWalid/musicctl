//! The bar at the bottom: what plays, and its controls.

mod seek;
mod transport;
mod volume;

use std::time::Duration;

use cpui::{IconName, Response, Ui};

use crate::state::client::{Playback, State};
use crate::theme::{size, space};

/// How often the position is drawn again while music plays.
const TICK: Duration = Duration::from_millis(500);

/// What the user asked of the player.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum PlayerEvent {
    Previous,
    /// Play or pause.
    Toggle,
    Next,
    Stop,
    /// To this second of the track.
    Seek(f64),
    /// From 0 to 100.
    Volume(f64),
    Lyrics,
}

/// `position` is in seconds, counted to now.
pub fn player_bar(ui: &mut Ui<'_>, now: &Playback, position: Option<f64>) -> Option<PlayerEvent> {
    let idle = now.player.is_none();
    let narrow = ui.window_size().0 < size::PLAYER_BAR_FROM;
    let mut event = None;
    let bar = ui.row().w_fill().h(size::PLAYER_BAR).px(space::LARGE).gap(space::MEDIUM);
    bar.items_center().bg_surface().children(|ui| {
        event = transport::transport(ui, now);
        track(ui, now, narrow);
        event = seek::seek(ui, now, position).map(PlayerEvent::Seek).or(event);
        event = volume::volume(ui, now.volume, narrow).map(PlayerEvent::Volume).or(event);
        let lyrics = ui.button("Lyrics").icon(IconName::Mic).ghost().tooltip("Lyrics of this track");
        if if narrow { lyrics.icon_only() } else { lyrics }.disabled(idle).clicked() {
            event = Some(PlayerEvent::Lyrics);
        }
    });
    if now.state == State::Playing {
        ui.request_repaint_after(TICK);
    }
    event
}

/// Title and artist.
fn track(ui: &mut Ui<'_>, now: &Playback, narrow: bool) {
    ui.column().w(if narrow { size::NOW_PLAYING_NARROW } else { size::NOW_PLAYING }).children(|ui| {
        if now.player.is_none() {
            ui.text("Nothing is playing").muted();
            return;
        }
        let title = now.title.as_deref().or(now.player.as_deref()).unwrap_or_default();
        // Not as wide as the column: an Arabic title would go to its far side.
        ui.text(title).truncate();
        ui.text(now.artist.as_deref().unwrap_or_default()).muted().text_sm().truncate();
    });
}

/// Keeps under `key` where a slider is dragged to; returns that value when it is let go.
fn released(ui: &mut Ui<'_>, key: &str, dragged: Option<f64>, shown: f64, slider: &Response) -> Option<f64> {
    let value = if slider.changed() { Some(shown) } else { dragged };
    // With the keyboard the value changes without a press.
    let done = value.is_some() && !slider.pressed();
    ui.local_mut(key, || None, |kept| *kept = value.filter(|_| !done));
    value.filter(|_| done).map(|_| shown)
}
