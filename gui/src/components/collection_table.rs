//! All artists or albums, a row for each.

use cpui::{Align, Color, FontWeight, Response, TableColumn, Theme, Ui};

use super::bare_table::bare;
use super::link_text::{Look, Words, artist_words, link_text};
use super::menus::rows::{hold_cursor, row_menu_on};
use super::menus::song::collection_menu;
use super::play_cover::play_cover;
use crate::state::asked::SongAction;
use crate::state::covers::Art;
use crate::state::library::{Playlist, Source};
use crate::text::{count_plays, count_tracks};
use crate::theme::{grown, size, space, track_row};

/// An artist or album as its row shows it.
pub struct Entry {
    pub name: String,
    /// The artist of an album.
    pub artist: String,
    /// The number of albums, or the year.
    pub more: String,
    pub tracks: usize,
    pub plays: usize,
    pub file: String,
    pub source: Source,
}

pub enum CollectionEvent {
    Open(Source),
    Play(Source),
    /// Something else asked of it.
    Songs(Source, SongAction),
}

/// How much of the window the numbers may take from the names.
const NUMBERS: f32 = 0.4;

/// Whether there is room for the number of songs too.
fn has_songs(ui: &Ui<'_>) -> bool {
    3.0 * grown(&ui.theme(), size::COLUMN_ADDED) <= NUMBERS * ui.window_size().0
}

fn columns<'a>(theme: &Theme, songs: bool) -> Vec<TableColumn<'a>> {
    let number = |title| TableColumn::new(title).w(grown(theme, size::COLUMN_ADDED)).align(Align::End);
    let songs = songs.then(|| number("Songs"));
    [TableColumn::new("Name").w_fill(), number("More")]
        .into_iter()
        .chain(songs)
        .chain([number("Plays")])
        .collect()
}

/// `entry` and `art` are asked for rows on screen only. `cursor` is the row of the keyboard. Returns the area
/// too, for its scroll position.
pub fn collection_table(
    ui: &mut Ui<'_>,
    count: usize,
    (cursor, playlists): (&mut Option<usize>, &[Playlist]),
    entry: impl Fn(usize) -> Entry,
    mut art: impl FnMut(&Ui<'_>, &str) -> Art,
) -> (Option<CollectionEvent>, Response) {
    let songs = has_songs(ui);
    let (columns, before, mut event) = (columns(&ui.theme(), songs), *cursor, None);
    let table = bare(ui, |ui| {
        let height = track_row(&ui.theme());
        let table = ui.table(&columns, count).row_height(height).selected(cursor).h_fill();
        table.show(|row, i| {
            let it = entry(i);
            event = row.cell(|ui| name(ui, &it, &art(ui, &it.file))).or(event.take());
            let tracks = songs.then(|| count_tracks(it.tracks));
            for text in [Some(it.more), tracks, Some(count_plays(it.plays))].into_iter().flatten() {
                row.cell(|ui| drop(ui.text(text).muted().tabular_nums(true)));
            }
        })
    });
    let area = table.response();
    if !hold_cursor(ui, &area, count, (cursor, before))
        && let Some(row) = table.activated()
    {
        event = Some(CollectionEvent::Open(entry(row).source));
    }
    if let Some(it) = cursor.map(&entry) {
        let menu = |_| collection_menu(&it.source, &it.artist, playlists);
        let asked = row_menu_on(ui, &area, *cursor, menu);
        event = asked.map(|action| CollectionEvent::Songs(it.source.clone(), action)).or(event);
    }
    (event, area)
}

/// The cover, which plays it, and the names, which open their pages.
fn name(ui: &mut Ui<'_>, it: &Entry, art: &Art) -> Option<CollectionEvent> {
    ui.row().fill().gap(space::MEDIUM).items_center().children(|ui| {
        let play = play_cover(ui, art, &it.file, size::COVER_ROW, &it.name, false);
        let open = ui.column().w_fill().gap(space::HAIR).items_start().children(|ui| {
            let color: Color = ui.theme().foreground;
            let look = Look { color, weight: FontWeight::MEDIUM, ..Look::quiet(ui).in_row() };
            let words = [Words { text: it.name.clone(), to: Some(it.source.clone()) }];
            let (open, _) = link_text(ui, &words, look);
            if it.artist.is_empty() {
                return open;
            }
            let small = Look::small(ui).in_row();
            ui.key("artist", |ui| link_text(ui, &artist_words(&it.artist, &[]), small).0).or(open)
        });
        if play.clicked() {
            Some(CollectionEvent::Play(it.source.clone()))
        } else {
            open.map(CollectionEvent::Open)
        }
    })
}
