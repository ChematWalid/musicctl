//! Cards beside each other below a title, in a row that scrolls sideways. Tab stops once at each row; the
//! arrows go from card to card.

use cpui::{Font, IconName, Key, Response, Scrollbar, Ui};

use super::cut_text::cut_text;
use crate::theme::{size, space};

/// The space around the picture in a card, by which a row begins further left: the pictures are in line with
/// what is above them, not the cards or their focus rings.
const INSET: f32 = space::SMALL + size::RING;
/// The part of what is in view that a click on an arrow scrolls by.
const PAGE: f32 = 0.9;

pub struct Shelf<'a> {
    pub title: &'a str,
    /// Why it is here; may be empty.
    pub about: &'a str,
    /// What the button for the rest is called, if there is more.
    pub more: Option<&'a str>,
    /// The keyboard comes from another row.
    pub enter: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ShelfEvent {
    More,
    /// To the row before this one, or after it.
    Up,
    Down,
}

/// How far a row can be scrolled, as of the last frame.
#[derive(Clone, Copy, Default, PartialEq)]
struct Room {
    left: bool,
    right: bool,
}

/// An area for shelves and other things below each other with this `gap`, which scrolls. Fills what is there.
pub fn shelves<R>(ui: &mut Ui<'_>, gap: f32, content: impl FnOnce(&mut Ui<'_>) -> R) -> (R, Response) {
    ui.stack().fill().children(|ui| {
        let around = ui.stack().absolute().top(0).bottom(0).left(-INSET).right(0);
        around.children(|ui| {
            let page = ui.scroll().fill().gap(gap).py(space::SMALL).pl(INSET).pr(space::LARGE);
            page.children_with_response(content)
        })
    })
}

impl Shelf<'_> {
    /// `tools` are drawn beside the title and `above` over the cards. `card` draws one card, at which Tab
    /// stops or not, and returns what has the keyboard there. For something in [`shelves`].
    ///
    /// The row itself cannot be moved, only what it is in.
    pub fn show(
        &self,
        ui: &mut Ui<'_>,
        count: usize,
        tools: impl FnOnce(&mut Ui<'_>),
        above: impl FnOnce(&mut Ui<'_>),
        mut card: impl FnMut(&mut Ui<'_>, usize, bool) -> Response,
    ) -> Option<ShelfEvent> {
        ui.column().w_fill().gap(space::TIGHT).children(|ui| {
            let (more, turn) = self.head(ui, tools);
            let mut done = more.then_some(ShelfEvent::More);
            above(ui);
            if count == 0 {
                return done;
            }
            let current = ui.local("current", || 0).min(count - 1);
            let wanted = ui.local("wanted", || None::<usize>).or(self.enter.then_some(current));
            let moved = ui.column().w_fill().translate(-INSET, 0);
            let (row, now, went) = moved.children(|ui| cards(ui, count, current, wanted, &mut card));
            let mut next = None;
            match went {
                Some(Step::To(place)) => next = Some(place),
                Some(Step::Leave(event)) => done = Some(event),
                None => {}
            }
            ui.local_mut("current", || 0, |kept| *kept = next.unwrap_or(now));
            ui.local_mut("wanted", || None, |kept| *kept = next);
            if next.is_some() {
                ui.request_repaint();
            }
            scroll(ui, &row, turn);
            done
        })
    }

    /// Returns whether the rest was asked for, and the way that the row is to be scrolled.
    ///
    /// The buttons are no stop for Tab, since the arrow keys do the same.
    fn head(&self, ui: &mut Ui<'_>, tools: impl FnOnce(&mut Ui<'_>)) -> (bool, f32) {
        let room = ui.local("room", Room::default);
        ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
            ui.column().w_fill().gap(space::HAIR).items_start().children(|ui| {
                ui.heading(self.title);
                if !self.about.is_empty() {
                    let font = Font::ui(ui.theme().font_size_sm);
                    cut_text(ui, self.about, font, |text| text.muted().text_sm());
                }
            });
            tools(ui);
            let more = self.more.is_some_and(|name| {
                ui.button(name).ghost().aria_label(format_args!("{name}: {}", self.title)).clicked()
            });
            let mut turn = 0.0;
            if room != Room::default() {
                let title = self.title;
                for (icon, way, open, by) in [
                    (IconName::ChevronLeft, "Previous", room.left, -PAGE),
                    (IconName::ChevronRight, "Next", room.right, PAGE),
                ] {
                    let button = ui.button(format_args!("{way}: {title}")).icon(icon).icon_only();
                    if button.ghost().large().tooltip(way).tab_stop(false).disabled(!open).clicked() {
                        turn = by;
                    }
                }
            }
            (more, turn)
        })
    }
}

