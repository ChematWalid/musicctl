//! When something takes so long that it has to be said.

use std::time::Duration;

use cpui::Ui;

/// What ends before this needs no sign: it would only flicker.
pub const PATIENCE: Duration = Duration::from_secs(1);

#[derive(Default)]
pub struct Patience {
    since: Option<Duration>,
}

impl Patience {
    /// Whether it has been `busy` for longer than that. For every frame.
    pub fn is_over(&mut self, ui: &mut Ui<'_>, busy: bool) -> bool {
        if !busy {
            self.since = None;
            return false;
        }
        let now = ui.elapsed();
        let left = PATIENCE.saturating_sub(now.saturating_sub(*self.since.get_or_insert(now)));
        if !left.is_zero() {
            ui.request_repaint_after(left);
        }
        left.is_zero()
    }
}
