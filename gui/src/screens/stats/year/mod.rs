//! The review of a year: one chapter fills the page, in the colours of its cover.

mod earlier;
mod parts;
mod picture;

use cpui::{Color, Gradient, IconName, Key, Motion, Shortcut, Ui};

use self::earlier::earlier;
use self::picture::{Card, save_picture};
use super::on_stats;
use crate::components::back_button::back_button;
use crate::components::chapter_line::chapter_line;
use crate::components::loaded::loaded_from_library;
use crate::components::menus::known::Known;
use crate::components::own_keys::{are_keys_kept, keep_keys};
use crate::components::play_cover::{CoverUse, cover_button};
use crate::components::stats::{StatsEvent, thing_menu};
use crate::state::covers::Covers;
use crate::state::shared::Shared;
use crate::state::year::{Chapter, Review, Year, save_title};
use crate::theme::{self, DISPLAY, Tint, grown, motion, size, space, spread, text};

/// What the last chapter is called, which tells where earlier years come from.
const EARLIER: &str = "Earlier years";

/// The page, and the colours it moves from and to.
#[derive(Default)]
pub struct YearPage {
    before: Tint,
    now: Tint,
}

impl YearPage {
    /// `turned` goes from 1, when another chapter was opened, to 0, when it is in its place.
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, year: &mut Year) {
        year.read(ui, shared);
        keys(ui, year);
        let (turned, back) = year.turned;
        let (to, moves) = (f32::from(turned), Motion::new(motion::CHAPTER).ease_out());
        let left = (ui.animate_with("chapter", to, moves) - to).abs();
        self.follow(shared, year.chapter(), left);
        let stage = theme::stage(&shared.look, ui.theme(), self.now.mix(self.before, left));
        ui.with_theme(stage.theme, |ui| {
            let ink = ui.theme().foreground;
            let [top, bottom] = stage.colours;
            let page = ui.column().fill().bg_gradient(Gradient::linear(180.0, top, bottom)).text_color(ink);
            page.px(space::WIDE).pt(space::PAGE + shared.top()).pb(space::PAGE).gap(space::MEDIUM).children(
                |ui| {
                    let way = size::CHAPTER_WAY * left * if back { -1.0 } else { 1.0 };
                    content(ui, shared, year, stage.colours, way);
                },
            );
        });
    }

    /// Takes the colours of the cover of `chapter` once they are known; until then those before stay.
    fn follow(&mut self, shared: &mut Shared, chapter: Option<&Chapter>, left: f32) {
        let file = chapter.and_then(|chapter| chapter.files.first());
        let palette = match file {
            Some(file) => shared.covers.palette(file),
            None => Some(None),
        };
        let Some(palette) = palette else { return };
        let tint = palette.map(Tint::from).unwrap_or_default();
        if tint != self.now {
            (self.before, self.now) = (self.now.mix(self.before, left), tint);
        }
    }
}

/// What is on the background. The chapter is `way` beside its place.
fn content(ui: &mut Ui<'_>, shared: &mut Shared, year: &mut Year, colours: [Color; 2], way: f32) {
    let reading = shared.reading.now(ui);
    loaded_from_library(ui, &year.review, reading, |_, _| {});
    let Some(review) = &year.review.value else { return };
    let chosen = head(ui, shared, (review, year.chapter()), colours);
    ui.stack().fill().children(|ui| {
        ui.key(year.open(), |ui| {
            let place = ui.row().fill().translate(way, 0.0).items_center().justify_center();
            place.gap(space::WIDE).children(|ui| match year.chapter() {
                Some(chapter) => about(ui, shared, chapter),
                None => earlier(ui, shared, review),
            });
        });
    });
    let names = review.chapters.iter().map(|it| it.title.as_str()).chain([EARLIER]);
    let there = chapter_line(ui, &names.collect::<Vec<_>>(), year.open());
    if !review.note.is_empty() && !review.chapters.is_empty() {
        let line = ui.row().w_fill().justify_center();
        line.children(|ui| drop(ui.text(&review.note).muted().text_sm()));
    }
    if let Some(chosen) = chosen {
        year.choose(Some(chosen));
    } else if let Some(there) = there {
        year.go_to(there);
    }
}

/// The arrows go from chapter to chapter. Space is in `app/keys.rs`: it belongs to the player first.
fn keys(ui: &mut Ui<'_>, year: &mut Year) {
    if are_keys_kept() {
        return;
    }
    let pressed = |ui: &Ui<'_>, key| ui.input().shortcuts.contains(&Shortcut::new(key));
    for (key, back) in [(Key::Left, true), (Key::Right, false)] {
        if pressed(ui, key) && ui.take_key(key) {
            year.step(back);
        }
    }
}

