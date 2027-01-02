//! What is above the songs: the name of the list, how much is in it, and its buttons.

use cpui::{IconName, Ui};

use super::Tracks;
use super::actions::{act, actions};
use super::list_order::order_menu;
use crate::components::artist_overview::albums_menu;
use crate::components::collection_header::CollectionHeader;
use crate::components::link_text::{Words, artist_words};
use crate::components::menus::playlist::PlaylistMenu;
use crate::components::track_actions::list_buttons;
use crate::state::asked::PlaylistAction;
use crate::state::browse::Browse;
use crate::state::covers::Art;
use crate::state::daily::Daily;
use crate::state::library::{Amount, Playlist, Source};
use crate::state::shared::Shared;
use crate::state::sorting::SortKey;
use crate::text::{count_tracks, long_time};
use crate::theme::{size, space};

impl Tracks {
    pub(super) fn header(
        &mut self,
        ui: &mut Ui<'_>,
        shared: &mut Shared,
        browse: &mut Browse,
        daily: &Daily,
        playing: Option<bool>,
    ) {
        let title = match &browse.about {
            Some(about) => about.name.clone(),
            None => browse.source.title(),
        };
        let day = browse.source.playlist().and_then(|name| daily.day(name));
        let mut about = about(browse);
        about.extend(day.and_then(|day| daily.goes(day)).map(|goes| Words::plain(format!(" · {goes}"))));
        let art = art(ui, shared, browse);
        let low = ui.window_size().1 < size::ROOMY_FROM;
        let header = CollectionHeader { title: &title, about: &about, art: art.as_deref(), playing, low };
        let opened = header.show(ui, |ui| {
            ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
                toolbar(ui, shared, browse, day.is_some(), playing);
                let name = if self.pane { "Hide details" } else { "Show details" };
                let button = ui.button(name).icon(IconName::Info).icon_only().ghost();
                if button.tooltip(format_args!("{name} (I)")).clicked() {
                    self.toggle_details(ui, shared, browse);
                }
            });
        });
        if let Some(source) = opened {
            shared.later(ui, |model, ui| model.open(ui, source));
        }
    }
}

/// Who made it and when, for an album, how much is in it, and the playlists that have some of it.
fn about(browse: &Browse) -> Vec<Words> {
    let mut words = Vec::new();
    if let (Source::Album { .. }, Some(about)) = (&browse.source, &browse.about) {
        if !about.artist.is_empty() {
            words.push(Words::plain("Album by "));
            words.extend(artist_words(&about.artist, &[]));
            words.push(Words::plain(" · "));
        }
        words.extend(about.year.map(|year| Words::plain(format!("{year} · "))));
    }
    words.push(Words::plain(how_much(browse)));
    let playlists = browse.about.iter().flat_map(|about| &about.playlists);
    for (i, name) in playlists.enumerate() {
        words.push(Words::plain(if i == 0 { " · In " } else { ", " }));
        words.push(Words { text: name.clone(), to: Some(Source::Playlist(name.clone())) });
    }
    words
}

/// How much is in the list, as far as that is known.
fn how_much(browse: &Browse) -> String {
    if browse.tracks.value.is_none() {
        if browse.tracks.loading { "Loading…".to_owned() } else { String::new() }
    } else {
        amount(browse.whole)
    }
}

/// The number of songs and their length.
fn amount(amount: Amount) -> String {
    let count = count_tracks(amount.songs);
    match amount.seconds {
        0 => count,
        seconds => format!("{count}, {}", long_time(seconds)),
    }
}

/// Covers of the list; `None` while they are not known. Those of a playlist are the same as on its card, whatever
/// the filter and the order show.
///
/// The covers have one size for every window, as they are kept by size.
fn art(ui: &Ui<'_>, shared: &mut Shared, browse: &Browse) -> Option<Vec<Art>> {
    browse.tracks.value.as_ref()?;
    if let Source::Playlist(name) = &browse.source {
        return shared.playlist_mosaic(ui, name, size::COVER_HEADER);
    }
    let files = browse.shown().iter().map(|track| track.file.as_str());
    shared.covers.mosaic(ui, files, size::COVER_HEADER)
}

fn menu(shared: &Shared, browse: &Browse, name: &str) -> PlaylistMenu {
    let playlist = shared.known_playlists().iter().find(|playlist| playlist.name == name);
    let menu = PlaylistMenu::of(playlist.unwrap_or(&Playlist::default()), shared.editing);
    PlaylistMenu { sorted: browse.order().key != SortKey::Own, page: None, ..menu }
}

/// What can be done with a playlist; saving the one of a day is the first of it.
fn playlist_buttons(ui: &mut Ui<'_>, menu: &PlaylistMenu, daily: bool) -> Option<PlaylistAction> {
    let save = daily && ui.button("Save").outline().disabled(menu.locked).clicked();
    let asked = menu.button(ui);
    save.then_some(PlaylistAction::Keep).or(asked)
}

/// The buttons above the tracks.
///
/// `daily`: it is the playlist of a day.
///
/// It wraps where the window is narrow.
fn toolbar(ui: &mut Ui<'_>, shared: &mut Shared, browse: &mut Browse, daily: bool, playing: Option<bool>) {
    let mut action = None;
    ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
        action = list_buttons(ui, browse.shown().is_empty(), playing);
        if let Source::Playlist(name) = &browse.source
            && let Some(event) = playlist_buttons(ui, &menu(shared, browse, name), daily)
        {
            let name = name.clone();
            shared.later(ui, move |model, ui| model.on_playlist(ui, &name, event));
        }
        order_menu(ui, shared, browse);
        let albums = browse.about.as_ref().map_or(&[][..], |about| &about.albums);
        if let Some(source) = albums_menu(ui, albums) {
            shared.later(ui, |model, ui| model.open(ui, source));
        }
    });
    if let Some(action) = actions(browse, shared).keys(ui).or(action) {
        act(ui, shared, browse, action);
    }
}
