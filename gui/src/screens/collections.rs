//! All artists, and all albums, of the library.

use cpui::{IconName, Ui};

use crate::components::back_button::back_button;
use crate::components::collection_table::{CollectionEvent, Entry, collection_table};
use crate::components::empty::empty;
use crate::components::header::header;
use crate::components::library_tabs::library_tabs;
use crate::components::loaded::loaded;
use crate::nav::Page;
use crate::state::collections::{ALBUM_ORDERS, ARTIST_ORDERS, Album, Artist, Collections, List, Order};
use crate::state::library::Source;
use crate::state::shared::Shared;
use crate::theme::{size, space};

#[derive(Default)]
pub struct Lists {
    /// The name of the place that Back leads to.
    pub back: Option<String>,
    /// The row that the keyboard is on, of the artists and of the albums.
    artist: Option<usize>,
    album: Option<usize>,
}

impl Lists {
    /// The artists, or else the albums.
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, known: &mut Collections, artists: bool) {
        if artists { self.artists(ui, shared, known) } else { self.albums(ui, shared, known) }
    }

    fn artists(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, known: &mut Collections) {
        known.read_artists(ui, shared);
        top(ui, shared, (Page::Artists, self.back.as_deref()), &mut known.artists, ARTIST_ORDERS);
        list(ui, shared, &known.artists, &mut self.artist, |artist: &Artist| Entry {
            name: artist.name.clone(),
            artist: String::new(),
            more: match artist.albums {
                0 => String::new(),
                1 => "1 album".to_owned(),
                n => format!("{n} albums"),
            },
            tracks: artist.tracks,
            plays: artist.plays,
            file: artist.file.clone(),
            source: Source::Artist(artist.name.clone()),
        });
    }

    fn albums(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, known: &mut Collections) {
        known.read_albums(ui, shared);
        top(ui, shared, (Page::Albums, self.back.as_deref()), &mut known.albums, ALBUM_ORDERS);
        list(ui, shared, &known.albums, &mut self.album, |album: &Album| Entry {
            name: album.name.clone(),
            artist: album.artist.clone(),
            more: album.year.map(|year| year.to_string()).unwrap_or_default(),
            tracks: album.tracks,
            plays: album.plays,
            file: album.file.clone(),
            source: album.source(),
        });
    }
}

/// The title, the way back to the songs, and the order.
fn top<T>(
    ui: &mut Ui<'_>,
    shared: &Shared,
    (page, back): (Page, Option<&str>),
    list: &mut List<T>,
    orders: &[Order],
) {
    ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        back_button(ui, back);
        header(ui, "Library", "");
    });
    ui.row().w_fill().gap(space::MEDIUM).items_center().children(|ui| {
        if let Some(page) = library_tabs(ui, page) {
            shared.later(ui, move |model, ui| model.show_library(ui, page));
        }
        ui.text("Sort by").muted();
        if ui.select(&mut list.order, orders).aria_label("Sort by").w(size::INPUT_KIND).changed() {
            list.rows.reload();
        }
    });
}

fn list<T>(
    ui: &mut Ui<'_>,
    shared: &mut Shared,
    List { rows, order }: &List<T>,
    cursor: &mut Option<usize>,
    entry: impl Fn(&T) -> Entry,
) {
    let mut event = None;
    loaded(ui, rows, |ui, rows| {
        if rows.is_empty() {
            empty(ui, IconName::Music, "Nothing here yet", "The tags of your songs say who made them.");
            return;
        }
        let covers = &mut shared.covers;
        let art = |ui: &Ui<'_>, file: &str| covers.track(ui, file, size::COVER_ROW);
        // Another order begins at its top.
        let (asked, area) =
            ui.key(*order, |ui| collection_table(ui, rows.len(), cursor, |i| entry(&rows[i]), art));
        shared.scrolled.keep(ui, &area);
        event = asked;
    });
    match event {
        Some(CollectionEvent::Open(source)) => shared.later(ui, |model, ui| model.open(ui, source)),
        Some(CollectionEvent::Play(source)) => shared.play_source(ui, &source),
        None => {}
    }
}
