//! The track that plays: its cover, what comes next, and its lyrics in time with it.

use std::time::Duration;

use cpui::{Gradient, IconName, Response, Ui};

use crate::args;
use crate::components::empty::empty;
use crate::components::fade_edge::{Edge, fade_edge};
use crate::components::like_button::SongEvent;
use crate::components::loaded::loaded;
use crate::components::lyrics::Lyrics;
use crate::components::menus::known::Known;
use crate::components::menus::player::PlayingMenu;
use crate::components::menus::thing::LineAction;
use crate::components::menus::{Spot, menu_on};
use crate::components::player_bar::PlayerEvent;
use crate::components::queue_list::{MoveKeys, QueueEvent, QueueList};
use crate::components::track_stage::TrackStage;
use crate::state::client::{Client, Playback, State};
use crate::state::covers::Art;
use crate::state::library::{self, Details};
use crate::state::loaded::Loaded;
use crate::state::model::Model;
use crate::state::picked::{Picked, copy};
use crate::state::player::Player;
use crate::state::queue::Queue;
use crate::state::shared::Shared;
use crate::theme::{self, Stage, Tint, size, space, text};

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
        if self.file != now.file {
            self.file.clone_from(&now.file);
            self.lyrics = Lyrics::default();
            music.words.clear();
            if let Some(file) = now.file.clone() {
                let show = move |client: &dyn Client| library::show(client, &file);
                shared.load(ui, music.words, |model| &mut model.words, show);
            }
        }
        if !now.has_song() {
            let hint = "Play something from the library. Its cover and lyrics appear here.";
            empty(ui, IconName::Music, "Nothing is playing", hint);
            return;
        }
        let colours = theme::stage(ui.theme(), tint);
        ui.with_theme(colours.theme, |ui| {
            let ink = ui.theme().foreground;
            let [top, bottom] = colours.colours;
            let stage = ui.column().fill().bg_gradient(Gradient::linear(180.0, top, bottom)).text_color(ink);
            stage.children(|ui| self.stage(ui, shared, music, &colours));
        });
    }

    fn stage(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, music: Music<'_>, colours: &Stage) {
        let now = &music.player.now;
        let next = music.queue.next(now.repeat).cloned();
        let wordless = self.beside == Beside::Lyrics && is_wordless(music.words, now);
        let measures = Measures::of((music.width, ui.window_size().1), wordless, next.is_some());
        let art = art_of(ui, shared, now.file.as_deref(), measures.side);
        let next_art = next.as_ref().map(|next| art_of(ui, shared, next.file.as_deref(), size::COVER_ROW));
        let after = next.as_ref().zip(next_art.as_ref());
        let liked = now.file.as_deref().is_some_and(|file| shared.likes.has(file));
        let stage = TrackStage { now, art: &art, side: measures.side, width: measures.names, liked, after };
        if wordless {
            let (opened, song) = without_words(ui, &stage, &measures);
            on_song(ui, shared, opened);
            self.menu(ui, shared, music.player, &song);
            // Where it is beside the lyrics.
            let top = ui.row().absolute().top(0).right(space::WIDE);
            top.children(|ui| self.choice(ui));
            return;
        }
        ui.row().fill().px(space::WIDE).gap(space::WIDE).children(|ui| {
            let song = ui.column().h_fill().py(space::WIDE).justify_center().gap(space::LARGE);
            let ((), song) = song.children_with_response(|ui| {
                stage.cover(ui);
                let opened = stage.names(ui, measures.lines);
                on_song(ui, shared, opened);
                stage.next(ui);
            });
            self.menu(ui, shared, music.player, &song);
            ui.column().fill().children(|ui| {
                ui.row().w_fill().justify_end().children(|ui| self.choice(ui));
                match self.beside {
                    Beside::Lyrics => self.words(ui, shared, &music, (measures.lyric, colours)),
                    Beside::UpNext => up_next(ui, shared, music),
                }
            });
        });
    }

    /// The menu of what plays, for a right click on its cover and names.
    fn menu(&mut self, ui: &mut Ui<'_>, shared: &Shared, player: &Player, song: &Response) {
        let (now, from) = (&player.now, player.source().filter(|source| shared.has(source)));
        let liked = now.file.as_deref().is_some_and(|file| shared.likes.has(file));
        let playlists = shared.known_playlists();
        let menu = PlayingMenu { now, liked, from: from.as_ref(), playlists };
        match menu_on(ui, Spot::of(song), || menu.menu()).event {
            Some(PlayerEvent::UpNext) => self.beside = Beside::UpNext,
            Some(event) => shared.later(ui, |model, ui| on_menu(model, ui, event)),
            None => {}
        }
    }

    fn choice(&mut self, ui: &mut Ui<'_>) {
        ui.row().h(size::STAGE_CHOICE).items_end().children(|ui| {
            ui.segmented(&mut self.beside).aria_label("Beside the cover").children(|g| {
                g.item(Beside::Lyrics, "Lyrics");
                g.item(Beside::UpNext, "Up next");
            });
        });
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
        let Some(track) = &music.words.value else {
            ui.column().fill().justify_center().children(|ui| loaded(ui, music.words, |_, _| {}));
            return;
        };
        if track.timed.is_empty() {
            untimed(ui, track, size);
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
            fade_edge(ui, Edge::Top, top);
            fade_edge(ui, Edge::Bottom, bottom);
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

fn is_wordless(words: &Loaded<Details>, now: &Playback) -> bool {
    let none = |track: &Details| track.timed.is_empty() && track.lyrics.is_empty();
    now.file.is_none() || words.value.as_ref().is_some_and(none)
}

/// Lyrics without times, for the user to scroll.
fn untimed(ui: &mut Ui<'_>, track: &Details, size: f32) {
    ui.key(&track.file, |ui| {
        ui.scroll().fill().py(space::WIDE).gap(size * 0.4).children(|ui| {
            ui.text("These lyrics have no times, so they do not follow the music.").muted().text_sm();
            for line in track.lyrics.lines() {
                ui.text(line).w_fill().text_size(size).line_height(size * 1.25).selectable();
            }
        });
    });
}

/// How large the parts of the stage are.
struct Measures {
    /// The cover is beside its names, not above them.
    beside: bool,
    /// Of the cover.
    side: f32,
    /// Width of the names, and the lines of the title.
    names: f32,
    lines: u32,
    /// Size of the lyrics.
    lyric: f32,
}

impl Measures {
    /// `width` is that of the page, and `height` that of the window.
    fn of((width, height): (f32, f32), wordless: bool, has_next: bool) -> Measures {
        let height = height - size::PLAYER_BAR;
        // Below the cover: the names, and what comes next.
        let (names, after) = (
            if height < size::ROOMY_FROM { size::STAGE_NAMES_LOW } else { size::STAGE_NAMES },
            size::STAGE_NEXT,
        );
        let room = height - 2.0 * space::WIDE - names - if has_next { after } else { 0.0 };
        // In a low window, what would be below the cover is beside it when no lyrics are there.
        let beside = wordless && height < size::ROOMY_FROM;
        let room = if beside { height - 2.0 * space::WIDE } else { room };
        let side = room.min(width * size::STAGE_SHARE).clamp(size::COVER_STAGE_MIN, size::COVER_STAGE);
        let side = (side / size::COVER_STAGE_STEP).floor() * size::COVER_STAGE_STEP;
        let names = if beside { width - side - 3.0 * space::WIDE } else { side };
        Measures {
            beside,
            side,
            names: names.min(size::COVER_STAGE),
            lines: if beside || side >= size::STAGE_TWO_LINES_FROM { 2 } else { 1 },
            lyric: if width - side < size::LYRIC_FROM { text::LYRIC_NARROW } else { text::LYRIC },
        }
    }
}

/// Does what was chosen in the menu of what plays.
fn on_menu(model: &mut Model, ui: &mut Ui<'_>, event: PlayerEvent) {
    match event {
        PlayerEvent::Song(action) => model.on_playing(ui, action),
        PlayerEvent::Open(source) => model.open(ui, source),
        PlayerEvent::Stop => model.shared.control(ui, args!["stop"]),
        PlayerEvent::Add(target) => {
            let urls = model.player.now.url.iter().cloned().collect();
            model.suggestions.add_to(ui, &mut model.shared, urls, target);
        }
        // The buttons of the bar.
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

/// The song alone in the middle, and why no lyrics are there. Returns what was clicked.
fn without_words(
    ui: &mut Ui<'_>,
    stage: &TrackStage<'_>,
    measures: &Measures,
) -> (Option<SongEvent>, Response) {
    let why = match stage.now.file {
        Some(_) => "No lyrics. Maintenance → Lyrics can look for them.",
        None => "This song is not in your library, so its lyrics are not known.",
    };
    let around = if measures.beside { ui.row() } else { ui.column() };
    let gap = if measures.beside { space::WIDE } else { space::LARGE };
    around.fill().center().gap(gap).children_with_response(|ui| {
        stage.cover(ui);
        ui.column().gap(space::LARGE).children(|ui| {
            let opened = stage.names(ui, measures.lines);
            stage.next(ui);
            ui.text(why).muted().text_sm();
            opened
        })
    })
}

fn art_of(ui: &Ui<'_>, shared: &mut Shared, file: Option<&str>, side: f32) -> Art {
    file.map_or(Art::None, |file| shared.covers.track(ui, file, side))
}

/// What plays after this song.
fn up_next(ui: &mut Ui<'_>, shared: &mut Shared, Music { player, queue, keys, .. }: Music<'_>) {
    let now = &player.now;
    let area = ui.column().fill().py(space::MEDIUM);
    let event = area.children(|ui| match &now.player {
        None => {
            ui.text("What comes after this song is shown once it plays.").muted();
            None
        }
        Some(player) if !queue.is_known() => {
            ui.text(format_args!("Only mpv has a list that can be shown here, not {player}.")).muted();
            None
        }
        _ => {
            let mut event = None;
            loaded(ui, &queue.tracks, |ui, tracks| {
                let playing = now.state == State::Playing;
                let Shared { covers, playlists, likes, .. } = &mut *shared;
                let known = Known { playlists: playlists.value.as_deref().unwrap_or_default(), likes };
                let list = QueueList { tracks, repeat: now.repeat, playing, keys, known };
                event = list.show(ui, |ui, file| {
                    file.map_or(Art::None, |file| covers.track(ui, file, size::COVER_ROW))
                });
            });
            event
        }
    });
    match event {
        Some(QueueEvent::Jump(id)) => queue.jump(ui, shared, &id),
        Some(QueueEvent::Remove(id)) => queue.remove(ui, shared, &id),
        Some(QueueEvent::Move(id, gap)) => queue.move_to(ui, shared, &id, gap),
        Some(QueueEvent::Clear) => queue.clear(ui, shared),
        Some(QueueEvent::Song(song, action)) => {
            shared.later(ui, |model, ui| model.on_songs(ui, &Picked::song(song), action));
        }
        Some(QueueEvent::PlayLibrary) => shared.play_library(ui),
        None => {}
    }
}
