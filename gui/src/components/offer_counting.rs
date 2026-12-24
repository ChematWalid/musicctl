//! The offer to count what is played, or why there is none.

use cpui::Ui;

use super::remedy::remedies;
use crate::state::problem::Action;

/// A button that turns the counting on, where the system can do it.
pub fn offer_counting(ui: &mut Ui<'_>, without_timers: bool) {
    if without_timers {
        no_counting(ui);
    } else {
        remedies(ui, &[Action::CountPlays]);
    }
}

/// Says why nothing can be turned on here.
pub fn no_counting(ui: &mut Ui<'_>) {
    let why = "Counting plays in the background needs systemd, which does not run here.";
    ui.text(why).muted().text_sm().w_fill();
}
