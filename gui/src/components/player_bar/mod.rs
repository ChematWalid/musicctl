//! The bar at the bottom: what plays, and its controls.

mod seek;
mod transport;
mod volume;

use std::time::Duration;

use cpui::{IconName, Response, Theme, Ui};

use super::cover::cover_with;
use super::song_names::title_and_artist;
use crate::state::client::{Playback, State};
use crate::state::covers::Art;
use crate::theme::{self, COVER_SCRIM, ON_SCRIM, size, space};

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
    /// Open the Now playing screen.
    Lyrics,
}

/// `position` is in seconds, counted to now; `art` is the cover of the track.
pub fn player_bar(ui: &mut Ui<'_>, now: &Playback, position: Option<f64>, art: &Art) -> Option<PlayerEvent> {
    let narrow = ui.window_size().0 < size::PLAYER_BAR_FROM;
    let side = if narrow { size::PLAYER_SIDE_NARROW } else { size::PLAYER_SIDE };
    let shelf = theme::shelf(&ui.theme());
    let mut event = None;
    let bar = ui.row().w_fill().h(size::PLAYER_BAR).px(space::MEDIUM).gap(space::LARGE);
    bar.items_center().bg(shelf).children(|ui| {
        ui.row().w(side).gap(space::MEDIUM).items_center().children(|ui| {
            if track(ui, now, art) {
                event = Some(PlayerEvent::Lyrics);
            }
        });
        ui.column().w_fill().items_center().children(|ui| {
            let controls = ui.column().w_fill().max_w(size::SEEK).h(size::HIT + seek::HEIGHT).items_center();
            controls.children(|ui| {
                // First, so that the buttons are above the part of it that reaches under them.
                let row = ui.row().absolute().left(0).right(0).bottom(0).h(seek::HEIGHT);
                row.gap(space::SMALL).items_center().children(|ui| {
                    event = seek::seek(ui, now, position).map(PlayerEvent::Seek).or(event);
                });
                event = transport::transport(ui, now).or(event);
            });
        });
        ui.row().w(side).pr(space::SMALL).gap(space::TIGHT).items_center().justify_end().children(|ui| {
            event = volume::volume(ui, now.volume, narrow).map(PlayerEvent::Volume).or(event);
        });
    });
    if now.state == State::Playing {
        ui.request_repaint_after(TICK);
    }
    event
}

/// The cover, title and artist. Returns whether the cover was clicked: it opens Now playing.
fn track(ui: &mut Ui<'_>, now: &Playback, art: &Art) -> bool {
    if now.player.is_none() {
        ui.text("Nothing is playing").muted();
        return false;
    }
    let title = now.title.as_deref().or(now.player.as_deref()).unwrap_or_default();
    let mut open = false;
    cover_with(ui, art, now.file.as_deref().unwrap_or(title), size::COVER_PLAYER, "", |ui| {
        let t = ui.theme();
        let clear = Theme { muted: COVER_SCRIM, foreground: ON_SCRIM.alpha(0.0), ..t };
        let over = Theme { control_height: size::COVER_PLAYER, radius: 0.0, ..clear };
        let hovered = ui.local("hovered", || false);
        let shown = Theme { foreground: if hovered { ON_SCRIM } else { clear.foreground }, ..over };
        let lyrics = ui.with_theme(shown, |ui| {
            let button = ui.button("Lyrics").icon(IconName::Mic).icon_only().ghost();
            button.tooltip("Cover and lyrics").response()
        });
        if lyrics.hovered() != hovered {
            ui.local_mut("hovered", || false, |kept| *kept = lyrics.hovered());
            ui.request_repaint();
        }
        open = lyrics.clicked();
    });
    title_and_artist(ui, title, now.artist.as_deref().unwrap_or_default(), false);
    open
}

/// Keeps under `key` where a slider is dragged to; returns that value when it is let go.
fn released(ui: &mut Ui<'_>, key: &str, dragged: Option<f64>, shown: f64, slider: &Response) -> Option<f64> {
    let value = if slider.changed() { Some(shown) } else { dragged };
    // With the keyboard the value changes without a press.
    let done = value.is_some() && !slider.pressed();
    ui.local_mut(key, || None, |kept| *kept = value.filter(|_| !done));
    value.filter(|_| done).map(|_| shown)
}
