//! The pages, and the playlists at hand.

mod edge;
mod nav_group;
mod nav_item;
mod now;
mod playlist_row;

use std::collections::BTreeSet;

use cpui::accesskit::Role;
use cpui::{Color, IconName, Rect, Ui};

pub use self::edge::edge;
pub use self::nav_group::NavEvent;
use self::nav_group::nav_group;
pub use self::nav_item::Badge;
use self::nav_item::Line;
pub use self::now::{Now, NowEvent};
use self::playlist_row::PlaylistRow;
use crate::components::drop_target::{drop_target, is_over};
use crate::components::fade_edge::{Edge, fade_edge};
use crate::components::menus::playlist::{PlaylistMenu, library_menu};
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

/// The first pages, and the button for the other form: in the rail above them, else beside the first.
fn top(ui: &mut Ui<'_>, first: &'static [NavGroup], props: &SidebarProps<'_>) -> Option<SidebarEvent> {
    let rail = props.form == SidebarForm::Rail;
    let mut event = None;
    ui.stack().w_fill().children(|ui| {
        let below = if rail { size::HIT + space::HAIR } else { 0.0 };
        ui.column().w_fill().pt(below).gap(space::HAIR).children(|ui| event = groups(ui, first, props));
        let place = ui.row().absolute().top(0).right(0).h(if rail { size::HIT } else { size::NAV_ROW });
        let place = if rail { place.left(0).justify_center() } else { place.pr(space::TIGHT) };
        place.items_center().children(|ui| {
            if collapse_button(ui, rail) {
                event = Some(SidebarEvent::Collapse);
            }
        });
    });
    event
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

/// Where it is `roomy` they scroll by themselves.
///
/// The menu of the library is for a press beside the playlists: one on them goes to the playlist.
fn playlists(
    ui: &mut Ui<'_>,
    props: &SidebarProps<'_>,
    roomy: bool,
    art: &mut impl FnMut(&Ui<'_>, &Playlist) -> Art,
) -> Option<SidebarEvent> {
    let (mut event, mut under) = (None, None);
    if roomy {
        let ((), around) = ui.stack().fill().children_with_response(|ui| {
            let list = ui.scroll().fill().gap(space::HAIR).pb(space::LARGE);
            list.children(|ui| (event, under) = rows(ui, props, art));
            fade_edge(ui, Edge::Bottom, space::LARGE, props.back);
        });
        let asked = menu_on(ui, Spot::of(&around), || library_menu(props.order)).event;
        event = asked.map(SidebarEvent::Playlists).or(event.take());
        under = under.filter(|_| is_over(ui, props.dragged, around.rect()));
    } else {
        (event, under) = rows(ui, props, art);
    }
    if let Some((playlist, area)) = under
        && drop_target(ui, props.dragged, area, |dragged| dragged.to(playlist))
    {
        event = Some(SidebarEvent::Drop(Target::Existing(playlist.name.clone())));
    }
    event
}

/// The playlists, and below them the way to all.
///
/// Also returns the one that songs are dragged over, and where it is.
fn rows<'a>(
    ui: &mut Ui<'_>,
    props: &SidebarProps<'a>,
    art: &mut impl FnMut(&Ui<'_>, &Playlist) -> Art,
) -> (Option<SidebarEvent>, Option<(&'a Playlist, Rect)>) {
    let (mut event, mut under) = (None, None);
    for &playlist in props.playlists {
        let (open, playing) = (props.is_open(playlist), props.playing_now(playlist));
        let art = &art(ui, playlist);
        let (pressed, asked) = ui.key(&playlist.name, |ui| {
            let lit = ui.local("menu", || false);
            let pressed = PlaylistRow { playlist, art, open, playing, lit }.show(ui, props.form);
            let menu = menu_on(ui, Spot::with_keys(&pressed.whole, &pressed.keys), || {
                PlaylistMenu::of(playlist, props.locked).menu()
            });
            if menu.open != lit {
                ui.local_mut("menu", || false, |kept| *kept = menu.open);
                ui.request_repaint();
            }
            (pressed, menu.event)
        });
        let area = pressed.whole.rect();
        under = under.or(is_over(ui, props.dragged, area).then_some((playlist, area)));
        if pressed.used {
            event = Some(SidebarEvent::Open(playlist.name.clone()));
        } else if let Some(asked) = asked {
            event = Some(SidebarEvent::Playlist(playlist.name.clone(), asked));
        }
    }
    if let Some(error) = props.error.filter(|_| props.form != SidebarForm::Rail) {
        ui.text("Not available").muted().text_sm().w_fill().tooltip(error);
    }
    if props.total > props.playlists.len() {
        event = all_playlists(ui, props).or(event);
    }
    (event, under)
}

/// The way to those that are not at hand.
fn all_playlists(ui: &mut Ui<'_>, props: &SidebarProps<'_>) -> Option<SidebarEvent> {
    let line = Line {
        role: Role::Link,
        name: &format!("All playlists ({})", props.total),
        about: "",
        icon: IconName::More,
        key: None,
        chosen: false,
        badge: Badge::default(),
    };
    line.show(ui, props.form).used.then_some(SidebarEvent::Nav(NavEvent::Page(Page::Playlists)))
}
