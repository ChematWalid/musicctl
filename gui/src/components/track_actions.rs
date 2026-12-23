//! What can be done with a list of songs, as buttons, and with those selected in it, as a menu.

use cpui::{IconName, Ui};

use super::like_button::like_name;
use super::link_text::{Words, album_words, artist_words};
use super::playlist_menu::target_items;
use crate::nav::{Command, keymap};
use crate::state::library::{Playlist, Source, Track};
use crate::state::playlists::Target;
use crate::text::count_tracks;

pub enum TrackAction {
    /// All that is shown.
    PlayAll,
    /// Pause what plays, or go on.
    Toggle,
    /// All that is shown, in random order.
    Shuffle,
    /// The selected songs; one alone goes on with the rest of the list.
    Play,
    /// The selected song, and nothing after it.
    PlayOnly,
    /// The selected songs, after the one in the player.
    PlayNext,
    /// The selected songs, after all that was added before.
    Queue,
    Add(Target),
    /// The selected songs, or no longer.
    Like(bool),
    /// The page of an artist or album.
    Open(Source),
    Remove,
    /// Before this row, counted from 0.
    Move(usize),
    /// To a position that the user types.
    MoveTo,
    Unpin,
    /// Selects nothing.
    Deselect,
}

/// Buttons for the whole list, whatever is selected in it.
/// `playing` tells whether it plays now or is paused; `None` if it is not in the player.
pub fn list_buttons(ui: &mut Ui<'_>, empty: bool, playing: Option<bool>) -> Option<TrackAction> {
    let mut action = None;
    let (name, icon, chosen) = match playing {
        None => ("Play", IconName::Play, TrackAction::PlayAll),
        Some(true) => ("Pause", IconName::Pause, TrackAction::Toggle),
        Some(false) => ("Resume", IconName::Play, TrackAction::Toggle),
    };
    // The same button, so that it keeps the keyboard.
    if ui.button(name).icon(icon).primary().disabled(empty && playing.is_none()).clicked() {
        action = Some(chosen);
    }
    if ui.button("Shuffle").icon(IconName::Shuffle).outline().disabled(empty).clicked() {
        action = Some(TrackAction::Shuffle);
    }
    action
}

/// What decides which actions there are.
pub struct TrackActions<'a> {
    /// Number of tracks shown, and of those selected.
    pub shown: usize,
    pub selected: usize,
    /// Whether one of the selected is pinned.
    pub pinned: bool,
    /// Whether all of them are liked.
    pub liked: bool,
    /// The pages of the artists and the album, if one song is selected.
    pub artists: Vec<Source>,
    pub album: Option<Source>,
    /// Whether they are entries of a playlist, and whether its order can change now.
    pub in_playlist: bool,
    pub sortable: bool,
    /// Where "up" and "down" put the selected rows; `None` at the ends.
    pub gaps: (Option<usize>, Option<usize>),
    /// A playlist is being changed.
    pub editing: bool,
    /// Those that tracks can be added to.
    pub playlists: &'a [Playlist],
}

/// The pages of the artists and of the album of `track`.
pub fn pages_of(track: &Track) -> (Vec<Source>, Option<Source>) {
    let pages = |words: Vec<Words>| words.into_iter().filter_map(|words| words.to);
    let artists = pages(artist_words(&track.artist, &track.artists)).collect();
    (artists, pages(album_words(&track.album, &track.album_artist)).next())
}

