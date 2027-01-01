//! What is selected in a list, whatever it is a list of.

use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::ops::Deref;

use super::library::{Playlist, Track};

/// Something that can be selected in a list.
pub trait Selectable {
    /// What it is known by when the list changes around it; `None` if it cannot be selected.
    fn key(&self) -> Option<&str>;
}

impl Selectable for Playlist {
    fn key(&self) -> Option<&str> {
        Some(&self.name)
    }
}

impl Selectable for Track {
    fn key(&self) -> Option<&str> {
        Some(&self.file)
    }
}

/// What already is a key, or something between them that has none.
impl Selectable for Option<&str> {
    fn key(&self) -> Option<&str> {
        *self
    }
}

impl<T: Selectable> Selectable for &T {
    fn key(&self) -> Option<&str> {
        (*self).key()
    }
}

/// Some entries of a list. The same thing may be there twice: the second one stays the second one.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Selected {
    /// By their rows: the keys, and which of its entries it is, from 1.
    entries: BTreeMap<usize, (String, usize)>,
}

impl Selected {
    /// Those in these `rows` of `items`.
    pub fn of(items: &[impl Selectable], rows: &BTreeSet<usize>) -> Selected {
        if rows.is_empty() {
            return Selected::default();
        }
        let chosen = counted(items).filter(|(row, ..)| rows.contains(row));
        Selected { entries: chosen.map(|(row, key, nth)| (row, (key.to_owned(), nth))).collect() }
    }

    pub fn len(&self) -> usize {
        self.entries.len()
    }

    /// Whether they were chosen in these `rows`.
    pub fn is_of(&self, rows: &BTreeSet<usize>) -> bool {
        self.entries.keys().eq(rows)
    }

    /// The rows in which they are in `items`.
    pub fn rows_in(&self, items: &[impl Selectable]) -> BTreeSet<usize> {
        if self.entries.is_empty() {
            return BTreeSet::new();
        }
        let entries: HashSet<_> = self.entries.values().map(|(key, nth)| (key.as_str(), *nth)).collect();
        let there = counted(items).filter(|&(_, key, nth)| entries.contains(&(key, nth)));
        there.map(|(row, ..)| row).collect()
    }

    /// Whether all of them are still in the same rows of `items`.
    fn is_in_place(&self, items: &[impl Selectable]) -> bool {
        let is_there = |(row, (key, _)): (&usize, &(String, usize))| {
            items.get(*row).and_then(Selectable::key) == Some(key.as_str())
        };
        self.entries.iter().all(is_there)
    }
}

/// The row and the key of each entry, and how often it was there until then.
fn counted(items: &[impl Selectable]) -> impl Iterator<Item = (usize, &str, usize)> {
    let mut seen = HashMap::new();
    items.iter().enumerate().filter_map(move |(row, item)| {
        let key = item.key()?;
        let nth = seen.entry(key).or_insert(0);
        *nth += 1;
        Some((row, key, *nth))
    })
}

/// The selected rows of a list, from 0, as a user changes them.
#[derive(Clone, Debug, Default)]
pub struct Selection {
    pub rows: BTreeSet<usize>,
    /// The row that the keyboard is on.
    pub cursor: Option<usize>,
    /// Whether rows were added one by one or in a range: then also one gets the bar for a selection.
    pub marking: bool,
    /// The other end of a range.
    anchor: Option<usize>,
    /// The keyboard was on one of them in the last frame; for lists where each has its own place for it.
    pub held: bool,
    /// What the rows and the cursor were on in the last frame.
    kept: (Selected, Selected),
}

impl Selection {
    /// Notes which `items` are selected. For every frame, after they were drawn.
    pub fn remember(&mut self, items: &[impl Selectable]) {
        let cursor = self.cursor.into_iter().collect();
        for (kept, rows) in [(&mut self.kept.0, &self.rows), (&mut self.kept.1, &cursor)] {
            if !(kept.is_of(rows) && kept.is_in_place(items)) {
                *kept = Selected::of(items, rows);
            }
        }
    }

    /// Stays on what it was on when that is in other rows of `items` now. For every frame, before they are drawn.
    /// Returns whether the keyboard has to follow it to another row.
    pub fn recall(&mut self, items: &[impl Selectable]) -> bool {
        let ((rows, cursor), before) = (&self.kept, self.cursor);
        if rows.is_of(&self.rows) && !(rows.is_in_place(items) && cursor.is_in_place(items)) {
            self.go_to_kept(items);
        }
        self.held && self.cursor != before
    }

    /// The same at once for a list that was `before` and is `after` now.
    pub fn follow(&mut self, before: &[impl Selectable], after: &[impl Selectable]) {
        self.remember(before);
        self.go_to_kept(after);
    }

    fn go_to_kept(&mut self, items: &[impl Selectable]) {
        self.rows = self.kept.0.rows_in(items);
        self.cursor = self.kept.1.rows_in(items).first().copied();
    }

    /// Selects this row too, or no longer.
    pub fn toggle(&mut self, row: usize) {
        if !self.rows.remove(&row) {
            self.rows.insert(row);
        }
        (self.cursor, self.anchor, self.marking) = (Some(row), Some(row), true);
    }

