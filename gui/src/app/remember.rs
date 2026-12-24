//! What the window keeps until the next start, and what happens to the music when it closes.

use cpui::Ui;

use super::Gui;
use crate::components::close_dialog::{CLOSE, close_dialog};
use crate::state::client::State;
use crate::state::model::Model;
use crate::state::playlists::rename;
use crate::state::window::WhenClosed;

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
        window.keep(ui);
    }

    /// Makes a window that was larger than this screen fit on it.
    ///
    /// On Wayland the screen is known only after the first frames.
    fn fit(&mut self, ui: &mut Ui<'_>) {
        if self.fits {
            return;
        }
        let Some(monitor) = ui.window_monitor() else { return };
        self.fits = true;
        let ((width, height), room) = (ui.window_size(), monitor.work_area);
        if !ui.window_maximized() && (width > room.w || height > room.h) {
            ui.set_window_size(width.min(room.w), height.min(room.h));
        }
    }

    /// The player that this window started, if it plays now. A preview is not music to keep.
    fn own_music(&self) -> Option<String> {
        let now = &self.player.now;
        let playing = now.player.as_ref().filter(|_| now.state == State::Playing && !now.preview);
        self.shared.owned_player().filter(|own| Some(own) == playing)
    }

    /// Whether the window closes at once. Else the next frame asks about the music.
    pub(super) fn may_close(&mut self) -> bool {
        match self.window.state.when_closed {
            None if self.own_music().is_some() => {
                self.closing = true;
                false
            }
            choice => {
                self.leave(choice.unwrap_or(WhenClosed::Stop));
                true
            }
        }
    }

    /// Asks about the music, and closes the window after the answer.
    pub(super) fn closing(&mut self, ui: &mut Ui<'_>) {
        if std::mem::take(&mut self.closing) && !ui.is_dialog_open(CLOSE) {
            self.always = false;
            ui.open_dialog(CLOSE);
        }
        if let Some(choice) = close_dialog(ui, &mut self.always) {
            if self.always {
                self.window.state.when_closed = Some(choice);
            }
            self.leave(choice);
            ui.close_window();
        }
    }

    /// The last thing before the window closes. What it still owns then ends with it; music that is
    /// paused does too, as nobody would find it again.
    ///
    /// The preview has ended, and what plays now may belong to somebody else.
    fn leave(&mut self, choice: WhenClosed) {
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
            self.discover.rename(&old, &new);
            self.services.rename(&old, &new);
            if let Some(draft) = &mut self.model.smart.draft {
                let rule = &mut draft.rule;
                rename(rule.in_playlist.iter_mut().chain(&mut rule.not_in_playlist), &old, &new);
            }
        }
    }
}
