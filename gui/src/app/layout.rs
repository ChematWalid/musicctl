//! What is where in the window, and what the pieces around the page do.

use cpui::{Edges, Ui};

use super::Gui;
use crate::args;
use crate::components::activity::{StripEvent, activity_strip};
use crate::components::dialogs::{confirm, prompt};
use crate::components::player_bar::{PlayerBar, PlayerEvent};
use crate::components::problem::offline;
use crate::components::queue_list::{Direction, MoveKeys};
use crate::components::remedy::remedy;
use crate::components::sidebar::{SidebarEvent, SidebarProps, sidebar};
use crate::nav::{Command, Page, keymap};
use crate::screens::all_playlists::{self, Around};
use crate::screens::discover::Found;
use crate::screens::playing::{Beside, Music};
use crate::state::browse::Browse;
use crate::state::client::State;
use crate::state::covers::Art;
use crate::state::library::{Playlist, Source};
use crate::state::model::Model;
use crate::state::questions::{PROMPT, QUESTION};
use crate::state::shared::Shared;
use crate::theme::{size, space};

impl Gui {
    pub(super) fn layout(&mut self, ui: &mut Ui<'_>) {
        ui.column().fill().children(|ui| {
            ui.row().fill().children(|ui| {
                self.sidebar(ui);
                // Now playing has colours of its own up to its edges.
                let padding = if self.page == Page::Playing { 0.0 } else { space::PAGE };
                ui.column().fill().p(padding).gap(space::MEDIUM).children(|ui| self.content(ui));
                if self.page == Page::Tracks {
                    self.tracks.details_pane(ui, &mut self.model.shared, &self.model.browse);
                }
            });
            self.activity_strip(ui);
            self.player_bar(ui);
        });
        self.questions(ui);
        self.closing(ui);
        self.playlists.dialogs(ui, &mut self.model.shared, &mut self.model.import);
    }

    fn sidebar(&mut self, ui: &mut Ui<'_>) {
        let Model { shared, browse, page, player, .. } = &mut self.model;
        let plays = player.source();
        let playing = match &plays {
            Some(Source::Playlist(name)) => Some((name.as_str(), player.now.state == State::Playing)),
            _ => None,
        };
        let running = shared.running();
        let Shared { playlists, covers, .. } = shared;
        let props = SidebarProps {
            page: *page,
            source: &browse.source,
            playlists: playlists.value.as_deref().unwrap_or_default(),
            playing,
            error: playlists.error.as_deref(),
            running,
        };
        let art =
            |ui: &Ui<'_>, playlist: &Playlist| covers.playlist(ui, &playlist.front, size::COVER_SIDEBAR);
        match sidebar(ui, &props, art) {
            Some(SidebarEvent::Page(page)) => self.page = page,
            Some(SidebarEvent::Open(source)) => self.open(ui, source),
            Some(SidebarEvent::Playlists(event)) => {
                self.playlists.on_library(ui, &mut self.model.shared, event)
            }
            None => {}
        }
    }

    fn content(&mut self, ui: &mut Ui<'_>) {
        if let Some(why) = &self.shared.offline {
            offline(ui, why);
        }
        self.error(ui);
        let tint = self.tint(ui);
        let model = &mut self.model;
        let shared = &mut model.shared;
        ui.key(model.page as u8, |ui| match model.page {
            Page::Tracks => {
                self.tracks.show(ui, shared, &mut model.browse, &mut self.playlists, &model.player);
                say_why_fixed(ui, &model.browse, &mut self.tracks.drag_refused);
            }
            Page::Playlists => {
                let Model { overview, daily, player, .. } = model;
                let around = Around { overview, daily, player, dialogs: &mut self.playlists };
                all_playlists::show(ui, shared, around);
            }
            Page::Playing => {
                let Model { player, queue, words, .. } = model;
                let music = Music { player, queue, words, keys: move_keys(ui) };
                self.playing.show(ui, shared, music, tint);
            }
            Page::Query => self.query.show(ui, shared, &mut model.query, &model.player),
            Page::Discover => {
                let Model { suggestions, daily, player, .. } = model;
                self.discover.show(ui, shared, Found { suggestions, daily, now: &player.now });
            }
            Page::Services => self.services.show(ui, shared, &mut model.difference, &mut model.sinks),
            Page::Smart => self.smart.show(ui, shared, &mut model.smart),
            Page::Stats => self.stats.show(ui, shared, &mut model.stats),
            Page::Upkeep => self.upkeep.show(ui, shared, &mut model.upkeep),
            Page::Settings => {
                let when_closed = &mut model.window.state.when_closed;
                self.settings.show(ui, shared, &mut model.settings, when_closed, &mut model.daily);
            }
            Page::Activity => self.activity.show(ui, shared),
        });
    }

