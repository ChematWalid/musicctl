//! What is where in the window, and what the pieces around the page do.

use cpui::Ui;

use super::Gui;
use crate::args;
use crate::components::dialogs::{confirm, prompt};
use crate::components::messages::messages;
use crate::components::player_bar::{PlayerBar, PlayerEvent};
use crate::components::program_dialog::{ProgramOffer, program_dialog};
use crate::components::queue_list::{Direction, MoveKeys};
use crate::components::secret_rows::secret_dialog;
use crate::components::shortcut_list::shortcut_list;
use crate::components::sidebar::SidebarForm;
use crate::nav::{Command, Page};
use crate::screens::all_playlists::{self, Around};
use crate::screens::discover::Found;
use crate::screens::home;
use crate::screens::playing::Music;
use crate::screens::playlists::dialogs;
use crate::screens::programs;
use crate::screens::refused::Listening;
use crate::screens::setup;
use crate::screens::tracks::Songs;
use crate::state::asked::SongAction;
use crate::state::browse::Browse;
use crate::state::covers::Art;
use crate::state::dismiss::{Dismissible, PlayingView};
use crate::state::message::{hide_toasts, message};
use crate::state::model::Model;
use crate::state::picked::copy;
use crate::state::questions::{PROMPT, QUESTION};
use crate::state::secrets::SECRET;
use crate::state::sidebar::SidebarState;
use crate::state::tabs::Beside;
use crate::state::waiting::{Came, PROGRAM};
use crate::theme::{self, Tint, size, space};