impl<'a> TrackActions<'a> {
    /// For one song, wherever it is shown.
    pub fn of_song(track: &Track, liked: bool, editing: bool, playlists: &'a [Playlist]) -> TrackActions<'a> {
        let (artists, album) = pages_of(track);
        TrackActions {
            shown: 1,
            selected: 1,
            pinned: false,
            liked,
            artists,
            album,
            in_playlist: false,
            sortable: false,
            gaps: (None, None),
            editing,
            playlists,
        }
    }

    fn locked(&self) -> bool {
        self.selected == 0 || self.editing
    }

    /// The keys that move the selected rows.
    pub fn keys(&self, ui: &mut Ui<'_>) -> Option<TrackAction> {
        let mut action = None;
        if self.sortable && !self.locked() {
            let (up, down) = self.gaps;
            for (command, gap) in [(Command::MoveUp, up), (Command::MoveDown, down)] {
                if ui.action(command) {
                    action = gap.map(TrackAction::Move);
                }
            }
        }
        action
    }

    fn play_items(&self, ui: &mut Ui<'_>) -> Option<TrackAction> {
        let mut action = None;
        let play =
            if self.selected > 1 { format!("Play {}", count_tracks(self.selected)) } else { "Play".into() };
        if ui.menu_item(play).icon(IconName::Play).disabled(self.selected == 0).clicked() {
            action = Some(TrackAction::Play);
        }
        if self.selected == 1 && ui.menu_item("Play only this").clicked() {
            action = Some(TrackAction::PlayOnly);
        }
        if ui.menu_item("Play next").icon(IconName::ListOrdered).disabled(self.selected == 0).clicked() {
            action = Some(TrackAction::PlayNext);
        }
        if ui.menu_item("Add to the queue").disabled(self.selected == 0).clicked() {
            action = Some(TrackAction::Queue);
        }
        action
    }

    /// Items for the menu of the tracks.
    pub fn menu(&self, ui: &mut Ui<'_>) -> Option<TrackAction> {
        let mut action = self.play_items(ui);
        let locked = self.locked();
        if ui.menu_item(like_name(self.liked)).icon(IconName::Heart).disabled(self.selected == 0).clicked() {
            action = Some(TrackAction::Like(!self.liked));
        }
        ui.submenu("Add to").icon(IconName::Plus).disabled(locked).children(|ui| {
            if let Some(target) = target_items(ui, self.playlists) {
                action = Some(TrackAction::Add(target));
            }
        });
        action = self.go_items(ui).or(action);
        if !self.in_playlist {
            return action;
        }
        if self.sortable {
            ui.menu_separator();
            action = self.move_items(ui).or(action);
        }
        ui.menu_separator();
        if self.pinned && ui.menu_item("Unpin").icon(IconName::PinOff).clicked() {
            action = Some(TrackAction::Unpin);
        }
        if ui.menu_item("Remove…").icon(IconName::Trash).danger().disabled(locked).clicked() {
            action = Some(TrackAction::Remove);
        }
        action
    }

    fn go_items(&self, ui: &mut Ui<'_>) -> Option<TrackAction> {
        let mut to = None;
        match self.artists.as_slice() {
            [] => {}
            [artist] => to = ui.menu_item("Go to artist").clicked().then_some(artist),
            several => {
                ui.submenu("Go to artist").children(|ui| {
                    for artist in several {
                        to = ui.menu_item(artist.title()).clicked().then_some(artist).or(to);
                    }
                });
            }
        }
        if let Some(album) = &self.album {
            to = ui.menu_item("Go to album").clicked().then_some(album).or(to);
        }
        to.cloned().map(TrackAction::Open)
    }

    fn move_items(&self, ui: &mut Ui<'_>) -> Option<TrackAction> {
        let mut action = None;
        let (up, down) = self.gaps;
        for (name, gap, command) in [
            ("Move to the start", Some(0), None),
            ("Move up", up, Some(Command::MoveUp)),
            ("Move down", down, Some(Command::MoveDown)),
            ("Move to the end", Some(self.shown), None),
        ] {
            let mut item = ui.menu_item(name).disabled(self.locked() || gap.is_none());
            if let Some(keys) = command.and_then(|c| keymap().keys(c).next()) {
                item = item.shortcut(keys);
            }
            if item.clicked() {
                action = gap.map(TrackAction::Move);
            }
        }
        if ui.menu_item("Move to position…").disabled(self.locked()).clicked() {
            action = Some(TrackAction::MoveTo);
        }
        action
    }
}
