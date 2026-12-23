//! What an artist has besides all songs: the albums, and the songs that are played most.

use cpui::{FontWeight, Ui};

use super::link_text::{Look, album_words, link_text};
use super::play_cover::play_cover;
use super::stats::StatsEvent;
use crate::state::collections::{About, Album};
use crate::state::covers::Art;
use crate::state::library::Track;
use crate::text::{count_plays, count_tracks};
use crate::theme::{size, space};

/// `art` gives the cover of a file in this size.
pub fn artist_overview(
    ui: &mut Ui<'_>,
    about: &About,
    mut art: impl FnMut(&Ui<'_>, &str, f32) -> Art,
) -> Option<StatsEvent> {
    let low = ui.window_size().1 < size::ROOMY_FROM;
    let height = if low { size::OVERVIEW_LOW } else { size::OVERVIEW };
    ui.row().w_fill().h(height).gap(space::WIDE).children(|ui| {
        let album = half(ui, "Albums", &about.albums, |ui, albums| {
            let cards = ui.flow().w_fill().gap(space::MEDIUM);
            cards.children(|ui| {
                let card = |album: &Album| {
                    let art = art(ui, &album.file, size::COVER_HEADER_LOW);
                    ui.key((&album.name, &album.artist), |ui| album_card(ui, album, &art))
                };
                // All are drawn, also after the one that was clicked.
                albums.iter().map(card).fold(None, Option::or)
            })
        });
        let song = half(ui, "Played most", &about.most_played, |ui, songs| {
            let row = |song: &Track| {
                let art = art(ui, &song.file, size::COVER_SIDEBAR);
                ui.key(&song.file, |ui| song_row(ui, song, &art))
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
    ui.column().w_fill().h_fill().gap(space::SMALL).children(|ui| {
        ui.heading(title);
        ui.scroll().fill().pr(space::MEDIUM).gap(space::TIGHT).children(|ui| content(ui, items))
    })
}

fn song_row(ui: &mut Ui<'_>, song: &Track, art: &Art) -> Option<StatsEvent> {
    ui.row().w_fill().gap(space::MEDIUM).items_center().children(|ui| {
        let play = play_cover(ui, art, &song.file, size::COVER_SIDEBAR, &song.title);
        ui.text(&song.title).truncate().w_fill();
        ui.text(count_plays(song.plays.unwrap_or(0) as usize)).muted().text_sm().tabular_nums(true);
        play.then(|| StatsEvent::Play(song.file.clone()))
    })
}

fn album_card(ui: &mut Ui<'_>, album: &Album, art: &Art) -> Option<StatsEvent> {
    ui.row().w(size::ALBUM_CARD).gap(space::MEDIUM).items_center().children(|ui| {
        let play = play_cover(ui, art, &album.file, size::COVER_HEADER_LOW, &album.name);
        let open = ui.column().w_fill().gap(space::HAIR).items_start().children(|ui| {
            let look = Look { color: ui.theme().foreground, weight: FontWeight::MEDIUM, ..Look::quiet(ui) };
            let (open, _) = link_text(ui, &album_words(&album.name, &album.artist), look);
            let year = album.year.map_or(String::new(), |year| format!("{year} · "));
            ui.text(format_args!("{year}{}", count_tracks(album.tracks))).muted().text_sm();
            open
        });
        if play { Some(StatsEvent::PlayAll(album.source())) } else { open.map(StatsEvent::Open) }
    })
}
