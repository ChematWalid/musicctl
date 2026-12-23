//! The dialogs about playlists, which menus open.

use cpui::Ui;

use crate::components::playlist_forms::{import_form, merge_form, slice_form};
use crate::components::push_dialogs::{BeforePush, after_push, before_push};
use crate::components::versions_dialog::versions_dialog;
use crate::screens::previews;
use crate::state::loaded::Loaded;
use crate::state::playlist_actions::Forms;
use crate::state::shared::Shared;
use crate::state::versions::Versions;

pub fn dialogs(ui: &mut Ui<'_>, shared: &mut Shared, forms: &mut Forms, versions: &Loaded<Versions>) {
    let Forms { playlist, merge, slice, import } = forms;
    if let Some(version) = versions_dialog(ui, playlist, versions) {
        shared.go_back(ui, playlist, &version);
    }
    push(ui, shared);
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

/// Asks before a push, with what it would change, and tells what came of the last one.
fn push(ui: &mut Ui<'_>, shared: &mut Shared) {
    let args = &shared.push.args;
    let looking = shared.preview.of(args).is_some_and(|changes| changes.loading);
    let chosen = before_push(ui, &shared.push.question, looking, |ui| previews::show(ui, shared, args));
    match chosen {
        Some(BeforePush::Preview) => {
            let args = shared.push.args.clone();
            shared.preview(ui, "Push", args);
        }
        Some(BeforePush::Push) => shared.push(ui),
        None => {}
    }
    after_push(ui, &shared.push.done);
}
