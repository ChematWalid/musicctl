//! The bar at the bottom: what plays, and its controls.

mod modes;
mod seek;
mod transport;
mod volume;

use std::time::Duration;

use cpui::{IconName, Response, Theme, Ui};

use super::cover::cover_with;
use super::song_names::title_and_artist;
use crate::state::client::{Playback, Repeat, Shuffle, State};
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
    /// Silent or not; the volume stays.
    Mute(bool),
    Shuffle(Shuffle),
    Repeat(Repeat),
    /// Open the Now playing screen.
    Lyrics,
    /// Open what plays next.
    UpNext,
}

/// `position` is in seconds, counted to now; `art` is the cover of the track.
pub fn player_bar(ui: &mut Ui<'_>, now: &Playback, position: Option<f64>, art: &Art) -> Option<PlayerEvent> {
    let narrow = ui.window_size().0 < size::PLAYER_BAR_FROM;
    let side = if narrow { size::PLAYER_SIDE_NARROW } else { size::PLAYER_SIDE };
    let shelf = theme::shelf(&ui.theme());
    let mut event = None;
    let bar = ui.row().w_fill().h(size::PLAYER_BAR).px(space::MEDIUM).gap(space::LARGE);
    let ((), area) = bar.items_center().bg(shelf).children_with_response(|ui| {
        ui.row().w(side).gap(space::MEDIUM).items_center().children(|ui| {
            if track(ui, now, art) {
                event = Some(PlayerEvent::Lyrics);
            }
        });
        ui.column().w_fill().items_center().children(|ui| {
            let controls =
                ui.column().w_fill().max_w(size::SEEK).h(size::HIT + size::SEEK_ROW).items_center();
            controls.children(|ui| {
                // First, so that the buttons are above the part of it that reaches under them.
                let row = ui.row().absolute().left(0).right(0).bottom(0).h(size::SEEK_ROW);
                row.gap(space::SMALL).items_center().children(|ui| {
                    event = seek::seek(ui, now, position).map(PlayerEvent::Seek).or(event);
                });
                event = transport::transport(ui, now).or(event);
            });
        });
        ui.row().w(side).pr(space::SMALL).gap(space::TIGHT).items_center().justify_end().children(|ui| {
            if button(ui, IconName::ListOrdered, "Up next", "Up next", now.has_song()) {
                event = Some(PlayerEvent::UpNext);
            }
            event = volume::volume(ui, now, narrow).or(event);
        });
    });
    event = stop_menu(ui, &area, now).or(event);
    if now.state == State::Playing {
        ui.request_repaint_after(TICK);
    }
    event
}

/// What is not needed every day, for a right click on `target`.
fn stop_menu(ui: &mut Ui<'_>, target: &Response, now: &Playback) -> Option<PlayerEvent> {
    let mut event = None;
    ui.context_menu(target).children(|ui| {
        if ui.menu_item("Stop").icon(IconName::Stop).disabled(now.player.is_none()).clicked() {
            event = Some(PlayerEvent::Stop);
        }
    });
    event
}

fn button(ui: &mut Ui<'_>, icon: IconName, name: &str, tip: &str, enabled: bool) -> bool {
    let button = ui.button(name).icon(icon).icon_only().large().ghost().disabled(!enabled);
    // With the keyboard too, one can find out why it does nothing.
    button.focusable_when_disabled(true).tooltip(tip).clicked()
}

/// The cover, title and artist. Returns whether the cover was clicked: it opens Now playing.
fn track(ui: &mut Ui<'_>, now: &Playback, art: &Art) -> bool {
    if !now.has_song() {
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
