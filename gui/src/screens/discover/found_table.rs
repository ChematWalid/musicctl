//! The songs that Tarab suggests, and the button that adds them.

use cpui::{IconName, Ui};

use crate::components::bare_table::{bare, pressed_row};
use crate::components::menus::known::Known;
use crate::components::menus::menu_button;
use crate::components::menus::rows::{row_menu_on, select_rows};
use crate::components::menus::targets::target_menu;
use crate::components::menus::thing::suggestion_menu;
use crate::components::suggestion_row::{SuggestionArt, SuggestionEvent, suggestion_columns, suggestion_row};
use crate::state::client::Playback;
use crate::state::covers::Covers;
use crate::state::playlists::Target;
use crate::state::selection::Selection;
use crate::state::shared::Shared;
use crate::state::suggestions::{Suggestion, Suggestions};
use crate::text::count_tracks;
use crate::theme::{size, space, track_row};

/// The button that adds the `selected` ones of `count` songs (none: all) to a playlist.
pub(super) fn add_button(ui: &mut Ui<'_>, shared: &Shared, count: usize, selected: usize) -> Option<Target> {
    let mut target = None;
    ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
        let what = if selected == 0 { "Add all to…" } else { "Add selected to…" };
        let add = ui.button(what).icon(IconName::Plus).outline().disabled(count == 0).response();
        target = menu_button(ui, &add, || target_menu(shared.known_playlists())).event;
        let text = match selected {
            0 => count_tracks(count),
            n => format!("{n} of {count} selected"),
        };
        ui.text(text).muted();
    });
    target
}

/// Returns what was asked, and of which song.
///
/// Songs are taken one at a time: what the menu says depends on the song.
pub(super) fn songs_table(
    ui: &mut Ui<'_>,
    shared: &mut Shared,
    suggestions: &Suggestions,
    now: &Playback,
    selection: &mut Selection,
) -> Option<(usize, SuggestionEvent)> {
    let songs = suggestions.songs();
    let columns = suggestion_columns(&ui.theme());
    let (mut asked, before, height) = (None, selection.clone(), track_row(&ui.theme()));
    let Selection { rows, cursor, .. } = &mut *selection;
    let table = bare(ui, |ui| {
        let table = ui.table(&columns, songs.len()).row_height(height);
        table.selection(rows).selected(cursor).h_fill().show(|row, i| {
            let song = &songs[i];
            let progress = suggestions.progress(song, shared, now);
            let Shared { covers, playlists, likes, lyrics, .. } = &mut *shared;
            let known = Known { playlists: playlists.value.as_deref().unwrap_or_default(), likes, lyrics };
            let art = |ui: &Ui<'_>| pictures(ui, covers, song);
            if let Some(event) = suggestion_row(row, song, &progress, art, known) {
                asked = Some((i, event));
            }
        })
    });
    let area = table.response();
    let menu_open = ui.local("menu", || false);
    select_rows(ui, &table, songs, (selection, &before), menu_open);
    if let Some(row) = pressed_row(ui, &area, songs.len()) {
        selection.rows = [row].into();
    }
    let cursor = selection.first().copied().filter(|_| selection.len() == 1);
    let known = cursor.map(|row| &songs[row].artist).filter(|artist| shared.covers.has_artist(artist));
    let menu = |row: usize| {
        let progress = suggestions.progress(&songs[row], shared, now);
        suggestion_menu(&progress, shared.known_playlists(), known.map(String::as_str))
    };
    row_menu_on(ui, &area, cursor, menu).and_then(|event| Some((cursor?, event))).or(asked)
}

fn pictures(ui: &Ui<'_>, covers: &mut Covers, song: &Suggestion) -> SuggestionArt {
    SuggestionArt {
        song: match &song.cover {
            Some(path) => covers.at(ui, path, size::COVER_ROW),
            None => covers.song(ui, &song.label(), size::COVER_ROW),
        },
        seed: covers.song(ui, &song.seed, size::COVER_SMALL),
        seed_file: covers.file_of(&song.seed),
        known_artist: covers.has_artist(&song.artist),
    }
}
