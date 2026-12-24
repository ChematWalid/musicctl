//! Entries of the sidebar that belong together, below a title that may close them.

use cpui::accesskit::Role;
use cpui::{IconName, Key, Response, Side, Ui};

use super::nav_item::{Badge, Line, open_bar};
use super::{SidebarForm, SidebarProps};
use crate::components::drop_target::is_over;
use crate::components::own_keys::take_keys;
use crate::nav::{NavGroup, NavItem, Page};
use crate::theme::{size, space};

pub enum NavEvent {
    Page(Page),
    /// Open or close the group with this `id`.
    Toggle(&'static str),
    /// Songs are held over the way to all playlists.
    Linger,
}

/// The badge is about [`Page::Activity`]: a closed group has it on its title. In the rail a group that closes is one icon with a menu.
pub fn nav_group(
    ui: &mut Ui<'_>,
    group: &'static NavGroup,
    open: bool,
    props: &SidebarProps<'_>,
) -> Option<NavEvent> {
    let (selected, badge, form) = (props.selected(), props.badge, props.form);
    let Some(title) = group.title.filter(|_| group.closable) else {
        return items(ui, group.items, props);
    };
    let chosen = selected.is_some_and(|page| group.has(page));
    if form == SidebarForm::Rail {
        return ui.key(group.id, |ui| menu(ui, group, title, chosen, badge)).map(NavEvent::Page);
    }
    let toggled = ui.key(group.id, |ui| heading(ui, title, open, chosen, badge));
    let mut event = toggled.then_some(NavEvent::Toggle(group.id));
    if open {
        ui.column().w_fill().pl(space::MEDIUM).gap(space::HAIR).children(|ui| {
            event = items(ui, group.items, props).or(event.take());
        });
    }
    event
}

/// Returns whether to open or close the group.
///
/// shortcut: a canvas of CPUI cannot say `aria-expanded`, so that it is in words. Use that once it can.
fn heading(ui: &mut Ui<'_>, title: &str, open: bool, chosen: bool, badge: Badge) -> bool {
    let state = if open { "Open" } else { "Closed" };
    let badge = if open { Badge::default() } else { badge };
    let line = Line {
        role: Role::Button,
        name: title,
        about: &badge.about(Some(state)),
        icon: if open { IconName::ChevronDown } else { IconName::ChevronRight },
        key: None,
        chosen: chosen && !open,
        badge,
    };
    let pressed = line.show(ui, SidebarForm::Full(size::SIDEBAR));
    keep_focus(ui, &pressed.keys, false);
    let key = if open { Key::Left } else { Key::Right };
    pressed.used || ui.key_pressed_on(&pressed.keys, key)
}

/// The group as one icon, with its pages in a menu. Returns the page that was chosen.
fn menu(ui: &mut Ui<'_>, group: &NavGroup, title: &str, chosen: bool, badge: Badge) -> Option<Page> {
    let t = ui.theme();
    let around = ui.stack().w_fill().h(size::HIT).rounded(t.radius);
    let around = if chosen { around.bg(t.muted) } else { around };
    let button = around.children(|ui| {
        let button = ui.row().w_fill().h(size::HIT).center().children(|ui| {
            let button = ui.button(title).icon(group.icon).icon_only().large().ghost().tooltip(title);
            button.aria_description(badge.about(None)).response()
        });
        badge.on_icon(ui);
        if chosen {
            open_bar(ui);
        }
        button
    });
    keep_focus(ui, &button, true);
    let mut page = None;
    ui.dropdown_menu(&button).side(Side::Right).children(|ui| {
        take_keys();
        for item in group.items {
            if ui.menu_item(item.name).icon(item.icon).clicked() {
                page = Some(item.page);
            }
        }
    });
    page
}

/// Gives `title` the keyboard if it had that in the other form, where it is another widget.
fn keep_focus(ui: &mut Ui<'_>, title: &Response, rail: bool) {
    let (was_rail, focused) = ui.local("title", || (rail, false));
    if was_rail != rail && focused {
        ui.focus(title);
    }
    let now = (rail, title.focused() || (was_rail != rail && focused));
    ui.local_mut("title", || now, |kept| *kept = now);
}

fn items(ui: &mut Ui<'_>, items: &[NavItem], props: &SidebarProps<'_>) -> Option<NavEvent> {
    let (selected, mut event) = (props.selected(), None);
    for item in items {
        let open = selected == Some(item.page);
        let badge = if item.page == Page::Activity { props.badge } else { Badge::default() };
        let line = Line {
            role: Role::Link,
            name: item.name,
            about: &badge.about(open.then_some("Open now")),
            icon: item.icon,
            key: item.key,
            chosen: open,
            badge,
        };
        let pressed = line.show(ui, props.form);
        if pressed.used {
            event = Some(NavEvent::Page(item.page));
        } else if item.page == Page::Playlists && is_over(ui, props.dragged, pressed.whole.rect()) {
            event = Some(NavEvent::Linger);
        }
    }
    event
}
