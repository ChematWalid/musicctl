//! Says that a filter hides songs, so that nobody takes them for lost.

use cpui::{IconName, Ui};

use super::notice_line::notice_line;
use crate::text::count_tracks;

pub enum FilterNotice {
    /// Show all songs again.
    Clear,
}

/// `shown` of `all` songs pass `filter`: a line above them, or in the place of the list if there are none.
pub fn filter_notice(ui: &mut Ui<'_>, shown: usize, all: usize, filter: &str) -> Option<FilterNotice> {
    let label = "Clear the filter";
    let cleared = if shown == 0 {
        let none = format!("None of the {} match {filter}", count_tracks(all));
        ui.empty(none)
            .icon(IconName::Music)
            .children(|ui| ui.button("Clear").outline().aria_label(label).clicked())
    } else {
        let some = format!("Showing {shown} of {} · {filter}", count_tracks(all));
        notice_line(ui, &some, "Clear", label)
    };
    cleared.then_some(FilterNotice::Clear)
}
