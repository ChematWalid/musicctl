//! Where the events of Tarab go.

use cpui::Ui;

use super::activity::{Entry, RunState};
use super::client::{Event, Playback, State};
use super::library;
use super::model::Model;
use super::reading::Progress;
use crate::args;

impl Model {
    /// Something that Tarab reported.
    pub fn event(&mut self, ui: &mut Ui<'_>, event: Event) {
        match event {
            Event::Connected => self.connected(ui),
            Event::Lost(why) => {
                self.shared.offline = Some(why);
                self.lose_jobs(ui);
            }
            Event::Progress { job, done, total, message } => {
                self.shared.jobs.progress(&job, done, total, message);
            }
            Event::Log { job, level, message } => {
                let text = if level.is_empty() { message } else { format!("{level}: {message}") };
                self.shared.jobs.log(&job, text);
            }
            Event::Finished { job, envelope } => self.finish(ui, &job, Ok(envelope)),
            Event::Library => self.library_is_another(),
            Event::Reading { done, total } => {
                self.shared.reading.hear(ui.elapsed(), Progress { done, total });
            }
            Event::Missed => {
                self.library_is_another();
                self.catch_up(ui);
            }
            Event::Player(now) => self.hear(ui, now),
            Event::Activity { entry } => {
                if entry.state != RunState::Running {
                    self.outdated(&entry);
                }
                self.shared.record(entry);
            }
            Event::Unknown => {}
        }
    }

    /// Whatever happened while the server was away was not heard of.
    fn connected(&mut self, ui: &mut Ui<'_>) {
        if self.shared.offline.take().is_some() {
            self.library_is_another();
        }
        self.shared.covers.forget();
        self.shared.likes.reload();
        self.catch_up(ui);
        self.daily.reload();
        self.home.reload();
        self.shared.control(ui, args!["status"]);
    }

    /// Songs, tags or playlists are others: what shows them is read again.
    pub fn library_changed(&mut self) {
        self.search.reload();
        self.shared.stale = true;
        self.shared.preview.outdated();
        self.shared.covers.forget();
        self.shared.likes.reload();
        self.suggestions.reload();
        self.collections.reload();
        self.daily.days.reload();
        self.home.reload();
        self.setup.reload();
        self.smart.reload();
        self.stats.reload();
        self.sinks.reload();
        self.words.reload();
        self.themes.list.reload();
        self.upkeep.is_old = true;
    }

    /// Tarab tells by itself what plays. While a command is on its way, that may be how it was before.
    fn hear(&mut self, ui: &Ui<'_>, now: Playback) {
        self.shared.heard += 1;
        let same =
            now.player.is_some() && now.file == self.player.now.file && now.title == self.player.now.title;
        if !(same && self.shared.controls.is_waiting()) {
            self.playback(ui, now);
        }
    }

    /// The player says that `now` is true.
    ///
    /// Music that the last window left playing belongs to this one, and is noted for the next: this one may be
    /// ended at any time. The song before it may count as played now.
    pub fn playback(&mut self, ui: &Ui<'_>, now: Playback) {
        let left = self.left_playing.take();
        if left.is_some() && left == now.player {
            self.shared.own_player(left.as_deref());
        }
        let before = &self.player.now;
        if (&now.file, &now.title) != (&before.file, &before.title) {
            self.stats.reload();
            self.browse.plays.reload();
            self.overview.plays.reload();
        }
        if now.player.is_some() && !now.preview {
            self.home.played();
        }
        self.queue.follow(&now);
        self.player.update(ui, &self.shared, now);
        self.window.state.left_playing = self.own_music();
    }

    /// The player that this window started, if it plays now. A preview is not music to keep.
    pub fn own_music(&self) -> Option<String> {
        let now = &self.player.now;
        let playing = now.player.as_ref().filter(|_| now.state == State::Playing && !now.preview);
        self.shared.owned_player().filter(|own| Some(own) == playing)
    }

    /// `entry` ended, here or elsewhere: what it may have changed is read again when it is shown.
    ///
    /// Another song or state is a reason to look again which players are on. Another config may have another
    /// playlist of liked songs.
    fn outdated(&mut self, entry: &Entry) {
        self.smart.reload();
        self.settings.reload(entry);
        self.themes.outdated(entry);
        self.shared.options.reload();
        self.sinks.reload();
        self.stats.reload();
        self.shared.preview.outdated();
        self.daily.outdated(entry);
        self.counting.outdated(entry);
        self.phone.outdated(entry);
        self.home.outdated(entry);
        self.upkeep.outdated(entry);
        self.shared.likes.reload();
    }

    /// Reads playlists and tracks again after a change, one read at a time however many changes come.
    pub fn refresh(&mut self, ui: &mut Ui<'_>) {
        if self.shared.activity.is_new() && !self.shared.activity.loading {
            self.shared.read_activity(ui);
        }
        self.look_for_disk(ui);
        self.shared.read_likes(ui);
        self.shared.read_options(ui);
        if self.shared.stale && !self.shared.playlists.loading && !self.browse.tracks.loading {
            self.shared.stale = false;
            let mut slot = std::mem::take(&mut self.shared.playlists);
            self.shared.load(ui, &mut slot, |model| &mut model.shared.playlists, library::playlists);
            self.shared.playlists = slot;
            self.browse.reload(ui, &self.shared);
            self.browse.plays.reload();
            self.overview.plays.reload();
        }
    }
}
