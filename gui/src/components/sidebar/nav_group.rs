//! Entries of the sidebar that belong together, below a title that may close them.

use cpui::accesskit::Role;
use cpui::{IconName, Key, Ui};

use super::nav_item::{Badge, Line};
use crate::nav::{NavGroup, NavItem, Page};
use crate::theme::space;

pub enum NavEvent {
    Page(Page),
    /// Open or close the group with this `id`.
    Toggle(&'static str),
}

/// `selected` is the entry of what the window shows, and `badge` is about [`Page::Activity`]: a closed group
/// has it on its title.
pub fn nav_group(
    ui: &mut Ui<'_>,
    group: &'static NavGroup,
    open: bool,
    selected: Option<Page>,
    badge: Badge,
) -> Option<NavEvent> {
    let Some(title) = group.title.filter(|_| group.closable) else {
        return items(ui, group.items, selected, badge).map(NavEvent::Page);
    };
    let mut event = heading(ui, group, title, open, selected, badge).then_some(NavEvent::Toggle(group.id));
    if open {
        ui.column().w_fill().pl(space::MEDIUM).gap(space::HAIR).children(|ui| {
            event = items(ui, group.items, selected, badge).map(NavEvent::Page).or(event.take());
        });
    }
    event
}

/// Returns whether to open or close the group.
fn heading(
    ui: &mut Ui<'_>,
    group: &NavGroup,
    title: &str,
    open: bool,
    selected: Option<Page>,
    badge: Badge,
) -> bool {
    let badge = if !open && group.has(Page::Activity) { badge } else { Badge::default() };
    let line = Line {
        // shortcut: a canvas of CPUI cannot say `aria-expanded`, so that it is in words. Use that once it can.
        role: Role::Button,
        name: title,
        about: &badge.about(Some(if open { "Open" } else { "Closed" })),
        icon: if open { IconName::ChevronDown } else { IconName::ChevronRight },
        chosen: !open && selected.is_some_and(|page| group.has(page)),
        badge,
    };
    let pressed = line.show(ui);
    let key = if open { Key::Left } else { Key::Right };
    pressed.used || ui.key_pressed_on(&pressed.keys, key)
}

/// Returns the page that was chosen.
fn items(ui: &mut Ui<'_>, items: &[NavItem], selected: Option<Page>, badge: Badge) -> Option<Page> {
    let mut chosen = None;
    for item in items {
        let open = selected == Some(item.page);
        let badge = if item.page == Page::Activity { badge } else { Badge::default() };
        let line = Line {
            role: Role::Link,
            name: item.name,
            about: &badge.about(open.then_some("Open now")),
            icon: item.icon,
            chosen: open,
            badge,
        };
        if line.show(ui).used {
            chosen = Some(item.page);
        }
    }
    chosen
}
