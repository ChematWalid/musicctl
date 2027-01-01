//! What is known while the rows of the queue are drawn.

use super::QueueEvent;
use crate::state::dragging::Deed;

/// What drawing the rows needs to know, and what it finds out.
#[derive(Default)]
pub(super) struct Pass {
    /// Rows, of the frame before.
    pub(super) hovered: Option<usize>,
    pub(super) chosen: Option<usize>,
    /// Something is dragged now.
    pub(super) dragging: bool,
    /// The row whose button is under the pointer.
    pub(super) on_button: Option<usize>,
    /// The row whose handle a finger rests on.
    pub(super) held: Option<usize>,
    /// What to do with the songs that were dropped between the rows.
    pub(super) dropped: Option<Deed>,
    pub(super) event: Option<QueueEvent>,
}

impl Pass {
    pub(super) fn is_shown(&self, at: usize) -> bool {
        self.hovered == Some(at) || self.chosen == Some(at)
    }
}
