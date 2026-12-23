//! The pages, and the playlists at hand.

mod nav_group;
mod nav_item;
mod playlist_row;

use std::collections::BTreeSet;

use cpui::accesskit::Role;
use cpui::{IconName, Ui};

pub use self::nav_group::NavEvent;
use self::nav_group::nav_group;
pub use self::nav_item::Badge;
use self::nav_item::Line;
use self::playlist_row::PlaylistRow;
use crate::components::fade_edge::{Edge, fade_edge};
use crate::components::playlist_menu::{LibraryEvent, PlaylistEvent, PlaylistMenu, library_menu};
use crate::nav::{NAV, NavGroup, Page};
use crate::state::covers::Art;
use crate::state::library::{Playlist, Source};
use crate::theme::{self, size, space};

pub struct SidebarProps<'a> {
    pub page: Page,
    /// What [`Page::Tracks`] shows.
    pub source: &'a Source,
    /// Those at hand, in order, and how many there are in all.
    pub playlists: &'a [&'a Playlist],
    pub total: usize,
    /// The playlist in the player, and whether it plays now.
    pub playing: Option<(&'a str, bool)>,
    /// Why the playlists could not be read.
    pub error: Option<&'a str>,
    /// Of [`Page::Activity`].
    pub badge: Badge,
    /// The groups that are open, by `id`.
    pub open: &'a BTreeSet<String>,
    /// A playlist is being changed.
    pub locked: bool,
}

impl SidebarProps<'_> {
    /// The entry of what the window shows; `None` for a playlist or a search.
    fn selected(&self) -> Option<Page> {
        self.page.entry().filter(|&page| page != Page::Tracks || *self.source == Source::Library)
    }

    fn is_open(&self, playlist: &Playlist) -> bool {
        self.page == Page::Tracks && matches!(self.source, Source::Playlist(name) if *name == playlist.name)
    }

    fn playing_now(&self, playlist: &Playlist) -> Option<bool> {
        self.playing.filter(|(name, _)| *name == playlist.name).map(|(_, playing)| playing)
    }
}

pub enum SidebarEvent {
    Nav(NavEvent),
    /// Show this playlist.
    Open(String),
    /// Something asked of one playlist.
    Playlist(String, PlaylistEvent),
    /// Something asked of them as a whole.
    Playlists(LibraryEvent),
}

/// `art` tells the cover of a playlist; it is asked only for those that are drawn.
pub fn sidebar(
    ui: &mut Ui<'_>,
    props: &SidebarProps<'_>,
    mut art: impl FnMut(&Ui<'_>, &Playlist) -> Art,
) -> Option<SidebarEvent> {
    let mut event = None;
    let shelf = theme::shelf(&ui.theme());
    // The tools stay in view below the playlists, where there is room for both.
    let roomy = ui.window_size().1 >= size::ROOMY_FROM;
    let around = if roomy { ui.column() } else { ui.scroll() };
    around.w(size::SIDEBAR).h_fill().p(space::SMALL).gap(space::HAIR).bg(shelf).children(|ui| {
        let (first, others) = NAV.split_at(1);
        event = groups(ui, first, props);
        event = heading(ui).map(SidebarEvent::Playlists).or(event.take());
        event = playlists(ui, props, roomy, &mut art).or(event.take());
        ui.column().w_fill().py(space::SNUG).children(|ui| ui.separator());
        event = groups(ui, others, props).or(event.take());
    });
    event
}

fn groups(ui: &mut Ui<'_>, groups: &'static [NavGroup], props: &SidebarProps<'_>) -> Option<SidebarEvent> {
    let mut event = None;
    for group in groups {
        let open = props.open.contains(group.id);
        let done = nav_group(ui, group, open, props.selected(), props.badge);
        event = done.map(SidebarEvent::Nav).or(event);
    }
    event
}

/// Above the playlists.
fn heading(ui: &mut Ui<'_>) -> Option<LibraryEvent> {
    ui.row().w_fill().pr(space::TIGHT).items_center().justify_between().children(|ui| {
        ui.sidebar_label("Pinned and recent");
        library_menu(ui)
    })
}

/// Where it is `roomy` they scroll by themselves, above the way to all of them.
fn playlists(
    ui: &mut Ui<'_>,
    props: &SidebarProps<'_>,
    roomy: bool,
    art: &mut impl FnMut(&Ui<'_>, &Playlist) -> Art,
) -> Option<SidebarEvent> {
    let mut event = None;
    if roomy {
        let shelf = theme::shelf(&ui.theme());
        ui.stack().fill().children(|ui| {
            ui.scroll().fill().gap(space::HAIR).pb(space::LARGE).children(|ui| event = rows(ui, props, art));
            fade_edge(ui, Edge::Bottom, shelf);
        });
    } else {
        event = rows(ui, props, art);
    }
    if props.total > props.playlists.len() {
        event = all_playlists(ui, props.total).or(event);
    }
    event
}

fn rows(
    ui: &mut Ui<'_>,
    props: &SidebarProps<'_>,
    art: &mut impl FnMut(&Ui<'_>, &Playlist) -> Art,
) -> Option<SidebarEvent> {
    let mut event = None;
    for &playlist in props.playlists {
        let (open, playing) = (props.is_open(playlist), props.playing_now(playlist));
        let row = PlaylistRow { playlist, art: &art(ui, playlist), open, playing };
        let pressed = row.show(ui);
        let menu = PlaylistMenu::of(playlist, props.locked);
        let asked = ui.context_menu(&pressed.whole).children(|ui| menu.items(ui)).flatten();
        if pressed.used {
            event = Some(SidebarEvent::Open(playlist.name.clone()));
        } else if let Some(asked) = asked {
            event = Some(SidebarEvent::Playlist(playlist.name.clone(), asked));
        }
    }
    if let Some(error) = props.error {
        ui.text(error).muted().text_sm().w_fill();
    }
    event
}

/// The way to those that are not at hand.
fn all_playlists(ui: &mut Ui<'_>, total: usize) -> Option<SidebarEvent> {
    let line = Line {
        role: Role::Link,
        name: &format!("All playlists ({total})"),
        about: "",
        icon: IconName::Layers,
        chosen: false,
        badge: Badge::default(),
    };
    line.show(ui).used.then_some(SidebarEvent::Nav(NavEvent::Page(Page::Playlists)))
}
