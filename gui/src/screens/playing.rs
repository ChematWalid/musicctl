//! The track that plays: its cover, what comes next, and its lyrics in time with it.

use std::time::Duration;

use cpui::{Color, Gradient, IconName, Ui};

use crate::args;
use crate::components::empty::empty;
use crate::components::loaded::loaded;
use crate::components::lyrics::Lyrics;
use crate::components::queue_list::{MoveKeys, QueueEvent, QueueList};
use crate::components::track_stage::TrackStage;
use crate::state::client::{Client, Playback, State};
use crate::state::covers::Art;
use crate::state::library::{self, Details};
use crate::state::loaded::Loaded;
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
    pub keys: MoveKeys,
}

#[derive(Default)]
pub struct Playing {
    pub beside: Beside,
    details: Loaded<Details>,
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
            self.details.clear();
            if let Some(file) = now.file.clone() {
                let show = move |client: &dyn Client| library::show(client, &file);
                shared.load(ui, &mut self.details, |gui| &mut gui.playing.details, show);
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
        let wordless = self.beside == Beside::Lyrics && self.is_wordless(now);
        let measures = Measures::of(ui.window_size(), wordless, next.is_some());
        let art = art_of(ui, shared, now.file.as_deref(), measures.side);
        let next_art = next.as_ref().map(|next| art_of(ui, shared, next.file.as_deref(), size::COVER_ROW));
        let after = next.as_ref().zip(next_art.as_ref());
        let stage = TrackStage { now, art: &art, side: measures.side, width: measures.names, after };
        if wordless {
            without_words(ui, &stage, &measures);
            // Where it is beside the lyrics.
            let top = ui.row().absolute().top(0).right(space::WIDE);
            top.children(|ui| self.choice(ui));
            return;
        }
        ui.row().fill().px(space::WIDE).gap(space::WIDE).children(|ui| {
            ui.column().h_fill().py(space::WIDE).justify_center().gap(space::LARGE).children(|ui| {
                stage.cover(ui);
                stage.names(ui, measures.lines);
                stage.next(ui);
            });
            ui.column().fill().children(|ui| {
                ui.row().w_fill().justify_end().children(|ui| self.choice(ui));
                match self.beside {
                    Beside::Lyrics => self.words(ui, shared, music.player, (measures.lyric, colours)),
                    Beside::UpNext => up_next(ui, shared, music),
                }
            });
        });
    }

    fn is_wordless(&self, now: &Playback) -> bool {
        let none = |track: &Details| track.timed.is_empty() && track.lyrics.is_empty();
        now.file.is_none() || self.details.value.as_ref().is_some_and(none)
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
        player: &Player,
        (size, colours): (f32, &Stage),
    ) {
        let now = &player.now;
        let Some(track) = &self.details.value else {
            ui.column().fill().justify_center().children(|ui| loaded(ui, &self.details, |_, _| {}));
            return;
        };
        if track.timed.is_empty() {
            ui.key(&track.file, |ui| {
                ui.scroll().fill().py(space::WIDE).gap(size * 0.4).children(|ui| {
                    ui.text("These lyrics have no times, so they do not follow the music.").muted().text_sm();
                    for line in track.lyrics.lines() {
                        ui.text(line).w_fill().text_size(size).line_height(size * 1.25).selectable();
                    }
                });
            });
            return;
        }
        let playing = now.state == State::Playing;
        let position = player.position(ui);
        let seek = ui.stack().fill().children(|ui| {
            let seek = ui.key(&track.file, |ui| {
                let look = (size, colours.unsung);
                self.lyrics.show(ui, &track.timed, position, playing, look)
            });
            fade(ui, colours.colours);
            if self.lyrics.is_away() {
                ui.row().absolute().bottom(space::PAGE).right(0).children(|ui| {
                    if ui.button("Follow the song").icon(IconName::Mic).primary().clicked() {
                        self.lyrics.follow();
                    }
                });
            }
            seek
        });
        if let Some(start) = seek.filter(|_| now.can_seek != Some(false)) {
            shared.control(ui, args!["seek", format!("{start:.2}")]);
        }
        if playing {
            ui.request_repaint_after(Duration::from_millis(60));
        }
    }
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
    fn of((width, height): (f32, f32), wordless: bool, has_next: bool) -> Measures {
        let (width, height) = (width - size::SIDEBAR, height - size::PLAYER_BAR);
        // Below the cover: the names, and what comes next.
        let (names, after) = (if height < size::ROOMY_FROM { 88.0 } else { 150.0 }, 64.0);
        let room = height - 2.0 * space::WIDE - names - if has_next { after } else { 0.0 };
        // In a low window, what would be below the cover is beside it when no lyrics are there.
        let beside = wordless && height < size::ROOMY_FROM;
        let room = if beside { height - 2.0 * space::WIDE } else { room };
        // In steps: each size is read from the file again.
        let side = (room.min(width * 0.4).min(size::COVER_STAGE) / 20.0).floor().max(6.0) * 20.0;
        let names = if beside { width - side - 3.0 * space::WIDE } else { side };
        Measures {
            beside,
            side,
            names: names.min(size::COVER_STAGE),
            lines: if beside || side >= 300.0 { 2 } else { 1 },
            lyric: if width - side < 560.0 { text::LYRIC_NARROW } else { text::LYRIC },
        }
    }
}

