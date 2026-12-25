//! What the window keeps until the next start, and what happens to the music when it closes.

use cpui::{Rect, Ui};

use super::Gui;
use crate::components::close_dialog::{CLOSE, close_dialog};
use crate::components::restart_line::loses;
use crate::screens::setup::LAST;
use crate::state::model::Model;
use crate::state::playlists::rename;
use crate::state::questions::QUESTION;
use crate::state::window::WhenClosed;
use crate::theme::size;

const CLOSE_ANYWAY: &str = "Close anyway";
const WORKING: &str = "Close while musicctl is working?";

impl Gui {
    /// Notes how the window is now. For every frame.
    pub(super) fn remember(&mut self, ui: &mut Ui<'_>) {
        self.fit(ui);
        let Model { window, browse, overview, page, setup, .. } = &mut self.model;
        let state = &mut window.state;
        state.maximised = ui.window_maximized();
        if !state.maximised {
            state.size = ui.window_size();
        }
        if state.page != *page {
            state.page = *page;
            state.sidebar.reveal(*page);
        }
        state.source.clone_from(&browse.source);
        state.orders.clone_from(&browse.orders);
        state.playlists = overview.look;
        state.details = self.tracks.pane;
        state.without_guide = setup.without_guide;
        state.guide = if setup.step < LAST { setup.step } else { 0 };
        window.keep(ui);
        if let Some(problem) = self.model.window.take_problem() {
            self.model.shared.error = Some(problem.into());
        }
    }

    /// Puts a window that reached past the edges of this screen on it.
    ///
    /// On Wayland the screen is known only after the first frames, and a window has no position.
    fn fit(&mut self, ui: &mut Ui<'_>) {
        if self.fits || ui.window_maximized() {
            return;
        }
        let Some(monitor) = ui.window_monitor() else { return };
        self.fits = true;
        let (room, (w, h)) = (monitor.work_area, ui.window_size());
        let (x, y) = ui.window_position().unwrap_or((room.x, room.y));
        let window = Rect::new(x, y, w, h);
        let edges = if self.shared.opened.own_bar { size::WINDOW_BORDERS } else { size::WINDOW_FRAME };
        let on_screen = placed(window, room, edges);
        if (on_screen.w, on_screen.h) != (w, h) {
            ui.set_window_size(on_screen.w, on_screen.h);
        }
        if (on_screen.x, on_screen.y) != (x, y) {
            ui.set_window_position(on_screen.x, on_screen.y);
        }
    }

    /// What the user has not agreed to lose when the window closes, as the title and the text of a question.
    pub(super) fn loss(&self) -> Option<(&'static str, String)> {
        if self.agreed {
            return None;
        }
        let at_stake = self.shared.jobs.at_stake().filter(|_| self.shared.server_ends_too());
        let running = at_stake.map(|job| job.title.as_str()).collect::<Vec<_>>().join(", ");
        let unsaved = self.unsaved().join(", ");
        let ends = format!(
            "Still running: {running}. Closing the GUI ends it, and what is not done yet is left out."
        );
        let is_lost = loses(&unsaved);
        match (running.is_empty(), unsaved.is_empty()) {
            (true, true) => None,
            (true, false) => Some(("Close without saving?", is_lost)),
            (false, true) => Some((WORKING, ends)),
            (false, false) => Some((WORKING, format!("{ends}\n{is_lost}"))),
        }
    }

    /// Whether the window closes at once. Else the next frames ask about what is lost, or about the music.
    pub(super) fn may_close(&mut self) -> bool {
        if !self.model.save_numbers_now() {
            return false;
        }
        let choice = self.window.state.when_closed;
        self.closing = self.loss().is_some() || (choice.is_none() && self.own_music().is_some());
        if !self.closing {
            self.leave(choice.unwrap_or(WhenClosed::Stop));
            self.update_at_the_end();
        }
        !self.closing
    }

    /// Asks about what is lost and about the music, and closes the window after the answers.
    ///
    /// Another question is answered first. The consent holds until the window closes or somebody cancels that.
    pub(super) fn closing(&mut self, ui: &mut Ui<'_>) {
        if std::mem::take(&mut self.window.closes) {
            (self.agreed, self.closing) = (true, true);
        }
        let waits = self.closing && ui.is_dialog_open(QUESTION) && self.loss().is_some();
        if waits {
            let asked = self.shared.questions.question.as_ref();
            self.closing = asked.is_none_or(|question| question.confirm != CLOSE_ANYWAY);
        } else if self.closing {
            self.close(ui);
        }
        if let Some(choice) = close_dialog(ui, &mut self.always) {
            if self.always {
                self.window.state.when_closed = Some(choice);
            }
            self.leave(choice);
            self.update_at_the_end();
            ui.close_window();
        }
        self.agreed &= self.closing || ui.is_dialog_open(CLOSE);
    }

