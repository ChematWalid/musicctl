//! What a search found, by kind: the best kind first, and few of each.

use cpui::accesskit::Role;
use cpui::{Response, Ui};

use super::cover::cover;
use super::link_text::{Look, Words, artist_words};
use super::menus::playlist::PlaylistMenu;
use super::menus::song::collection_menu;
use super::menus::{Spot, menu_on};
use super::pressable::{Pressable, Pressed};
use super::song_names::title_and_artists;
use crate::state::asked::{PlaylistAction, SongAction};
use crate::state::browse::Browse;
use crate::state::covers::Art;
use crate::state::library::{Playlist, Source};
use crate::state::search::{Group, Items, Kind, Named};
use crate::text::count_tracks;
use crate::theme::{size, space};

pub enum ResultsEvent {
    /// Show all of a kind.
    All(Kind),
    /// Show few of each kind again.
    Few,
    /// Show this artist, album or playlist.
    Open(Source),
    /// Something asked of an artist or album.
    Songs(Source, SongAction),
    /// Something asked of the playlist of this name.
    Playlist(String, PlaylistAction),
}

/// What was done, and what the keyboard goes to from the field above.
#[derive(Default)]
pub struct Results {
    pub event: Option<ResultsEvent>,
    pub first: Option<Response>,
}

/// Draws `groups`, or `only` that of one kind. `songs` draws a list of songs.
pub fn search_results(
    ui: &mut Ui<'_>,
    groups: &mut [Group],
    (only, playlists): (Option<Kind>, &[Playlist]),
    mut art: impl FnMut(&Ui<'_>, &str) -> Art,
    mut songs: impl FnMut(&mut Ui<'_>, &mut Browse) -> Response,
) -> Results {
    let mut results = Results::default();
    for group in groups.iter_mut().filter(|group| only.is_none_or(|kind| kind == group.kind)) {
        let (kind, total) = (group.kind, group.total);
        ui.key(kind.title(), |ui| {
            ui.column().w_fill().gap(space::TIGHT).children(|ui| {
                let shown = match &group.items {
                    Items::Songs(songs) => songs.shown().len(),
                    Items::Names(names) => names.len(),
                };
                results.event = heading(ui, kind, (shown, total), only.is_some()).or(results.event.take());
                match &mut group.items {
                    Items::Songs(hits) => {
                        let height = size::TRACK_ROW * shown as f32 + size::TABLE_FRAME;
                        let table = ui.column().w_fill().h(height).children(|ui| songs(ui, hits));
                        results.first.get_or_insert(table);
                    }
                    Items::Names(names) => {
                        for named in names.iter() {
                            let art = art(ui, &named.file);
                            let (event, keys) = row(ui, (kind, named), &art, playlists);
                            results.first.get_or_insert(keys);
                            results.event = event.or(results.event.take());
                        }
                    }
                }
            });
        });
    }
    results
}

/// "Artists 12", with a button for those that are not shown, or for the other kinds.
fn heading(ui: &mut Ui<'_>, kind: Kind, (shown, total): (usize, usize), alone: bool) -> Option<ResultsEvent> {
    ui.row().w_fill().h(size::HIT).gap(space::SMALL).items_center().children(|ui| {
        ui.heading(kind.title());
        ui.text(total).muted().tabular_nums(true);
        ui.spacer();
        if alone {
            return ui.button("All results").ghost().clicked().then_some(ResultsEvent::Few);
        }
        if shown >= total {
            return None;
        }
        let label = format!("Show all {total}: {}", kind.title());
        ui.button("Show all").ghost().aria_label(label).clicked().then_some(ResultsEvent::All(kind))
    })
}

/// An artist, an album or a playlist. Returns the page that was asked for, and its part that takes the
/// keyboard: one stop for Tab.
fn row(
    ui: &mut Ui<'_>,
    (kind, named): (Kind, &Named),
    art: &Art,
    playlists: &[Playlist],
) -> (Option<ResultsEvent>, Response) {
    let mut words = artist_words(&named.artist, &[]);
    let mut more: Vec<String> = named.year.map(|year| year.to_string()).into_iter().collect();
    more.push(count_tracks(named.tracks));
    let separator = if words.is_empty() { "" } else { " · " };
    words.push(Words::plain(format!("{separator}{}", more.join(" · "))));
    let about: String = words.iter().map(|words| words.text.as_str()).collect();
    let link = Pressable {
        role: Role::Link,
        name: &named.name,
        about: &about,
        height: size::TRACK_ROW,
        chosen: false,
    };
    ui.key((&named.name, &named.artist), |ui| {
        // Its light reaches as far as that of a song.
        widened(ui, Some(size::TRACK_ROW), |ui| {
            let mut opened = None;
            let pressed = link.show(ui, |ui| {
                let row = ui.row().w_fill().h(size::TRACK_ROW).px(space::MEDIUM).gap(space::MEDIUM);
                row.items_center().children(|ui| {
                    cover(ui, art, &named.name, size::COVER_ROW);
                    let look = Look::small(ui).in_row();
                    opened = title_and_artists(ui, &named.name, &words, look, false).0;
                });
            });
            let whole = if pressed.used { kind.source(named) } else { None };
            let asked = menu(ui, &pressed, (kind, named), playlists);
            (asked.or(opened.or(whole).map(ResultsEvent::Open)), pressed.keys)
        })
    })
}

/// The menu of what the row `pressed` is about.
fn menu(
    ui: &mut Ui<'_>,
    pressed: &Pressed,
    (kind, named): (Kind, &Named),
    playlists: &[Playlist],
) -> Option<ResultsEvent> {
    let (spot, source) = (Spot::with_keys(&pressed.whole, &pressed.keys), kind.source(named)?);
    if let Source::Playlist(name) = &source {
        let playlist = playlists.iter().find(|playlist| playlist.name == *name)?;
        let asked = menu_on(ui, spot, || PlaylistMenu::of(playlist, false).menu()).event;
        return asked.map(|action| ResultsEvent::Playlist(name.clone(), action));
    }
    let asked = menu_on(ui, spot, || collection_menu(&source, &named.artist, playlists)).event;
    asked.map(|action| ResultsEvent::Songs(source, action))
}

/// Draws `content` with more room at both sides than what is around it: that for the light of a row.
/// `height` is that of all, if it does not fill what is there.
pub fn widened<R>(ui: &mut Ui<'_>, height: Option<f32>, content: impl FnOnce(&mut Ui<'_>) -> R) -> R {
    let around = ui.stack().w_fill();
    let around = match height {
        Some(height) => around.h(height),
        None => around.h_fill(),
    };
    let out = -space::MEDIUM;
    around.children(|ui| ui.column().absolute().top(0).bottom(0).left(out).right(out).children(content))
}