/// The song alone in the middle, and why no lyrics are there.
fn without_words(ui: &mut Ui<'_>, stage: &TrackStage<'_>, measures: &Measures) {
    let why = match stage.now.file {
        Some(_) => "No lyrics. Maintenance → Lyrics can look for them.",
        None => "This song is not in your library, so its lyrics are not known.",
    };
    let around = if measures.beside { ui.row() } else { ui.column() };
    let gap = if measures.beside { space::WIDE } else { space::LARGE };
    around.fill().center().gap(gap).children(|ui| {
        stage.cover(ui);
        ui.column().gap(space::LARGE).children(|ui| {
            stage.names(ui, measures.lines);
            stage.next(ui);
            ui.text(why).muted().text_sm();
        });
    });
}

fn art_of(ui: &Ui<'_>, shared: &mut Shared, file: Option<&str>, side: f32) -> Art {
    file.map_or(Art::None, |file| shared.covers.track(ui, file, side))
}

/// What plays after this song.
fn up_next(ui: &mut Ui<'_>, shared: &mut Shared, Music { player, queue, keys }: Music<'_>) {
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
                let list = QueueList { tracks, repeat: now.repeat, playing, keys };
                event = list.show(ui, |ui, file| art_of(ui, shared, file, size::COVER_ROW));
            });
            event
        }
    });
    match event {
        Some(QueueEvent::Jump(id)) => queue.jump(ui, shared, &id),
        Some(QueueEvent::Remove(id)) => queue.remove(ui, shared, &id),
        Some(QueueEvent::Move(id, gap)) => queue.move_to(ui, shared, &id, gap),
        Some(QueueEvent::Clear) => queue.clear(ui, shared),
        Some(QueueEvent::PlayLibrary) => shared.play_library(ui),
        None => {}
    }
}

/// Lets the lines at the top and the bottom fade into the background, which is `colours` there.
fn fade(ui: &mut Ui<'_>, [top, bottom]: [Color; 2]) {
    let down = Gradient::linear(180.0, top, top.alpha(0.0));
    ui.column().absolute().top(0).left(0).right(0).h(space::WIDE).bg_gradient(down).children(|_| {});
    let up = Gradient::linear(0.0, bottom, bottom.alpha(0.0));
    ui.column().absolute().bottom(0).left(0).right(0).h(space::WIDE).bg_gradient(up).children(|_| {});
}

#[cfg(test)]
impl Playing {
    /// Whether the lyrics of the track that plays are there.
    pub fn is_ready(&self) -> bool {
        self.details.value.is_some()
    }
}
