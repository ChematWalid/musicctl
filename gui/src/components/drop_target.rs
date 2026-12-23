//! Where dragged songs can be let go.

use cpui::{Rect, Ui};

use crate::state::dragging::{Dragged, Says};

/// Whether `area` has what is `dragged` under the pointer now.
pub fn is_over(ui: &Ui<'_>, dragged: Option<&Dragged>, area: Rect) -> bool {
    dragged.is_some() && ui.input().pointer.is_some_and(|(x, y)| area.contains(x, y))
}

/// Lets songs be dropped on `area`; `says` what that does or why it cannot be, or `None` where nothing happens.
/// Returns whether they were dropped. The window shows what it says, and lights the area up.
pub fn drop_target(
    ui: &Ui<'_>,
    dragged: Option<&Dragged>,
    area: Rect,
    says: impl FnOnce(&Dragged) -> Option<Says>,
) -> bool {
    let Some(dragged) = dragged.filter(|_| is_over(ui, dragged, area)) else { return false };
    let Some(says) = says(dragged) else { return false };
    let dropped = says.is_ok() && ui.input().released;
    dragged.enter(area, says);
    dropped
}