impl Gui {
    /// A page higher than its place is cut, so that the player bar stays whole.
    ///
    /// Pages with colours of their own have them up to their edges. While somebody searches, the song that is
    /// selected in the list is not seen.
    pub(super) fn layout(&mut self, ui: &mut Ui<'_>) {
        self.model.shared.here.back = self.model.back_name();
        self.model.shared.follow_dialog(ui);
        hide_toasts(ui);
        self.window_buttons(ui, false);
        ui.column().fill().children(|ui| {
            self.drag_area(ui);
            ui.row().fill().children(|ui| {
                let width = ui.window_size().0 - self.sidebar(ui);
                let padding = if matches!(self.page, Page::Playing | Page::Year) { 0.0 } else { space::PAGE };
                ui.column().fill().children(|ui| {
                    let page = ui.column().fill().overflow_hidden().p(padding);
                    let page = if padding > 0.0 { page.pt(padding + self.shared.top()) } else { page };
                    page.gap(space::MEDIUM).children(|ui| {
                        let tint = self.tint(ui);
                        self.content(ui, width, tint);
                    });
                    self.error(ui);
                    say_why_fixed(ui, &self.model.browse, &mut self.tracks.drag_refused);
                    messages(ui, self.shared.questions.in_front);
                });
                self.follow_wish(ui);
                if self.page == Page::Tracks && !self.model.search.is_on(&self.model.browse) {
                    self.tracks.details_pane(ui, &mut self.model.shared, &self.model.browse);
                }
            });
            self.look_notice(ui);
            self.player_bar(ui);
        });
        self.questions(ui);
        self.closing(ui);
        self.updates(ui);
        let Model { shared, smart, forms, versions, .. } = &mut self.model;
        dialogs(ui, shared, smart, forms, versions);
        self.lyrics_dialog(ui);
        shortcut_list(ui);
        self.window_buttons(ui, true);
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
                let Model { browse, search, player, daily, .. } = model;
                self.tracks.show(ui, shared, &mut Songs { browse, search, player, daily, width });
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
            Page::Upkeep => {
                let Model { suggestions, player, upkeep, .. } = model;
                self.upkeep.show(ui, shared, upkeep, &mut Listening { suggestions, now: &player.now });
            }
            Page::Settings | Page::Setup | Page::Programs | Page::Activity => self.page_of_tarab(ui, width),
        }
    }

    /// The pages that are about Tarab itself.
    fn page_of_tarab(&mut self, ui: &mut Ui<'_>, width: f32) {
        let model = &mut self.model;
        if model.page == Page::Settings {
            self.settings.show(ui, model, width);
            return;
        }
        let shared = &mut model.shared;
        match model.page {
            Page::Setup => setup::show(ui, shared, &mut model.setup, &mut model.settings.accounts),
            Page::Programs => programs::show(ui, shared, &mut model.setup),
            Page::Activity => {
                let Model { suggestions, player, window, .. } = model;
                let mut listening = Listening { suggestions, now: &player.now };
                self.activity.show(ui, shared, &mut listening, &mut window.state.failures_seen);
            }
            _ => {}
        }
    }

    /// A deleted playlist goes on playing, but there is nothing to open.
    fn player_bar(&mut self, ui: &mut Ui<'_>) {
        let Model { shared, player, suggestions, page, .. } = &mut self.model;
        let position = player.position(ui);
        let now = &player.now;
        let picture = now.url.as_ref().and_then(|url| suggestions.get(url)?.cover.as_deref());
        let art = match (&now.file, picture) {
            (Some(file), _) => shared.covers.track(ui, file, size::COVER_PLAYER),
            (None, Some(path)) => shared.covers.at(ui, path, size::COVER_PLAYER),
            (None, None) => Art::None,
        };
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
            shelf: theme::shelf(&shared.look, &ui.theme()),
            starting: shared.starting.is_some(),
            open: (*page == Page::Playing).then_some(shared.here.tabs.beside),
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
            PlayerEvent::Lyrics => self.show_playing(ui, Beside::Lyrics),
            PlayerEvent::UpNext => self.show_playing(ui, Beside::UpNext),
        }
    }

    /// Used again, it leads back to where it was opened.
    pub(super) fn show_playing(&mut self, ui: &mut Ui<'_>, beside: Beside) {
        PlayingView { model: &mut self.model, beside }.activate(ui);
    }

    /// The open dialog of [`Shared::ask`](crate::state::shared::Shared::ask) or
    /// [`Shared::prompt`](crate::state::shared::Shared::prompt).
    fn questions(&mut self, ui: &mut Ui<'_>) {
        let shared = &mut self.shared;
        shared.chosen(ui);
        shared.ask_next(ui);
        let questions = &mut shared.questions;
        if let Some(question) = &questions.question
            && confirm(ui, QUESTION, &question.title, &question.text, &question.confirm)
            && let Some(question) = questions.question.take()
        {
            shared.later(ui, question.run);
        }
        self.ask_for_secret(ui);
        self.offer_program(ui);
        let shared = &mut self.shared;
        let refused = shared.questions.refused(PROMPT).map(str::to_owned);
        if let Some(asked) = &mut shared.questions.prompt
            && prompt(ui, asked, (shared.editing, refused.as_deref()))
        {
            shared.answer_prompt(ui);
        }
    }

    fn offer_program(&mut self, ui: &mut Ui<'_>) {
        if !self.shared.waiting.asks() {
            return;
        }
        match program_dialog(ui, &self.shared.waiting) {
            Some(ProgramOffer::Install) => self.model.install_program(ui),
            Some(ProgramOffer::NotNow) => {
                ui.close_dialog(PROGRAM);
                self.model.program_came(ui, Came::NotNow);
            }
            Some(ProgramOffer::Copy(command)) => copy(ui, &command, "Copied the command"),
            None => {}
        }
    }

    /// The dialog for a key or password. What was typed goes with it when it closes.
    fn ask_for_secret(&mut self, ui: &mut Ui<'_>) {
        let shared = &mut self.shared;
        let Some(asked) = &mut shared.questions.secret else { return };
        let answered = secret_dialog(ui, asked);
        let open = ui.is_dialog_open(SECRET);
        let asked = shared.questions.secret.take_if(|_| answered || !open);
        if let Some(asked) = asked.filter(|_| answered) {
            shared.save_secret(ui, asked);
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
