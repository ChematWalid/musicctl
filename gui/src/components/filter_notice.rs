//! Says that a filter hides songs, so that nobody takes them for lost.

use cpui::{IconName, Ui};

use crate::text::count_tracks;
use crate::theme::space;

pub enum FilterNotice {
    /// Show all songs again.
    Clear,
}

/// `shown` of `all` songs pass `filter`: a line above them, or in the place of the list if there are none.
pub fn filter_notice(ui: &mut Ui<'_>, shown: usize, all: usize, filter: &str) -> Option<FilterNotice> {
    let mut cleared = false;
    let mut clear = |ui: &mut Ui<'_>| {
        cleared = ui.button("Clear").outline().aria_label("Clear the filter").clicked();
    };
    if shown == 0 {
        let none = format!("None of the {} match {filter}", count_tracks(all));
        ui.empty(none).icon(IconName::Music).children(clear);
    } else {
        ui.row().w_fill().gap(space::MEDIUM).items_center().children(|ui| {
            let some = format!("Showing {shown} of {} · {filter}", count_tracks(all));
            ui.text(some).tabular_nums(true).truncate();
            clear(ui);
        });
    }
    cleared.then_some(FilterNotice::Clear)
}