/// The cards, of which Tab stops at `current` and `wanted` gets the keyboard. Returns the area that scrolls,
/// the card that has or had the keyboard, and where an arrow went.
///
/// It has no scroll bar, which would lie over the words of the cards.
fn cards(
    ui: &mut Ui<'_>,
    count: usize,
    current: usize,
    wanted: Option<usize>,
    card: &mut dyn FnMut(&mut Ui<'_>, usize, bool) -> Response,
) -> (Response, usize, Option<Step>) {
    let (mut now, mut went) = (current, None);
    let row = ui.scroll().flex_row().w_fill().p(size::RING).items_start().scrollbar(Scrollbar::Never);
    let ((), row) = row.children_with_response(|ui| {
        for i in 0..count {
            let area = card(ui, i, i == current);
            if wanted == Some(i) {
                ui.focus(&area);
            }
            if area.focused() {
                now = i;
            }
            went = step(ui, &area, i, count).or(went.take());
        }
    });
    (row, now, went)
}

/// Scrolls `row` by the part `turn` of what is in view, and notes how far it can go.
fn scroll(ui: &mut Ui<'_>, row: &Response, turn: f32) {
    let Some(metrics) = ui.scroll_metrics(row) else { return };
    if turn != 0.0 {
        ui.set_scroll_offset(row, (metrics.offset + turn * metrics.viewport).max(0.0));
        ui.request_repaint();
    }
    let room = Room { left: metrics.offset > 1.0, right: metrics.max_offset() - metrics.offset > 1.0 };
    if room != ui.local("room", Room::default) {
        ui.local_mut("room", Room::default, |kept| *kept = room);
        ui.request_repaint();
    }
}

enum Step {
    To(usize),
    Leave(ShelfEvent),
}

/// Where the arrow that was pressed on card `i` of `count` leads.
fn step(ui: &Ui<'_>, area: &Response, i: usize, count: usize) -> Option<Step> {
    let keys = [Key::Left, Key::Right, Key::Home, Key::End, Key::Up, Key::Down];
    let key = keys.into_iter().find(|&key| ui.key_pressed_on(area, key))?;
    Some(match key {
        Key::Left => Step::To(i.saturating_sub(1)),
        Key::Right => Step::To((i + 1).min(count - 1)),
        Key::Home => Step::To(0),
        Key::End => Step::To(count - 1),
        Key::Up => Step::Leave(ShelfEvent::Up),
        _ => Step::Leave(ShelfEvent::Down),
    })
}

/// Grey cards in the final size, while they are read: nothing jumps when they come.
pub fn waiting_shelf(ui: &mut Ui<'_>, width: f32) {
    let count = (width / size::CARD).ceil() as usize;
    ui.column().w_fill().gap(space::TIGHT).children(|ui| {
        ui.skeleton().w(size::CARD).h(size::LINE);
        waiting_row(ui, count);
    });
}

/// The cards of [`waiting_shelf`].
pub fn waiting_row(ui: &mut Ui<'_>, count: usize) {
    let row = ui.row().w_fill().overflow_hidden().gap(2.0 * space::SMALL).py(INSET);
    row.children(|ui| {
        for i in 0..count {
            ui.key(i, |ui| {
                ui.column().w(size::COVER_CARD).gap(space::SMALL).children(|ui| {
                    ui.skeleton().w(size::COVER_CARD).h(size::COVER_CARD);
                    ui.skeleton().w_fill().h(size::CARD_WORDS);
                });
            });
        }
    });
}
