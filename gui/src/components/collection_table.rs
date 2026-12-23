//! All artists or albums, a row for each.

use cpui::{Align, Color, FontWeight, Response, TableColumn, Ui};

use super::bare_table::{bare, pressed_row, row_place};
use super::link_text::{Look, Words, artist_words, link_text};
use super::menus::song::collection_menu;
use super::menus::{Spot, menu_on};
use super::play_cover::play_cover;
use crate::state::asked::SongAction;
use crate::state::covers::Art;
use crate::state::library::{Playlist, Source};
use crate::text::{count_plays, count_tracks};
use crate::theme::{size, space};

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

/// `entry` and `art` are asked for rows on screen only. `cursor` is the row of the keyboard. Returns the area
/// too, for its scroll position.
pub fn collection_table(
    ui: &mut Ui<'_>,
    count: usize,
    (cursor, playlists): (&mut Option<usize>, &[Playlist]),
    entry: impl Fn(usize) -> Entry,
    mut art: impl FnMut(&Ui<'_>, &str) -> Art,
) -> (Option<CollectionEvent>, Response) {
    let number = |title, width| TableColumn::new(title).w(width).align(Align::End);
    let columns = [
        TableColumn::new("Name").w_fill(),
        number("More", size::COLUMN_ADDED),
        number("Songs", size::COLUMN_ADDED),
        number("Plays", size::COLUMN_ADDED),
    ];
    let (mut event, before) = (None, *cursor);
    let table = bare(ui, |ui| {
        let table = ui.table(&columns, count).row_height(size::TRACK_ROW).selected(cursor).h_fill();
        table.show(|row, i| {
            let it = entry(i);
            let asked = row.cell(|ui| {
                let art = art(ui, &it.file);
                name(ui, &it, &art)
            });
            event = asked.or(event.take());
            for text in [it.more, count_tracks(it.tracks), count_plays(it.plays)] {
                row.cell(|ui| drop(ui.text(text).muted().tabular_nums(true)));
            }
        })
    });
    // The table also gets the keys of a menu that is open over it.
    let open = ui.local("menu", || false);
    if open && !ui.input().pressed && !ui.input().secondary {
        *cursor = before;
    } else if let Some(row) = table.activated() {
        event = Some(CollectionEvent::Open(entry(row).source));
    }
    let area = table.response();
    *cursor = pressed_row(ui, &area, count).or(*cursor);
    let mut open = false;
    if let Some(row) = *cursor {
        let spot = Spot { target: &area, keys: &area, place: row_place(ui, &area, row) };
        let it = entry(row);
        let menu = menu_on(ui, spot, || collection_menu(&it.source, &it.artist, playlists));
        event = menu.event.map(|action| CollectionEvent::Songs(it.source, action)).or(event);
        open = menu.open;
    }
    ui.local_mut("menu", || false, |kept| *kept = open);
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
