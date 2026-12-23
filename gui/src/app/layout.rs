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
use crate::components::shortcut_list::shortcut_list;
use crate::components::sidebar::SidebarForm;
use crate::nav::{Command, Page};
use crate::screens::all_playlists::{self, Around};
use crate::screens::discover::Found;
use crate::screens::home;
use crate::screens::playing::{Beside, Music};
use crate::screens::playlists::dialogs;
use crate::screens::settings;
use crate::screens::setup;
use crate::screens::tracks::Songs;
use crate::state::asked::SongAction;
use crate::state::browse::Browse;
use crate::state::covers::Art;
use crate::state::message::message;
use crate::state::model::Model;
use crate::state::questions::{PROMPT, QUESTION};
use crate::state::sidebar::SidebarState;
use crate::state::trail::Place;
use crate::theme::{Tint, size, space};

impl Gui {
    pub(super) fn layout(&mut self, ui: &mut Ui<'_>) {
        self.name_back();
        ui.column().fill().children(|ui| {
            ui.row().fill().children(|ui| {
                let width = ui.window_size().0 - self.sidebar(ui);
                // These have colours of their own up to their edges.
                let padding = if matches!(self.page, Page::Playing | Page::Year) { 0.0 } else { space::PAGE };
                ui.column().fill().p(padding).gap(space::MEDIUM).children(|ui| {
                    self.error(ui);
                    let tint = self.tint(ui);
                    self.content(ui, width, tint);
                    say_why_fixed(ui, &self.model.browse, &mut self.tracks.drag_refused);
                });
                self.follow_wish(ui);
                // While somebody searches, the song that is selected in the list is not seen.
                if self.page == Page::Tracks && !self.model.search.is_on(&self.model.browse) {
                    self.tracks.details_pane(ui, &mut self.model.shared, &self.model.browse);
                }
            });
            self.activity_strip(ui);
            self.player_bar(ui);
        });
        self.questions(ui);
        self.closing(ui);
        let Model { shared, forms, versions, .. } = &mut self.model;
        dialogs(ui, shared, forms, versions);
        shortcut_list(ui);
    }

    /// Tells the pages with links where Back leads to.
    fn name_back(&mut self) {
        let back = self.trail.last().map(Place::name);
        self.tracks.back.clone_from(&back);
        self.lists.back = back;
    }

    /// Leads to new music that somebody wants.
    fn follow_wish(&mut self, ui: &Ui<'_>) {
        if let Some(wish) = self.model.wish.take() {
            let Model { shared, suggestions, .. } = &mut self.model;
            self.discover.look_for(ui, shared, suggestions, wish);
            self.page = Page::Discover;
        }
    }

    /// The page, `width` wide with the details beside it.
    fn content(&mut self, ui: &mut Ui<'_>, width: f32, tint: Tint) {
        ui.key(self.model.page as u8, |ui| self.page(ui, width, tint));
    }