    /// Closes the window, or asks what has to be asked first.
    fn close(&mut self, ui: &mut Ui<'_>) {
        self.closing = false;
        if self.may_close() {
            ui.close_window();
            return;
        }
        let is_refused = !std::mem::take(&mut self.closing);
        if is_refused {
            return;
        }
        if let Some((title, text)) = self.loss() {
            self.shared.ask(ui, title, text, CLOSE_ANYWAY, |model, _| model.window.closes = true);
        } else if !ui.is_dialog_open(CLOSE) {
            self.always = false;
            ui.open_dialog(CLOSE);
        }
    }

    /// The last thing before the window closes. What it still owns then ends with it; music that is
    /// paused does too, as nobody would find it again.
    ///
    /// The preview has ended, and what plays now may belong to somebody else.
    pub(super) fn leave(&mut self, choice: WhenClosed) {
        if !self.player.now.preview {
            self.shared.own_preview(None);
        }
        let left = self.own_music().filter(|_| choice == WhenClosed::Keep);
        if left.is_some() {
            self.shared.own_player(None);
        }
        self.window.state.left_playing = left;
        self.window.save();
    }
}

impl Gui {
    /// Gives each playlist that is chosen somewhere the name that it has now.
    pub(super) fn follow_names(&mut self) {
        for (old, new) in std::mem::take(&mut self.model.shared.renamed) {
            self.model.shared.refusals.rename(&old, &new);
            self.model.browse.rename(&old, &new);
            self.discover.rename(&old, &new);
            self.services.rename(&old, &new);
            if let Some(draft) = &mut self.model.smart.draft {
                let rule = &mut draft.rule;
                rename(rule.in_playlist.iter_mut().chain(&mut rule.not_in_playlist), &old, &new);
            }
        }
    }
}

/// Where a `window` is with all of its edges in `room`. Its size is that of the content, without the `edges` around it.
fn placed(window: Rect, room: Rect, edges: (f32, f32)) -> Rect {
    let along = |at: f32, long: f32, from: f32, all: f32, frame: f32, least: f32| {
        let long = long.min(all - frame).max(least);
        (at.min(from + all - frame - long).max(from), long)
    };
    let least = size::WINDOW_MIN;
    let (x, w) = along(window.x, window.w, room.x, room.w, edges.0, least.0);
    let (y, h) = along(window.y, window.h, room.y, room.h, edges.1, least.1);
    Rect::new(x, y, w, h)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_window_has_all_of_its_edges_on_the_screen() {
        let small = Rect::new(0.0, 0.0, 1024.0, 728.0);
        let large = Rect::new(0.0, 0.0, 1920.0, 1040.0);
        let left = Rect::new(-1920.0, -200.0, 1920.0, 1040.0);
        for (what, room, (x, y, w, h), expected) in [
            ("larger", small, (138.0, 130.0, 1200.0, 760.0), (0.0, 0.0, 1008.0, 688.0)),
            ("too wide", small, (30.0, 20.0, 1200.0, 500.0), (0.0, 20.0, 1008.0, 500.0)),
            ("partly outside", large, (1500.0, 900.0, 1000.0, 600.0), (904.0, 400.0, 1000.0, 600.0)),
            ("above the screen", large, (100.0, -50.0, 1000.0, 600.0), (100.0, 0.0, 1000.0, 600.0)),
            ("it fits", large, (300.0, 200.0, 1200.0, 760.0), (300.0, 200.0, 1200.0, 760.0)),
            ("on the left screen", left, (-1800.0, -100.0, 1200.0, 760.0), (-1800.0, -100.0, 1200.0, 760.0)),
            ("past its edge", left, (-900.0, 500.0, 1200.0, 760.0), (-1216.0, 40.0, 1200.0, 760.0)),
            (
                "no room",
                Rect::new(0.0, 0.0, 800.0, 440.0),
                (50.0, 50.0, 1200.0, 760.0),
                (0.0, 0.0, 900.0, 480.0),
            ),
        ] {
            let on_screen = placed(Rect::new(x, y, w, h), room, size::WINDOW_FRAME);
            assert_eq!((on_screen.x, on_screen.y, on_screen.w, on_screen.h), expected, "{what}");
        }
        let without_bar = placed(Rect::new(0.0, 0.0, 1200.0, 760.0), small, size::WINDOW_BORDERS);
        assert_eq!((without_bar.w, without_bar.h), (1008.0, 720.0));
    }
}
