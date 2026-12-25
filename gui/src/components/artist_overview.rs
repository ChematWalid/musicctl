//! What an artist has besides all songs: the albums, and the songs that are played most.

use cpui::{FontWeight, IconName, Ui};

use super::cut_text::cut_line;
use super::link_text::{Look, album_words, link_text};
use super::menus::known::{Known, Thing};
use super::play_cover::play_cover;
use super::stats::{StatsEvent, thing_menu};
use crate::components::own_keys::take_keys;
use crate::state::collections::{About, Album};
use crate::state::covers::Art;
use crate::state::library::{Source, Track};
use crate::state::picked::Named;
use crate::text::{count_plays, count_tracks};
use crate::theme::{size, space, track_row};

/// The songs played most that are shown at most, and the songs of the list that stay in view below them.
const MOST: usize = 5;
const SONGS: f32 = 3.0;
/// One of the songs played most, with the gap below it.
const SONG: f32 = size::COVER_SIDEBAR + space::TIGHT;

/// The height that the window has for the songs or albums, below their titles.
///
/// Beside the rows, the height has the search, the names of the columns, and the gaps between all parts.
fn room(ui: &Ui<'_>) -> f32 {
    let height = ui.window_size().1;
    let cover = if height < size::ROOMY_FROM { size::COVER_HEADER_LOW } else { size::COVER_HEADER };
    let gaps = 3.0 * space::MEDIUM + space::TIGHT;
    let around = size::PLAYER_BAR + 2.0 * space::PAGE + ui.theme().control_height + cover + size::HIT + gaps;
    height - around - SONGS * track_row(&ui.theme()) - size::HEADING - space::SMALL
}

/// The height of a line of albums, with the gap below it.
fn card_line(ui: &Ui<'_>) -> f32 {
    size::COVER_HEADER_LOW.max(track_row(&ui.theme())) + space::MEDIUM
}

/// How many of `height` with their gap, which the last one does not need, fit into `room`.
fn fitting(room: f32, height: f32, gap: f32) -> usize {
    ((room + gap) / height) as usize
}

/// In a window that is too low for their covers: a button with all albums. Returns the one that was chosen.
pub fn albums_menu(ui: &mut Ui<'_>, albums: &[Album]) -> Option<Source> {
    if albums.is_empty() || fitting(room(ui), card_line(ui), space::MEDIUM) > 0 {
        return None;
    }
    let button = ui.button("Albums").icon_end(IconName::ChevronDown).outline().response();
    let mut chosen = None;
    ui.dropdown_menu(&button).children(|ui| {
        take_keys();
        for album in albums {
            let year = album.year.map_or(String::new(), |year| format!(" · {year}"));
            let item = ui.key((&album.name, &album.artist), |ui| {
                ui.menu_item(format_args!("{}{year}", album.name)).clicked()
            });
            chosen = item.then(|| album.source()).or(chosen.take());
        }
    });
    chosen
}

