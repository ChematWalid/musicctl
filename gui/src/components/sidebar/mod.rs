//! The pages, and the playlists at hand.

mod edge;
mod nav_group;
mod nav_item;
mod now;
mod playlist_row;
mod playlists;

use std::collections::BTreeSet;

use cpui::{Color, IconName, Ui};

pub use self::edge::edge;
pub use self::nav_group::NavEvent;
use self::nav_group::nav_group;
pub use self::nav_item::Badge;
pub use self::now::{Now, NowEvent};
use self::playlists::playlists;
use crate::components::drop_target::drop_target;
use crate::components::logo::{mark, wide_logo};
use crate::components::menus::playlist::library_menu;
use crate::components::menus::{Spot, menu_button, menu_on};
use crate::nav::{Command, NAV, NavGroup, Page, keymap};
use crate::state::asked::{LibraryAction, PlaylistAction};
use crate::state::covers::Art;
use crate::state::dragging::Dragged;
use crate::state::library::{Playlist, Source};
use crate::state::playlist_order::PlaylistKey;
use crate::state::playlists::Target;
use crate::state::sorting::Order;
use crate::theme::{size, space};

/// How much of it there is.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum SidebarForm {
    /// So wide.
    Full(f32),
    /// Icons and covers.
    Rail,
}

pub struct SidebarProps<'a> {
    pub form: SidebarForm,
    /// How much lower it begins.
    pub top: f32,
    /// What it lies on.
    pub back: Color,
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
    pub now: Now<'a>,
    /// The groups that are open, by `id`.
    pub open: &'a BTreeSet<String>,
    /// A playlist is being changed.
    pub locked: bool,
    /// That of the page of all playlists.
    pub order: Order<PlaylistKey>,
    /// Songs that can be dropped here.
    pub dragged: Option<&'a Dragged>,
}

impl SidebarProps<'_> {
    /// The entry of what the window shows; `None` for a playlist or a search.
    fn selected(&self) -> Option<Page> {
        self.page.entry().filter(|_| self.page != Page::Tracks || *self.source == Source::Library)
    }

    fn is_open(&self, playlist: &Playlist) -> bool {
        self.page == Page::Tracks && matches!(self.source, Source::Playlist(name) if *name == playlist.name)
    }

    fn playing_now(&self, playlist: &Playlist) -> Option<bool> {
        self.playing.filter(|(name, _)| *name == playlist.name).map(|(_, playing)| playing)
    }
}

pub enum SidebarEvent {
    /// Make it a rail, or wide again.
    Collapse,
    Nav(NavEvent),
    Now(NowEvent),
    /// Show this playlist.
    Open(String),
    /// Something asked of one playlist.
    Playlist(String, PlaylistAction),
    /// Something asked of them as a whole.
    Playlists(LibraryAction),
    /// The dragged songs were dropped on this.
    Drop(Target),
    /// Read the playlists again.
    ReadAgain,
}

