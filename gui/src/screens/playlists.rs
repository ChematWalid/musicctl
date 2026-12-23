//! The dialogs that the menus about playlists open.

use cpui::Ui;

use crate::components::playlist_forms::{import_form, merge_form, slice_form};
use crate::state::playlist_actions::Forms;
use crate::state::shared::Shared;
use crate::state::versions::Versions;

pub fn dialogs(ui: &mut Ui<'_>, shared: &mut Shared, forms: &mut Forms) {
    let Forms { playlist, merge, slice, import } = forms;
    let names = shared.playlist_names();
    let mut others = shared.playlist_options();
    others.retain(|(name, _)| name != playlist);
    if merge_form(ui, playlist, &others, merge) {
        shared.merge_playlists(ui, playlist, std::mem::take(merge));
    }
    if slice_form(ui, playlist, &others, names.contains(&slice.name), slice) {
        shared.slice_playlist(ui, playlist, slice);
    }
    let exists = names.iter().any(|name| name == import.name.trim());
    if import_form(ui, exists, import) {
        shared.import_playlists(ui, import);
    }
}
