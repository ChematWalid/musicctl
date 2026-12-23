//! The pages and the playlists.

use cpui::accesskit::Role;
use cpui::{Font, FontWeight, IconName, Ui};

use super::cover::cover;
use super::cut_text::is_cut;
use super::fade_edge::{Edge, fade_edge};
use super::playlist_menu::{LibraryEvent, library_menu};
use super::pressable::pressable;
use crate::app::{MUSIC, Page, TOOLS};
use crate::state::covers::Art;
use crate::state::library::{Playlist, Source};
use crate::theme::{self, size, space};

pub struct SidebarProps<'a> {
    pub page: Page,
    /// What [`Page::Tracks`] shows.
    pub source: &'a Source,
    pub playlists: &'a [Playlist],
    /// Their covers, in the same order.
    pub art: &'a [Art],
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

pub fn sidebar(ui: &mut Ui<'_>, props: &SidebarProps<'_>) -> Option<SidebarEvent> {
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
        ui.row().w_fill().pr(space::TIGHT).items_center().justify_between().children(|ui| {
            ui.sidebar_label("Playlists");
            event = library_menu(ui).map(SidebarEvent::Playlists);
        });
        if roomy {
            ui.stack().fill().children(|ui| {
                let list = ui.scroll().fill().pr(space::SMALL).pb(space::WIDE).gap(space::HAIR);
                list.children(|ui| playlists(ui, &mut selected, props));
                fade_edge(ui, Edge::Bottom, shelf);
            });
            ui.column().w_fill().py(space::SNUG).children(|ui| ui.separator());
        } else {
            playlists(ui, &mut selected, props);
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

fn playlists(ui: &mut Ui<'_>, selected: &mut Entry, props: &SidebarProps<'_>) {
    for (playlist, art) in props.playlists.iter().zip(props.art) {
        let entry = (Page::Tracks, Some(Source::Playlist(playlist.name.clone())));
        let chosen = *selected == entry;
        let pressed = ui.key(&playlist.name, |ui| {
            let mut cut = false;
            let (pressed, area) = pressable(
                ui,
                (Role::Link, &playlist.name),
                size::SIDEBAR_ROW,
                chosen.then_some("Open now"),
                |ui| {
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
                },
            );
            if cut {
                ui.tooltip(&area, &playlist.name);
            }
            pressed
        });
        if pressed {
            *selected = entry;
        }
    }
    if let Some(error) = props.error {
        ui.text(error).muted().text_sm().w_fill();
    }
}
