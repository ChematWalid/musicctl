//! The panel of a menu that the mouse or the keyboard opens on something. CPUI has one for a right click, but
//! that opens neither by the keyboard nor over a link or button in what was clicked.

use std::time::Duration;

use cpui::{Align, IconName, Key, Place, Rect, Response, Scrollbar, Side, Ui};

use super::{Entry, Menu, Shown, Spot};
use crate::components::own_keys::{take_keys, take_press};
use crate::nav::Command;
use crate::theme::{motion, size, space};

/// How far it is open.
#[derive(Clone, Copy)]
struct Opened {
    /// Below this.
    at: Rect,
    /// The item whose own items are shown beside it.
    more: Option<usize>,
    /// The keyboard is to go to this item, or the first after it that can be used, of the last panel.
    focus: Option<usize>,
    /// The item that the pointer is on while another one has its items open, and since when: on its way to
    /// them it crosses others.
    rest: Option<(usize, Duration)>,
    /// Something is typed in the field of the last panel: there the arrows move in the text.
    typed: bool,
    /// Where the pointer was when a key opened or closed the items beside this: it is not used while it stays
    /// there.
    parked: Option<(f32, f32)>,
}

/// What is to happen, besides that something was chosen.
#[derive(Clone, Copy, PartialEq)]
enum Step {
    Close,
    /// Close, and give the keyboard back.
    Leave,
    /// Show the items of this one; the keyboard goes there too.
    Enter(usize),
    /// The pointer is on this item, which has items of its own or not.
    Over(usize, bool),
    /// Hide the items of the one that is open.
    Back,
}

/// Opens the menu of `spot` where that is asked for, and shows it.
pub(super) fn panel<E>(ui: &mut Ui<'_>, spot: &Spot<'_>, menu: impl FnOnce() -> Menu<E>) -> Shown<E> {
    let before = ui.local("opened", || None::<Opened>);
    let now = asked(ui, spot);
    let Some(opened) = now.or(before) else { return Shown { open: false, event: None } };
    take_keys();
    let mut step = if now.is_some() { None } else { pressed(ui, opened) };
    let (mut event, mut typed) = (None, false);
    if step.is_none() {
        (event, step, typed) = draw(ui, menu(), opened, now.is_none());
    }
    if event.is_some() || step == Some(Step::Leave) {
        ui.focus(spot.keys);
    }
    let open = event.is_none() && !matches!(step, Some(Step::Close | Step::Leave));
    let next = Opened { typed, ..follow(ui, opened, step) };
    if event.is_some() || opened.focus.is_some() || step.is_some_and(|step| !matches!(step, Step::Over(..))) {
        ui.request_repaint();
    }
    ui.local_mut("opened", || None, |kept| *kept = open.then_some(next));
    Shown { open, event }
}

/// Where it is to open, if that is asked for now. The press may also be on a link or a button in it.
fn asked(ui: &Ui<'_>, spot: &Spot<'_>) -> Option<Opened> {
    let opened = Opened { at: spot.place, more: None, focus: None, rest: None, typed: false, parked: None };
    if spot.keys.focused() && ui.action(Command::Menu) {
        return Some(Opened { focus: Some(0), ..opened });
    }
    let (x, y) = ui.input().pointer.filter(|_| ui.input().secondary)?;
    let on = spot.target.secondary_clicked() || (spot.target.rect().contains(x, y) && take_press());
    on.then_some(Opened { at: Rect::new(x, y, 0.0, 0.0), ..opened })
}

/// The keys that lead out of it.
fn pressed(ui: &mut Ui<'_>, opened: Opened) -> Option<Step> {
    if ui.take_key(Key::Tab) {
        return Some(Step::Leave);
    }
    let left = opened.more.is_some() && !opened.typed && ui.take_key(Key::Left);
    let escape = ui.take_key(Key::Escape);
    match opened.more {
        Some(_) if left || escape => Some(Step::Back),
        None if escape => Some(Step::Leave),
        _ => None,
    }
}

fn follow(ui: &mut Ui<'_>, opened: Opened, step: Option<Step>) -> Opened {
    let still = Opened { focus: None, rest: None, ..opened };
    match step {
        Some(Step::Enter(place)) => {
            Opened { more: Some(place), focus: Some(0), parked: ui.input().pointer, ..still }
        }
        Some(Step::Back) => Opened { more: None, focus: opened.more, parked: ui.input().pointer, ..still },
        Some(Step::Over(place, has_items)) => {
            let now = ui.elapsed();
            let since = opened.rest.filter(|(on, _)| *on == place).map_or(now, |(_, since)| since);
            let wait = Duration::from_secs_f32(motion::SUBMENU).saturating_sub(now - since);
            if opened.more.is_none() || wait.is_zero() {
                ui.request_repaint();
                return Opened { more: has_items.then_some(place), ..still };
            }
            ui.request_repaint_after(wait);
            Opened { rest: Some((place, since)), ..still }
        }
        _ => still,
    }
}

