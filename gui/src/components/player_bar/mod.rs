//! The bar at the bottom: what plays, and its controls.

mod modes;
mod seek;
mod track;
mod transport;
mod volume;

use std::time::Duration;

use cpui::{Color, IconName, Response, Ui};

pub use self::modes::{next_repeat, next_shuffle};
use super::drop_target::drop_target;
use super::like_button::LikeButton;
use super::menus::player::PlayingMenu;
use super::menus::targets::target_menu;
use super::menus::{Spot, menu_button, menu_on};
use crate::nav::{Command, with_key};
use crate::state::asked::SongAction;
use crate::state::client::{Playback, Repeat, Shuffle, State};
use crate::state::covers::Art;
use crate::state::dragging::Dragged;
use crate::state::library::{Playlist, Source};
use crate::state::playlists::Target;
use crate::state::tabs::Beside;
use crate::theme::{self, size, space};

/// How often the position is drawn again while music plays.
const TICK: Duration = Duration::from_millis(500);

/// What the user asked of the player.
#[derive(Clone, Debug, PartialEq)]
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
    /// Like the song, or no longer.
    Like,
    /// Show the list that plays, or the page of an artist.
    Open(Source),
    /// Something else asked of the song.
    Song(SongAction),
    /// Download the song of this preview.
    Add(Target),
    /// The dragged songs were dropped on what plays next.
    Drop,
}

pub struct PlayerBar<'a> {
    pub now: &'a Playback,
    /// Seconds into the track, counted to now.
    pub position: Option<f64>,
    /// The cover of the track.
    pub art: &'a Art,
    /// The list that it comes from, if it can be shown.
    pub from: Option<&'a Source>,
    /// Those that a preview can be added to.
    pub playlists: &'a [Playlist],
    pub liked: bool,
    /// Whether there may be lyrics to look for.
    pub lyrics: bool,
    /// Songs that can be dropped on what plays next.
    pub dragged: Option<&'a Dragged>,
    /// Its background.
    pub shelf: Color,
    /// Other music was asked for and does not play yet.
    pub starting: bool,
    /// What of Now playing is in front of the page: its control closes it.
    pub open: Option<Beside>,
}

impl PlayerBar<'_> {
    /// The seek bar is drawn first, so that the buttons are above the part of it that reaches under them.
    pub fn show(&self, ui: &mut Ui<'_>) -> Option<PlayerEvent> {
        let PlayerBar { now, position, .. } = *self;
        let narrow = ui.window_size().0 < size::PLAYER_BAR_FROM;
        let (song, side) =
            if narrow { size::PLAYER_SIDES_NARROW } else { (size::PLAYER_SIDE, size::PLAYER_SIDE) };
        let mut event = None;
        let bar = ui.row().w_fill().h(size::PLAYER_BAR).px(space::MEDIUM).gap(space::LARGE);
        let ((), area) = bar.items_center().bg(self.shelf).children_with_response(|ui| {
            let row = ui.row().w(song).gap(space::MEDIUM).items_center();
            event = row.children(|ui| self.song(ui));
            ui.column().w_fill().items_center().children(|ui| {
                let height = theme::transport(&ui.theme()) + size::SEEK_ROW;
                let controls = ui.column().w_fill().max_w(size::SEEK).h(height).items_center();
                controls.children(|ui| {
                    let row = ui.row().absolute().left(0).right(0).bottom(0).h(size::SEEK_ROW);
                    row.gap(space::SMALL).items_center().children(|ui| {
                        event = seek::seek(ui, now, position).map(PlayerEvent::Seek).or(event.take());
                    });
                    event = transport::transport(ui, &self.menu(), self.starting).or(event.take());
                });
            });
            event = self.side(ui, side, narrow).or(event.take());
        });
        event = menu_on(ui, Spot::of(&area), || self.menu().menu()).event.or(event.take());
        if now.state == State::Playing {
            ui.request_repaint_after(TICK);
        }
        event
    }

    /// What comes next, and the volume.
    fn side(&self, ui: &mut Ui<'_>, width: f32, narrow: bool) -> Option<PlayerEvent> {
        let row = ui.row().w(width).pr(space::SMALL).gap(space::TIGHT).items_center().justify_end();
        row.children(|ui| {
            let open = self.open == Some(Beside::UpNext);
            let name = if open { "Close Up next" } else { "Up next" };
            let tip = with_key(name, Command::UpNext);
            let (theme, place) = (ui.theme(), ui.row());
            let place = if open { place.rounded(theme.radius).bg(theme.muted) } else { place };
            let (next, area) = place.children_with_response(|ui| {
                button(ui, IconName::ListOrdered, name, &tip, self.now.has_song())
            });
            let says = |_: &Dragged| {
                let runs = self.now.player.is_some();
                Some(if runs { Ok("Add to the queue".into()) } else { Err("Nothing is playing".into()) })
            };
            let dropped = drop_target(ui, self.dragged, area.rect(), says);
            let event = dropped.then_some(PlayerEvent::Drop).or(next.then_some(PlayerEvent::UpNext));
            volume::volume(ui, self.now, narrow).or(event)
        })
    }

    fn menu(&self) -> PlayingMenu<'_> {
        let PlayerBar { now, liked, lyrics, from, playlists, .. } = *self;
        PlayingMenu { now, liked, lyrics, from, playlists }
    }

    /// What plays, its heart, and for a preview the button to keep it.
    fn song(&self, ui: &mut Ui<'_>) -> Option<PlayerEvent> {
        let event = track::track(ui, self.art, &self.menu(), self.open == Some(Beside::Lyrics));
        let like = self.now.can_be_liked() && LikeButton::playing(self.liked, self.now.preview).show(ui);
        let add = if self.now.preview { add_menu(ui, self.playlists) } else { None };
        add.map(PlayerEvent::Add).or(like.then_some(PlayerEvent::Like)).or(event)
    }
}

/// Downloads the song that is only streamed.
fn add_menu(ui: &mut Ui<'_>, playlists: &[Playlist]) -> Option<Target> {
    let add = ui.button("Add to library").icon(IconName::Plus).icon_only().large().ghost();
    let add = add.tooltip("Download this song and add it to…").response();
    menu_button(ui, &add, || target_menu(playlists)).event
}

/// It keeps its place for the keyboard when it is off: one can find out why it does nothing.
fn button(ui: &mut Ui<'_>, icon: IconName, name: &str, tip: &str, enabled: bool) -> bool {
    let button = ui.button(name).icon(icon).icon_only().large().ghost().disabled(!enabled);
    button.focusable_when_disabled(true).tooltip(tip).clicked()
}

/// Keeps under `key` where a slider is dragged to; returns that value when it is let go.
///
/// With the keyboard the value changes without a press.
fn released(ui: &mut Ui<'_>, key: &str, dragged: Option<f64>, shown: f64, slider: &Response) -> Option<f64> {
    let value = if slider.changed() { Some(shown) } else { dragged };
    let done = value.is_some() && !slider.pressed();
    ui.local_mut(key, || None, |kept| *kept = value.filter(|_| !done));
    value.filter(|_| done).map(|_| shown)
}
