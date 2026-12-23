//! What is above the songs: the name of the list, how much is in it, and its buttons.

use cpui::{IconName, Ui};

use super::Tracks;
use super::actions::{act, actions};
use super::list_order::order_menu;
use crate::components::collection_header::CollectionHeader;
use crate::components::playlist_menu::PlaylistMenu;
use crate::components::track_actions::list_buttons;
use crate::screens::playlists::Playlists;
use crate::state::browse::Browse;
use crate::state::covers::Art;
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
        playlists: &mut Playlists,
        playing: Option<bool>,
    ) {
        let title = title(&browse.source);
        let about = how_much(browse);
        let art = art(ui, shared, browse);
        let low = ui.window_size().1 < size::ROOMY_FROM;
        let header = CollectionHeader { title: &title, about: &about, art: art.as_deref(), playing, low };
        header.show(ui, |ui| {
            ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
                toolbar(ui, shared, browse, playlists, playing);
                let name = if self.pane { "Hide details" } else { "Show details" };
                let button = ui.button(name).icon(IconName::Info).icon_only().ghost();
                if button.tooltip(format_args!("{name} (I)")).clicked() {
                    self.toggle_details(ui, shared, browse);
                }
            });
        });
    }
}

fn title(source: &Source) -> String {
    match source {
        Source::Library => "Library".to_owned(),
        Source::Playlist(name) => name.clone(),
        Source::Search(words) => format!("Results for “{words}”"),
    }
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

/// Covers of the list; `None` while they are not known.
fn art(ui: &Ui<'_>, shared: &mut Shared, browse: &Browse) -> Option<Vec<Art>> {
    browse.tracks.value.as_ref()?;
    let files = browse.shown().iter().map(|track| track.file.as_str());
    // The same size for every window, as the covers are kept by size.
    shared.covers.mosaic(ui, files, size::COVER_HEADER)
}

fn menu(shared: &Shared, browse: &Browse, name: &str) -> PlaylistMenu {
    let playlist = shared.known_playlists().iter().find(|playlist| playlist.name == name);
    let menu = PlaylistMenu::of(playlist.unwrap_or(&Playlist::default()), shared.editing);
    PlaylistMenu { sorted: browse.order().key != SortKey::Own, ..menu }
}

/// The buttons above the tracks.
fn toolbar(
    ui: &mut Ui<'_>,
    shared: &mut Shared,
    browse: &mut Browse,
    playlists: &mut Playlists,
    playing: Option<bool>,
) {
    let mut action = None;
    // Wraps where the window is narrow.
    ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
        action = list_buttons(ui, browse.shown().is_empty(), playing);
        if let Source::Playlist(name) = &browse.source
            && let Some(event) = menu(shared, browse, name).button(ui)
        {
            playlists.on_playlist(ui, shared, name, event);
        }
        order_menu(ui, browse);
    });
    if let Some(action) = actions(browse, shared).keys(ui).or(action) {
        act(ui, shared, browse, action);
    }
}
