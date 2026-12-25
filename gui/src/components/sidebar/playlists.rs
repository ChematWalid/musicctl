//! The playlists at hand, and the way to the others.

use cpui::accesskit::Role;
use cpui::{IconName, Rect, Ui};

use super::nav_item::{Badge, Line};
use super::playlist_row::PlaylistRow;
use super::{NavEvent, SidebarEvent, SidebarForm, SidebarProps};
use crate::components::drop_target::{drop_target, is_over};
use crate::components::fade_edge::{Edge, fade_edge};
use crate::components::menus::playlist::{PlaylistMenu, library_menu};
use crate::components::menus::{Spot, menu_on};
use crate::nav::Page;
use crate::state::covers::Art;
use crate::state::library::Playlist;
use crate::state::playlists::Target;
use crate::theme::space;

/// Where it is `roomy` they scroll by themselves.
///
/// The menu of the library is for a press beside the playlists: one on them goes to the playlist.
pub(super) fn playlists(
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
    if let Some(error) = props.error {
        event = unread(ui, props, error).or(event);
    }
    if props.total > props.playlists.len() {
        event = all_playlists(ui, props).or(event);
    }
    (event, under)
}

/// Why the playlists are not there, and the way to read them again.
fn unread(ui: &mut Ui<'_>, props: &SidebarProps<'_>, error: &str) -> Option<SidebarEvent> {
    let line = Line {
        role: Role::Button,
        name: "Read playlists again",
        about: error,
        icon: IconName::Refresh,
        key: None,
        chosen: false,
        badge: Badge::default(),
    };
    let pressed = line.show(ui, props.form);
    if props.form != SidebarForm::Rail {
        ui.tooltip(&pressed.whole, error);
    }
    pressed.used.then_some(SidebarEvent::ReadAgain)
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
