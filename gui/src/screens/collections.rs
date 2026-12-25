//! All artists, and all albums, of the library.

use cpui::{IconName, Ui};

use crate::components::collection_table::{CollectionEvent, Entry, collection_table};
use crate::components::empty::empty_with;
use crate::components::library_tabs::library_tabs;
use crate::components::loaded::loaded_from_library;
use crate::components::own_keys::keep_keys;
use crate::components::remedy::remedies;
use crate::nav::Page;
use crate::state::collections::{ALBUM_ORDERS, ARTIST_ORDERS, Album, Artist, Collections, List, Order};
use crate::state::library::Source;
use crate::state::picked::Picked;
use crate::state::problem::Action;
use crate::state::shared::Shared;
use crate::theme::{grown, size, space};

#[derive(Default)]
pub struct Lists {
    /// The name of the place that Back leads to.
    pub back: Option<String>,
    /// The row that the keyboard is on, of the artists and of the albums.
    artist: Option<usize>,
    album: Option<usize>,
}

impl Lists {
    pub fn artists(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, known: &mut Collections) {
        known.read_artists(ui, shared);
        if top(ui, shared, (Page::Artists, self.back.as_deref()), &mut known.artists, ARTIST_ORDERS) {
            self.artist = None;
        }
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

    pub fn albums(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, known: &mut Collections) {
        known.read_albums(ui, shared);
        if top(ui, shared, (Page::Albums, self.back.as_deref()), &mut known.albums, ALBUM_ORDERS) {
            self.album = None;
        }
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

/// The way back, the switch to the songs, and the order. Returns whether another order was chosen.
fn top<T>(
    ui: &mut Ui<'_>,
    shared: &Shared,
    (page, back): (Page, Option<&str>),
    list: &mut List<T>,
    orders: &[Order],
) -> bool {
    let mut sorted = false;
    let order = |ui: &mut Ui<'_>| {
        ui.row().gap(space::MEDIUM).items_center().children(|ui| {
            ui.text("Sort by").muted();
            let width = grown(&ui.theme(), size::INPUT_KIND);
            let sort = ui.select(&mut list.order, orders).aria_label("Sort by").w(width).response();
            keep_keys(&sort);
            if sort.changed() {
                list.rows.reload();
                sorted = true;
            }
        });
    };
    if let Some(page) = library_tabs(ui, page, back, order) {
        shared.later(ui, move |model, ui| model.show_library(ui, page));
    }
    sorted
}

/// Another order begins at its top.
fn list<T>(
    ui: &mut Ui<'_>,
    shared: &mut Shared,
    List { rows, order }: &List<T>,
    cursor: &mut Option<usize>,
    entry: impl Fn(&T) -> Entry,
) {
    let mut event = None;
    let reading = shared.reading.now(ui);
    loaded_from_library(ui, rows, reading, |ui, rows| {
        if rows.is_empty() {
            let about = "The tags of your songs say who made them.";
            empty_with(ui, IconName::Music, "Nothing here yet", about, |ui| {
                ui.row().w_fill().justify_center().children(|ui| remedies(ui, &[Action::AddSongs]));
            });
            return;
        }
        let Shared { covers, playlists, .. } = &mut *shared;
        let playlists = playlists.value.as_deref().unwrap_or_default();
        let art = |ui: &Ui<'_>, file: &str| covers.track(ui, file, size::COVER_ROW);
        let (asked, area) = ui.key(*order, |ui| {
            collection_table(ui, rows.len(), (cursor, playlists), |i| entry(&rows[i]), art)
        });
        shared.scrolled.keep(ui, &area);
        event = asked;
    });
    match event {
        Some(CollectionEvent::Open(source)) => shared.later(ui, |model, ui| model.open(ui, source)),
        Some(CollectionEvent::Songs(source, action)) => {
            shared.later(ui, |model, ui| model.on_songs(ui, &Picked::all(source), action));
        }
        Some(CollectionEvent::Play(source)) => shared.play_source(ui, &source),
        None => {}
    }
}
