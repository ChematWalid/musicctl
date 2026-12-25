//! The track that plays: its cover, what comes next, and its lyrics in time with it.

mod measures;
mod up_next;
mod wordless;

use std::time::Duration;

use cpui::{Gradient, IconName, Response, Sizing, Ui};

use self::measures::Measures;
use self::up_next::{on_next, up_next};
use self::wordless::{Used, is_wordless, untimed, without_words};
use crate::args;
use crate::components::empty::empty_with;
use crate::components::fade_edge::{Edge, fade_edge};
use crate::components::like_button::SongEvent;
use crate::components::loaded::loaded;
use crate::components::lyrics::Lyrics;
use crate::components::menus::player::PlayingMenu;
use crate::components::menus::thing::LineAction;
use crate::components::menus::{Spot, menu_on};
use crate::components::player_bar::PlayerEvent;
use crate::components::queue_list::MoveKeys;
use crate::components::track_stage::TrackStage;
use crate::screens::tracks::on_lyrics;
use crate::state::client::{Client, State};
use crate::state::covers::Art;
use crate::state::library::{self, Details, Source};
use crate::state::loaded::Loaded;
use crate::state::model::Model;
use crate::state::picked::{Named, copy};
use crate::state::player::Player;
use crate::state::queue::{Queue, QueueTrack};
use crate::state::shared::Shared;
use crate::theme::{self, Stage, Tint, growth, size, space};

/// What is beside the cover.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Beside {
    #[default]
    Lyrics,
    UpNext,
}

/// What plays, and what comes.
pub struct Music<'a> {
    pub player: &'a Player,
    pub queue: &'a mut Queue,
    pub words: &'a mut Loaded<Details>,
    pub keys: MoveKeys,
    /// Width of the page.
    pub width: f32,
}

#[derive(Default)]
pub struct Playing {
    pub beside: Beside,
    /// File whose lyrics are loaded.
    file: Option<String>,
    lyrics: Lyrics,
}