    fn page(&mut self, ui: &mut Ui<'_>, width: f32, tint: Tint) {
        let model = &mut self.model;
        let shared = &mut model.shared;
        match model.page {
            Page::Home => {
                let Model { home, suggestions, daily, player, setup, .. } = model;
                self.home.show(ui, shared, home::Around { home, suggestions, daily, player, setup, width });
            }
            Page::Tracks => {
                let Model { browse, search, player, .. } = model;
                self.tracks.show(ui, shared, &mut Songs { browse, search, player, width });
            }
            Page::Playlists => {
                let Model { overview, daily, smart, player, .. } = model;
                all_playlists::show(ui, shared, Around { overview, daily, smart, player, width });
            }
            Page::Artists => self.lists.artists(ui, shared, &mut model.collections),
            Page::Albums => self.lists.albums(ui, shared, &mut model.collections),
            Page::Playing => {
                let Model { player, queue, words, .. } = model;
                let music = Music { player, queue, words, keys: move_keys(ui), width };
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
            Page::Year => self.year_page.show(ui, shared, &mut model.year),
            Page::Upkeep => self.upkeep.show(ui, shared, &mut model.upkeep),
            Page::Settings | Page::Setup | Page::Activity => self.page_of_musicctl(ui),
        }
    }

    /// The pages that are about musicctl itself.
    fn page_of_musicctl(&mut self, ui: &mut Ui<'_>) {
        let model = &mut self.model;
        let shared = &mut model.shared;
        match model.page {
            Page::Settings => {
                let Model { window, settings, daily, counting, setup, .. } = model;
                self.settings.show(ui, shared, settings, settings::Around { window, daily, counting, setup });
            }
            Page::Setup => setup::show(ui, shared, &mut model.setup, &mut model.settings.accounts),
            Page::Activity => self.activity.show(ui, shared, &mut model.window.state.failures_seen),
            _ => {}
        }
    }

    /// Says that musicctl is not there, and why the last action failed: over the page where that was and only
    /// there.
    fn error(&mut self, ui: &mut Ui<'_>) {
        if let Some(why) = &self.shared.offline {
            offline(ui, why);
        }
        if let Some(error) = self.shared.error.take() {
            let key = self.error.next(ui, self.page);
            let toast =
                message(ui, "That did not work").danger().description(&error.text).key(key).persistent();
            if let Some((name, command)) = remedy(error.action) {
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
        let bar = PlayerBar {
            now,
            position,
            art: &art,
            from: from.as_ref(),
            playlists: shared.known_playlists(),
            liked: now.file.as_deref().is_some_and(|file| shared.likes.has(file)),
            lyrics: now.file.as_deref().is_some_and(|file| shared.lyrics.wanted(file)),
            dragged: shared.dragged.as_ref(),
        };
        if let Some(event) = bar.show(ui) {
            self.on_player(ui, event);
        }
    }

    pub(super) fn on_player(&mut self, ui: &mut Ui<'_>, event: PlayerEvent) {
        let Model { shared, player, suggestions, .. } = &mut self.model;
        match event {
            PlayerEvent::Add(target) => {
                let urls = player.now.url.iter().cloned().collect();
                suggestions.add_to(ui, shared, urls, target);
            }
            PlayerEvent::Like => self.like_playing(ui),
            PlayerEvent::Song(action) => self.on_playing(ui, action),
            PlayerEvent::Open(source) => self.open(ui, source),
            PlayerEvent::Drop => shared.drop_on(ui, SongAction::Queue),
            PlayerEvent::Previous => shared.control(ui, args!["previous"]),
            PlayerEvent::Toggle => player.toggle(ui, shared),
            PlayerEvent::Next => shared.control(ui, args!["next"]),
            PlayerEvent::Stop => shared.control(ui, args!["stop"]),
            PlayerEvent::Seek(seconds) => player.seek(ui, shared, seconds),
            PlayerEvent::Volume(volume) => player.set_volume(ui, shared, volume),
            PlayerEvent::Mute(muted) => player.mute(ui, shared, muted),
            PlayerEvent::Shuffle(mode) => player.set_shuffle(ui, shared, mode),
            PlayerEvent::Repeat(mode) => player.set_repeat(ui, shared, mode),
            PlayerEvent::Lyrics => self.show_playing(Beside::Lyrics),
            PlayerEvent::UpNext => self.show_playing(Beside::UpNext),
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

/// What a window `width` wide has room for, as far as the user wants it.
pub(super) fn sidebar_form(width: f32, wish: &SidebarState) -> SidebarForm {
    if wish.collapsed || width < size::SIDEBAR_FROM {
        SidebarForm::Rail
    } else {
        SidebarForm::Full(wish.width)
    }
}

/// The keys that move a song in a list.
fn move_keys(ui: &Ui<'_>) -> MoveKeys {
    let both = [(Command::MoveUp, Direction::Up), (Command::MoveDown, Direction::Down)];
    MoveKeys { pressed: both.into_iter().find_map(|(command, way)| ui.action(command).then_some(way)) }
}

/// Says it once after somebody tried to drag a song of a sorted playlist, which `refused` notes.
fn say_why_fixed(ui: &mut Ui<'_>, browse: &Browse, refused: &mut bool) {
    if std::mem::take(refused)
        && let Some(why) = browse.why_fixed()
    {
        message(ui, why).action("Own order", Command::OwnOrder).key("order");
    }
}
