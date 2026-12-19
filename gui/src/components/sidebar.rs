//! The pages and the playlists.

use cpui::{IconName, Ui};

use super::playlist_menu::{LibraryEvent, library_menu};
use crate::app::{PAGES, Page};
use crate::state::library::{Playlist, Source};
use crate::theme::{size, space};

pub struct SidebarProps<'a> {
    pub page: Page,
    /// What [`Page::Tracks`] shows.
    pub source: &'a Source,
    pub playlists: &'a [Playlist],
    /// Why the playlists could not be read.
    pub error: Option<&'a str>,
    /// Number of jobs that run now.
    pub running: usize,
}

pub enum SidebarEvent {
    Page(Page),
    Open(Source),
    Playlists(LibraryEvent),
}

pub fn sidebar(ui: &mut Ui<'_>, props: &SidebarProps<'_>) -> Option<SidebarEvent> {
    // The selected entry: a page, or a source of tracks.
    let on_tracks = props.page == Page::Tracks;
    let mut selected = (props.page, on_tracks.then(|| props.source.clone()));
    let before = selected.clone();
    let mut event = None;
    ui.scroll().w(size::SIDEBAR).h_fill().p(space::MEDIUM).gap(space::HAIR).bg_surface().children(|ui| {
        let library = (Page::Tracks, Some(Source::Library));
        ui.sidebar_item(&mut selected, library, "Library").icon(IconName::Music);
        for (page, name, icon) in PAGES {
            let item = ui.sidebar_item(&mut selected, (page, None), name).icon(icon);
            if page == Page::Activity && props.running > 0 {
                item.badge(props.running);
            }
        }
        ui.row().w_fill().items_center().justify_between().children(|ui| {
            ui.sidebar_label("Playlists");
            event = library_menu(ui).map(SidebarEvent::Playlists);
        });
        for playlist in props.playlists {
            ui.key(&playlist.name, |ui| {
                let source = Source::Playlist(playlist.name.clone());
                ui.sidebar_item(&mut selected, (Page::Tracks, Some(source)), &playlist.name)
                    .badge(playlist.tracks);
            });
        }
        if let Some(error) = props.error {
            ui.text(error).muted().text_sm().w_fill();
        }
    });
    if selected == before {
        return event;
    }
    Some(match selected {
        (_, Some(source)) => SidebarEvent::Open(source),
        (page, None) => SidebarEvent::Page(page),
    })
}