impl Playing {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, music: Music<'_>, tint: Tint) {
        music.queue.read(ui, shared);
        let now = &music.player.now;
        let another = self.file != now.file;
        if another {
            self.file.clone_from(&now.file);
            self.lyrics = Lyrics::default();
            music.words.clear();
        }
        if let Some(file) = now.file.clone().filter(|_| another || music.words.is_new()) {
            let show = move |client: &dyn Client| library::show(client, &file);
            shared.load(ui, music.words, |model| &mut model.words, show);
        }
        if !now.has_song() {
            let hint = "Play something from the library. Its cover and lyrics appear here.";
            let mut open = false;
            ui.column().fill().justify_center().children(|ui| {
                empty_with(ui, IconName::Music, "Nothing is playing", hint, |ui| {
                    ui.row().w_fill().justify_center().children(|ui| {
                        open = ui.button("Open the library").icon(IconName::Music).primary().clicked();
                    });
                });
            });
            if open {
                shared.later(ui, |model, ui| model.open(ui, Source::Library));
            }
            return;
        }
        let colours = theme::stage(&shared.look, ui.theme(), tint);
        ui.with_theme(colours.theme, |ui| {
            let ink = ui.theme().foreground;
            let [top, bottom] = colours.colours;
            let stage = ui.column().fill().bg_gradient(Gradient::linear(180.0, top, bottom)).text_color(ink);
            stage.children(|ui| self.stage(ui, shared, music, &colours));
        });
    }

    /// What is beside the cover is chosen at the same place in both forms, so that the keyboard stays on it.
    fn stage(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, mut music: Music<'_>, colours: &Stage) {
        let now = &music.player.now;
        let next = music.queue.next(now.repeat).cloned();
        let wordless = self.beside == Beside::Lyrics && is_wordless(music.words, now);
        let measures =
            Measures::of((music.width, ui.window_size().1), growth(&ui.theme()), wordless, next.is_some());
        let art = art_of(ui, shared, now.file.as_deref(), measures.side);
        let next_art = next.as_ref().map(|next| art_of(ui, shared, next.file.as_deref(), size::COVER_ROW));
        let after = next.as_ref().zip(next_art.as_ref());
        let liked = now.file.as_deref().is_some_and(|file| shared.likes.has(file));
        let from = music.player.source().filter(|source| shared.has(source));
        let (side, width) = (measures.side, measures.names);
        let stage = TrackStage { now, art: &art, side, width, liked, from: from.as_ref(), after };
        if wordless {
            let step = now.file.as_deref().and_then(|file| shared.lyrics.step(file));
            let (used, song) = without_words(ui, &stage, &measures, step);
            self.on_stage(ui, shared, &mut music, next.as_ref(), (used, &song));
            self.choice(ui, shared.top());
            return;
        }
        ui.row().fill().px(space::WIDE).gap(space::WIDE).children(|ui| {
            let song = ui.column().h_fill().py(space::WIDE).justify_center().gap(space::LARGE);
            let (used, song) = song.children_with_response(|ui| Used {
                cover: stage.cover(ui),
                named: stage.names(ui, measures.lines),
                next: stage.next(ui),
                lyrics: None,
            });
            self.on_stage(ui, shared, &mut music, next.as_ref(), (used, &song));
            self.beside(ui, shared, music, (measures.lyric, colours));
        });
        self.choice(ui, shared.top());
    }

    /// The lyrics, or what plays next. A word that is longer than the page is wide breaks, and pushes nothing
    /// out of the window.
    fn beside(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, music: Music<'_>, look: (f32, &Stage)) {
        ui.row().fill().overflow_hidden().children(|ui| {
            ui.column().w(Sizing::Percent(1.0)).h_fill().children(|ui| {
                let height = choice_height(ui, shared.top());
                ui.row().w_fill().h(height).children(|_| {});
                match self.beside {
                    Beside::Lyrics => self.words(ui, shared, &music, look),
                    Beside::UpNext => up_next(ui, shared, music),
                }
            });
        });
    }

    /// Does what was asked of the `song` on the stage, and of the one after it.
    fn on_stage(
        &mut self,
        ui: &mut Ui<'_>,
        shared: &mut Shared,
        music: &mut Music<'_>,
        next: Option<&QueueTrack>,
        (used, song): (Used, &Response),
    ) {
        let page = used.cover.as_ref().filter(|(button, _)| button.clicked());
        on_song(ui, shared, used.named.or(page.map(|(_, page)| SongEvent::Open(page.clone()))));
        if let Some((next, line)) = next.zip(used.next) {
            on_next(ui, shared, music.queue, next, line);
        }
        if let Some((event, track)) = used.lyrics.zip(music.words.value.as_ref()) {
            on_lyrics(ui, shared, Named::from(track), event);
        }
        let keys = used.cover.as_ref().map_or(song, |(button, _)| button);
        self.menu(ui, shared, music.player, Spot::with_keys(song, keys));
    }

    /// The menu of what plays, for a right click on its cover and names.
    fn menu(&mut self, ui: &mut Ui<'_>, shared: &Shared, player: &Player, spot: Spot<'_>) {
        let (now, from) = (&player.now, player.source().filter(|source| shared.has(source)));
        let liked = now.file.as_deref().is_some_and(|file| shared.likes.has(file));
        let lyrics = now.file.as_deref().is_some_and(|file| shared.lyrics.wanted(file));
        let playlists = shared.known_playlists();
        let menu = PlayingMenu { now, liked, lyrics, from: from.as_ref(), playlists };
        match menu_on(ui, spot, || menu.menu()).event {
            Some(PlayerEvent::UpNext) => self.beside = Beside::UpNext,
            Some(event) => shared.later(ui, |model, ui| on_menu(model, ui, event)),
            None => {}
        }
    }

    /// It lies above the rest.
    fn choice(&mut self, ui: &mut Ui<'_>, top: f32) {
        let height = choice_height(ui, top);
        let place = |ui: &mut Ui<'_>| {
            let row = ui.row().absolute().top(0).right(space::WIDE).h(height).items_end();
            row.children(|ui| {
                ui.segmented(&mut self.beside).aria_label("Beside the cover").children(|g| {
                    g.item(Beside::Lyrics, "Lyrics");
                    g.item(Beside::UpNext, "Up next");
                });
            });
        };
        ui.key("choice", place);
    }

    /// The lyrics, as far as they are read.
    fn words(
        &mut self,
        ui: &mut Ui<'_>,
        shared: &mut Shared,
        music: &Music<'_>,
        (size, colours): (f32, &Stage),
    ) {
        let now = &music.player.now;
        if let Some(track) = &music.words.value {
            shared.lyrics.note(track);
        }
        let Some(track) = &music.words.value else {
            ui.column().fill().justify_center().children(|ui| loaded(ui, music.words, |_, _| {}));
            return;
        };
        if track.timed.is_empty() {
            if let Some(event) = untimed(ui, track, size, shared.lyrics.step(&track.file)) {
                on_lyrics(ui, shared, Named::from(track), event);
            }
            return;
        }
        let playing = now.state == State::Playing;
        let position = music.player.position(ui);
        let can_seek = now.can_seek != Some(false);
        match self.timed(ui, track, (position, playing, can_seek), (size, colours)) {
            Some(LineAction::Seek(start)) => shared.control(ui, args!["seek", format!("{start:.2}")]),
            Some(LineAction::Copy(text)) => copy(ui, &text, "Copied"),
            None => {}
        }
        if playing {
            ui.request_repaint_after(Duration::from_millis(60));
        }
    }

    /// Lyrics that follow the music. Returns what was asked of a line.
    fn timed(
        &mut self,
        ui: &mut Ui<'_>,
        track: &Details,
        (position, playing, can_seek): (Option<f64>, bool, bool),
        (size, colours): (f32, &Stage),
    ) -> Option<LineAction> {
        ui.stack().fill().children(|ui| {
            let seek = ui.key(&track.file, |ui| {
                let look = (size, colours.unsung);
                self.lyrics.show(ui, &track.timed, position, playing, look, can_seek)
            });
            let [top, bottom] = colours.colours;
            fade_edge(ui, Edge::Top, space::WIDE, top);
            fade_edge(ui, Edge::Bottom, space::WIDE, bottom);
            if self.lyrics.is_away() {
                ui.row().absolute().bottom(space::PAGE).right(0).children(|ui| {
                    if ui.button("Follow the song").icon(IconName::Mic).primary().clicked() {
                        self.lyrics.follow();
                    }
                });
            }
            seek
        })
    }
}

