//! What is known while the rows of the queue are drawn.

use super::QueueEvent;

/// What drawing the rows needs to know, and what it finds out.
#[derive(Default)]
pub(super) struct Pass {
    /// Rows, of the frame before.
    pub(super) hovered: Option<usize>,
    pub(super) chosen: Option<usize>,
    /// Songs are dragged by a handle now.
    pub(super) dragging: bool,
    /// The row whose button is under the pointer.
    pub(super) on_button: Option<usize>,
    /// The id of the song that was dragged, and the place in the player's list that it was dropped before.
    pub(super) dropped: Option<(String, usize)>,
    pub(super) event: Option<QueueEvent>,
}

impl Pass {
    pub(super) fn is_shown(&self, at: usize) -> bool {
        self.hovered == Some(at) || self.chosen == Some(at)
    }
}

/// The id of the song that is dragged by its handle: its place changes while others change the queue.
pub(super) struct Carried(pub(super) String);