/// Beside each other in `width`, as tall as what is in them, and only what leaves room for some songs of the
/// list. `art` gives the cover of a file in this size.
pub fn artist_overview(
    ui: &mut Ui<'_>,
    (about, known): (&About, Known<'_>),
    width: f32,
    mut art: impl FnMut(&Ui<'_>, &str, f32) -> Art,
) -> Option<StatsEvent> {
    let room = room(ui);
    let lines = fitting(room, card_line(ui), space::MEDIUM);
    let songs =
        &about.most_played[..about.most_played.len().min(MOST).min(fitting(room, SONG, space::TIGHT))];
    if lines == 0 || (songs.is_empty() && about.albums.is_empty()) {
        return None;
    }
    let width = if songs.is_empty() { width } else { (width - space::WIDE) / 2.0 };
    ui.row().w_fill().gap(space::WIDE).items_start().children(|ui| {
        let album = half(ui, "Albums", &about.albums, |ui, albums| {
            let columns = fitting(width - space::MEDIUM, size::ALBUM_CARD + space::MEDIUM, space::MEDIUM);
            cards(ui, (albums, known), (columns.max(1), lines), |ui, file| {
                art(ui, file, size::COVER_HEADER_LOW)
            })
        });
        let song = half(ui, "Played most", songs, |ui, songs| {
            let row = |song: &Track| {
                let art = art(ui, &song.file, size::COVER_SIDEBAR);
                ui.key(&song.file, |ui| song_row(ui, song, &art, known))
            };
            songs.iter().map(row).fold(None, Option::or)
        });
        album.or(song)
    })
}

/// `items` below `title`, beside the other half; nothing if there are none.
fn half<T>(
    ui: &mut Ui<'_>,
    title: &str,
    items: &[T],
    content: impl FnOnce(&mut Ui<'_>, &[T]) -> Option<StatsEvent>,
) -> Option<StatsEvent> {
    if items.is_empty() {
        return None;
    }
    ui.column().w_fill().gap(space::SMALL).children(|ui| {
        ui.row().h(size::HEADING).items_center().children(|ui| drop(ui.heading(title)));
        ui.column().w_fill().gap(space::TIGHT).children(|ui| content(ui, items))
    })
}

/// The albums in lines of `columns`; more than `lines` of them scroll, a whole one at a time.
fn cards(
    ui: &mut Ui<'_>,
    (albums, known): (&[Album], Known<'_>),
    (columns, lines): (usize, usize),
    mut art: impl FnMut(&Ui<'_>, &str) -> Art,
) -> Option<StatsEvent> {
    let shown = albums.len().div_ceil(columns).min(lines);
    let line_height = card_line(ui);
    let area =
        ui.scroll().w_fill().h(shown as f32 * line_height - space::MEDIUM).gap(space::MEDIUM).snap_start();
    area.children(|ui| {
        let mut event = None;
        for (i, line) in albums.chunks(columns).enumerate() {
            ui.key(i, |ui| {
                ui.row().h(line_height - space::MEDIUM).gap(space::MEDIUM).children(|ui| {
                    for album in line {
                        let art = art(ui, &album.file);
                        let used =
                            ui.key((&album.name, &album.artist), |ui| album_card(ui, album, &art, known));
                        event = used.or(event.take());
                    }
                });
            });
        }
        event
    })
}

fn song_row(ui: &mut Ui<'_>, song: &Track, art: &Art, known: Known<'_>) -> Option<StatsEvent> {
    let row = ui.row().w_fill().gap(space::MEDIUM).items_center();
    let (play, row) = row.children_with_response(|ui| {
        let play = play_cover(ui, art, &song.file, size::COVER_SIDEBAR, &song.title, true);
        ui.column().w_fill().children(|ui| cut_line(ui, &song.title));
        ui.text(count_plays(song.plays.unwrap_or(0) as usize)).muted().text_sm().tabular_nums(true);
        play
    });
    let thing = Thing::Song { song: Named::from(song), artist: song.artist.clone() };
    let played = play.clicked().then(|| StatsEvent::Play(song.file.clone()));
    thing_menu(ui, (&row, &play), &thing, known).or(played)
}

fn album_card(ui: &mut Ui<'_>, album: &Album, art: &Art, known: Known<'_>) -> Option<StatsEvent> {
    let card = ui.row().w(size::ALBUM_CARD).gap(space::MEDIUM).items_center();
    let ((open, play), card) = card.children_with_response(|ui| {
        let play = play_cover(ui, art, &album.file, size::COVER_HEADER_LOW, &album.name, true);
        let open = ui.column().w_fill().gap(space::HAIR).items_start().children(|ui| {
            let look = Look { color: ui.theme().foreground, weight: FontWeight::MEDIUM, ..Look::quiet(ui) };
            let (open, _) = link_text(ui, &album_words(&album.name, &album.artist), look);
            let year = album.year.map_or(String::new(), |year| format!("{year} · "));
            ui.text(format_args!("{year}{}", count_tracks(album.tracks))).muted().text_sm().truncate();
            open
        });
        (open.map(StatsEvent::Open), play)
    });
    let thing = Thing::All { source: album.source(), artist: album.artist.clone() };
    let played = play.clicked().then(|| StatsEvent::PlayAll(album.source()));
    thing_menu(ui, (&card, &play), &thing, known).or(played).or(open)
}