    /// Says why the last action failed, over the page where that was and only there.
    fn error(&mut self, ui: &mut Ui<'_>) {
        if let Some(error) = self.shared.error.take() {
            let key = self.error.next(ui, self.page);
            let toast = ui.toast("That did not work").danger().description(&error).key(key).persistent();
            if let Some((name, command)) = remedy(&error) {
                toast.action(name, command);
            }
        }
        self.error.keep_to(ui, self.page);
        self.model.shared.problem.keep_to(ui, self.model.page);
    }

    fn activity_strip(&mut self, ui: &mut Ui<'_>) {
        // The one that started first.
        let job = self.shared.jobs.all().iter().rev().find(|job| job.result.is_none());
        // Messages stay clear of both bars.
        let bottom = size::PLAYER_BAR + if job.is_some() { size::ACTIVITY_STRIP } else { 0.0 };
        ui.set_toast_insets(Edges { bottom, ..Edges::default() });
        let Some(job) = job else { return };
        let number = job.number;
        match activity_strip(ui, job, self.shared.jobs.running() - 1) {
            Some(StripEvent::Show) => ui.trigger(Command::Activity),
            Some(StripEvent::Cancel) => self.shared.cancel(ui, number),
            None => {}
        }
    }

    fn player_bar(&mut self, ui: &mut Ui<'_>) {
        let Model { shared, player, suggestions, .. } = &mut self.model;
        let position = player.position(ui);
        let now = &player.now;
        let picture = now.url.as_ref().and_then(|url| suggestions.get(url)?.cover.as_deref());
        let art = match (&now.file, picture) {
            (Some(file), _) => shared.covers.track(ui, file, size::COVER_PLAYER),
            (None, Some(path)) => shared.covers.at(ui, path, size::COVER_PLAYER),
            (None, None) => Art::None,
        };
        // A deleted playlist goes on playing, but there is nothing to open.
        let from = player.source().filter(|source| shared.has(source));
        let bar =
            PlayerBar { now, position, art: &art, from: from.as_ref(), playlists: shared.known_playlists() };
        match bar.show(ui) {
            Some(PlayerEvent::Add(target)) => {
                let urls = now.url.iter().cloned().collect();
                suggestions.add_to(ui, shared, urls, target);
            }
            Some(PlayerEvent::Previous) => shared.control(ui, args!["previous"]),
            Some(PlayerEvent::Toggle) => player.toggle(ui, shared),
            Some(PlayerEvent::Next) => shared.control(ui, args!["next"]),
            Some(PlayerEvent::Stop) => shared.control(ui, args!["stop"]),
            Some(PlayerEvent::Seek(seconds)) => player.seek(ui, shared, seconds),
            Some(PlayerEvent::Volume(volume)) => player.set_volume(ui, shared, volume),
            Some(PlayerEvent::Mute(muted)) => player.mute(ui, shared, muted),
            Some(PlayerEvent::Shuffle(mode)) => player.set_shuffle(ui, shared, mode),
            Some(PlayerEvent::Repeat(mode)) => player.set_repeat(ui, shared, mode),
            Some(PlayerEvent::Lyrics) => self.show_playing(Beside::Lyrics),
            Some(PlayerEvent::Open(source)) => self.open(ui, source),
            Some(PlayerEvent::UpNext) => self.show_playing(Beside::UpNext),
            None => {}
        }
        if ui.action(Command::PlayPause) {
            self.model.player.toggle(ui, &mut self.model.shared);
        }
    }

    fn show_playing(&mut self, beside: Beside) {
        self.page = Page::Playing;
        self.playing.beside = beside;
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
            shared.later(ui, move |model, ui| (asked.run)(model, ui, value));
        }
    }
}

/// The keys that move a song in a list.
fn move_keys(ui: &Ui<'_>) -> MoveKeys {
    let keys = keymap();
    let shortcut = |command| keys.keys(command).next();
    let both = [(Command::MoveUp, Direction::Up), (Command::MoveDown, Direction::Down)];
    MoveKeys {
        up: shortcut(Command::MoveUp),
        down: shortcut(Command::MoveDown),
        pressed: both.into_iter().find_map(|(command, way)| ui.action(command).then_some(way)),
    }
}

/// Says it once after somebody tried to drag a song of a sorted playlist, which `refused` notes.
fn say_why_fixed(ui: &mut Ui<'_>, browse: &Browse, refused: &mut bool) {
    if std::mem::take(refused)
        && let Some(why) = browse.why_fixed()
    {
        ui.toast(why).action("Own order", Command::OwnOrder).key("order");
    }
}
