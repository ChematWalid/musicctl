//! The pages and the playlists.

mod playlist_row;

use cpui::{IconName, Ui};

use crate::components::fade_edge::{Edge, fade_edge};
use crate::components::playlist_menu::{LibraryEvent, library_menu};
use playlist_row::PlaylistRow;

use crate::nav::{MUSIC, Page, TOOLS};
use crate::state::covers::Art;
use crate::state::library::{Playlist, Source};
use crate::theme::{self, size, space};

pub struct SidebarProps<'a> {
    pub page: Page,
    /// What [`Page::Tracks`] shows.
    pub source: &'a Source,
    pub playlists: &'a [Playlist],
    /// The playlist in the player, and whether it plays now.
    pub playing: Option<(&'a str, bool)>,
    /// Why the playlists could not be read.
    pub error: Option<&'a str>,
    /// Number of jobs that run now.
    pub running: usize,
}

impl SidebarProps<'_> {
    fn playing_now(&self, playlist: &Playlist) -> Option<bool> {
        self.playing.filter(|(name, _)| *name == playlist.name).map(|(_, playing)| playing)
    }
}

pub enum SidebarEvent {
    Page(Page),
    Open(Source),
    Playlists(LibraryEvent),
}

type Entry = (Page, Option<Source>);

/// `art` tells the cover of a playlist; it is asked only for those that are drawn.
pub fn sidebar(
    ui: &mut Ui<'_>,
    props: &SidebarProps<'_>,
    mut art: impl FnMut(&Ui<'_>, &Playlist) -> Art,
) -> Option<SidebarEvent> {
    // The selected entry: a page, or a source of tracks.
    let on_tracks = props.page == Page::Tracks;
    let mut selected = (props.page, on_tracks.then(|| props.source.clone()));
    let before = selected.clone();
    let mut event = None;
    let shelf = theme::shelf(&ui.theme());
    // The tools stay in view below the playlists, where there is room for both.
    let roomy = ui.window_size().1 >= size::ROOMY_FROM;
    let around = if roomy { ui.column() } else { ui.scroll() };
    around.w(size::SIDEBAR).h_fill().p(space::SMALL).gap(space::HAIR).bg(shelf).children(|ui| {
        ui.sidebar_item(&mut selected, (Page::Tracks, Some(Source::Library)), "Library")
            .icon(IconName::Music);
        pages(ui, &MUSIC, &mut selected, props);
        event = heading(ui).map(SidebarEvent::Playlists);
        if roomy {
            playlists(ui, &mut selected, props, &mut art);
            ui.column().w_fill().py(space::SNUG).children(|ui| ui.separator());
        } else {
            for playlist in props.playlists {
                row(ui, &mut selected, props, playlist, &art(ui, playlist));
            }
            failure(ui, props);
            ui.sidebar_label("Tools");
        }
        pages(ui, &TOOLS, &mut selected, props);
    });
    if selected == before {
        return event;
    }
    Some(match selected {
        (_, Some(source)) => SidebarEvent::Open(source),
        (page, None) => SidebarEvent::Page(page),
    })
}

fn pages(ui: &mut Ui<'_>, pages: &[(Page, &str, IconName)], selected: &mut Entry, props: &SidebarProps<'_>) {
    for &(page, name, icon) in pages {
        let item = ui.sidebar_item(selected, (page, None), name).icon(icon);
        if page == Page::Activity && props.running > 0 {
            item.badge(props.running);
        }
    }
}

/// Above the playlists.
fn heading(ui: &mut Ui<'_>) -> Option<LibraryEvent> {
    ui.row().w_fill().pr(space::TIGHT).items_center().justify_between().children(|ui| {
        ui.sidebar_label("Playlists");
        library_menu(ui)
    })
}

/// Only those in view are drawn. The last line is empty: what is above it ends over the edge.
fn playlists(
    ui: &mut Ui<'_>,
    selected: &mut Entry,
    props: &SidebarProps<'_>,
    art: &mut impl FnMut(&Ui<'_>, &Playlist) -> Art,
) {
    let shelf = theme::shelf(&ui.theme());
    ui.stack().fill().children(|ui| {
        let list = ui.list(props.playlists.len() + 1).row_height(size::SIDEBAR_ROW + space::HAIR).fill();
        list.show(|ui, i| match props.playlists.get(i) {
            Some(playlist) => {
                ui.column().w_fill().pr(space::SMALL).children(|ui| {
                    row(ui, selected, props, playlist, &art(ui, playlist));
                });
            }
            None => failure(ui, props),
        });
        fade_edge(ui, Edge::Bottom, shelf);
    });
}

fn row(ui: &mut Ui<'_>, selected: &mut Entry, props: &SidebarProps<'_>, playlist: &Playlist, art: &Art) {
    let entry = (Page::Tracks, Some(Source::Playlist(playlist.name.clone())));
    let row = PlaylistRow { playlist, art, open: *selected == entry, playing: props.playing_now(playlist) };
    if row.show(ui) {
        *selected = entry;
    }
}

/// Why the playlists could not be read.
fn failure(ui: &mut Ui<'_>, props: &SidebarProps<'_>) {
    if let Some(error) = props.error {
        ui.text(error).muted().text_sm().w_fill();
    }
}
