//! The dialogs about playlists, which menus open.

use cpui::Ui;

use crate::components::playlist_forms::{import_form, merge_form, slice_form};
use crate::components::versions_dialog::versions_dialog;
use crate::state::loaded::Loaded;
use crate::state::playlist_actions::Forms;
use crate::state::shared::Shared;
use crate::state::versions::Versions;

pub fn dialogs(ui: &mut Ui<'_>, shared: &mut Shared, forms: &mut Forms, versions: &Loaded<Versions>) {
    let Forms { playlist, merge, slice, import } = forms;
    if let Some(version) = versions_dialog(ui, playlist, versions) {
        shared.go_back(ui, playlist, &version);
    }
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
