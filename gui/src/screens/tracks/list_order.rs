//! The controls that sort the list on the screen.

use cpui::Ui;

use crate::components::problem::problem_with_help;
use crate::components::sort_menu::{SortOption, sort_menu};
use crate::state::browse::Browse;
use crate::state::shared::Shared;
use crate::state::sorting::{Key, Order, SortKey};

pub fn order_menu(ui: &mut Ui<'_>, shared: &Shared, browse: &mut Browse) {
    let order = browse.order();
    let movable = browse.is_by_hand(shared);
    let option = |key: SortKey| SortOption {
        key,
        name: key.name(&browse.source),
        about: (movable && key == SortKey::Own).then_some("To move songs"),
        directions: key.directions(),
    };
    let options: Vec<_> = SortKey::all().map(option).collect();
    if let Some((key, reversed)) = sort_menu(ui, &options, (order.key, order.reversed), order.is_descending())
    {
        browse.set_order(Order { key, reversed });
    }
}

/// Why the songs may not be sorted by plays. For below the list: what is above it must not move while
/// the names of its columns are clicked.
pub fn order_problem(ui: &mut Ui<'_>, browse: &Browse) {
    if let Some(error) = browse.plays.error.as_ref().filter(|_| browse.order().key.needs_plays()) {
        problem_with_help(ui, error);
    }
}
