//! What is where in the window, and what the pieces around the page do.

use cpui::Ui;

use super::{Command, Gui, Page};
use crate::args;
use crate::components::activity::{StripEvent, activity_strip};
use crate::components::dialogs::{confirm, prompt};
use crate::components::player_bar::{PlayerEvent, player_bar};
use crate::components::problem::{dismissible, offline};
use crate::components::sidebar::{SidebarEvent, SidebarProps, sidebar};
use crate::screens::activity;
use crate::state::questions::{PROMPT, QUESTION};
use crate::theme::space;

impl Gui {
    pub(super) fn layout(&mut self, ui: &mut Ui<'_>) {
        ui.column().fill().children(|ui| {
            ui.row().fill().children(|ui| {
                self.sidebar(ui);
                ui.vertical_separator();
                ui.column().fill().p(space::LARGE).gap(space::MEDIUM).children(|ui| self.content(ui));
                if self.page == Page::Tracks {
                    self.tracks.details_pane(ui, &self.browse);
                }
            });
            ui.separator();
            self.activity_strip(ui);
            self.player_bar(ui);
        });
        self.questions(ui);
        self.playlists.dialogs(ui, &mut self.shared);
    }

    fn sidebar(&mut self, ui: &mut Ui<'_>) {
        let props = SidebarProps {
            page: self.page,
            source: &self.browse.source,
            playlists: self.shared.known_playlists(),
            error: self.shared.playlists.error.as_deref(),
            running: self.shared.jobs.running(),
        };
        match sidebar(ui, &props) {
            Some(SidebarEvent::Page(page)) => self.page = page,
            Some(SidebarEvent::Open(source)) => self.open(ui, source),
            Some(SidebarEvent::Playlists(event)) => self.playlists.on_library(ui, &mut self.shared, event),
            None => {}
        }
    }

    fn content(&mut self, ui: &mut Ui<'_>) {
        if let Some(why) = &self.shared.offline {
            offline(ui, why);
        }
        if let Some(error) = &self.shared.error
            && dismissible(ui, error)
        {
            self.shared.error = None;
        }
        let shared = &mut self.shared;
        ui.key(self.page as u8, |ui| match self.page {
            Page::Tracks => self.tracks.show(ui, shared, &mut self.browse, &mut self.playlists),
            Page::Playing => self.playing.show(ui, shared, &self.player),
            Page::Query => self.query.show(ui, shared),
            Page::Discover => self.discover.show(ui, shared),
            Page::Services => self.services.show(ui, shared),
            Page::Smart => self.smart.show(ui, shared),
            Page::Stats => self.stats.show(ui, shared),
            Page::Upkeep => self.upkeep.show(ui, shared),
            Page::Settings => self.settings.show(ui, shared),
            Page::Activity => activity::show(ui, shared),
        });
    }

    fn activity_strip(&mut self, ui: &mut Ui<'_>) {
        // The one that started first.
        let Some(job) = self.shared.jobs.all().iter().rev().find(|job| job.result.is_none()) else { return };
        let number = job.number;
        match activity_strip(ui, job, self.shared.jobs.running() - 1) {
            Some(StripEvent::Show) => ui.trigger(Command::Activity),
            Some(StripEvent::Cancel) => self.shared.cancel(ui, number),
            None => {}
        }
    }

    fn player_bar(&mut self, ui: &mut Ui<'_>) {
        let position = self.player.position(ui);
        let shared = &mut self.shared;
        match player_bar(ui, &self.player.now, position) {
            Some(PlayerEvent::Previous) => shared.control(ui, args!["previous"]),
            Some(PlayerEvent::Toggle) => self.player.toggle(ui, shared),
            Some(PlayerEvent::Next) => shared.control(ui, args!["next"]),
            Some(PlayerEvent::Stop) => shared.control(ui, args!["stop"]),
            Some(PlayerEvent::Seek(seconds)) => self.player.seek(ui, shared, seconds),
            Some(PlayerEvent::Volume(volume)) => self.player.set_volume(ui, shared, volume),
            Some(PlayerEvent::Lyrics) => self.page = Page::Playing,
            None => {}
        }
        if ui.action(Command::PlayPause) {
            self.player.toggle(ui, &mut self.shared);
        }
    }

    /// The open dialog of [`Shared::ask`](crate::state::shared::Shared::ask) or
    /// [`Shared::prompt`](crate::state::shared::Shared::prompt).
    fn questions(&mut self, ui: &mut Ui<'_>) {
        let shared = &mut self.shared;
        shared.chosen(ui);
        let questions = &mut shared.questions;
        if let Some(question) = &questions.question
            && confirm(ui, QUESTION, &question.title, &question.text, &question.confirm)
            && let Some(question) = questions.question.take()
        {
            shared.later(ui, question.run);
        }
        let questions = &mut shared.questions;
        if let Some(asked) = &mut questions.prompt
            && prompt(ui, PROMPT, &asked.title, &asked.label, &mut asked.value, &asked.confirm)
            && let Some(asked) = questions.prompt.take()
        {
            let value = asked.value.trim().to_owned();
            shared.later(ui, move |gui, ui| (asked.run)(gui, ui, value));
        }
    }
}
