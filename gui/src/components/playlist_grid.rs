//! Playlists as cards: those for each day in a group of their own, then the others. Only the lines on
//! screen are drawn.

use cpui::{Date, Key, Rect, Response, Ui};

use super::daily_row::{DailyEvent, today_card};
use super::drop_target::{drop_target, is_over};
use super::playlist_card::{CardEvent, PlaylistCard};
use crate::state::covers::Art;
use crate::state::daily::Today;
use crate::state::dragging::Dragged;
use crate::state::library::Playlist;
use crate::state::playlist_order::PlaylistKey;
use crate::state::trail::Scrolled;
use crate::theme::{cover_radius, size, space};

pub struct PlaylistGrid<'a> {
    /// The newest first.
    pub daily: &'a [&'a Playlist],
    pub others: &'a [&'a Playlist],
    /// What they are sorted by, which the cards show.
    pub key: PlaylistKey,
    pub today: Date,
    /// How it is with the playlist of today while there is none.
    pub offer: Option<Today<'a>>,
    /// Of the page.
    pub width: f32,
    /// A playlist is being changed.
    pub locked: bool,
    /// Songs that can be dropped on a card.
    pub dragged: Option<&'a Dragged>,
}

pub enum GridEvent {
    /// Something was done to the playlist of this name.
    Card(String, CardEvent),
    /// The dragged songs were dropped on the playlist of this name.
    Drop(String),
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
    fn new(width: f32) -> Columns {
        // The space in the first and the last card lies outside of what the covers are in line with.
        let room = width - 2.0 * space::PAGE;
        let count = ((room / size::CARD) as usize).max(1);
        Columns { count, gap: (room - count as f32 * size::CARD) / count.saturating_sub(1).max(1) as f32 }
    }

    /// The width of a card that takes the room of two.
    fn wide(self) -> f32 {
        2.0 * size::CARD + self.gap
    }
}

const MADE: &str = "Made for you";
const YOURS: &str = "Your playlists";

