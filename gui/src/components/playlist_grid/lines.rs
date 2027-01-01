//! The lines of the cards, and the ways between them.

use cpui::{Key, Response, Ui};

pub const MADE: &str = "Made for you";
pub const YOURS: &str = "Your playlists";

/// One line of the list.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Line {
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

/// The lines for `daily` and `others` cards. The first card is `today`'s if it is one of the daily ones.
pub fn lines(daily: usize, today: bool, others: usize, columns: usize) -> Vec<Line> {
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
pub fn step(ui: &Ui<'_>, area: &Response, lines: &[Line], i: usize) -> Option<usize> {
    let keys = [Key::Left, Key::Right, Key::Up, Key::Down, Key::Home, Key::End];
    let key = keys.into_iter().find(|&key| ui.key_pressed_on(area, key))?;
    Some(target(lines, i, key))
}

/// The card to which `key` leads from card `i`. A row is its first card, the number of its cards, and by how many
/// columns the cards after the first are shifted.
fn target(lines: &[Line], i: usize, key: Key) -> usize {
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

    /// The cards are in the rows `[0 0 1 2] [3 4]` and `[5 6 7 8] [9]`.
    #[test]
    fn arrows_go_to_what_is_beside_below_and_above() {
        let lines = lines(5, true, 5, 4);
        let go = |from, key| target(&lines, from, key);
        assert_eq!([go(0, Key::Right), go(0, Key::Left), go(9, Key::Right)], [1, 0, 9]);
        assert_eq!([go(1, Key::Down), go(0, Key::Down), go(4, Key::Up)], [4, 3, 0]);
        assert_eq!([go(3, Key::Down), go(8, Key::Down), go(9, Key::Down)], [5, 9, 9]);
        assert_eq!([go(8, Key::Up), go(0, Key::Up)], [4, 0]);
        assert_eq!([go(4, Key::Home), go(4, Key::End)], [0, 9]);
    }
}
