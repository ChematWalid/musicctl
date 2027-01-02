//! What is done with several playlists at once.

use cpui::Ui;

use super::asked::{PlaylistsAction, SongAction};
use super::model::Model;
use super::picked::Picked;
use super::push::PRIVATE;
use super::shared::Shared;
use crate::args;
use crate::text::count_playlists;

impl Model {
    /// Does with the playlists `names`, of which there is at least one, what was asked.
    pub fn on_playlists(&mut self, ui: &mut Ui<'_>, names: Vec<String>, action: PlaylistsAction) {
        let shared = &mut self.shared;
        match action {
            PlaylistsAction::Songs(SongAction::Play) if names.len() == 1 => {
                shared.play_playlist(ui, &names[0], &[]);
            }
            PlaylistsAction::Songs(action) => self.on_songs(ui, &Picked::playlists(names), action),
            PlaylistsAction::Pin(pinned) => shared.pin_playlists(ui, &names, pinned),
            PlaylistsAction::Push => shared.ask_to_push(ui, &names, PRIVATE),
            PlaylistsAction::Export => self.forms.ask_to_export_several(ui, names),
            PlaylistsAction::Delete => shared.delete_playlists(ui, names),
        }
    }
}

impl Shared {
    /// Keeps them at the top of the sidebar, or no longer.
    pub fn pin_playlists(&mut self, ui: &Ui<'_>, names: &[String], pinned: bool) {
        let be = if names.len() == 1 { "is" } else { "are" };
        let (action, done) = if pinned { ("pin", "at the top now") } else { ("unpin", "not pinned now") };
        let args = [args!["playlist", action, "--"], names.to_vec()].concat();
        self.act(ui, args, format!("{} {be} {done}", called(names)));
    }

    /// One Undo brings all of them back.
    pub fn delete_playlists(&mut self, ui: &Ui<'_>, names: Vec<String>) {
        let done = match names.as_slice() {
            [name] => format!("Deleted {name}"),
            names => format!("Deleted {}. Their songs stay in the library.", called(names)),
        };
        let args = [args!["playlist", "delete", "--"], names.clone()].concat();
        self.edit_all(ui, names, args, done);
    }
}

/// What people call them.
pub(super) fn called(names: &[String]) -> String {
    match names {
        [name] => name.clone(),
        names => count_playlists(names.len()),
    }
}
