//! The pages and the playlists.

use cpui::accesskit::Role;
use cpui::{Font, FontWeight, IconName, Ui};

use super::cover::cover;
use super::cut_text::is_cut;
use super::fade_edge::{Edge, fade_edge};
use super::playlist_menu::{LibraryEvent, library_menu};
use super::pressable::pressable;
use crate::nav::{MUSIC, Page, TOOLS};
use crate::state::covers::Art;
use crate::state::library::{Playlist, Source};
use crate::theme::{self, size, space};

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
                row(ui, &mut selected, playlist, &art(ui, playlist));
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
                    row(ui, selected, playlist, &art(ui, playlist));
                });
            }
            None => failure(ui, props),
        });
        fade_edge(ui, Edge::Bottom, shelf);
    });
}

fn row(ui: &mut Ui<'_>, selected: &mut Entry, playlist: &Playlist, art: &Art) {
    let entry = (Page::Tracks, Some(Source::Playlist(playlist.name.clone())));
    let chosen = *selected == entry;
    let pressed = ui.key(&playlist.name, |ui| {
        let mut cut = false;
        let what = (Role::Link, playlist.name.as_str());
        let (pressed, area) = pressable(ui, what, size::SIDEBAR_ROW, chosen.then_some("Open now"), |ui| {
            let row = ui.row().w_fill().h(size::SIDEBAR_ROW).px(space::TIGHT).gap(space::SMALL);
            row.items_center().children(|ui| {
                cover(ui, art, &playlist.name, size::COVER_SIDEBAR);
                ui.column().w_fill().items_start().children(|ui| {
                    let weight = if chosen { FontWeight::MEDIUM } else { FontWeight::NORMAL };
                    let font = Font::ui(ui.theme().font_size).weight(weight);
                    cut = is_cut(ui, &playlist.name, font);
                    let name = ui.text(&playlist.name).truncate();
                    name.when(chosen, |name| name.font_medium());
                });
                ui.text(playlist.tracks).muted().text_sm().tabular_nums(true);
            });
        });
        if cut {
            ui.tooltip(&area, &playlist.name);
        }
        pressed
    });
    if pressed {
        *selected = entry;
    }
}

/// Why the playlists could not be read.
fn failure(ui: &mut Ui<'_>, props: &SidebarProps<'_>) {
    if let Some(error) = props.error {
        ui.text(error).muted().text_sm().w_fill();
    }
}