/// The year and what can be done with it. Returns another year.
fn head(
    ui: &mut Ui<'_>,
    shared: &mut Shared,
    (review, chapter): (&Review, Option<&Chapter>),
    colours: [Color; 2],
) -> Option<i32> {
    let mut year = review.year;
    let narrow = ui.window_size().0 / spread(&ui.theme()) < size::YEAR_WIDE_FROM;
    ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        back_button(ui, shared.here.back.as_deref());
        ui.title("Your year").font(DISPLAY).font_bold();
        let mut years: Vec<_> = review.years.iter().rev().map(|&year| (year, year.to_string())).collect();
        if !review.years.contains(&review.year) {
            years.insert(0, (review.year, review.year.to_string()));
        }
        let width = grown(&ui.theme(), size::INPUT_COUNT);
        let choice = ui.select(&mut year, &years).aria_label("Year").w(width).response();
        keep_keys(&choice);
        ui.spacer();
        let songs = review.top_songs();
        if button(ui, "Play top songs", IconName::Play, narrow, songs.is_empty()) {
            shared.play_most_played(ui, &songs);
        }
        let busy = shared.jobs.runs(&save_title(review.year));
        if button(ui, "Save as playlist", IconName::Plus, narrow, songs.is_empty() || busy) {
            shared.save_top_songs(ui, review.year);
        }
        if button(ui, "Save as picture", IconName::Image, true, chapter.is_none()) {
            chapter.into_iter().for_each(|it| {
                save_picture(ui, shared, Card::of(ui, review.year, it, colours, &shared.opened.fonts.fonts))
            });
        }
    });
    (year != review.year).then_some(year)
}
/// Only its icon if `short`.
fn button(ui: &mut Ui<'_>, name: &str, icon: IconName, short: bool, off: bool) -> bool {
    let button = ui.button(name).icon(icon).outline().disabled(off);
    if short { button.icon_only().tooltip(name).clicked() } else { button.clicked() }
}

/// The height that a chapter has on the page.
fn room(ui: &Ui<'_>, shared: &Shared) -> f32 {
    ui.window_size().1 - shared.top() - size::PLAYER_BAR - size::YEAR_AROUND
}

/// Text in the middle of the height while there is room for it, and scrolled when there is not.
fn words(ui: &mut Ui<'_>, room: f32, content: impl FnOnce(&mut Ui<'_>)) {
    ui.scroll().fill().max_w(size::YEAR_WORDS).children(|ui| {
        let text = ui.column().w_fill().min_h(room).justify_center().gap(space::LARGE).pr(space::MEDIUM);
        text.children(content);
    });
}

fn headline(ui: &mut Ui<'_>, sentence: &str) {
    let low = ui.window_size().1 < size::ROOMY_FROM;
    let size = if low { text::LYRIC_NARROW } else { text::FINDING };
    let line = ui.text(sentence).font(DISPLAY).font_bold().text_size(size).line_height(size * 1.15);
    line.w_fill().selectable();
}

/// The cover of `chapter` and what it tells, beside each other. For something in a row, `room` high.
fn tell(
    ui: &mut Ui<'_>,
    (covers, known): (&mut Covers, Known<'_>),
    chapter: &Chapter,
    room: f32,
) -> Option<StatsEvent> {
    let mut event = None;
    if let Some(file) = chapter.files.first() {
        let side = room.min(ui.window_size().0 * size::YEAR_COVER_PART);
        let side = side.clamp(size::COVER_STAGE_MIN, size::COVER_YEAR);
        let side = (side / size::COVER_STAGE_STEP).floor() * size::COVER_STAGE_STEP;
        let (does, label, thing) = parts::hero_of(&chapter.parts, file);
        let way = if matches!(does, StatsEvent::Play(_)) { CoverUse::Play } else { CoverUse::Open };
        let art = covers.track(ui, file, side);
        let button = cover_button(ui, (&art, file, side), way, &label, true);
        let asked = thing.and_then(|thing| thing_menu(ui, (&button, &button), &thing, known));
        event = asked.or(button.clicked().then_some(does));
    }
    words(ui, room, |ui| {
        ui.column().w_fill().gap(space::TIGHT).children(|ui| {
            ui.text(&chapter.title).muted();
            headline(ui, &chapter.headline);
        });
        event = parts::show(ui, (covers, known), &chapter.parts).or(event.take());
        if !chapter.note.is_empty() {
            ui.text(&chapter.note).muted().text_sm().w_fill();
        }
    });
    event
}

fn about(ui: &mut Ui<'_>, shared: &mut Shared, chapter: &Chapter) {
    let room = room(ui, shared);
    let Shared { covers, playlists, likes, lyrics, .. } = &mut *shared;
    let known = Known { playlists: playlists.value.as_deref().unwrap_or_default(), likes, lyrics };
    if let Some(event) = tell(ui, (covers, known), chapter, room) {
        on_stats(ui, shared, event);
    }
}