    /// A click on `row` or an arrow that leads to it, as the tables of CPUI take them: with Ctrl (`adds`) it is selected
    /// too, or no longer, and with Shift (`extends`) all from the last one on.
    pub fn click(&mut self, row: usize, adds: bool, extends: bool) {
        if extends {
            self.extend_to(row);
        } else if adds {
            self.toggle(row);
        } else {
            (self.rows, self.marking) = ([row].into(), false);
            (self.cursor, self.anchor) = (Some(row), Some(row));
        }
    }

    fn extend_to(&mut self, row: usize) {
        let from = *self.anchor.get_or_insert(self.cursor.unwrap_or(row));
        self.rows = (from.min(row)..=from.max(row)).collect();
        (self.cursor, self.marking) = (Some(row), true);
    }

    /// All that is selected goes from a list of `count` rows: the keyboard goes to the row after it, else to the one
    /// before, among those that `fit`.
    pub fn leave(&mut self, count: usize, fit: impl Fn(usize) -> bool) {
        let (Some(&first), Some(&last)) = (self.first(), self.last()) else { return };
        self.cursor = (last + 1..count).chain((0..first).rev()).find(|&row| fit(row));
        self.clear();
    }

    pub fn all(&mut self, items: &[impl Selectable]) {
        self.rows =
            items.iter().enumerate().filter(|(_, it)| it.key().is_some()).map(|(row, _)| row).collect();
        self.marking = true;
    }

    /// The keyboard stays where it is.
    pub fn clear(&mut self) {
        self.rows.clear();
        self.marking = false;
    }

    /// Whether what can be done with all of them is to be shown.
    pub fn has_bar(&self) -> bool {
        self.len() > 1 || (self.len() == 1 && self.marking)
    }
}

impl Deref for Selection {
    type Target = BTreeSet<usize>;

    fn deref(&self) -> &BTreeSet<usize> {
        &self.rows
    }
}

impl<const N: usize> From<[usize; N]> for Selection {
    fn from(rows: [usize; N]) -> Selection {
        rows.into_iter().collect()
    }
}

impl FromIterator<usize> for Selection {
    fn from_iter<I: IntoIterator<Item = usize>>(rows: I) -> Selection {
        Selection { rows: rows.into_iter().collect(), ..Selection::default() }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// "-" cannot be selected.
    struct Item(String);

    impl Selectable for Item {
        fn key(&self) -> Option<&str> {
            (self.0 != "-").then_some(&self.0)
        }
    }

    fn list(items: &str) -> Vec<Item> {
        items.chars().map(|c| Item(c.to_string())).collect()
    }

    /// The second "a" is selected, not the first.
    #[test]
    fn the_selection_follows_its_entries() {
        let follow = |before: &str, after: &str, rows: &[usize]| {
            let mut selection: Selection = rows.iter().copied().collect();
            selection.cursor = rows.last().copied();
            selection.remember(&list(before));
            selection.recall(&list(after));
            assert_eq!(selection.cursor, selection.last().copied());
            selection.rows
        };
        assert_eq!(follow("aba", "baac", &[2]), [2].into());
        assert_eq!(follow("abc", "xc", &[0, 2]), [1].into());
        assert_eq!(follow("abc", "abcd", &[0, 2]), [0, 2].into());
        assert_eq!(follow("abc", "ab", &[2]), [].into());
    }

    #[test]
    fn what_was_cleared_does_not_come_back() {
        let mut selection = Selection::from([1]);
        selection.remember(&list("abc"));
        selection.clear();
        selection.recall(&list("xabc"));
        assert!(selection.is_empty());
    }

    #[test]
    fn a_heading_is_never_selected() {
        let mut selection = Selection::default();
        selection.all(&list("-ab-c"));
        assert_eq!(selection.rows, [1, 2, 4].into());
        assert!(!Selected::of(&list("-a"), &[0, 1].into()).is_of(&[0, 1].into()));
    }

    #[test]
    fn clicks_and_arrows_select_as_in_a_table() {
        let mut selection = Selection::default();
        selection.click(2, false, false);
        selection.click(4, false, true);
        assert!(selection.iter().eq([&2, &3, &4]) && selection.has_bar());
        selection.click(1, false, true);
        assert!(selection.iter().eq([&1, &2]), "the range begins where it was");
        selection.click(7, true, false);
        assert!(selection.iter().eq([&1, &2, &7]));
        selection.click(5, false, false);
        assert!(selection.iter().eq([&5]) && !selection.has_bar());
    }

    #[test]
    fn the_keyboard_stays_beside_what_goes() {
        let leave = |rows: &[usize]| {
            let mut selection: Selection = rows.iter().copied().collect();
            selection.leave(5, |row| row != 3);
            assert!(selection.is_empty());
            selection.cursor
        };
        assert_eq!([leave(&[1, 2]), leave(&[2, 4]), leave(&[0, 4])], [Some(4), Some(1), None]);
    }

    #[test]
    fn one_has_a_bar_only_when_it_was_marked() {
        let mut selection = Selection::from([1]);
        assert!(!selection.has_bar());
        selection.toggle(2);
        selection.toggle(2);
        assert!(selection.has_bar() && selection.iter().eq([&1]));
        selection.clear();
        assert!(!selection.has_bar());
    }
}