/// `art` tells the cover of a playlist; it is asked only for those that are drawn.
pub fn sidebar(
    ui: &mut Ui<'_>,
    props: &SidebarProps<'_>,
    mut art: impl FnMut(&Ui<'_>, &Playlist) -> Art,
) -> Option<SidebarEvent> {
    let mut event = None;
    let width = match props.form {
        SidebarForm::Full(width) => width,
        SidebarForm::Rail => size::RAIL,
    };
    let roomy = ui.window_size().1 >= size::ROOMY_FROM;
    ui.column().w(width).h_fill().pt(props.top).bg(props.back).children(|ui| {
        let around = if roomy { ui.column() } else { ui.scroll() };
        around.fill().p(space::SMALL).gap(space::HAIR).children(|ui| {
            event = entries(ui, props, roomy, &mut art);
        });
        if !roomy && props.form == SidebarForm::Rail {
            ui.column().w_fill().px(space::SMALL).children(|ui| event = now(ui, props).or(event.take()));
        }
    });
    event
}

/// Where it is `roomy`, the tools stay in view below the playlists.
fn entries(
    ui: &mut Ui<'_>,
    props: &SidebarProps<'_>,
    roomy: bool,
    art: &mut impl FnMut(&Ui<'_>, &Playlist) -> Art,
) -> Option<SidebarEvent> {
    let (first, others) = NAV.split_at(1);
    let signs = !roomy && props.form != SidebarForm::Rail;
    let mut event = top(ui, first, props);
    event = heading(ui, props, signs).or(event);
    event = playlists(ui, props, roomy, art).or(event);
    if roomy {
        event = now(ui, props).or(event);
    }
    ui.column().w_fill().py(space::SNUG).children(|ui| ui.separator());
    groups(ui, others, props).or(event)
}

fn now(ui: &mut Ui<'_>, props: &SidebarProps<'_>) -> Option<SidebarEvent> {
    props.now.show(ui, props.form).map(SidebarEvent::Now)
}

/// The logo and the button for the other form, and below them the first pages.
fn top(ui: &mut Ui<'_>, first: &'static [NavGroup], props: &SidebarProps<'_>) -> Option<SidebarEvent> {
    let mut pressed = false;
    let place = ui.stack().w_fill();
    match props.form {
        SidebarForm::Rail => place.h(size::LOGO + size::HIT).children(|ui| {
            let column = ui.column().fill().pt(space::TIGHT).items_center().justify_between();
            column.children(|ui| {
                mark(ui, size::LOGO, size::LOGO);
                pressed = collapse_button(ui, true);
            });
        }),
        SidebarForm::Full(width) => place.h(size::HIT).children(|ui| {
            let row = ui.row().fill().pl(space::SNUG).pr(space::TIGHT).items_center().justify_between();
            row.children(|ui| {
                wide_logo(ui, width - size::LOGO_AROUND, size::LOGO);
                pressed = collapse_button(ui, false);
            });
        }),
    };
    let event = groups(ui, first, props);
    if pressed { Some(SidebarEvent::Collapse) } else { event }
}

fn collapse_button(ui: &mut Ui<'_>, rail: bool) -> bool {
    let name = if rail { "Open the sidebar" } else { "Collapse the sidebar" };
    let shortcut = keymap().keys(Command::Sidebar).next();
    let tip = shortcut.map_or(name.to_owned(), |shortcut| format!("{name} ({shortcut})"));
    ui.button(name).icon(IconName::Sidebar).icon_only().ghost().small().tooltip(tip).clicked()
}

fn groups(ui: &mut Ui<'_>, groups: &'static [NavGroup], props: &SidebarProps<'_>) -> Option<SidebarEvent> {
    let mut event = None;
    for group in groups {
        let open = props.open.contains(group.id);
        let done = nav_group(ui, group, open, props);
        event = done.map(SidebarEvent::Nav).or(event);
    }
    event
}

/// Above the playlists.
/// With the `signs` of what goes on now, where they have no place of their own.
fn heading(ui: &mut Ui<'_>, props: &SidebarProps<'_>, signs: bool) -> Option<SidebarEvent> {
    let form = props.form;
    let mut sign = None;
    let row = ui.row().w_fill().items_center();
    let row = match form {
        SidebarForm::Rail => row.py(space::TIGHT).justify_center(),
        SidebarForm::Full(_) => row.pr(space::TIGHT).justify_between(),
    };
    let (by_button, row) = row.children_with_response(|ui| {
        if form != SidebarForm::Rail {
            ui.sidebar_label("Pinned and recent");
        }
        if signs {
            ui.spacer();
            sign = props.now.signs(ui).map(SidebarEvent::Now);
        }
        let add = ui.button("New or import").icon(IconName::Plus).icon_only().ghost().small();
        let add = add.tooltip("New playlist, import, export").response();
        menu_button(ui, &add, || library_menu(props.order)).event
    });
    if drop_target(ui, props.dragged, row.rect(), |_| Some(Ok("Add to a new playlist".to_owned()))) {
        return Some(SidebarEvent::Drop(Target::New));
    }
    menu_on(ui, Spot::of(&row), || library_menu(props.order))
        .event
        .or(by_button)
        .map(SidebarEvent::Playlists)
        .or(sign)
}
