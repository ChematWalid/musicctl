//! The songs of a list on the pointer, and back into its order.

use std::collections::BTreeSet;

use cpui::Ui;

use super::Browse;
use crate::state::dragging::{Deed, Draggable, Dragged, DropTarget, Home, Offer, Says};
use crate::state::library::Source;
use crate::state::selection::Selected;
use crate::state::shared::Shared;
use crate::state::sorting::SortKey;

/// A list, and what is known of its playlist.
pub struct Listed<'a> {
    pub browse: &'a Browse,
    pub shared: &'a Shared,
}

impl Draggable for Listed<'_> {
    fn carries(&self, rows: &BTreeSet<usize>) -> Option<Dragged> {
        let dragged = Dragged::new(self.browse.pick(rows)?);
        Some(match &self.browse.source {
            Source::Playlist(name) if self.browse.is_by_hand(self.shared) => {
                let entries = Selected::of(self.browse.shown(), rows);
                dragged.from(Home::Playlist(name.clone(), entries))
            }
            _ => dragged,
        })
    }
}

/// The order of a playlist, between whose songs others of it can be dropped.
pub struct SongOrder {
    playlist: String,
    /// Why not now.
    fixed: Option<&'static str>,
}

impl SongOrder {
    /// That of the list that is shown, if the user gives it its order.
    pub fn of(browse: &Browse, shared: &Shared) -> Option<SongOrder> {
        let playlist = browse.source.playlist().filter(|_| browse.is_by_hand(shared))?;
        let fixed = if !browse.applied_filter.is_empty() {
            Some("Clear the filter to move songs")
        } else if browse.order().key != SortKey::Own {
            Some("Switch to own order to move songs")
        } else {
            None
        };
        Some(SongOrder { playlist: playlist.to_owned(), fixed })
    }

    pub fn can_change(&self) -> bool {
        self.fixed.is_none()
    }
}

impl DropTarget for SongOrder {
    fn takes(&self, dragged: &Dragged, gap: Option<usize>) -> Option<Says> {
        let is_from_here = matches!(&dragged.home, Some(Home::Playlist(name, _)) if *name == self.playlist);
        let gap = gap.filter(|_| is_from_here)?;
        let offer = Offer { says: "Move here".into(), deed: Deed::Reorder(gap) };
        Some(self.fixed.map_or(Ok(offer), |why| Err(why.into())))
    }
}

impl Browse {
    /// Moves these `entries` of the playlist `name` before the row `gap`, if it is still the one that is shown.
    pub fn reorder(
        &mut self,
        ui: &Ui<'_>,
        shared: &mut Shared,
        (name, entries): (&str, &Selected),
        gap: usize,
    ) {
        if matches!(&self.source, Source::Playlist(shown) if shown == name) {
            let rows = entries.rows_in(self.shown());
            let positions: Vec<_> = rows.iter().map(|&row| self.shown()[row].index).collect();
            self.move_to_gap(ui, shared, &positions, gap);
        }
    }
}