/// One line of the list.
#[derive(Clone, Copy, Debug, PartialEq)]
enum Line {
    Title(&'static str),
    /// What is said while there is no playlist for today.
    Offer,
    /// Cards, the first of which may take the room of two.
    Cards {
        from: usize,
        count: usize,
        wide: bool,
    },
}

/// What happened while the cards were drawn.
#[derive(Default)]
struct Done {
    event: Option<GridEvent>,
    /// The arrows went to this card.
    next: Option<usize>,
    /// The keyboard is on the card that they went to before.
    arrived: bool,
}

impl PlaylistGrid<'_> {
    /// `art` tells the covers of a playlist and `playing` whether it plays; both are asked only for those
    /// on screen, or near it. `scrolled` keeps their place. Returns what was done to which one.
    pub fn show(
        &self,
        ui: &mut Ui<'_>,
        scrolled: &mut Scrolled,
        mut art: impl FnMut(&Ui<'_>, &Playlist) -> Option<Vec<Art>>,
        playing: impl Fn(&Playlist) -> Option<bool>,
    ) -> Option<GridEvent> {
        let columns = Columns::new(self.width);
        let lines = self.lines(columns.count);
        // The card that gets the keyboard once it is drawn.
        let wanted = ui.local("wanted", || None::<usize>);
        let mut done = Done::default();
        let (mut asked, mut under) = (None, None);
        let offer = |ui: &mut Ui<'_>| asked = self.offer(ui);
        let list = draw(ui, &lines, columns, offer, |ui, i, wide| {
            let playlist = self.at(i);
            let art = art(ui, playlist);
            let wide = wide.then(|| columns.wide());
            let (event, area) = self.card(ui, playlist, (art.as_deref(), playing(playlist)), wide);
            if let Some(event) = event {
                done.event = Some(GridEvent::Card(playlist.name.clone(), event));
            }
            under = under.or(is_over(ui, self.dragged, area.rect()).then_some((playlist, area.rect())));
            done.next = step(ui, &area, &lines, i).or(done.next);
            if wanted == Some(i) {
                ui.focus(&area);
                done.arrived = area.focused();
            }
        });
        scrolled.keep(ui, &list);
        go_to(ui, &list, &lines, done.next, wanted.filter(|_| !done.arrived));
        // Not on the part of a card that is scrolled away.
        let under = under.filter(|_| is_over(ui, self.dragged, list.rect()));
        under.and_then(|under| self.drop_on(ui, under)).or(asked.map(GridEvent::Daily)).or(done.event)
    }

    /// `wide` is its width if it has the room of two.
    fn card(
        &self,
        ui: &mut Ui<'_>,
        playlist: &Playlist,
        (art, playing): (Option<&[Art]>, Option<bool>),
        wide: Option<f32>,
    ) -> (Option<CardEvent>, Response) {
        let card = PlaylistCard {
            playing,
            width: wide.unwrap_or(size::CARD),
            wide: wide.is_some(),
            fact: self.key.fact(playlist),
            locked: self.locked,
            art,
            ..PlaylistCard::of(playlist, self.today)
        };
        ui.key(&playlist.name, |ui| card.show(ui))
    }

    fn drop_on(&self, ui: &Ui<'_>, (playlist, area): (&Playlist, Rect)) -> Option<GridEvent> {
        let dropped = drop_target(ui, self.dragged, area, |dragged| dragged.to(playlist));
        dropped.then(|| GridEvent::Drop(playlist.name.clone()))
    }

    fn offer(&self, ui: &mut Ui<'_>) -> Option<DailyEvent> {
        let offer = self.offer.as_ref()?;
        let around = ui.column().w_fill().px(space::SMALL + size::RING).pb(space::SMALL);
        around.children(|ui| today_card(ui, offer, None, (&Art::None, None), false))
    }

    fn lines(&self, columns: usize) -> Vec<Line> {
        let mut lines = lines(self.daily.len(), self.has_today(), self.others.len(), columns);
        if self.offer.is_some() {
            // Below the title of the daily ones, which there may be none of.
            if self.daily.is_empty() {
                lines.insert(0, Line::Title(MADE));
                if !self.others.is_empty() {
                    lines.insert(1, Line::Title(YOURS));
                }
            }
            lines.insert(1, Line::Offer);
        }
        lines
    }

    fn at(&self, i: usize) -> &Playlist {
        self.daily.get(i).unwrap_or_else(|| &self.others[i - self.daily.len()])
    }

    fn has_today(&self) -> bool {
        self.daily.first().is_some_and(|playlist| playlist.is_of(self.today))
    }
}

/// The lines in view: `offer` draws what is said about today, and `card` one card, which may have the room of
/// two. Returns the list.
fn draw(
    ui: &mut Ui<'_>,
    lines: &[Line],
    columns: Columns,
    mut offer: impl FnMut(&mut Ui<'_>),
    mut card: impl FnMut(&mut Ui<'_>, usize, bool),
) -> Response {
    ui.stack().fill().children(|ui| {
        // Further left, so that the covers and not the cards or their focus rings are in line with what is above.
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

/// The lines for `daily` and `others` cards. The first card is `today`'s if it is one of the daily ones.
fn lines(daily: usize, today: bool, others: usize, columns: usize) -> Vec<Line> {
    let mut lines = Vec::new();
    let mut add = |title, from: usize, end: usize, today: bool| {
        if daily > 0 && from < end {
            lines.push(Line::Title(title));
        }
        let (mut from, mut wide) = (from, today && columns > 1);
        while from < end {
            let count = (columns - usize::from(wide)).min(end - from);
            lines.push(Line::Cards { from, count, wide });
            (from, wide) = (from + count, false);
        }
    };
    add(MADE, 0, daily, today);
    add(YOURS, daily, daily + others, false);
    lines
}

/// Where the arrow that was pressed on card `i` leads.
fn step(ui: &Ui<'_>, area: &Response, lines: &[Line], i: usize) -> Option<usize> {
    let keys = [Key::Left, Key::Right, Key::Up, Key::Down, Key::Home, Key::End];
    let key = keys.into_iter().find(|&key| ui.key_pressed_on(area, key))?;
    Some(target(lines, i, key))
}

fn target(lines: &[Line], i: usize, key: Key) -> usize {
    // First card, number of cards, and by how many columns the cards after the first are shifted.
    let rows: Vec<(usize, usize, usize)> = lines
        .iter()
        .filter_map(|line| match *line {
            Line::Cards { from, count, wide } => Some((from, count, usize::from(wide))),
            Line::Title(_) | Line::Offer => None,
        })
        .collect();
    let last = rows.last().map_or(0, |(from, count, _)| from + count - 1);
    let Some(row) = rows.iter().position(|(from, count, _)| (*from..from + count).contains(&i)) else {
        return i;
    };
    let (from, _, shift) = rows[row];
    let column = if i == from { 0 } else { i - from + shift };
    let other = match key {
        Key::Left => return i.saturating_sub(1),
        Key::Right => return (i + 1).min(last),
        Key::Home => return 0,
        Key::End => return last,
        Key::Up => row.checked_sub(1),
        _ => Some(row + 1),
    };
    let Some(&(from, count, shift)) = other.and_then(|row| rows.get(row)) else { return i };
    from + column.saturating_sub(shift).min(count - 1)
}

#[cfg(test)]
mod tests {
    use super::*;

    const fn cards(from: usize, count: usize, wide: bool) -> Line {
        Line::Cards { from, count, wide }
    }

    #[test]
    fn today_takes_the_room_of_two() {
        let made = Line::Title("Made for you");
        let yours = Line::Title("Your playlists");
        assert_eq!(
            lines(5, true, 5, 4),
            [made, cards(0, 3, true), cards(3, 2, false), yours, cards(5, 4, false), cards(9, 1, false)]
        );
        assert_eq!(lines(1, false, 0, 4), [made, cards(0, 1, false)], "today's is missing");
        assert_eq!(lines(0, false, 2, 4), [cards(0, 2, false)], "no titles without daily ones");
        assert_eq!(lines(2, true, 0, 1), [made, cards(0, 1, false), cards(1, 1, false)]);
        assert!(lines(0, false, 0, 4).is_empty());
    }

    #[test]
    fn arrows_go_to_what_is_beside_below_and_above() {
        // [0 0 1 2] [3 4] / [5 6 7 8] [9]
        let lines = lines(5, true, 5, 4);
        let go = |from, key| target(&lines, from, key);
        assert_eq!([go(0, Key::Right), go(0, Key::Left), go(9, Key::Right)], [1, 0, 9]);
        assert_eq!([go(1, Key::Down), go(0, Key::Down), go(4, Key::Up)], [4, 3, 0]);
        assert_eq!([go(3, Key::Down), go(8, Key::Down), go(9, Key::Down)], [5, 9, 9]);
        assert_eq!([go(8, Key::Up), go(0, Key::Up)], [4, 0]);
        assert_eq!([go(4, Key::Home), go(4, Key::End)], [0, 9]);
    }
}
