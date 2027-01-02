//! Playlists as cards: those for each day in a group of their own, then the others. Only the lines on
//! screen are drawn.

mod lines;

use cpui::{Date, Rect, Response, Ui};

use self::lines::{Line, MADE, YOURS, lines, step};
use super::card::Used;
use super::daily_row::{DailyEvent, today_card};
use super::drop_target::{drop_on, is_over};
use super::menus::playlists::PlaylistsMenu;
use super::playlist_card::{CardEvent, PlaylistCard};
use crate::nav::Command;
use crate::state::asked::PlaylistsAction;
use crate::state::covers::Art;
use crate::state::daily::Today;
use crate::state::dragging::{Deed, Dragged};
use crate::state::library::Playlist;
use crate::state::playlist_order::PlaylistKey;
use crate::state::selection::Selection;
use crate::state::trail::Scrolled;
use crate::theme::{cover_radius, size, space};

pub struct PlaylistGrid<'a> {
    pub daily: usize,
    /// First the daily ones, of which there are so many, then the others.
    pub playlists: &'a [&'a Playlist],
    /// All that there are, also those that are not shown.
    pub known: &'a [Playlist],
    /// What they are sorted by, which the cards show.
    pub key: PlaylistKey,
    pub today: Date,
    /// How it is with the playlist of today while there is none.
    pub offer: Option<Today<'a>>,
    /// Of the page.
    pub width: f32,
    /// A playlist is being changed.
    pub locked: bool,
    /// The keyboard is to go to the card where the cursor is.
    pub focus: bool,
    /// Songs that can be dropped on a card.
    pub dragged: Option<&'a Dragged>,
}

pub enum GridEvent {
    /// Something was done to the playlist of this name.
    Card(String, CardEvent),
    /// Something was asked of all that are selected.
    Selected(PlaylistsAction),
    /// The pointer carries this card from now on.
    Dragged(usize),
    /// What was dragged was dropped on a playlist.
    Drop(Deed),
    /// The same to what is offered for today.
    Daily(DailyEvent),
}

/// How many cards there are beside each other, and the gap between them.
#[derive(Clone, Copy)]
struct Columns {
    count: usize,
    gap: f32,
}

impl Columns {
    /// As many as fit into a page `width` wide; the gaps take what is left.
    /// The space in the first and the last card lies outside of what the covers are in line with.
    fn new(width: f32) -> Columns {
        let room = width - 2.0 * space::PAGE;
        let count = ((room / size::CARD) as usize).max(1);
        Columns { count, gap: (room - count as f32 * size::CARD) / count.saturating_sub(1).max(1) as f32 }
    }

    /// The width of a card that takes the room of two.
    fn wide(self) -> f32 {
        2.0 * size::CARD + self.gap
    }
}

/// What happened while the cards were drawn.
#[derive(Default)]
struct Done {
    event: Option<GridEvent>,
    /// The arrows went to this card.
    next: Option<usize>,
    /// The keyboard is on the card that they went to before.
    arrived: bool,
    /// It is on a card.
    held: bool,
    /// The card, and its place, that the pointer carries something over.
    under: Option<(usize, Rect)>,
}