/// The room above the lyrics, which has the choice at its end. Where that begins `top` lower, it does so with large
/// text too.
fn choice_height(ui: &Ui<'_>, top: f32) -> f32 {
    if top > 0.0 {
        top + size::STAGE_CHOICE.max(ui.theme().control_height + space::PAGE)
    } else {
        size::STAGE_CHOICE
    }
}

/// Does what was chosen in the menu of what plays. What the bar has buttons for is done there.
fn on_menu(model: &mut Model, ui: &mut Ui<'_>, event: PlayerEvent) {
    match event {
        PlayerEvent::Song(action) => model.on_playing(ui, action),
        PlayerEvent::Open(source) => model.open(ui, source),
        PlayerEvent::Stop => model.shared.control(ui, args!["stop"]),
        PlayerEvent::Add(target) => {
            let urls = model.player.now.url.iter().cloned().collect();
            model.suggestions.add_to(ui, &mut model.shared, urls, target);
        }
        _ => {}
    }
}

/// Does what was asked of the song.
fn on_song(ui: &mut Ui<'_>, shared: &Shared, event: Option<SongEvent>) {
    match event {
        Some(SongEvent::Open(source)) => shared.later(ui, |model, ui| model.open(ui, source)),
        Some(SongEvent::Like(_)) => shared.later(ui, |model, ui| model.like_playing(ui)),
        None => {}
    }
}

fn art_of(ui: &Ui<'_>, shared: &mut Shared, file: Option<&str>, side: f32) -> Art {
    file.map_or(Art::None, |file| shared.covers.track(ui, file, side))
}
