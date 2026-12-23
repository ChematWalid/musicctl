//! The controls that sort the list on the screen.

use cpui::Ui;

use crate::components::notice_line::notice_line;
use crate::components::problem::problem;
use crate::components::sort_menu::{SortOption, sort_menu};
use crate::state::browse::Browse;
use crate::state::library::Source;
use crate::state::sorting::{Order, SortKey};

/// The menu with all orders.
pub fn order_menu(ui: &mut Ui<'_>, browse: &mut Browse) {
    let order = browse.order();
    let option =
        |key: SortKey| SortOption { key, name: key.name(&browse.source), directions: key.directions() };
    let options: Vec<_> = SortKey::all().map(option).collect();
    if let Some((key, reversed)) = sort_menu(ui, &options, (order.key, order.reversed), order.is_descending())
    {
        browse.set_order(Order { key, reversed });
    }
}

/// Why the songs of a sorted playlist cannot be moved, and why they may not be sorted.
pub fn order_notice(ui: &mut Ui<'_>, browse: &mut Browse) {
    let key = browse.order().key;
    if let Some(error) = browse.plays.error.as_ref().filter(|_| key.needs_plays()) {
        problem(ui, error);
    }
    if key == SortKey::Own || !matches!(browse.source, Source::Playlist(_)) {
        return;
    }
    let by = key.name(&browse.source).to_lowercase();
    let text = format!("Sorted by {by}. Switch to own order to move songs.");
    if notice_line(ui, &text, "Own order", "Switch to own order") {
        browse.set_order(Order::default());
    }
}