impl PlaylistGrid<'_> {
    /// `art` tells the covers of a playlist and `playing` whether it plays; both are asked only for those
    /// on screen, or near it. `scrolled` keeps their place. Returns what was done to which one.
    /// `wanted` gets the keyboard once it is drawn. A drop counts only where a card is not scrolled away.
    pub fn show(
        &self,
        ui: &mut Ui<'_>,
        selection: &mut Selection,
        scrolled: &mut Scrolled,
        mut art: impl FnMut(&Ui<'_>, &Playlist) -> Option<Vec<Art>>,
        playing: impl Fn(&Playlist) -> Option<bool>,
    ) -> Option<GridEvent> {
        let columns = Columns::new(self.width);
        let lines = self.lines(columns.count);
        let wanted = selection.cursor.filter(|_| self.focus).or(ui.local("wanted", || None));
        let before = selection.rows.clone();
        let (mut done, mut asked) = (Done::default(), None);
        let offer = |ui: &mut Ui<'_>| asked = self.offer(ui);
        let list = draw(ui, &lines, columns, offer, |ui, i, wide| {
            let playlist = self.at(i);
            let art = art(ui, playlist);
            let wide = wide.then(|| columns.wide());
            let used = self.card(ui, (i, &*selection), (art.as_deref(), playing(playlist)), wide);
            let area = self.used(ui, (i, &mut *selection), used, (&lines, &mut done));
            if wanted == Some(i) {
                ui.focus(&area);
                done.arrived = area.focused();
            }
        });
        selection.held = done.held;
        if selection.rows != before {
            ui.request_repaint();
        }
        scrolled.keep(ui, &list);
        go_to(ui, &list, &lines, done.next, wanted.filter(|_| !done.arrived));
        let under = done.under.filter(|_| is_over(ui, self.dragged, list.rect()));
        under
            .and_then(|(i, area)| drop_on(ui, self.dragged, area, self.at(i)))
            .map(GridEvent::Drop)
            .or(asked.map(GridEvent::Daily))
            .or(done.event)
    }

    /// Notes what was done to the card `i`, and returns what takes its keys.
    fn used(
        &self,
        ui: &Ui<'_>,
        (i, selection): (usize, &mut Selection),
        used: Used<CardEvent>,
        (lines, done): (&[Line], &mut Done),
    ) -> Response {
        Self::select(ui, (i, &mut *selection), &used);
        let Used { event, dragged, area, .. } = used;
        let event = event.map(|event| match event {
            CardEvent::Selected(action) => GridEvent::Selected(action),
            event => GridEvent::Card(self.at(i).name.clone(), event),
        });
        let event = event.or(dragged.then_some(GridEvent::Dragged(i)));
        done.event = event.or(done.event.take());
        done.held |= area.focused();
        let is_under = is_over(ui, self.dragged, area.rect());
        done.under = done.under.or(is_under.then_some((i, area.rect())));
        if let Some(next) = step(ui, &area, lines, i) {
            selection.click(next, false, ui.input().shift);
            done.next = Some(next);
        }
        area
    }

    /// The pointer and the keys select the card `i`.
    fn select(ui: &Ui<'_>, (i, selection): (usize, &mut Selection), used: &Used<CardEvent>) {
        if used.marked || (used.area.focused() && ui.action(Command::Mark)) {
            selection.toggle(i);
        } else if used.clicked {
            selection.click(i, ui.input().command, ui.input().shift);
        } else if used.asked && !selection.contains(&i) {
            selection.click(i, false, false);
        }
    }

    /// `wide` is its width if it has the room of two.
    fn card(
        &self,
        ui: &mut Ui<'_>,
        (i, selection): (usize, &Selection),
        (art, playing): (Option<&[Art]>, Option<bool>),
        wide: Option<f32>,
    ) -> Used<CardEvent> {
        let (playlist, selected) = (self.at(i), selection.contains(&i));
        let all = || PlaylistsMenu::of((self.playlists, selection), self.known, self.locked);
        let card = PlaylistCard {
            playing,
            width: wide.unwrap_or(size::CARD),
            wide: wide.is_some(),
            fact: self.key.fact(playlist),
            locked: self.locked,
            art,
            selected: Some(selected),
            together: (selected && selection.len() > 1).then(all),
            ..PlaylistCard::of(playlist, self.today)
        };
        ui.key(&playlist.name, |ui| card.show(ui))
    }

    fn offer(&self, ui: &mut Ui<'_>) -> Option<DailyEvent> {
        let offer = self.offer.as_ref()?;
        let around = ui.column().w_fill().px(space::SMALL + size::RING).pb(space::SMALL);
        around.children(|ui| today_card(ui, offer, None, (&Art::None, None), false))
    }

    fn lines(&self, columns: usize) -> Vec<Line> {
        let mut lines = lines(self.daily, self.has_today(), self.playlists.len() - self.daily, columns);
        if self.offer.is_some() {
            if self.daily == 0 {
                lines.insert(0, Line::Title(MADE));
                if self.playlists.len() > self.daily {
                    lines.insert(1, Line::Title(YOURS));
                }
            }
            lines.insert(1, Line::Offer);
        }
        lines
    }

    fn at(&self, i: usize) -> &'_ Playlist {
        self.playlists[i]
    }

    fn has_today(&self) -> bool {
        self.playlists[..self.daily].first().is_some_and(|playlist| playlist.is_of(self.today))
    }
}

/// The lines in view: `offer` draws what is said about today, and `card` one card, which may have the room of
/// two. Returns the list.
/// It reaches further left, so that the covers, not the cards or their rings, are in line with what is above.
fn draw(
    ui: &mut Ui<'_>,
    lines: &[Line],
    columns: Columns,
    mut offer: impl FnMut(&mut Ui<'_>),
    mut card: impl FnMut(&mut Ui<'_>, usize, bool),
) -> Response {
    ui.stack().fill().children(|ui| {
        let around = ui.stack().absolute().top(0).bottom(0).left(-space::SMALL - size::RING).right(0);
        around.children(|ui| {
            let list = ui.list(lines.len()).estimated_row_height(size::CARD_LINE).fill();
            list.show(|ui, line| match lines[line] {
                Line::Title(title) => heading(ui, title),
                Line::Offer => offer(ui),
                Line::Cards { from, count, wide } => {
                    let row = ui.row().w_fill().gap(columns.gap).items_start();
                    let row = row.px(size::RING).pt(size::RING).pb(space::SMALL);
                    row.children(|ui| (from..from + count).for_each(|i| card(ui, i, wide && i == from)));
                }
            })
        })
    })
}

fn heading(ui: &mut Ui<'_>, title: &str) {
    ui.column().w_fill().pl(space::SMALL + size::RING).pt(space::SMALL).pb(space::TIGHT).children(|ui| {
        ui.heading(title);
    });
}

/// Grey cards in the final size, while the playlists are read: nothing jumps when they come.
pub fn waiting_cards(ui: &mut Ui<'_>, width: f32) {
    let columns = Columns::new(width);
    ui.row().w_fill().gap(columns.gap + 2.0 * space::SMALL).pt(space::SMALL).children(|ui| {
        for i in 0..columns.count {
            ui.key(i, |ui| {
                ui.column().w(size::COVER_CARD).gap(space::SMALL).children(|ui| {
                    let radius = cover_radius(size::COVER_CARD);
                    ui.skeleton().w(size::COVER_CARD).h(size::COVER_CARD).rounded(radius);
                    ui.skeleton().w_fill();
                });
            });
        }
    });
}

/// Moves the keyboard to the card `next`, or still to `wanted`, which was not drawn yet.
fn go_to(ui: &mut Ui<'_>, list: &Response, lines: &[Line], next: Option<usize>, wanted: Option<usize>) {
    let to = next.or(wanted);
    let holds = |line: &Line, i| matches!(line, Line::Cards { from, count, .. } if (*from..from + count).contains(&i));
    let line = to.and_then(|i| lines.iter().position(|line| holds(line, i)));
    ui.local_mut("wanted", || None, |kept| *kept = line.and(to));
    if let Some(line) = line {
        ui.scroll_to_row(list, line);
        ui.request_repaint();
    }
}
