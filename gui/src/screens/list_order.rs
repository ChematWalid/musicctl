//! The controls that sort the list on the screen.

use cpui::Ui;

use crate::app::Command;
use crate::components::problem::problem;
use crate::components::sort_menu::{SortOption, sort_menu};
use crate::state::browse::Browse;
use crate::state::library::Source;
use crate::state::sorting::{Order, SortKey};

/// The menu with all orders.
pub fn order_menu(ui: &mut Ui<'_>, browse: &mut Browse) {
    let order = browse.order();
    let is_playlist = matches!(browse.source, Source::Playlist(_));
    let option = |key: SortKey| SortOption {
        key,
        name: key.name(&browse.source),
        about: (is_playlist && key == SortKey::Own).then_some("To move songs"),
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
        problem(ui, error);
    }
}

/// Says why the songs of a sorted playlist cannot be dragged.
pub fn explain_order(ui: &mut Ui<'_>, browse: &Browse) {
    let key = browse.order().key;
    let movable = matches!(browse.source, Source::Playlist(_)) && browse.applied_filter.is_empty();
    if key == SortKey::Own || !movable {
        return;
    }
    let by = key.name(&browse.source).to_lowercase();
    ui.toast(format_args!("Sorted by {by}. Switch to own order to move songs."))
        .action("Own order", Command::OwnOrder)
        .key("order");
}
