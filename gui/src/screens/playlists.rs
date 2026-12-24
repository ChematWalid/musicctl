//! The dialogs about playlists, which menus open.

use cpui::Ui;

use crate::components::menus::known::Known;
use crate::components::playlist_forms::{export_form, import_form, merge_form, slice_form};
use crate::components::push_dialogs::{BeforePush, after_push, before_push};
use crate::components::smart_rule_form::delete_form;
use crate::components::tag_form::tag_form;
use crate::components::versions_dialog::versions_dialog;
use crate::screens::previews;
use crate::screens::stats::on_stats;
use crate::state::loaded::Loaded;
use crate::state::options::pairs;
use crate::state::playlist_actions::Forms;
use crate::state::playlists::Export;
use crate::state::shared::Shared;
use crate::state::smart::Smart;
use crate::state::versions::Versions;

pub fn dialogs(
    ui: &mut Ui<'_>,
    shared: &mut Shared,
    smart: &mut Smart,
    forms: &mut Forms,
    versions: &Loaded<Versions>,
) {
    let Forms { playlist, merge, slice, export, import, tags } = forms;
    if tag_form(ui, tags, shared.editing) {
        shared.save_tags(ui, tags);
    }
    if let Some(version) = versions_dialog(ui, playlist, versions) {
        shared.go_back(ui, playlist, &version);
    }
    push(ui, shared);
    if delete_form(ui, &mut smart.doomed) {
        shared.delete_smart(ui, &smart.doomed.name, smart.doomed.with_playlist);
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
    export_dialog(ui, shared, playlist, export);
    let exists = names.iter().any(|name| name == import.name.trim());
    if import_form(ui, exists, import) {
        shared.import_playlists(ui, import);
    }
}

fn export_dialog(ui: &mut Ui<'_>, shared: &mut Shared, playlist: &str, export: &mut Export) {
    let formats = shared.lists().map(|lists| pairs(&lists.playlist_files)).unwrap_or_default();
    if export_form(ui, playlist, &formats, export) {
        let format = export.format.clone();
        if export.all {
            shared.export_all_playlists(ui, format);
        } else {
            shared.export_playlist(ui, playlist, format);
        }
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
    let Shared { covers, playlists, likes, lyrics, push, .. } = &mut *shared;
    let known = Known { playlists: playlists.value.as_deref().unwrap_or_default(), likes, lyrics };
    let asked = after_push(ui, &push.done, known, |label| covers.file_of(label));
    if let Some(event) = asked {
        on_stats(ui, shared, event);
    }
}
