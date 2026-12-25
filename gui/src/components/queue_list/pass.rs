//! What is known while the rows of the queue are drawn.

use cpui::Ui;

use super::QueueEvent;
use crate::components::drag_rows::drop_cell;

/// What drawing the rows needs to know, and what it finds out.
#[derive(Default)]
pub(super) struct Pass {
    /// Rows, of the frame before.
    pub(super) hovered: Option<usize>,
    pub(super) chosen: Option<usize>,
    /// Songs are dragged, or were until now.
    pub(super) dragging: bool,
    /// The row whose button is under the pointer.
    pub(super) on_button: Option<usize>,
    /// The id of the song that was dragged, and the gap it was dropped into.
    pub(super) dropped: Option<(String, usize)>,
    pub(super) event: Option<QueueEvent>,
}

impl Pass {
    pub(super) fn is_shown(&self, at: usize) -> bool {
        self.hovered == Some(at) || self.chosen == Some(at)
    }

    /// Draws `content`, on which songs can be dropped while some are dragged.
    /// Nothing goes before the song that plays.
    pub(super) fn droppable(
        &mut self,
        ui: &mut Ui<'_>,
        i: usize,
        plays: bool,
        content: impl FnOnce(&mut Ui<'_>, &mut Pass),
    ) {
        if !self.dragging {
            content(ui, self);
        } else if let Some((Carried(id), gap)) = drop_cell(ui, i, |ui| content(ui, self)) {
            self.dropped = Some((id, if plays { i + 1 } else { gap }));
        }
    }
}

/// The id of the song that is dragged by its handle: its place changes while others change the queue.
pub(super) struct Carried(pub(super) String);