/// Draws the items, and beside them those of the one that is open. A press beside both closes it, unless it is
/// the one that opened it: then it is not `settled`. Also returns whether something is typed in it.
fn draw<E>(ui: &mut Ui<'_>, menu: Menu<E>, opened: Opened, settled: bool) -> (Option<E>, Option<Step>, bool) {
    let (first, area) = frame(ui, opened.at, Side::Bottom, |ui| items(ui, menu, opened));
    let (mut chosen, mut step, mut inside) = (first.chosen, first.step, pointer_in(ui, &area));
    let mut typed = first.typed;
    if let Some((beside, menu)) = first.more {
        let alone = Opened { more: None, ..opened };
        let (more, area) = ui.key("more", |ui| frame(ui, beside, Side::Right, |ui| items(ui, menu, alone)));
        inside |= pointer_in(ui, &area);
        chosen = more.chosen.or(chosen);
        typed = more.typed;
    }
    let input = ui.input();
    if settled && (input.pressed || input.secondary) && !inside {
        step = Some(Step::Close);
    }
    (chosen, step, typed)
}

fn pointer_in(ui: &Ui<'_>, area: &Response) -> bool {
    ui.input().pointer.is_some_and(|(x, y)| area.rect().contains(x, y))
}

fn frame<R>(
    ui: &mut Ui<'_>,
    anchor: Rect,
    side: Side,
    content: impl FnOnce(&mut Ui<'_>) -> R,
) -> (R, Response) {
    let (t, height) = (ui.theme(), ui.window_size().1);
    let panel = ui.overlay(Place::Anchored { anchor, side, align: Align::Start });
    let panel = panel.min_w(size::MENU).p(space::TIGHT).bg_surface().rounded(t.radius);
    let panel = panel.border(1, t.border).shadow(size::MENU_SHADOW, space::TIGHT, t.shadow);
    let most = height - 2.0 * space::PAGE;
    panel.children_with_response(|ui| {
        ui.scroll().w_fill().max_h(most).scrollbar(Scrollbar::Auto).children(content)
    })
}

/// What one of the panels had to say.
struct Drawn<E> {
    chosen: Option<E>,
    step: Option<Step>,
    /// The items to show beside it, and the place of the item that they belong to.
    more: Option<(Rect, Menu<E>)>,
    typed: bool,
}

/// Only the last panel that is open takes the keyboard.
fn items<E>(ui: &mut Ui<'_>, mut menu: Menu<E>, opened: Opened) -> Drawn<E> {
    let words = menu.search(ui);
    let typed = words.as_ref().is_some_and(|words| !words.is_empty());
    let mut drawn = Drawn { chosen: None, step: None, more: None, typed };
    let mut focus = opened.focus.filter(|_| opened.more.is_none() && words.is_none());
    let pointer = ui.input().pointer.filter(|at| opened.parked != Some(*at));
    let right = ui.input().keys.contains(&Key::Right);
    for (place, entry) in menu.entries.into_iter().enumerate() {
        let (item, ready) = match &entry {
            Entry::Item(item) => (item.draw(ui).response(), !item.disabled),
            Entry::More(item) => (ui.key(place, |ui| with_arrow(ui, item)), !item.disabled),
            Entry::Line => {
                ui.menu_separator();
                continue;
            }
        };
        if ready && focus.is_some_and(|from| place >= from) {
            ui.focus(&item);
            focus = None;
        }
        let (on, open) = (item.hovered() && pointer.is_some(), opened.more == Some(place));
        match entry {
            Entry::Item(it) if item.clicked() => drawn.chosen = Some(it.chosen),
            Entry::More(it) if open => drawn.more = Some((item.rect(), it.chosen)),
            Entry::More(_) if ready && (item.clicked() || (right && item.focused())) => {
                drawn.step = Some(Step::Enter(place));
            }
            Entry::More(_) if ready && on => drawn.step = Some(Step::Over(place, true)),
            _ if on && opened.more.is_some() => drawn.step = Some(Step::Over(place, false)),
            _ => {}
        }
    }
    drawn
}

/// An item that has items of its own.
fn with_arrow<E>(ui: &mut Ui<'_>, item: &super::Item<Menu<E>>) -> Response {
    ui.stack().w_fill().children(|ui| {
        let drawn = item.draw(ui).response();
        let quiet = ui.theme().muted_foreground;
        let end = ui.row().absolute().top(0).bottom(0).right(space::SMALL).items_center();
        end.children(|ui| drop(ui.icon(IconName::ChevronRight).size(size::PIN).text_color(quiet)));
        drawn
    })
}
